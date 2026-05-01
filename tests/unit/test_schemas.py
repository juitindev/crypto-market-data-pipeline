"""Pydantic v2 schema tests — invariants, normalizations, parser round-trips."""
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from pydantic import ValidationError

from market_pipeline.schemas import (
    Kline,
    Liquidation,
    OrderBookLevel,
    OrderBookSnapshot,
    Side,
    Trade,
)
from market_pipeline.schemas._validators import normalize_symbol


# ---------------------------------------------------------------------------
# Kline
# ---------------------------------------------------------------------------

def _binance_kline_row(o="100", h="110", lo="95", c="105"):
    return [
        1700000000000,
        o, h, lo, c,
        "1000",                # volume
        1700003599999,
        "100000",              # quote volume
        50,                    # trades
        "500", "50000",        # taker buy base/quote
        "0",                   # ignore
    ]


def test_kline_valid_construction():
    k = Kline.from_binance_rest("BTCUSDT", "1h", _binance_kline_row())
    assert k.symbol == "BTC/USDT"  # normalized
    assert k.open == Decimal("100")
    assert k.is_closed is True
    assert k.open_time.tzinfo is not None


def test_kline_ohlc_invariant_low_too_high():
    with pytest.raises(ValidationError, match="low"):
        # low=98 but min(open, close)=95
        Kline.from_binance_rest("BTCUSDT", "1h", _binance_kline_row(o="100", h="110", lo="98", c="95"))


def test_kline_ohlc_invariant_high_too_low():
    with pytest.raises(ValidationError, match="high"):
        # high=102 but max(open, close)=105
        Kline.from_binance_rest("BTCUSDT", "1h", _binance_kline_row(o="100", h="102", lo="95", c="105"))


def test_kline_naive_datetime_rejected():
    with pytest.raises(ValidationError, match="timezone-aware"):
        Kline(
            symbol="BTC/USDT", timeframe="1h",
            open_time=datetime(2026, 1, 1),  # naive
            close_time=datetime(2026, 1, 1, 1, tzinfo=timezone.utc),
            open=Decimal("1"), high=Decimal("1"), low=Decimal("1"), close=Decimal("1"),
            volume=Decimal("1"),
        )


def test_kline_symbol_normalization_roundtrip():
    # parser receives raw 'BTCUSDT', model stores 'BTC/USDT'
    k = Kline.from_binance_rest("BTCUSDT", "1h", _binance_kline_row())
    assert k.symbol == "BTC/USDT"

    # idempotent
    k2 = Kline.from_binance_rest("BTC/USDT", "1h", _binance_kline_row())
    assert k2.symbol == "BTC/USDT"


def test_kline_frozen():
    k = Kline.from_binance_rest("BTCUSDT", "1h", _binance_kline_row())
    with pytest.raises(ValidationError):
        k.open = Decimal("999")


# ---------------------------------------------------------------------------
# OrderBook
# ---------------------------------------------------------------------------

def test_orderbook_valid_uncrossed():
    ob = OrderBookSnapshot.from_binance("BTC/USDT", {
        "lastUpdateId": 1,
        "bids": [["100", "1"], ["99", "2"]],
        "asks": [["101", "1"], ["102", "2"]],
    })
    assert ob.symbol == "BTC/USDT"
    assert ob.best_bid == Decimal("100")
    assert ob.best_ask == Decimal("101")
    assert ob.spread == Decimal("1")


def test_orderbook_crossed_book_rejected():
    with pytest.raises(ValidationError, match="crossed"):
        OrderBookSnapshot.from_binance("BTC/USDT", {
            "lastUpdateId": 1,
            "bids": [["101", "1"]],
            "asks": [["100", "1"]],
        })


def test_orderbook_unsorted_bids_rejected():
    with pytest.raises(ValidationError, match="bids must be sorted"):
        OrderBookSnapshot.from_binance("BTC/USDT", {
            "lastUpdateId": 1,
            "bids": [["99", "1"], ["100", "1"]],   # ascending — wrong
            "asks": [],
        })


def test_orderbook_unsorted_asks_rejected():
    with pytest.raises(ValidationError, match="asks must be sorted"):
        OrderBookSnapshot.from_binance("BTC/USDT", {
            "lastUpdateId": 1,
            "bids": [],
            "asks": [["102", "1"], ["101", "1"]],  # descending — wrong
        })


