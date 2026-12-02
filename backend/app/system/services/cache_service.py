from __future__ import annotations

from functools import lru_cache

import redis

from app.core.config import get_settings


@lru_cache(maxsize=1)
def get_redis_client() -> redis.Redis:
    """Return the shared Redis client used by backend services."""
    settings = get_settings()
    return redis.Redis.from_url(settings.redis_url, decode_responses=True)
