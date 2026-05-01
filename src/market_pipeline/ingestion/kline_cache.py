"""
=============================================================================
Module: ingestion/kline_cache.py
Local SQLite cache for OHLCV klines. Rolling storage with per-timeframe
TTL, deduplicated by (symbol, timeframe, open_time).

Storage path: data/kline_cache.db (override via constructor)
Footprint: ~2-3 MB at default retention (150 klines per symbol/timeframe).
=============================================================================
"""
import logging
import os
import time

import aiosqlite

logger = logging.getLogger(__name__)

DEFAULT_DB_PATH = os.path.join(
    os.environ.get("MARKET_PIPELINE_DATA_DIR", "data"),
    "kline_cache.db",
)
MAX_KLINES_PER_TF = 150

CACHE_TTL_SEC = {
    "15m": 14 * 60,
    "1h":  55 * 60,
    "4h":  3.5 * 60 * 60,
}
DEFAULT_TTL = 14 * 60


class KlineCache:
    """Local SQLite cache for OHLCV klines with per-timeframe TTL."""

    def __init__(self, db_path: str | None = None):
        self.db_path = db_path or DEFAULT_DB_PATH
        os.makedirs(os.path.dirname(self.db_path) or ".", exist_ok=True)
        self._initialized = False
        self._last_cleanup = 0

    async def _ensure_init(self):
        if self._initialized:
            return
        async with aiosqlite.connect(self.db_path, timeout=10.0) as db:
            await db.execute('PRAGMA journal_mode=WAL;')
            await db.execute('PRAGMA synchronous=NORMAL;')
            await db.execute('''
                CREATE TABLE IF NOT EXISTS klines (
                    symbol      TEXT NOT NULL,
                    timeframe   TEXT NOT NULL,
                    open_time   INTEGER NOT NULL,
                    open        REAL,
                    high        REAL,
                    low         REAL,
                    close       REAL,
                    volume      REAL,
                    close_time  INTEGER,
                    quote_vol   REAL,
                    trades      INTEGER,
                    taker_buy   REAL,
                    taker_buy_q REAL,
                    fetched_at  REAL,
                    PRIMARY KEY (symbol, timeframe, open_time)
                )
            ''')
            await db.execute('''
                CREATE INDEX IF NOT EXISTS idx_klines_lookup
                ON klines (symbol, timeframe, open_time DESC)
            ''')
            await db.commit()
        self._initialized = True
        logger.info("KlineCache initialized | path=%s", self.db_path)

    async def get_klines(
        self, symbol: str, timeframe: str, limit: int = 100
    ) -> list[list] | None:
        """Return cached rows in Binance's list-of-lists format, or None on miss/expiry."""
        await self._ensure_init()
        ttl = CACHE_TTL_SEC.get(timeframe, DEFAULT_TTL)
        min_fetched = time.time() - ttl
        fmt_sym = symbol.replace("/", "").upper()

        try:
            async with aiosqlite.connect(self.db_path, timeout=10.0) as db:
                cursor = await db.execute(
                    """SELECT fetched_at FROM klines
                       WHERE symbol=? AND timeframe=?
                       ORDER BY open_time DESC LIMIT 1""",
                    (fmt_sym, timeframe),
                )
                row = await cursor.fetchone()
                if not row or row[0] < min_fetched:
                    return None

                cursor = await db.execute(
                    """SELECT open_time, open, high, low, close, volume,
                              close_time, quote_vol, trades, taker_buy,
                              taker_buy_q, 0
                       FROM klines
                       WHERE symbol=? AND timeframe=?
                       ORDER BY open_time DESC LIMIT ?""",
                    (fmt_sym, timeframe, limit),
                )
                rows = await cursor.fetchall()

            if len(rows) < min(30, limit):
                return None

            result = [[
                r[0], str(r[1]), str(r[2]), str(r[3]), str(r[4]),
                str(r[5]), r[6], str(r[7]), r[8], str(r[9]),
                str(r[10]), str(r[11]),
            ] for r in reversed(rows)]

            logger.debug(f"cache hit: {symbol} {timeframe} ({len(result)} rows)")
            return result

        except Exception as e:
            logger.debug(f"KlineCache read: {e}")
            return None

    async def save_klines(
        self, symbol: str, timeframe: str, klines: list[list]
    ):
        """UPSERT a batch of klines."""
        if not klines:
            return
        await self._ensure_init()
        fmt_sym = symbol.replace("/", "").upper()
        now = time.time()

        try:
            async with aiosqlite.connect(self.db_path, timeout=10.0) as db:
                data = []
                for k in klines:
                    try:
                        data.append((
                            fmt_sym, timeframe,
                            int(k[0]),
                            float(k[1]), float(k[2]), float(k[3]),
                            float(k[4]), float(k[5]),
                            int(k[6]) if len(k) > 6 else 0,
                            float(k[7]) if len(k) > 7 else 0,
                            int(k[8]) if len(k) > 8 else 0,
                            float(k[9]) if len(k) > 9 else 0,
                            float(k[10]) if len(k) > 10 else 0,
                            now,
                        ))
                    except (ValueError, IndexError):
                        continue

                if data:
                    await db.executemany(
                        """INSERT OR REPLACE INTO klines
                           (symbol, timeframe, open_time, open, high, low,
                            close, volume, close_time, quote_vol, trades,
                            taker_buy, taker_buy_q, fetched_at)
                           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        data,
                    )
                    await db.commit()

            if now - self._last_cleanup > 3600:
                await self._cleanup(fmt_sym, timeframe)
                self._last_cleanup = now

        except Exception as e:
            logger.error(f"KlineCache write: {e}")

    async def _cleanup(self, symbol: str, timeframe: str):
        try:
            async with aiosqlite.connect(self.db_path, timeout=10.0) as db:
                await db.execute(
                    f"""DELETE FROM klines
                        WHERE symbol=? AND timeframe=?
                        AND open_time NOT IN (
                            SELECT open_time FROM klines
                            WHERE symbol=? AND timeframe=?
                            ORDER BY open_time DESC
                            LIMIT {MAX_KLINES_PER_TF}
                        )""",
                    (symbol, timeframe, symbol, timeframe),
                )
                await db.commit()
        except Exception as e:
            logger.debug(f"KlineCache cleanup: {e}")

    async def get_stats(self) -> dict:
        await self._ensure_init()
        try:
            async with aiosqlite.connect(self.db_path, timeout=10.0) as db:
                c = await db.execute("SELECT COUNT(*) FROM klines")
                total = (await c.fetchone())[0]
                c = await db.execute(
                    "SELECT COUNT(DISTINCT symbol || '|' || timeframe) FROM klines"
                )
                combos = (await c.fetchone())[0]
            size_kb = os.path.getsize(self.db_path) / 1024 if os.path.exists(self.db_path) else 0
            return {"total_rows": total, "combos": combos, "size_kb": round(size_kb, 1)}
        except Exception:
            return {"total_rows": 0, "combos": 0, "size_kb": 0}
