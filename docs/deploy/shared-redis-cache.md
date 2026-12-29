# Deploy note: shared Redis cache, persistent DB connections, run/HJD index

Branch `perf/api-queries` (2026-12). Settings: `ostdata/cache_config.py`, `ostdata/settings_production.py`.

## What changes in production

| | Before | After |
|---|---|---|
| Dashboard statistics | per process (LocMemCache): the Celery task filled its own memory, every Gunicorn worker computed the stats itself | cache alias `shared` in **Redis database 2**, filled by Celery, read by all workers |
| Admin "needs attention" counts | per worker | `shared` cache (Redis) |
| DRF throttle counters | per worker | **unchanged**, per worker (`default` cache stays LocMem) |
| PostgreSQL connections | new connection per request | reused for 60 s (`CONN_MAX_AGE`), health check before reuse |

Redis location: `SHARED_CACHE_URL` if set, else the host/password of `CELERY_BROKER_URL` with database `/2`
(0 = broker, 1 = Celery results). Keys are prefixed `ostdata:1:` (e.g. `ostdata:1:dashboard_stats_v6_public`).

**Why database 2 must be free:** Django's `cache.clear()` runs `FLUSHDB` on the whole database. The
application never calls it in production (only the test runner does, and tests always use LocMem), but a
database shared with another project could be wiped by that project's `cache.clear()` – and ours with it.

## 1. Before the deploy: check the Redis database

On the production server (with a password: `export REDISCLI_AUTH='<password>'` first, so it does not end
up in the shell history):

```bash
redis-cli info keyspace          # databases in use, e.g. "db0:keys=3,..."  "db1:keys=120,..."
redis-cli -n 2 dbsize            # expected: 0
redis-cli -n 2 --scan | head     # expected: no output
redis-cli config get databases   # must be > 2 (default 16)
```

Also check that no other project on the host is configured for database 2 (their `.env` files, e.g.
`grep -rn ':6379/2' /path/to/other/projects/*/.env`).

- **Database 2 is free** → nothing to configure.
- **Database 2 is taken** → choose a free one (e.g. 3) and add to `ostdata/.env`:
  `SHARED_CACHE_URL=redis://:password@127.0.0.1:6379/3`

PostgreSQL connections: every Gunicorn worker and every Celery process keeps one connection open.
Check the headroom:

```sql
SHOW max_connections;
SELECT count(*) FROM pg_stat_activity;
```

With 3 Gunicorn workers plus the Celery worker processes (one per CPU core by default) and beat, a
dozen or two extra connections are normal; `max_connections` is usually 100.

## 2. Deploy

```bash
git pull   # branch merged into main
python manage.py migrate obs_run   # 0029: index DataFile(observation_run, hjd)
sudo systemctl restart gunicorn_ostdata celery celery-beat
```

The index build blocks writes to the DataFile table for its duration (seconds for a few hundred thousand
rows); deploy outside an ingest, or stop the watchdog/Celery worker for that moment.

All three must restart: the settings are read at process start.

## 3. Verify

Run in `OSTdata/` with the production venv (`DJANGO_ENV=production` comes from `ostdata/.env`):

**a) Configuration**

```bash
python manage.py shell -c "from django.conf import settings; print(settings.CACHES['shared']['BACKEND'], settings.CACHES['shared'].get('LOCATION'))"
```

Expected: `django.core.cache.backends.redis.RedisCache redis://...:6379/2` (the printed URL contains the
password, if one is set).

**b) Round trip through Redis**

```bash
python manage.py shell -c "from django.core.cache import caches; c = caches['shared']; c.set('deploy_check', 'ok', 300); print(c.get('deploy_check'))"
redis-cli -n 2 --scan --pattern 'ostdata:*'      # shows ostdata:1:deploy_check
redis-cli -n 2 ttl ostdata:1:deploy_check         # ~300
```

**c) Dashboard statistics come from Celery**

```bash
python manage.py shell -c "from obs_run.tasks import refresh_dashboard_stats; print(refresh_dashboard_stats.delay().get(timeout=300))"
redis-cli -n 2 ttl ostdata:1:dashboard_stats_v6_public    # ~3600 (refreshed every 30 min by beat)
for i in 1 2 3 4 5 6; do curl -s -o /dev/null -w '%{http_code} %{time_total}s\n' https://<host>/data_archive/api/runs/dashboard/stats/; done
```

Expected: all six requests fast and about equally fast (before, the first request per Gunicorn worker
computed the statistics). The start page shows the same numbers as before.

**d) Database connections are reused**

```sql
SELECT pid, backend_start, state FROM pg_stat_activity WHERE datname = '<DATABASE_NAME>' ORDER BY backend_start;
```

Click through a few pages: the same `pid`s stay, `backend_start` does not move with every request.

## Rollback (no code change)

In `ostdata/.env`, then restart the three services:

- Shared cache back to per process: `SHARED_CACHE_URL=locmem`
- New DB connection per request again: `CONN_MAX_AGE=0`

Optionally remove our keys: `redis-cli -n 2 --scan --pattern 'ostdata:*' | xargs -r redis-cli -n 2 del`

## If Redis is down

The broker is down too, so Celery jobs do not run anyway. The web pages keep working: the dashboard view
and the admin counts fall back to computing the values (slower). Connection timeouts are 2 s, so a
hanging Redis delays these requests by a few seconds at most.

## Optional: try it locally first

Development uses LocMem unless `SHARED_CACHE_URL` is set; tests always use LocMem (the test runner
overrides it), so they never flush a local Redis.

```bash
podman run --rm -d --name ostdata-redis -p 6379:6379 docker.io/library/redis:7
# ostdata/.env (development):  SHARED_CACHE_URL=redis://localhost:6379/2
python manage.py runserver
# open the start page, then:
podman exec ostdata-redis redis-cli -n 2 --scan --pattern 'ostdata:*'   # ostdata:1:dashboard_stats_v6_public
podman stop ostdata-redis   # and remove SHARED_CACHE_URL from .env again
```
