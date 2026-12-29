"""Settings for persistent database connections and the shared (Redis) cache."""
import json
import os
import subprocess
import sys
from pathlib import Path

from django.conf import settings as django_settings
from django.test import SimpleTestCase

from ostdata.cache_config import caches_config, location_from_broker

ROOT = Path(__file__).resolve().parents[2]
LOCMEM = 'django.core.cache.backends.locmem.LocMemCache'
REDIS = 'django.core.cache.backends.redis.RedisCache'


def _settings(extra_env: dict | None = None, django_env: str = 'production') -> dict:
    env = os.environ.copy()
    env.update({
        'PYTHONPATH': str(ROOT),
        'DJANGO_SETTINGS_MODULE': 'ostdata.settings',
        'DJANGO_ENV': django_env,
        'SECRET_KEY': 'audit-only-secret-key-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx',
        'ALLOWED_HOSTS': 'example.org',
        'TRUSTED_ORIGIN': 'https://example.org',
        'DATABASE_NAME': 'audit',
        'DATABASE_USER': 'audit',
        'DATABASE_PASSWORD': 'audit',
        'DATABASE_HOST': 'localhost',
        'DATABASE_PORT': '5432',
        'DEFAULT_FROM_EMAIL': 'audit@example.com',
        'LDAP_SERVER_URI': '',
        'CELERY_BROKER_URL': 'redis://redis.example:6379/0',
        'SHARED_CACHE_URL': '',
        'CONN_MAX_AGE': '',
    })
    env = {key: value for key, value in env.items() if value != '' or key in ('LDAP_SERVER_URI',)}
    env.update(extra_env or {})
    code = (
        'import json, django; django.setup(); from django.conf import settings; '
        'db = settings.DATABASES["default"]; '
        'print(json.dumps({"caches": settings.CACHES, "conn_max_age": db.get("CONN_MAX_AGE"), '
        '"health_checks": db.get("CONN_HEALTH_CHECKS")}))'
    )
    proc = subprocess.run([sys.executable, '-c', code], cwd=str(ROOT), env=env, capture_output=True,
                          text=True, check=False)
    if proc.returncode != 0:
        raise AssertionError(proc.stderr or proc.stdout)
    return json.loads(proc.stdout.strip().splitlines()[-1])


class ProductionPerformanceSettingsTest(SimpleTestCase):
    def test_persistent_database_connections(self):
        settings = _settings()
        self.assertEqual(settings['conn_max_age'], 60)
        self.assertTrue(settings['health_checks'])
        self.assertEqual(_settings({'CONN_MAX_AGE': '0'})['conn_max_age'], 0)

    def test_shared_cache_uses_own_database_of_the_broker_redis(self):
        caches = _settings()['caches']
        # Throttle counters stay per process
        self.assertEqual(caches['default']['BACKEND'], 'django.core.cache.backends.locmem.LocMemCache')
        self.assertEqual(caches['shared']['BACKEND'], 'django.core.cache.backends.redis.RedisCache')
        self.assertEqual(caches['shared']['LOCATION'], 'redis://redis.example:6379/2')
        self.assertEqual(caches['shared']['KEY_PREFIX'], 'ostdata')

    def test_shared_cache_url_overrides_and_no_redis_falls_back(self):
        explicit = _settings({'SHARED_CACHE_URL': 'redis://cache.example:6380/5'})['caches']
        self.assertEqual(explicit['shared']['LOCATION'], 'redis://cache.example:6380/5')
        no_redis = _settings({'CELERY_BROKER_URL': 'amqp://guest@localhost//'})['caches']
        self.assertEqual(no_redis['shared']['BACKEND'], 'django.core.cache.backends.locmem.LocMemCache')

    def test_locmem_rolls_back_without_redis(self):
        caches = _settings({'SHARED_CACHE_URL': 'locmem'})['caches']
        self.assertEqual(caches['shared']['BACKEND'], LOCMEM)


class DevelopmentCacheSettingsTest(SimpleTestCase):
    def test_per_process_unless_shared_cache_url_is_set(self):
        # The developer's .env may set SHARED_CACHE_URL: compare against an explicit empty value
        plain = _settings({'SHARED_CACHE_URL': 'locmem'}, django_env='development')['caches']
        self.assertEqual(plain['shared']['BACKEND'], LOCMEM)
        redis = _settings({'SHARED_CACHE_URL': 'redis://localhost:6379/2'}, django_env='development')['caches']
        self.assertEqual(redis['shared']['BACKEND'], REDIS)
        self.assertEqual(redis['default']['BACKEND'], LOCMEM)

    def test_tests_never_use_redis(self):
        # CacheIsolatingTestRunner: clearing a Redis cache would flush the whole database
        for alias in ('default', 'shared'):
            self.assertEqual(django_settings.CACHES[alias]['BACKEND'], LOCMEM)


class CacheConfigTest(SimpleTestCase):
    def test_location_from_broker_keeps_credentials_and_tls(self):
        self.assertEqual(location_from_broker('redis://:secret@127.0.0.1:6379/0'), 'redis://:secret@127.0.0.1:6379/2')
        self.assertEqual(location_from_broker('rediss://host:6380'), 'rediss://host:6380/2')
        self.assertEqual(location_from_broker('memory://'), '')

    def test_caches_config(self):
        self.assertEqual(caches_config('')['shared']['BACKEND'], LOCMEM)
        self.assertEqual(caches_config(' locmem ')['shared']['BACKEND'], LOCMEM)
        shared = caches_config('redis://h:6379/3')['shared']
        self.assertEqual((shared['BACKEND'], shared['LOCATION'], shared['KEY_PREFIX']),
                         (REDIS, 'redis://h:6379/3', 'ostdata'))
