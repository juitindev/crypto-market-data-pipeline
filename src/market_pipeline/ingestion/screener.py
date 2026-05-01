"""
=============================================================================
Module: ingestion/screener.py
Dynamic symbol screener for Binance USD-M Futures.

Pulls /fapi/v1/exchangeInfo and /fapi/v1/ticker/24hr, applies
liquidity tiers + a volatility-weighted score, and caches the
result in Redis (1h TTL).
=============================================================================
"""
import json
import logging
import math
import os

import aiohttp
import redis.asyncio as redis

logger = logging.getLogger(__name__)

# Stablecoin pairs that are never useful for screener results.
SYMBOL_BLACKLIST = {
    'USDCUSDT', 'BUSDUSDT', 'TUSDUSDT', 'FDUSDUSDT',
    'USDTUSDT', 'DAIUSDT', 'FRAXUSDT',
}

# Per-symbol liquidity floor (24h quote-volume USD).
LIQUIDITY_TIERS = {
    'BTCUSDT':  500_000_000,
    'ETHUSDT':  300_000_000,
    'default':   30_000_000,
}

CACHE_KEY = "screener:whitelist"
CACHE_TTL = 3600


class SymbolScreener:
    """Dynamic symbol screener for Binance USD-M Futures perpetuals."""

    def __init__(self, redis_url: str | None = None):
        self.base_url = "https://fapi.binance.com"
        url = redis_url or os.getenv("REDIS_URL", "redis://localhost:6379/0")
        self.redis = redis.from_url(url, decode_responses=True)

    async def get_dynamic_whitelist(
        self, limit: int = 20, sort_by: str = "score"
    ) -> list:
        """Return the top-`limit` symbols sorted by `sort_by`.

        sort_by: 'score' (volatility * log10(volume)), 'volume', 'volatility'
        """
        try:
            cached = await self.redis.get(f"{CACHE_KEY}:{sort_by}:{limit}")
            if cached:
                result = json.loads(cached)
                logger.debug(f"whitelist cache hit ({len(result)} symbols)")
                return result
        except Exception:
            pass

        result = await self._fetch_whitelist(limit, sort_by)

        try:
            await self.redis.setex(
                f"{CACHE_KEY}:{sort_by}:{limit}",
                CACHE_TTL,
                json.dumps(result),
            )
        except Exception:
            pass

        return result

    async def _fetch_whitelist(self, limit: int, sort_by: str) -> list:
        exchange_info_url = f"{self.base_url}/fapi/v1/exchangeInfo"
        ticker_url        = f"{self.base_url}/fapi/v1/ticker/24hr"

        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(exchange_info_url, timeout=aiohttp.ClientTimeout(total=8)) as r:
                    if r.status != 200:
                        logger.error(f"exchangeInfo failed: {r.status}")
                        return ["BTC/USDT"]
                    info = await r.json()

                valid_symbols = {
                    s['symbol']
                    for s in info.get('symbols', [])
                    if s.get('status') == 'TRADING'
                    and s.get('contractType') == 'PERPETUAL'
                    and s.get('quoteAsset') == 'USDT'
                }

                async with session.get(ticker_url, timeout=aiohttp.ClientTimeout(total=8)) as r:
                    if r.status != 200:
                        logger.error(f"ticker failed: {r.status}")
                        return ["BTC/USDT"]
                    tickers = await r.json()

            valid_pairs = []
            for item in tickers:
                symbol = item['symbol']
                if symbol not in valid_symbols or symbol in SYMBOL_BLACKLIST:
                    continue

                vol_usd      = float(item['quoteVolume'])
                volatility   = abs(float(item['priceChangePercent']))
                min_liq      = LIQUIDITY_TIERS.get(symbol, LIQUIDITY_TIERS['default'])

                if vol_usd < min_liq:
                    continue

                std_symbol = symbol.replace("USDT", "/USDT")
                composite_score = volatility * math.log10(vol_usd + 1)

                valid_pairs.append({
                    'symbol':     std_symbol,
                    'volume':     vol_usd,
                    'volatility': volatility,
                    'score':      composite_score,
                })

                # Cache per-symbol 24h volume for downstream consumers.
                try:
                    await self.redis.setex(f"vol24h:{std_symbol}", 3600, str(vol_usd))
                except Exception:
                    pass

            sort_key = sort_by if sort_by in ('volume', 'volatility', 'score') else 'score'
            sorted_pairs = sorted(valid_pairs, key=lambda x: x[sort_key], reverse=True)
            whitelist = [p['symbol'] for p in sorted_pairs[:limit]]

            logger.info(f"whitelist built | sort={sort_key} | n={len(whitelist)}")
            return whitelist if whitelist else ["BTC/USDT"]

        except Exception as e:
            logger.error(f"whitelist fetch failed: {e}")
            return ["BTC/USDT"]

    async def invalidate_cache(self):
        try:
            keys = await self.redis.keys(f"{CACHE_KEY}:*")
            if keys:
                await self.redis.delete(*keys)
                logger.info("whitelist cache cleared")
        except Exception as e:
            logger.error(f"cache clear failed: {e}")
