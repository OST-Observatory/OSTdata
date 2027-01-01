from __future__ import annotations

import json
import os
import sys
import time as _time
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from pathlib import Path
from typing import Any, Dict
from urllib.parse import urlparse, urlunparse

from django.db import connection
from django.utils import timezone

try:
    import redis as _redis
except Exception:
    _redis = None
try:
    import django
    _django_version = getattr(django, 'get_version', lambda: '')()
except Exception:
    _django_version = ''
try:
    import ldap as _ldap
except Exception:
    _ldap = None


def _as_text(value: Any) -> str | None:
    """Decode Redis bytes/str values without assuming a single type."""
    if value is None:
        return None
    if isinstance(value, (bytes, bytearray)):
        return value.decode('utf-8')
    return str(value)


def _mask_broker_url(url: str) -> str:
    """Return broker URL with password redacted."""
    if not url:
        return ''
    try:
        u = urlparse(url)
        if not u.hostname:
            return url
        user = u.username or ''
        auth = f'{user}:***@' if (user or u.password) else ''
        host = u.hostname
        port = f':{u.port}' if u.port else ''
        netloc = f'{auth}{host}{port}'
        return urlunparse((u.scheme, netloc, u.path or '', '', '', ''))
    except Exception:
        return '***'


def _mask_fs_path(path: str | None) -> str | None:
    """Return only the last two path components."""
    if not path:
        return path
    try:
        parts = Path(path).parts
        if len(parts) <= 2:
            return str(path)
        return '.../' + '/'.join(parts[-2:])
    except Exception:
        return '***'


