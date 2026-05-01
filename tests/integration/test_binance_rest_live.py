"""Live integration tests against Binance Futures public endpoints.

Marked ``integration`` and DESELECTED by default. Run explicitly with:

    pytest -m integration

Requires network access to ``fapi.binance.com``. No API keys.
"""
from decimal import Decimal

import pytest

from market_pipeline.adapters.binance_rest import BinanceRestAdapter
from market_pipeline.schemas import Kline, OrderBookSnapshot


pytestmark = pytest.mark.integration


@pytest.fixture
def adapter():
    return BinanceRestAdapter()


async def test_fetch_klines_returns_typed_list(adapter):
    klines = await adapter.fetch_klines("BTC/USDT", timeframe="1h", limit=10)

    assert isinstance(klines, list)
    assert len(klines) == 10
    assert all(isinstance(k, Kline) for k in klines)
    assert all(k.symbol == "BTC/USDT" for k in klines)
    assert all(k.open_time.tzinfo is not None for k in klines)
    # Sanity: klines come back in chronological order.
    times = [k.open_time for k in klines]
    assert times == sorted(times)


async def test_fetch_order_book_returns_typed_snapshot(adapter):
    book = await adapter.fetch_order_book("BTC/USDT", limit=10)

    assert isinstance(book, OrderBookSnapshot)
    assert book.symbol == "BTC/USDT"
    assert book.best_bid is not None
    assert book.best_ask is not None
    assert book.best_ask > book.best_bid  # uncrossed
    assert book.spread is not None and book.spread > Decimal("0")
    assert len(book.bids) > 0
    assert len(book.asks) > 0


async def test_get_market_price_returns_positive_float(adapter):
    price = await adapter.get_market_price("BTC/USDT")
    assert isinstance(price, float)
    assert price > 0


async def test_get_mark_price_payload_shape(adapter):
    payload = await adapter.get_mark_price("BTC/USDT")
    assert payload is not None
    assert "markPrice" in payload
    assert float(payload["markPrice"]) > 0


async def test_fetch_open_interest_returns_rows(adapter):
    rows = await adapter.fetch_open_interest("BTC/USDT", timeframe="1h", limit=5)
    assert isinstance(rows, list)
    assert len(rows) > 0
    assert "sumOpenInterest" in rows[0]
