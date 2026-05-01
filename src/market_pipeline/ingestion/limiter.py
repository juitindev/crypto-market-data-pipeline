"""
=============================================================================
Module: ingestion/limiter.py
Per-platform async rate limiter. Prevents HTTP 429 by enforcing a
minimum interval between requests, with platform-scoped locks so that
concurrent callers serialize cleanly.
=============================================================================
"""
import asyncio
import logging
import time

logger = logging.getLogger(__name__)


class RateLimiter:
    """Per-platform async rate limiter with platform-scoped locks."""

    def __init__(self):
        # Last request time per platform.
        self.last_call: dict[str, float] = {}
        # Minimum interval per platform (seconds).
        self.min_intervals: dict[str, float] = {
            "binance": 0.1,   # 10 req/s — adjust per Binance weight rules
            "solana":  0.2,   # avoid free RPC bans
        }
        # Per-platform locks, lazily created in the running event loop.
        self._locks: dict[str, asyncio.Lock] = {}

    async def _get_lock(self, platform: str) -> asyncio.Lock:
        if platform not in self._locks:
            self._locks[platform] = asyncio.Lock()
        return self._locks[platform]

    async def wait_if_needed(self, platform: str):
        """Block until this platform's minimum interval has elapsed."""
        lock = await self._get_lock(platform)

        # Critical section: only one caller per platform proceeds at a time.
        async with lock:
            now      = time.time()
            interval = self.min_intervals.get(platform, 0.5)
            last     = self.last_call.get(platform, 0.0)

            elapsed = now - last
            if elapsed < interval:
                sleep_time = interval - elapsed
                logger.debug(
                    f"rate-limit: {platform} sleeping {sleep_time:.3f}s"
                )
                await asyncio.sleep(sleep_time)

            # Stamp completion time so the next queued caller waits from here.
            self.last_call[platform] = time.time()
