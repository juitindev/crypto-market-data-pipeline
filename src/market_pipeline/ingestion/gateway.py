"""
=============================================================================
Module: ingestion/gateway.py
Public-data gateway. Routes a request for a given symbol to the right
adapter and applies rate limiting on the way out.

This gateway is restricted to public market-data calls. It does not
expose order routing or balance/position queries.
=============================================================================
"""
import logging

from market_pipeline.adapters.base import BaseAdapter
from market_pipeline.ingestion.limiter import RateLimiter
from market_pipeline.schemas import Kline, OrderBookSnapshot

logger = logging.getLogger(__name__)


class APIGateway:
    """Routes a market-data request to the appropriate adapter and applies rate limiting."""

    def __init__(self, adapters: dict[str, BaseAdapter], limiter: RateLimiter):
        self.adapters = adapters
        self.limiter  = limiter
        logger.info(f"APIGateway initialized | adapters={list(adapters.keys())}")

    def _route_by_symbol(self, symbol: str) -> str:
        """Pick an adapter by symbol convention. 'binance:BTC/USDT' → 'binance'."""
        if ":" in symbol:
            platform = symbol.split(":", 1)[0].lower()
            if platform in self.adapters:
                return platform
        # Default: first registered adapter.
        return next(iter(self.adapters))

    def _clean_symbol(self, symbol: str) -> str:
        return symbol.split(":", 1)[1] if ":" in symbol else symbol

    async def get_market_info(self, symbol: str) -> dict:
        platform = self._route_by_symbol(symbol)
        adapter = self.adapters.get(platform)
        if adapter and hasattr(adapter, 'get_market_info'):
            return await adapter.get_market_info(self._clean_symbol(symbol))
        return {'tick_size': 0.001, 'step_size': 0.001}

    async def fetch_klines(
        self, symbol: str, timeframe: str = "1h", limit: int = 100
    ) -> list[Kline]:
        platform = self._route_by_symbol(symbol)
        adapter = self.adapters.get(platform)
        if adapter and hasattr(adapter, 'fetch_klines'):
            await self.limiter.wait_if_needed(platform)
            return await adapter.fetch_klines(self._clean_symbol(symbol), timeframe, limit)
        return []

    async def fetch_order_book(
        self, symbol: str, limit: int = 100
    ) -> OrderBookSnapshot:
        platform = self._route_by_symbol(symbol)
        adapter = self.adapters.get(platform)
        if adapter and hasattr(adapter, 'fetch_order_book'):
            await self.limiter.wait_if_needed(platform)
            return await adapter.fetch_order_book(self._clean_symbol(symbol), limit)
        return OrderBookSnapshot(symbol=self._clean_symbol(symbol))

    async def fetch_open_interest(
        self, symbol: str, timeframe: str = "1h", limit: int = 10
    ) -> list[dict]:
        platform = self._route_by_symbol(symbol)
        adapter = self.adapters.get(platform)
        if adapter and hasattr(adapter, 'fetch_open_interest'):
            await self.limiter.wait_if_needed(platform)
            return await adapter.fetch_open_interest(
                self._clean_symbol(symbol), timeframe, limit
            )
        return []

    async def fetch_long_short_ratio(
        self, symbol: str, timeframe: str = "1h", limit: int = 10
    ) -> list[dict]:
        platform = self._route_by_symbol(symbol)
        adapter = self.adapters.get(platform)
        if adapter and hasattr(adapter, 'fetch_long_short_ratio'):
            await self.limiter.wait_if_needed(platform)
            return await adapter.fetch_long_short_ratio(
                self._clean_symbol(symbol), timeframe, limit
            )
        return []

    async def get_market_price(self, symbol: str) -> float:
        platform = self._route_by_symbol(symbol)
        adapter = self.adapters.get(platform)
        if adapter and hasattr(adapter, 'get_market_price'):
            await self.limiter.wait_if_needed(platform)
            return await adapter.get_market_price(self._clean_symbol(symbol))
        return 0.0
