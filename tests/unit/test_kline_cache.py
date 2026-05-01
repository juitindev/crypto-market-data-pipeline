"""KlineCache tests — write, read, TTL expiry, UPSERT idempotency."""
import aiosqlite
import pytest

from market_pipeline.ingestion.kline_cache import KlineCache


def _row(open_time_ms: int, close="100"):
    """A Binance-shaped raw kline row."""
    return [
        open_time_ms,
        "100", "110", "95", close,         # OHLC
        "1000",                             # volume
        open_time_ms + 3_599_999,           # close_time
        "100000",                           # quote vol
        50,                                 # trades
        "500", "50000",                     # taker buy base/quote
        "0",                                # ignore
    ]


@pytest.fixture
def cache_path(tmp_path):
    return str(tmp_path / "klines.db")


async def test_save_and_get_klines(cache_path):
    cache = KlineCache(db_path=cache_path)
    rows = [_row(1700000000000 + i * 3_600_000) for i in range(40)]

    await cache.save_klines("BTC/USDT", "1h", rows)
    out = await cache.get_klines("BTC/USDT", "1h", limit=40)

    assert out is not None
    assert len(out) == 40
    # Round-trip preserves the open_time order (ascending).
    times = [r[0] for r in out]
    assert times == sorted(times)


async def test_get_klines_empty_returns_none(cache_path):
    cache = KlineCache(db_path=cache_path)
    out = await cache.get_klines("BTC/USDT", "1h", limit=100)
    assert out is None


async def test_save_klines_upsert_idempotent(cache_path):
    cache = KlineCache(db_path=cache_path)
    rows = [_row(1700000000000 + i * 3_600_000, close="100") for i in range(40)]

    # Write twice — should not duplicate due to PRIMARY KEY on (symbol, tf, open_time).
    await cache.save_klines("BTC/USDT", "1h", rows)
    await cache.save_klines("BTC/USDT", "1h", rows)

    stats = await cache.get_stats()
    assert stats["total_rows"] == 40

    # Same key, different value — UPSERT should overwrite.
    rows2 = [_row(1700000000000 + i * 3_600_000, close="999") for i in range(40)]
    await cache.save_klines("BTC/USDT", "1h", rows2)

    out = await cache.get_klines("BTC/USDT", "1h", limit=40)
    assert all(float(r[4]) == 999.0 for r in out)


async def test_get_klines_ttl_expiry(cache_path):
    cache = KlineCache(db_path=cache_path)
    rows = [_row(1700000000000 + i * 3_600_000) for i in range(40)]
    await cache.save_klines("BTC/USDT", "1h", rows)

    # Sanity: data is fresh, returned.
    fresh = await cache.get_klines("BTC/USDT", "1h", limit=40)
    assert fresh is not None and len(fresh) == 40

    # Backdate every row's fetched_at to 0 (epoch). Now older than any TTL.
    async with aiosqlite.connect(cache_path) as db:
        await db.execute("UPDATE klines SET fetched_at = 0")
        await db.commit()

    expired = await cache.get_klines("BTC/USDT", "1h", limit=40)
    assert expired is None


async def test_get_klines_below_min_count_returns_none(cache_path):
    cache = KlineCache(db_path=cache_path)
    # Only 5 rows; default min count is 30 (or limit, whichever is smaller).
    rows = [_row(1700000000000 + i * 3_600_000) for i in range(5)]
    await cache.save_klines("BTC/USDT", "1h", rows)

    out = await cache.get_klines("BTC/USDT", "1h", limit=100)
    assert out is None  # below minimum
