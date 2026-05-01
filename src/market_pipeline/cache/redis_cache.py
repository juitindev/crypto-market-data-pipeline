"""
=============================================================================
Module: cache/redis_cache.py
Lightweight async Redis utilities for the ingestion layer.

Provides three primitives:
  - price cache (60s TTL)
  - rate limiter (sliding-window via INCR + EXPIRE)
  - system variables (durable counters / flags)
=============================================================================
"""
import logging
import os

import redis.asyncio as redis

logger = logging.getLogger(__name__)


class RedisCache:
    """Lightweight async Redis utilities: price cache, rate limiter, system vars."""

    def __init__(self, redis_url: str | None = None):
        url = redis_url or os.getenv("REDIS_URL", "redis://localhost:6379/0")
        self.redis = redis.from_url(url, decode_responses=True)
        logger.info(f"RedisCache initialized | url={url}")

    # ----- Price cache (short TTL) -----
    async def set_price(self, symbol: str, price: float):
        try:
            await self.redis.setex(f"price:{symbol}", 60, str(price))
        except Exception as e:
            logger.debug(f"set_price failed: {e}")

    async def get_price(self, symbol: str) -> float:
        try:
            val = await self.redis.get(f"price:{symbol}")
            return float(val) if val else 0.0
        except Exception as e:
            logger.debug(f"get_price failed: {e}")
            return 0.0

    # ----- Rate limiter (fixed-window) -----
    async def check_rate_limit(
        self, key: str, max_requests: int, window_sec: int
    ) -> bool:
        """Return True if the request is permitted, False if it exceeds the limit."""
        try:
            redis_key = f"ratelimit:{key}"
            current = await self.redis.incr(redis_key)
            if current == 1:
                await self.redis.expire(redis_key, window_sec)
            return current <= max_requests
        except Exception as e:
            logger.debug(f"rate_limit check failed (allowing): {e}")
            return True

    # ----- System variables (durable) -----
    async def set_system_var(self, key: str, value: float):
        try:
            await self.redis.set(f"sys_var:{key}", str(value))
        except Exception as e:
            logger.error(f"set_system_var [{key}] failed: {e}")

    async def get_system_var(self, key: str, default_val: float = 0.0) -> float:
        try:
            val = await self.redis.get(f"sys_var:{key}")
            return float(val) if val is not None else default_val
        except Exception as e:
            logger.error(f"get_system_var [{key}] failed: {e}")
            return default_val