def gather_admin_health() -> Dict[str, Any]:
    from django.conf import settings
    data: Dict[str, Any] = {}
    data['versions'] = {
        'python': sys.version.split()[0],
        'django': _django_version,
    }
    try:
        import bokeh  # type: ignore
        data['versions']['bokeh'] = getattr(bokeh, '__version__', None) or ''
    except Exception:
        data['versions']['bokeh'] = None
    try:
        data['celery'] = {
            'broker_url': _mask_broker_url(getattr(settings, 'CELERY_BROKER_URL', '')),
            'result_backend': _mask_broker_url(getattr(settings, 'CELERY_RESULT_BACKEND', '')),
            'task_always_eager': bool(getattr(settings, 'CELERY_TASK_ALWAYS_EAGER', False)),
        }
        _raw_broker_url = getattr(settings, 'CELERY_BROKER_URL', '') or ''
        try:
            from adminops.redis_helpers import plate_solving_task_enabled_get
            redis_enabled = plate_solving_task_enabled_get()
            plate_solving_enabled = redis_enabled if redis_enabled is not None else bool(getattr(settings, 'PLATE_SOLVING_ENABLED', False))
        except Exception:
            plate_solving_enabled = bool(getattr(settings, 'PLATE_SOLVING_ENABLED', False))
        data['features'] = {
            'fs_reconcile_enabled': bool(getattr(settings, 'ENABLE_FS_RECONCILE', False)),
            'download_cleanup_enabled': bool(getattr(settings, 'ENABLE_DOWNLOAD_CLEANUP', False)),
            'personal_data_retention_enabled': bool(getattr(settings, 'ENABLE_PERSONAL_DATA_RETENTION', False)),
            'plate_solving_enabled': plate_solving_enabled,
            'scan_missing_enabled': bool(getattr(settings, 'ENABLE_SCAN_MISSING_FILESYSTEM', False)),
            'orphans_hashcheck_enabled': bool(getattr(settings, 'ENABLE_ORPHANS_HASHCHECK', False)),
        }
    except Exception:
        data['celery'] = {}
        data['features'] = {}
        _raw_broker_url = ''

    # DB check
    db_ok = False
    db_latency_ms = None
    try:
        t0 = _time.time()
        with connection.cursor() as cursor:
            cursor.execute('SELECT 1')
            cursor.fetchone()
        db_latency_ms = int((_time.time() - t0) * 1000)
        db_ok = True
    except Exception as e:
        data['db_error'] = str(e)
    data['database'] = {'ok': db_ok, 'latency_ms': db_latency_ms}

    # Celery ping
    worker_ok = False
    workers = []
    try:
        from ostdata.celery import app as celery_app
        if celery_app:
            insp = celery_app.control.inspect(timeout=1.0)
            pong = insp.ping() or {}
            workers = list(pong.keys())
            worker_ok = len(workers) > 0
    except Exception as e:
        data['celery_ping_error'] = str(e)
    data.setdefault('celery', {})
    data['celery']['workers'] = workers
    data['celery']['workers_alive'] = worker_ok

    # Redis ping
    redis_ok = None
    redis_latency_ms = None
    try:
        broker = _raw_broker_url or getattr(settings, 'CELERY_BROKER_URL', '') or ''
        if broker.startswith('redis') and _redis:
            u = urlparse(broker)
            host = u.hostname or '127.0.0.1'
            port = int(u.port or 6379)
            db = int((u.path or '/0').lstrip('/') or 0)
            password = u.password
            client = _redis.Redis(host=host, port=port, db=db, password=password, socket_timeout=1.0)
            t0 = _time.time()
            pong = client.ping()
            redis_latency_ms = int((_time.time() - t0) * 1000)
            redis_ok = bool(pong)
    except Exception as e:
        data['redis_error'] = str(e)
    data['redis'] = {'ok': redis_ok, 'latency_ms': redis_latency_ms}

    # Periodic task status from Redis (when broker is Redis)
    try:
        periodic = {}
        broker = data.get('celery', {}).get('broker_url') or ''
        if broker.startswith('redis') and _redis:
            u = urlparse(broker)
            host = u.hostname or '127.0.0.1'
            port = int(u.port or 6379)
            db = int((u.path or '/0').lstrip('/') or 0)
            password = u.password
            client = _redis.Redis(host=host, port=port, db=db, password=password, socket_timeout=1.0)
            # Scan keys like health:task:<name>
            for key in client.scan_iter(match='health:task:*', count=50):
                try:
                    name = (_as_text(key) or '').split(':', 2)[-1]
                except Exception:
                    continue
                try:
                    raw = client.hgetall(key)
                except Exception:
                    continue
                item = {}
                # last_run
                try:
                    last_run = _as_text(raw.get(b'last_run') or raw.get('last_run'))
                    item['last_run'] = last_run
                    if last_run:
                        try:
                            # Python 3.11: fromisoformat handles offsets
                            dt = datetime.fromisoformat(last_run)
                            # Convert to aware timezone.now() for delta
                            try:
                                if dt.tzinfo is None:
                                    dt = dt.replace(tzinfo=dt_timezone.utc)
                            except Exception:
                                pass
                            age = (timezone.now() - dt).total_seconds()
                            item['age_seconds'] = int(age) if age is not None else None
                        except Exception:
                            item['age_seconds'] = None
                except Exception:
                    item['last_run'] = None
                # last_error
                try:
                    item['last_error'] = _as_text(raw.get(b'last_error') or raw.get('last_error')) or ''
                except Exception:
                    item['last_error'] = ''
                # data (JSON)
                try:
                    dj = _as_text(raw.get(b'data') or raw.get('data'))
                    if dj:
                        try:
                            item['data'] = json.loads(dj)
                        except Exception:
                            item['data'] = None
                    else:
                        item['data'] = None
                except Exception:
                    item['data'] = None
                periodic[name] = item
        data['periodic'] = periodic
    except Exception as e:
        data['periodic'] = {'error': str(e)}

    # Data directory watchdog (separate process; reports via Redis)
    try:
        from adminops.watchdog_status import watchdog_status_get
        data['watchdog'] = watchdog_status_get(include_errors=True)
    except Exception as e:
        data['watchdog'] = {'available': False, 'error': str(e)}

    # Sky map survey tiles: Aladin Lite itself is bundled (npm), but the DSS2 color tiles of the object
    # page and the sky view come from the CDS HiPS server (key 'aladin' kept for the admin UI)
    aladin_url = 'https://alasky.cds.unistra.fr/DSS/DSSColor/properties'
    try:
        import urllib.request  # type: ignore
        t0 = _time.time()
        req = urllib.request.Request(aladin_url, method='HEAD')
        with urllib.request.urlopen(req, timeout=2.5) as resp:  # nosec - external status check
            status = getattr(resp, 'status', 200)
        latency = int((_time.time() - t0) * 1000)
        data['aladin'] = {
            'ok': bool(status == 200),
            'latency_ms': latency,
            'url': aladin_url,
            'status_code': status,
        }
    except Exception as e:
        data['aladin'] = {
            'ok': False,
            'latency_ms': None,
            'url': aladin_url,
            'error': str(e),
        }

    # Download jobs summary
    try:
        from obs_run.models import DownloadJob  # lazy import
        qs = DownloadJob.objects.all()
        jobs = {
            'total': qs.count(),
            'queued': qs.filter(status='queued').count(),
            'running': qs.filter(status='running').count(),
            'done': qs.filter(status='done').count(),
            'failed': qs.filter(status='failed').count(),
            'cancelled': qs.filter(status='cancelled').count(),
            'expired': qs.filter(status='expired').count(),
        }
        jobs['active'] = jobs['queued'] + jobs['running']
        # recent (last 24h) finished (done or failed or cancelled)
        try:
            since = timezone.now() - timedelta(hours=24)
            jobs['finished_24h'] = qs.filter(finished_at__gte=since, status__in=['done', 'failed', 'cancelled']).count()
            jobs['created_24h'] = qs.filter(created_at__gte=since).count()
        except Exception:
            pass
        data['jobs'] = jobs
    except Exception as e:
        data['jobs'] = {'error': str(e)}

    # Selected settings (sanitized) and app-specific envs expected by UI
    try:
        s = {
            'debug': bool(getattr(settings, 'DEBUG', False)),
            'force_script_name': getattr(settings, 'FORCE_SCRIPT_NAME', None),
            'static_url': getattr(settings, 'STATIC_URL', None),
            'allowed_hosts': list(getattr(settings, 'ALLOWED_HOSTS', []) or []),
            'csrf_trusted_origins': list(getattr(settings, 'CSRF_TRUSTED_ORIGINS', []) or []),
            'cors_allowed_origins': list(getattr(settings, 'CORS_ALLOWED_ORIGINS', []) or []),
            'django_settings_module': os.environ.get('DJANGO_SETTINGS_MODULE', None),
            # Values referenced on AdminHealth page
            'DOWNLOAD_JOB_TTL_HOURS': getattr(settings, 'DOWNLOAD_JOB_TTL_HOURS', None),
            'DATA_DIRECTORY': _mask_fs_path(os.environ.get('DATA_DIRECTORY', None) or str(getattr(settings, 'DATA_DIRECTORY', '') or '')),
            'WATCH_DEBOUNCE_SECONDS': os.environ.get('WATCH_DEBOUNCE_SECONDS', None),
            'WATCH_CREATED_DELAY_SECONDS': os.environ.get('WATCH_CREATED_DELAY_SECONDS', None),
            'WATCH_STABILITY_SECONDS': os.environ.get('WATCH_STABILITY_SECONDS', None),
            'SIMBAD_MIN_INTERVAL': os.environ.get('SIMBAD_MIN_INTERVAL', None),
        }
        data['settings'] = s
    except Exception:
        data['settings'] = {}

    # Storage summary
    storage: dict[str, Any] = {'ok': None}
    try:
        data_path = os.environ.get('DATA_DIRECTORY', '') or str(getattr(settings, 'DATA_DIRECTORY', '') or '')
        p = Path(data_path) if data_path else None
        if p:
            exists = p.exists()
            storage['path'] = _mask_fs_path(str(p))
            storage['exists'] = exists
            if exists:
                st = os.statvfs(str(p))
                total = st.f_frsize * st.f_blocks
                free = st.f_frsize * st.f_bavail
                used = total - free
                storage.update({'total_bytes': total, 'used_bytes': used, 'free_bytes': free})
                storage['ok'] = True
            else:
                storage['ok'] = False
    except Exception as e:
        storage['ok'] = False
        storage['error'] = str(e)
    data['storage'] = storage

    # Optional psutil
    try:
        import psutil  # type: ignore
        vm = psutil.virtual_memory()
        cpu = psutil.cpu_percent(interval=0.1)
        sysinfo = {
            'cpu_percent': float(cpu),
            'memory': {
                'total_bytes': int(vm.total),
                'used_bytes': int(vm.total - vm.available),
                'free_bytes': int(vm.available),
                'percent': float(vm.percent),
            }
        }
        data['system'] = sysinfo
    except Exception:
        data['system'] = None

    # LDAP check
    ldap_data = {
        'configured': False,
        'server_uri': None,
        'can_import': False,
        'bind_ok': False,
        'errors': {},
    }
    try:
        server_uri = getattr(settings, 'AUTH_LDAP_SERVER_URI', None) or os.environ.get('LDAP_SERVER_URI')
        if server_uri:
            ldap_data['configured'] = True
            # Host only — no credentials
            try:
                parsed = urlparse(server_uri)
                ldap_data['server_uri'] = f'{parsed.scheme}://{parsed.hostname or ""}' + (f':{parsed.port}' if parsed.port else '')
            except Exception:
                ldap_data['server_uri'] = '***'
            if _ldap:
                ldap_data['can_import'] = True
                # Try to connect and bind
                try:
                    start_tls = bool(getattr(settings, 'AUTH_LDAP_START_TLS', False) or str(os.environ.get('LDAP_START_TLS', 'false')).lower() in ('1', 'true', 'yes'))
                    bind_dn = getattr(settings, 'AUTH_LDAP_BIND_DN', None) or os.environ.get('LDAP_BIND_DN') or ''
                    bind_pw = getattr(settings, 'AUTH_LDAP_BIND_PASSWORD', None) or os.environ.get('LDAP_BIND_PASSWORD') or ''
                    
                    conn = _ldap.initialize(server_uri)
                    conn.set_option(getattr(_ldap, 'OPT_REFERRALS'), 0)
                    conn.set_option(getattr(_ldap, 'OPT_NETWORK_TIMEOUT'), getattr(settings, 'AUTH_LDAP_CONNECT_TIMEOUT', 5))
                    
                    if start_tls:
                        try:
                            conn.start_tls_s()
                        except Exception as e:
                            ldap_data['errors']['start_tls'] = str(e)
                    
                    try:
                        if bind_dn:
                            conn.simple_bind_s(bind_dn, bind_pw or '')
                        else:
                            conn.simple_bind_s()
                        ldap_data['bind_ok'] = True
                    except Exception as e:
                        ldap_data['errors']['bind'] = str(e)
                    finally:
                        try:
                            conn.unbind_s()
                        except Exception:
                            pass
                except Exception as e:
                    ldap_data['errors']['connect'] = str(e)
    except Exception as e:
        ldap_data['errors']['check'] = str(e)
    data['ldap'] = ldap_data

    return data


