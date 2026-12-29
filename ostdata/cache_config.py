"""
Cache configuration shared by settings_base (development) and settings_production.

'default' stays per process (LocMemCache): DRF keeps its throttle counters there, so the rate limits per
Gunicorn worker are unchanged. 'shared' holds values that the Celery workers precompute for the web
workers (dashboard statistics) and counts shared by all web workers: Redis when a location is given.
Deployment notes: docs/deploy/shared-redis-cache.md
"""
from urllib.parse import urlsplit, urlunsplit

#   SHARED_CACHE_URL value that keeps the shared cache per process (rollback without Redis)
LOCMEM = 'locmem'

#   Redis database of the shared cache, next to the broker (0) and the Celery results (1).
#   Own database: Django's cache.clear() flushes the whole database.
SHARED_CACHE_REDIS_DB = 2


def location_from_broker(broker_url: str) -> str:
    """Database 2 of the broker's Redis; '' when the broker is not Redis."""
    if not broker_url.startswith(('redis://', 'rediss://')):
        return ''
    return urlunsplit(urlsplit(broker_url)._replace(path=f'/{SHARED_CACHE_REDIS_DB}'))


def caches_config(shared_location: str) -> dict:
    """CACHES with the shared cache in Redis at shared_location ('' or 'locmem': per process)."""
    shared_location = (shared_location or '').strip()
    if shared_location and shared_location != LOCMEM:
        shared = {
            'BACKEND': 'django.core.cache.backends.redis.RedisCache',
            'LOCATION': shared_location,
            'KEY_PREFIX': 'ostdata',  # several projects may share the Redis server
            # Fail fast when Redis is unreachable; callers fall back to computing the value
            'OPTIONS': {'socket_connect_timeout': 2, 'socket_timeout': 2},
        }
    else:
        shared = {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'ostdata-shared'}
    return {
        'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'},
        'shared': shared,
    }
