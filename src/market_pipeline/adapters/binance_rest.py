"""
=============================================================================
Module: adapters/binance_rest.py
Public REST client for Binance USD-M Futures market data.

This adapter hits only unauthenticated endpoints. It contains no signed
requests, no account/balance access, and no order-management methods.
=============================================================================
"""
import asyncio
import logging

import aiohttp

from market_pipeline.adapters.base import BaseAdapter
from market_pipeline.schemas import Kline, OrderBookSnapshot

logger = logging.getLogger(__name__)


class BinanceRestAdapter(BaseAdapter):
    """Async REST client for Binance USD-M Futures public endpoints.

    Endpoints used:
      - /fapi/v1/klines
      - /fapi/v1/depth
      - /fapi/v1/ticker/price
      - /fapi/v1/premiumIndex
      - /fapi/v1/exchangeInfo
      - /futures/data/openInterestHist
      - /futures/data/globalLongShortAccountRatio
    """

    def __init__(self, base_url: str = "https://fapi.binance.com"):
        self.base_url = base_url
        self._market_info_cache: dict = {}
        self._exchange_info_cache: dict = {}
        logger.info(f"BinanceRestAdapter initialized | url={base_url}")

    def _format_symbol(self, symbol: str) -> str:
        return symbol.replace("/", "").upper()

    async def _async_get(self, endpoint: str, params: dict | None = None):
        url = f"{self.base_url}{endpoint}"
        max_retries = 4
        for attempt in range(max_retries + 1):
            try:
                async with aiohttp.ClientSession() as session:
                    async with session.get(url, params=params, timeout=10) as response:
                        if response.status == 200:
                            return await response.json()
                        if response.status in [429, 500, 502, 503, 504] and attempt < max_retries:
                            await asyncio.sleep(2 ** attempt)
                            continue
                        return None
            except Exception:
                if attempt < max_retries:
                    await asyncio.sleep(2 ** attempt)
                    continue
                return None
        return None

    async def load_exchange_info(self):
        """Load and cache exchange-wide trading rules. Required before per-symbol lookups."""
        data = await self._async_get('/fapi/v1/exchangeInfo')
        if not data:
            return
        for symbol_data in data.get('symbols', []):
            symbol = symbol_data['symbol']
            filters = {f['filterType']: f for f in symbol_data['filters']}
            self._market_info_cache[symbol] = {
                'tick_size': float(filters.get('PRICE_FILTER', {}).get('tickSize', 0.001)),
                'step_size': float(filters.get('LOT_SIZE', {}).get('stepSize', 0.001)),
            }
            self._exchange_info_cache[symbol] = symbol_data

    async def get_market_info(self, symbol: str) -> dict:
        """Return tick_size and step_size for a single symbol."""
        formatted_symbol = self._format_symbol(symbol)
        if not self._market_info_cache:
            await self.load_exchange_info()
        return self._market_info_cache.get(
            formatted_symbol, {'tick_size': 0.001, 'step_size': 0.001}
        )

    async def get_exchange_info(self, symbol: str) -> dict | None:
        """Return the full trading rules block for a single symbol."""
        formatted_symbol = self._format_symbol(symbol)
        if formatted_symbol in self._exchange_info_cache:
            return self._exchange_info_cache[formatted_symbol]
        if not self._exchange_info_cache:
            await self.load_exchange_info()
        if formatted_symbol in self._exchange_info_cache:
            return self._exchange_info_cache[formatted_symbol]
        logger.warning(f"{formatted_symbol} not found in exchange info")
        return None

    async def get_mark_price(self, symbol: str) -> dict | None:
        """Mark price / premium index. Public endpoint."""
        formatted_symbol = self._format_symbol(symbol)
        data = await self._async_get(
            "/fapi/v1/premiumIndex", {"symbol": formatted_symbol}
        )
        if data and 'markPrice' in data:
            return data
        return None

    async def get_market_price(self, symbol: str) -> float:
        """Latest trade price (last) from the public ticker endpoint."""
        d = await self._async_get(
            "/fapi/v1/ticker/price", {"symbol": self._format_symbol(symbol)}
        )
        return float(d['price']) if d else 0.0

    async def fetch_klines(
        self, symbol: str, timeframe: str = "1h", limit: int = 100
    ) -> list[Kline]:
        """Fetch historical OHLCV klines as a list of typed Pydantic models."""
        raw = await self._async_get(
            "/fapi/v1/klines",
            {"symbol": self._format_symbol(symbol), "interval": timeframe, "limit": limit},
        )
        if not raw:
            return []
        return [Kline.from_binance_rest(symbol, timeframe, row) for row in raw]

    async def fetch_order_book(
        self, symbol: str, limit: int = 100
    ) -> OrderBookSnapshot:
        """Fetch a depth snapshot as a typed OrderBookSnapshot."""
        raw = await self._async_get(
            "/fapi/v1/depth",
            {"symbol": self._format_symbol(symbol), "limit": limit},
        )
        if not raw:
            return OrderBookSnapshot(symbol=symbol)
        return OrderBookSnapshot.from_binance(symbol, raw)

    async def fetch_open_interest(
        self, symbol: str, timeframe: str = "1h", limit: int = 10
    ) -> list[dict]:
        """Fetch open-interest history. Returns raw rows from the futures-data endpoint."""
        return await self._async_get(
            "/futures/data/openInterestHist",
            {"symbol": self._format_symbol(symbol), "period": timeframe, "limit": limit},
        ) or []

    async def fetch_long_short_ratio(
        self, symbol: str, timeframe: str = "1h", limit: int = 10
    ) -> list[dict]:
        """Fetch global long/short account-ratio history. Returns raw rows."""
        return await self._async_get(
            "/futures/data/globalLongShortAccountRatio",
            {"symbol": self._format_symbol(symbol), "period": timeframe, "limit": limit},
        ) or []