def test_orderbook_empty_sides_ok():
    ob = OrderBookSnapshot(symbol="BTC/USDT")
    assert ob.best_bid is None
    assert ob.best_ask is None
    assert ob.spread is None


def test_orderbook_level_frozen():
    lvl = OrderBookLevel(price=Decimal("100"), quantity=Decimal("1"))
    with pytest.raises(ValidationError):
        lvl.price = Decimal("200")


# ---------------------------------------------------------------------------
# Trade
# ---------------------------------------------------------------------------

def test_trade_valid():
    t = Trade(
        symbol="BTC/USDT", trade_id=1,
        price=Decimal("50000"), quantity=Decimal("0.001"),
        side=Side.BUY,
        timestamp=datetime.now(timezone.utc),
    )
    assert t.quote_value == Decimal("50")


def test_trade_negative_price_rejected():
    with pytest.raises(ValidationError, match="price"):
        Trade(
            symbol="BTC/USDT", trade_id=1,
            price=Decimal("-1"), quantity=Decimal("1"),
            side=Side.BUY,
            timestamp=datetime.now(timezone.utc),
        )


def test_trade_zero_quantity_rejected():
    with pytest.raises(ValidationError, match="quantity"):
        Trade(
            symbol="BTC/USDT", trade_id=1,
            price=Decimal("1"), quantity=Decimal("0"),
            side=Side.BUY,
            timestamp=datetime.now(timezone.utc),
        )


def test_trade_naive_datetime_rejected():
    with pytest.raises(ValidationError, match="timezone-aware"):
        Trade(
            symbol="BTC/USDT", trade_id=1,
            price=Decimal("1"), quantity=Decimal("1"),
            side=Side.BUY,
            timestamp=datetime(2026, 1, 1),  # naive
        )


def test_trade_aggressor_buy_when_buyer_is_taker():
    # m=False → buyer is taker → BUY
    t = Trade.from_binance_aggtrade({
        "s": "BTCUSDT", "a": 1,
        "p": "50000", "q": "0.001",
        "T": 1700000000000, "m": False,
    })
    assert t.side == Side.BUY
    assert t.symbol == "BTC/USDT"
    assert t.is_buyer_maker is False


def test_trade_aggressor_sell_when_buyer_is_maker():
    # m=True → buyer is maker → seller is aggressor → SELL
    t = Trade.from_binance_aggtrade({
        "s": "BTCUSDT", "a": 1,
        "p": "50000", "q": "0.001",
        "T": 1700000000000, "m": True,
    })
    assert t.side == Side.SELL
    assert t.is_buyer_maker is True


# ---------------------------------------------------------------------------
# Liquidation
# ---------------------------------------------------------------------------

def test_liquidation_valid():
    liq = Liquidation.from_binance_force_order({
        "o": {
            "s": "BTCUSDT", "S": "SELL",
            "p": "50000", "q": "0.5", "ap": "50000",
            "T": 1700000000000, "X": "FILLED",
        }
    })
    assert liq.symbol == "BTC/USDT"
    assert liq.side == Side.SELL
    assert liq.notional_usd == Decimal("25000.0")


def test_liquidation_negative_price_rejected():
    with pytest.raises(ValidationError, match="price"):
        Liquidation(
            symbol="BTC/USDT", side=Side.SELL,
            price=Decimal("-1"), quantity=Decimal("1"),
            avg_price=Decimal("1"),
            timestamp=datetime.now(timezone.utc),
        )


def test_liquidation_unwrapped_payload():
    # Some payloads come unwrapped (no outer 'o' key)
    liq = Liquidation.from_binance_force_order({
        "s": "BTCUSDT", "S": "BUY",
        "p": "100", "q": "1", "ap": "100",
        "T": 1700000000000, "X": "FILLED",
    })
    assert liq.symbol == "BTC/USDT"
    assert liq.side == Side.BUY


# ---------------------------------------------------------------------------
# normalize_symbol
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("raw,expected", [
    ("BTCUSDT", "BTC/USDT"),
    ("BTC/USDT", "BTC/USDT"),
    ("btc/usdt", "BTC/USDT"),
    ("ETH-USDT", "ETH/USDT"),
    ("BTC-USD", "BTC/USD"),
    ("ETHBUSD", "ETH/BUSD"),
    ("SOLUSDC", "SOL/USDC"),
    ("DOGEFDUSD", "DOGE/FDUSD"),
])
def test_normalize_symbol(raw, expected):
    assert normalize_symbol(raw) == expected
