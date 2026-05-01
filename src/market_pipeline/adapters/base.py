"""Abstract base class for public market-data REST adapters.

Restricted to unauthenticated, public-data endpoints. Trading and
account methods are intentionally absent from this interface.
"""
from abc import ABC, abstractmethod

from market_pipeline.schemas import Kline, OrderBookSnapshot


class BaseAdapter(ABC):
    """Abstract interface for public market-data REST adapters."""

    @abstractmethod
    async def get_market_price(self, symbol: str) -> float:
        """Return the latest trade price for a symbol."""

    @abstractmethod
    async def fetch_klines(
        self, symbol: str, timeframe: str = "1h", limit: int = 100
    ) -> list[Kline]:
        """Fetch a historical kline series."""

    @abstractmethod
    async def fetch_order_book(
        self, symbol: str, limit: int = 100
    ) -> OrderBookSnapshot:
        """Fetch a depth snapshot."""
