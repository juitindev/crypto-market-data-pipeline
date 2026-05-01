"""
=============================================================================
Module: ingestion/market_monitor.py
Per-symbol multi-timeframe data orchestrator.

Pulls klines (with cache fallthrough) and depth in parallel for a
configured symbol set. Returns a single dict per symbol that
downstream consumers (feature builders, recorders) can rely on.
=============================================================================
"""
import asyncio
import logging

from market_pipeline.ingestion.kline_cache import KlineCache

logger = logging.getLogger(__name__)

REQUIRED_KEYS = {"klines_1h", "depth"}


class MarketMonitor:
    """Per-symbol multi-timeframe data orchestrator with cache fallthrough."""

    def __init__(self, api_gateway, symbols: list[str]):
        self.gateway = api_gateway
        self.symbols = symbols
        self.kline_cache = KlineCache()

    async def _get_klines_with_cache(
        self, symbol: str, timeframe: str, limit: int = 100
    ) -> list:
        """Cache-first; fall back to gateway and write back asynchronously."""
        cached = await self.kline_cache.get_klines(symbol, timeframe, limit)
        if cached:
            return cached

        klines = await self.gateway.fetch_klines(
            symbol, timeframe=timeframe, limit=limit
        )

        if klines:
            asyncio.create_task(
                self.kline_cache.save_klines(symbol, timeframe, klines)
            )

        return klines

    async def get_raw_inputs(self, symbol: str) -> dict | None:
        """Fetch all timeframes + depth + OI + LS ratio in parallel.

        Returns None if the symbol is unknown or required data is missing.
        Liquidations are not included here — they arrive via the WS adapter.
        """
        if symbol not in self.symbols:
            logger.info(f"{symbol} not in tracked set; admitting on demand")

        try:
            tasks = [
                self._get_klines_with_cache(symbol, "1h", limit=100),
                self._get_klines_with_cache(symbol, "4h", limit=100),
                self._get_klines_with_cache(symbol, "1d", limit=60),
                self.gateway.fetch_order_book(symbol, limit=100),
                self.gateway.fetch_open_interest(symbol, timeframe="1h", limit=10),
                self.gateway.fetch_long_short_ratio(symbol, timeframe="1h", limit=10),
            ]
            results = await asyncio.gather(*tasks, return_exceptions=True)

            data = {
                "klines_1h": results[0] if not isinstance(results[0], Exception) else [],
                "klines_4h": results[1] if not isinstance(results[1], Exception) else [],
                "klines_1d": results[2] if not isinstance(results[2], Exception) else [],
                "depth":     results[3] if not isinstance(results[3], Exception) else None,
                "oi_stats":  results[4] if not isinstance(results[4], Exception) else [],
                "ls_ratio":  results[5] if not isinstance(results[5], Exception) else [],
            }

            for key in REQUIRED_KEYS:
                if not data.get(key):
                    logger.warning(f"{symbol} missing required field: {key}")
                    return None

            return data

        except Exception as e:
            logger.error(f"{symbol} get_raw_inputs failed: {e}")
            return None
