"""The read cache a process is assembled with (D103): the backend and the
pipeline runner build it the same way from the same settings."""

import base64

from app.adapters.cache import DataCache, MemoryDataCache
from app.adapters.redis.cache import RedisDataCache
from app.core.config import settings


def build_data_cache() -> DataCache:
    if settings.DATA_CACHE_BACKEND == "memory":
        return MemoryDataCache(max_entries=settings.DATA_CACHE_MAX_ENTRIES)
    url = settings.DATA_CACHE_REDIS_URL
    encoded_key = settings.DATA_CACHE_SECRET_KEY
    if url is None or encoded_key is None:
        # Settings validation normally makes this unreachable. Keeping the
        # assembly boundary explicit makes a partially constructed Settings
        # double fail closed as well.
        raise RuntimeError("Redis cache settings are incomplete")
    cache = RedisDataCache.from_url(
        url.get_secret_value(),
        deployment=settings.DATA_CACHE_DEPLOYMENT,
        encryption_key=base64.urlsafe_b64decode(encoded_key),
        timeout_seconds=settings.DATA_CACHE_REDIS_TIMEOUT_SECONDS,
        max_entries=settings.DATA_CACHE_MAX_ENTRIES,
    )
    cache.start()
    return cache
