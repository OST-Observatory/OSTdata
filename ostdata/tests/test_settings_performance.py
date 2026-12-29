"""Production settings for persistent database connections and the shared (Redis) cache."""
import json
import os
import subprocess
import sys
from pathlib import Path

from django.test import SimpleTestCase

ROOT = Path(__file__).resolve().parents[2]


def _production_settings(extra_env: dict | None = None) -> dict:
    env = os.environ.copy()
    env.update({
        'PYTHONPATH': str(ROOT),
        'DJANGO_SETTINGS_MODULE': 'ostdata.settings',
        'DJANGO_ENV': 'production',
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
        settings = _production_settings()
        self.assertEqual(settings['conn_max_age'], 60)
        self.assertTrue(settings['health_checks'])
        self.assertEqual(_production_settings({'CONN_MAX_AGE': '0'})['conn_max_age'], 0)

    def test_shared_cache_uses_own_database_of_the_broker_redis(self):
        caches = _production_settings()['caches']
        # Throttle counters stay per process
        self.assertEqual(caches['default']['BACKEND'], 'django.core.cache.backends.locmem.LocMemCache')
        self.assertEqual(caches['shared']['BACKEND'], 'django.core.cache.backends.redis.RedisCache')
        self.assertEqual(caches['shared']['LOCATION'], 'redis://redis.example:6379/2')
        self.assertEqual(caches['shared']['KEY_PREFIX'], 'ostdata')

    def test_shared_cache_url_overrides_and_no_redis_falls_back(self):
        explicit = _production_settings({'SHARED_CACHE_URL': 'redis://cache.example:6380/5'})['caches']
        self.assertEqual(explicit['shared']['LOCATION'], 'redis://cache.example:6380/5')
        no_redis = _production_settings({'CELERY_BROKER_URL': 'amqp://guest@localhost//'})['caches']
        self.assertEqual(no_redis['shared']['BACKEND'], 'django.core.cache.backends.locmem.LocMemCache')
