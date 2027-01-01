"""
Django settings base for ostdata project (shared across environments).
"""
# django-environ's runtime defaults are fine; its inferred stubs reject typed defaults.
# pyright: reportArgumentType=false, reportOptionalMemberAccess=false, reportAttributeAccessIssue=false
from pathlib import Path

import environ
from celery.schedules import crontab
from django.core.exceptions import ImproperlyConfigured

from ostdata.cache_config import caches_config
from users.ldap_setup import configure_ldap_from_env

# Initialise environment variables
env = environ.Env()
environ.Env.read_env()

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = env.str("SECRET_KEY", default="")

_INSECURE_SECRET_PLACEHOLDERS = frozenset({
    "+some_kind_of_secret+",
    "____secret_key_used_in_production+++keep_secret+++",
    "changeme",
    "django-insecure",
})
_django_env_for_secret = env.str('DJANGO_ENV', default='development').strip().lower()
if _django_env_for_secret == 'production':
    if (
        not SECRET_KEY
        or SECRET_KEY in _INSECURE_SECRET_PLACEHOLDERS
        or len(SECRET_KEY) < 50
    ):
        raise ImproperlyConfigured(
            "SECRET_KEY must be set to a strong, unique value in production "
            "(not a placeholder; at least 50 characters)."
        )

# Application definition
INSTALLED_APPS = [
    'obs_run.apps.RunConfig',
    'users.apps.UsersConfig',
    'tags.apps.TagsConfig',
    'objects.apps.ObjectsConfig',
    'adminops.apps.AdminopsConfig',
    'drf_spectacular',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'rest_framework',
    'django_filters',
    'simple_history',
    'corsheaders',
    'django_celery_results',
]

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'simple_history.middleware.HistoryRequestMiddleware',
]

ROOT_URLCONF = 'ostdata.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

# DRF
# Tests: clear the cache (DRF throttle counters) before every test
TEST_RUNNER = 'ostdata.test_runner.CacheIsolatingTestRunner'

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'rest_framework.authentication.SessionAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticatedOrReadOnly',
        'ostdata.custom_permissions.IsAllowedOnRun',
    ],
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
    'DEFAULT_RENDERER_CLASSES': (
        'rest_framework.renderers.JSONRenderer',
        'rest_framework.renderers.BrowsableAPIRenderer',
    ),
    'DEFAULT_FILTER_BACKENDS': (
        'django_filters.rest_framework.DjangoFilterBackend',
        'rest_framework.filters.OrderingFilter',
    ),
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 10,
    'DEFAULT_THROTTLE_CLASSES': [
        'rest_framework.throttling.AnonRateThrottle',
        'rest_framework.throttling.UserRateThrottle',
        'rest_framework.throttling.ScopedRateThrottle',
    ],
    'DEFAULT_THROTTLE_RATES': {
        'anon': '60/min',
        'user': '600/min',
        'plots': '30/min',
        'stats': '60/min',  # dashboard stats on the start page (served from the cache)
        'jobs': '30/min',
        'login': '10/min',
        'password_change': '5/min',
        'thumbnails': '30/min',
    },
    'DATETIME_FORMAT': 'iso-8601',
    'EXCEPTION_HANDLER': 'ostdata.exception_handlers.custom_exception_handler',
}

# drf-spectacular
SPECTACULAR_SETTINGS = {
    'TITLE': 'OST Data Archive API',
    'DESCRIPTION': 'OpenAPI schema for the OST Data Archive REST API.',
    'VERSION': '1.0.0',
    'SERVE_INCLUDE_SCHEMA': False,
    'SERVE_PERMISSIONS': [],
    'COMPONENT_SPLIT_REQUEST': True,
    # Shared choice set used by exposure_type / exposure_type_ml / exposure_type_user
    'ENUM_NAME_OVERRIDES': {
        'ExposureTypeEnum': 'obs_run.models.DataFile.EXPOSURE_TYPE_POSSIBILITIES',
    },
}

# Caches (see ostdata/cache_config.py): 'shared' stays per process in development unless SHARED_CACHE_URL
# is set (e.g. redis://localhost:6379/2 to try the production setup); production: settings_production.py
CACHES = caches_config(env.str('SHARED_CACHE_URL', default=''))

# Canonical archive filesystem root (path jail for downloads/thumbnails/tasks)
DATA_DIRECTORY = env.path('DATA_DIRECTORY', default=BASE_DIR / 'data' / 'archive')

# Public SPA configuration (exposed via GET /api/ui-config/)
# Override in .env, e.g. DOWNLOAD_JOB_MAX_WAIT_MS=2700000 (milliseconds; 45 min default).
# Values below ~5 minutes are treated as misconfiguration by the SPA and clamped upward.
DOWNLOAD_JOB_POLL_INTERVAL_MS = env.int('DOWNLOAD_JOB_POLL_INTERVAL_MS', default=2000)
DOWNLOAD_JOB_MAX_WAIT_MS = env.int('DOWNLOAD_JOB_MAX_WAIT_MS', default=45 * 60 * 1000)
DOWNLOAD_JOB_MAX_FILES = env.int('DOWNLOAD_JOB_MAX_FILES', default=500)
DOWNLOAD_JOB_MAX_BYTES = env.int('DOWNLOAD_JOB_MAX_BYTES', default=10 * 1024 * 1024 * 1024)  # 10 GiB
DOWNLOAD_JOB_MAX_CONCURRENT_ANON = env.int('DOWNLOAD_JOB_MAX_CONCURRENT_ANON', default=2)
DOWNLOAD_JOB_MAX_CONCURRENT_USER = env.int('DOWNLOAD_JOB_MAX_CONCURRENT_USER', default=5)
DOWNLOAD_JOB_MAX_CONCURRENT_GLOBAL = env.int('DOWNLOAD_JOB_MAX_CONCURRENT_GLOBAL', default=20)
DOWNLOAD_JOB_MAX_CREATES_PER_HOUR_ANON = env.int('DOWNLOAD_JOB_MAX_CREATES_PER_HOUR_ANON', default=10)
DOWNLOAD_JOB_MAX_CREATES_PER_HOUR_USER = env.int('DOWNLOAD_JOB_MAX_CREATES_PER_HOUR_USER', default=30)
DOWNLOAD_JOB_TMP_DIR = env.path(
    'DOWNLOAD_JOB_TMP_DIR',
    default=BASE_DIR / 'data' / 'download_jobs',
)

# Thumbnail / image processing limits
THUMBNAIL_MAX_SOURCE_BYTES = env.int('THUMBNAIL_MAX_SOURCE_BYTES', default=500 * 1024 * 1024)  # 500 MiB
THUMBNAIL_MAX_PIXELS = env.int('THUMBNAIL_MAX_PIXELS', default=120_000_000)
SOLAR_IMAGE_MAX_UPLOAD_BYTES = env.int('SOLAR_IMAGE_MAX_UPLOAD_BYTES', default=10 * 1024 * 1024)  # 10 MiB

LOGIN_URL = '/login'
LOGIN_REDIRECT_URL = '/'
LOGOUT_REDIRECT_URL = '/'

WSGI_APPLICATION = 'ostdata.wsgi.application'

AUTH_USER_MODEL = 'users.User'

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Europe/Berlin'
USE_I18N = True
USE_TZ = True

# Static files
STATIC_URL = env.str('STATIC_URL', default='/static/')
STATIC_ROOT = BASE_DIR / 'static/'
STATICFILES_DIRS = []
_site_static = BASE_DIR / 'site_static'
_frontend_dist = BASE_DIR / 'frontend' / 'dist'
if _site_static.exists():
    STATICFILES_DIRS.append(str(_site_static))
if _frontend_dist.exists():
    STATICFILES_DIRS.append(str(_frontend_dist))

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Solar-system object preview images (filename stem = sanitized object name)
SOLAR_SYSTEM_OBJECT_IMAGES_DIR = env.path(
    'SOLAR_SYSTEM_OBJECT_IMAGES_DIR',
    default=BASE_DIR / 'data' / 'solar_system_images',
)

# Cached PNG thumbnails for SER data files (see obs_run.ser_thumbnails)
SER_THUMBNAIL_CACHE_DIR = env.path(
    'SER_THUMBNAIL_CACHE_DIR',
    default=BASE_DIR / 'data' / 'ser_thumbnails',
)

# SIMBAD auxiliary objects for observation runs (see obs_run.aux_objects)
AUX_OBJECTS_PENDING_STALE_SECONDS = env.int('AUX_OBJECTS_PENDING_STALE_SECONDS', default=120)
AUX_OBJECTS_ROW_LIMIT = env.int('AUX_OBJECTS_ROW_LIMIT', default=100)
AUX_OBJECTS_CLUSTER_SEPARATION_DEG = env.float('AUX_OBJECTS_CLUSTER_SEPARATION_DEG', default=1.0)
AUX_OBJECTS_CLUSTER_FOV_FRACTION = env.float('AUX_OBJECTS_CLUSTER_FOV_FRACTION', default=0.5)
AUX_OBJECTS_CLUSTER_MIN_ARCMIN = env.float('AUX_OBJECTS_CLUSTER_MIN_ARCMIN', default=2.0)
AUX_OBJECTS_ENABLED = env.bool('AUX_OBJECTS_ENABLED', default=False)
AUX_OBJECTS_SIMBAD_MIN_INTERVAL_SECONDS = env.float('AUX_OBJECTS_SIMBAD_MIN_INTERVAL_SECONDS', default=10.0)
AUX_OBJECTS_BATCH_SIZE = env.int('AUX_OBJECTS_BATCH_SIZE', default=5)
AUX_OBJECTS_AUTO_ON_WCS = env.bool('AUX_OBJECTS_AUTO_ON_WCS', default=True)

# Celery
CELERY_TASK_ALWAYS_EAGER = env.bool('CELERY_TASK_ALWAYS_EAGER', default=False)
CELERY_TASK_EAGER_PROPAGATES = env.bool('CELERY_TASK_EAGER_PROPAGATES', default=True)
CELERY_BROKER_URL = env.str('CELERY_BROKER_URL', default='redis://localhost:6379/0')
CELERY_RESULT_BACKEND = env.str('CELERY_RESULT_BACKEND', default='redis://localhost:6379/1')
CELERY_RESULT_EXTENDED = True
CELERY_BEAT_SCHEDULE = {}

# Optional second queue for long maintenance/background tasks (docs/deploy/celery-queues.md): plate solving
# (up to PLATE_SOLVING_TIMEOUT_SECONDS per file), filesystem scans and hash checks, SIMBAD batches. On the
# default queue they can occupy every worker process while users wait for download ZIPs. Empty (default):
# all tasks on the default queue as before. Set only together with a worker consuming that queue
# (celery -A ostdata worker -Q <name>), else these tasks wait forever.
CELERY_BACKGROUND_QUEUE = env.str('CELERY_BACKGROUND_QUEUE', default='').strip()
CELERY_BACKGROUND_TASKS = (
    'obs_run.tasks.plate_solve_pending_files',
    'obs_run.tasks.plate_solve_selected_files',
    'obs_run.tasks.re_evaluate_plate_solved_files',
    'obs_run.tasks.reconcile_filesystem',
    'obs_run.tasks.scan_missing_filesystem',
    'obs_run.tasks.cleanup_orphans_and_hashcheck',
    'obs_run.tasks.cleanup_orphan_objects',
    'obs_run.tasks.unlink_non_light_datafiles_from_objects',
    'obs_run.tasks.process_aux_objects_queue',
    'obs_run.tasks.retry_simbad_objects',
    'obs_run.tasks.recompute_spectrograph_suggestions',
    'obs_run.tasks.check_data_files',
    'obs_run.tasks.sync_ai_notices',
    'obs_run.tasks.cleanup_preview_cache',
    'obs_run.tasks.cleanup_expired_downloads',
    'adminops.tasks.pseudonymise_old_audit_data',
    'users.tasks.clear_expired_sessions',
    'users.tasks.deactivate_departed_ldap_users',
)
# Default queue: what users wait for (download ZIPs, auxiliary objects of a run page, dashboard stats)
CELERY_TASK_ROUTES = (
    {name: {'queue': CELERY_BACKGROUND_QUEUE} for name in CELERY_BACKGROUND_TASKS}
    if CELERY_BACKGROUND_QUEUE else {}
)
if env.bool('ENABLE_FS_RECONCILE', default=False):
    CELERY_BEAT_SCHEDULE['reconcile_filesystem'] = {
        'task': 'obs_run.tasks.reconcile_filesystem',
        'schedule': crontab(minute=0, hour='3'),
        'args': (),
    }
if env.bool('ENABLE_DOWNLOAD_CLEANUP', default=False):
    CELERY_BEAT_SCHEDULE['cleanup_expired_downloads'] = {
        'task': 'obs_run.tasks.cleanup_expired_downloads',
        'schedule': crontab(minute='15', hour='*/1'),
        'args': (),
    }
if env.bool('ENABLE_DASHBOARD_STATS_REFRESH', default=True):
    # Pre-compute dashboard stats in background (default: every 30 min)
    CELERY_BEAT_SCHEDULE['refresh_dashboard_stats'] = {
        'task': 'obs_run.tasks.refresh_dashboard_stats',
        'schedule': crontab(minute='*/30'),
        'args': (),
    }
if env.bool('ENABLE_SPECTROGRAPH_SUGGESTIONS', default=True):
    # Spectrograph suggestions + evaluation for the data files admin view (obs_run/spectrograph_heuristics.py)
    CELERY_BEAT_SCHEDULE['recompute_spectrograph_suggestions'] = {
        'task': 'obs_run.tasks.recompute_spectrograph_suggestions',
        'schedule': crontab(minute=20, hour='5'),  # Daily at 5:20
        'args': (),
    }
if env.bool('ENABLE_SCAN_MISSING_FILESYSTEM', default=False):
    CELERY_BEAT_SCHEDULE['scan_missing_filesystem'] = {
        'task': 'obs_run.tasks.scan_missing_filesystem',
        'schedule': crontab(minute=0, hour='2'),  # Daily at 2:00
        'kwargs': {'dry_run': False},
    }
if env.bool('ENABLE_ORPHANS_HASHCHECK', default=False):
    CELERY_BEAT_SCHEDULE['cleanup_orphans_hashcheck'] = {
        'task': 'obs_run.tasks.cleanup_orphans_and_hashcheck',
        'schedule': crontab(minute=30, hour='3'),  # Daily at 3:30
        'kwargs': {'dry_run': False, 'fix_missing_hashes': True},
    }

DOWNLOAD_JOB_TTL_HOURS = env.int('DOWNLOAD_JOB_TTL_HOURS', default=72)
# Expired DownloadJob rows are deleted this many days after `expires_at` (by cleanup_expired_downloads)
DOWNLOAD_JOB_RETENTION_DAYS = env.int('DOWNLOAD_JOB_RETENTION_DAYS', default=30)

# Data protection: retention stated in the central privacy policy (landing page, #data-archive).
# History rows and AuditLogEntry keep their content but lose the link to the acting user after
# PERSONAL_DATA_RETENTION_DAYS. On by default because the policy promises it.
PERSONAL_DATA_RETENTION_DAYS = env.int('PERSONAL_DATA_RETENTION_DAYS', default=730)
# Lab course AI notice (obs_run/ai_notice.py): FITS header keyword in student spectra observed within
# the last AI_NOTICE_DAYS asking AI tools not to analyse them; removed again afterwards. The daily sync
# also runs when disabled, so switching off removes existing notices.
AI_NOTICE_ENABLED = env.bool('AI_NOTICE_ENABLED', default=False)
AI_NOTICE_TEXT = env.str('AI_NOTICE_TEXT', default='')  # empty: obs_run.ai_notice.DEFAULT_TEXT
AI_NOTICE_DAYS = env.int('AI_NOTICE_DAYS', default=183)
AI_NOTICE_SINCE = env.str('AI_NOTICE_SINCE', default='')  # ISO date: no notice for older observations
CELERY_BEAT_SCHEDULE['sync_ai_notices'] = {
    'task': 'obs_run.tasks.sync_ai_notices',
    'schedule': crontab(minute=10, hour='1'),  # Daily at 1:10
}

# Sky view (obs_run/sky_view.py): render the image right after a new plate solution; the cache of
# previews has no size limit, the optional cleanup (admin maintenance) removes previews unused for
# PREVIEW_CACHE_MAX_AGE_DAYS days
SKY_VIEW_PRERENDER = env.bool('SKY_VIEW_PRERENDER', default=True)
PREVIEW_CACHE_MAX_AGE_DAYS = env.int('PREVIEW_CACHE_MAX_AGE_DAYS', default=90)

# Objects created while SIMBAD was unreachable (utilities.retry_simbad_objects); cheap when none pending
CELERY_BEAT_SCHEDULE['retry_simbad_objects'] = {
    'task': 'obs_run.tasks.retry_simbad_objects',
    'schedule': crontab(minute='25,55'),  # Every 30 minutes
}

ENABLE_PERSONAL_DATA_RETENTION = env.bool('ENABLE_PERSONAL_DATA_RETENTION', default=True)
if ENABLE_PERSONAL_DATA_RETENTION:
    CELERY_BEAT_SCHEDULE['clear_expired_sessions'] = {
        'task': 'users.tasks.clear_expired_sessions',
        'schedule': crontab(minute=40, hour='4'),  # Daily at 4:40
        'args': (),
    }
    CELERY_BEAT_SCHEDULE['pseudonymise_old_audit_data'] = {
        'task': 'adminops.tasks.pseudonymise_old_audit_data',
        'schedule': crontab(minute=50, hour='4'),  # Daily at 4:50
        'kwargs': {'dry_run': False},
    }
    # No-op without LDAP; accounts removed from LDAP are deactivated and lose name/e-mail.
    CELERY_BEAT_SCHEDULE['deactivate_departed_ldap_users'] = {
        'task': 'users.tasks.deactivate_departed_ldap_users',
        'schedule': crontab(minute=55, hour='4'),  # Daily at 4:55
        'args': (),
    }

# Plate Solving Configuration
PLATE_SOLVING_ENABLED = env.bool('PLATE_SOLVING_ENABLED', default=False)
# Ordered list: the next solver is tried when one finds no solution; unavailable solvers are skipped
PLATE_SOLVING_TOOLS = env.list('PLATE_SOLVING_TOOLS', default=['astap', 'watney'])
PLATE_SOLVING_FOV_MARGIN = env.float('PLATE_SOLVING_FOV_MARGIN', default=0.2)  # 20% margin
PLATE_SOLVING_MAX_RADIUS = env.float('PLATE_SOLVING_MAX_RADIUS', default=30.0)  # degrees
PLATE_SOLVING_MIN_RADIUS = env.float('PLATE_SOLVING_MIN_RADIUS', default=0.11)  # degrees
PLATE_SOLVING_TIMEOUT_SECONDS = env.int('PLATE_SOLVING_TIMEOUT_SECONDS', default=600)  # 10 minutes
PLATE_SOLVING_BATCH_SIZE = env.int('PLATE_SOLVING_BATCH_SIZE', default=10)  # Files per batch
# For nearby search: search radius in degrees around center coordinate (used when ra/dec known)
PLATE_SOLVING_NEARBY_SEARCH_RADIUS = env.float('PLATE_SOLVING_NEARBY_SEARCH_RADIUS', default=5.0)
# Re-evaluation: threshold (arcmin) for WCS vs header coord difference to trigger re-eval
PLATE_SOLVING_RE_EVAL_COORD_THRESHOLD_ARCMIN = env.float(
    'PLATE_SOLVING_RE_EVAL_COORD_THRESHOLD_ARCMIN', default=5.0
)
PLATE_SOLVING_RE_EVAL_BATCH_SIZE = env.int('PLATE_SOLVING_RE_EVAL_BATCH_SIZE', default=50)

# Watney-specific settings
WATNEY_SOLVE_PATH = env.str('WATNEY_SOLVE_PATH', default='watney-solve')
# Supported file formats for Watney (comma-separated, lowercase, without dot)
# Default: fits,fit,fts,tiff,tif (Watney does not support PNG)
WATNEY_SUPPORTED_FORMATS = env.list('WATNEY_SUPPORTED_FORMATS', default=['fits', 'fit', 'fts', 'tiff', 'tif'])

# ASTAP-specific settings (obs_run/astap_solver.py): command line version astap_cli
ASTAP_PATH = env.str('ASTAP_PATH', default='astap_cli')
# Star database directory (-d) and name (-D, e.g. d80); empty: directory found automatically (next to
# astap_cli or /opt/astap; astap_cli itself only looks next to its executable), ASTAP's database choice
ASTAP_DATABASE_DIR = env.str('ASTAP_DATABASE_DIR', default='')
ASTAP_DATABASE = env.str('ASTAP_DATABASE', default='')
# Timeout of one ASTAP call; all calls of one search (retries) share PLATE_SOLVING_TIMEOUT_SECONDS
ASTAP_TIMEOUT_SECONDS = env.int('ASTAP_TIMEOUT_SECONDS', default=120)
# Directory for the temporary links/copies and ASTAP's output files (empty: system temp directory)
ASTAP_WORK_DIR = env.str('ASTAP_WORK_DIR', default='')
ASTAP_SUPPORTED_FORMATS = env.list('ASTAP_SUPPORTED_FORMATS', default=['fits', 'fit', 'fts', 'tiff', 'tif'])

# Enable Celery Beat schedule for plate solving if enabled
if PLATE_SOLVING_ENABLED:
    CELERY_BEAT_SCHEDULE['plate_solve_pending_files'] = {
        'task': 'obs_run.tasks.plate_solve_pending_files',
        'schedule': crontab(minute='*/30'),  # Every 30 minutes
        'args': (),
    }
    CELERY_BEAT_SCHEDULE['re_evaluate_plate_solved_files'] = {
        'task': 'obs_run.tasks.re_evaluate_plate_solved_files',
        'schedule': crontab(minute=0, hour='*/2'),  # Every 2 hours
        'args': (),
    }

if AUX_OBJECTS_ENABLED:
    CELERY_BEAT_SCHEDULE['process_aux_objects_queue'] = {
        'task': 'obs_run.tasks.process_aux_objects_queue',
        'schedule': crontab(minute='*/15'),
        'args': (),
    }

# Orphan Objects cleanup - removes Objects with no DataFiles (e.g. after special_targets removal)
if env.bool('ENABLE_ORPHAN_OBJECTS_CLEANUP', default=False):
    CELERY_BEAT_SCHEDULE['cleanup_orphan_objects'] = {
        'task': 'obs_run.tasks.cleanup_orphan_objects',
        'schedule': crontab(minute=0, hour='4'),  # Daily at 4:00
        'kwargs': {'dry_run': False},
    }

# Unlink non-Light DataFiles from Objects (removes flats, darks, bias etc. from Object associations)
UNLINK_NON_LIGHT_OBJECTS_ENABLED = env.bool('ENABLE_UNLINK_NON_LIGHT_OBJECTS_CLEANUP', default=False)
UNLINK_NON_LIGHT_OBJECTS_HOUR = env.int('UNLINK_NON_LIGHT_OBJECTS_HOUR', default=5)  # 0-23, default 5:00
UNLINK_NON_LIGHT_OBJECTS_MINUTE = env.int('UNLINK_NON_LIGHT_OBJECTS_MINUTE', default=0)  # 0-59
if UNLINK_NON_LIGHT_OBJECTS_ENABLED:
    CELERY_BEAT_SCHEDULE['unlink_non_light_datafiles_from_objects'] = {
        'task': 'obs_run.tasks.unlink_non_light_datafiles_from_objects',
        'schedule': crontab(minute=UNLINK_NON_LIGHT_OBJECTS_MINUTE, hour=UNLINK_NON_LIGHT_OBJECTS_HOUR),
        'kwargs': {'dry_run': False},
    }

# CORS
CORS_ALLOWED_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]
CORS_ALLOW_CREDENTIALS = True

# Session / CSRF cookies (SECURE flags overridden per environment)
# Distinct cookie names per application: several Django projects share this host and
# the defaults ('sessionid' / 'csrftoken') would overwrite each other across apps.
# Keep in sync with the SPA (frontend VITE_CSRF_COOKIE_NAME).
SESSION_COOKIE_NAME = env.str('SESSION_COOKIE_NAME', default='ostdata_sessionid')
CSRF_COOKIE_NAME = env.str('CSRF_COOKIE_NAME', default='ostdata_csrftoken')
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_HTTPONLY = False  # SPA reads csrfToken from cookie in development; production overrides to True
# Login sessions last at most 12 h on all observatory services; the CSRF cookie lives only as long
# as the browser session (Django default: one year). Both stated in the central privacy policy
# (landing page, #data-archive) — change them together.
SESSION_COOKIE_AGE = env.int('SESSION_COOKIE_AGE', default=60 * 60 * 12)
CSRF_COOKIE_AGE = None

# CORS: allow download job token header from SPA
CORS_ALLOWED_HEADERS = [
    'accept', 'accept-encoding', 'authorization', 'content-type', 'dnt',
    'origin', 'user-agent', 'x-csrftoken', 'x-requested-with', 'x-download-token',
]

# Optional LDAP scaffolding
AUTH_LDAP_SERVER_URI = env.str('LDAP_SERVER_URI', default='')
AUTH_LDAP_START_TLS = env.bool('LDAP_START_TLS', default=False)
AUTH_LDAP_BIND_DN = env.str('LDAP_BIND_DN', default='')
AUTH_LDAP_BIND_PASSWORD = env.str('LDAP_BIND_PASSWORD', default='')
AUTH_LDAP_USER_SEARCH_BASE = env.str('LDAP_USER_SEARCH_BASE', default='')
AUTH_LDAP_GROUP_SEARCH_BASE = env.str('LDAP_GROUP_SEARCH_BASE', default='')
AUTH_LDAP_CONNECT_TIMEOUT = env.int('LDAP_CONNECT_TIMEOUT', default=5)
AUTH_LDAP_USER_FILTER = env.str('LDAP_USER_FILTER', default='(uid=%(user)s)')
LDAP_GROUP_STAFF_DN = env.str('LDAP_GROUP_STAFF_DN', default='')
LDAP_GROUP_SUPERUSER_DN = env.str('LDAP_GROUP_SUPERUSER_DN', default='')
LDAP_GROUP_SUPERVISOR_DN = env.str('LDAP_GROUP_SUPERVISOR_DN', default='')
LDAP_GROUP_STUDENT_DN = env.str('LDAP_GROUP_STUDENT_DN', default='')

configure_ldap_from_env(globals(), env)

# ML Model Configuration for Exposure Type Classification
# Legacy model, v2 model or ensemble file (<stem>_ensemble.json of ost_image_classification). Leave thresholds
# and temperature unset for v2 models and ensembles: the classifier then uses the calibration saved with the
# model (fitted on val); unset for a legacy model means no thresholds (0.5) and temperature 0.7
ML_EXPOSURE_TYPE_MODEL_PATH = env('ML_EXPOSURE_TYPE_MODEL_PATH', default=None)
ML_EXPOSURE_TYPE_THRESHOLDS_PATH = env('ML_EXPOSURE_TYPE_THRESHOLDS_PATH', default=None)
ML_EXPOSURE_TYPE_TEMPERATURE = env.float('ML_EXPOSURE_TYPE_TEMPERATURE', default=None)
ML_EXPOSURE_TYPE_TTA = env.bool('ML_EXPOSURE_TYPE_TTA', default=False)
ML_EXPOSURE_TYPE_ABSTAIN_UNKNOWN = env.bool('ML_EXPOSURE_TYPE_ABSTAIN_UNKNOWN', default=True)
ML_EXPOSURE_TYPE_SUPPORTED_FORMATS = env.list('ML_EXPOSURE_TYPE_SUPPORTED_FORMATS', default=['FITS', 'TIFF'])
ML_EXPOSURE_TYPE_TARGET_SIZE = env.list('ML_EXPOSURE_TYPE_TARGET_SIZE', cast=int, default=[448, 448])  # [width, height]
ML_EXPOSURE_TYPE_ENABLED = env.bool('ML_EXPOSURE_TYPE_ENABLED', default=False)
# How header, ML and user label combine into the effective exposure type (see obs_run/exposure_type.py):
# 'header_first' (header wins, ML fills header gaps, disagreement -> UK) or 'agree' (legacy: ML must equal header)
EXPOSURE_TYPE_EFFECTIVE_RULE = env.str('EXPOSURE_TYPE_EFFECTIVE_RULE', default='header_first')
# Name rule (obs_run/exposure_type.py): arc lamp names (Ar-Ne, ThAr, neon, argon, wavecal, arc) in file name
# or OBJECT make light/unknown frames WA, ranked above header and ML. Evaluate first with
# `apply_exposure_type_name_rule --dry-run`, then enable and run the command without --dry-run
EXPOSURE_TYPE_NAME_RULE = env.bool('EXPOSURE_TYPE_NAME_RULE', default=False)
# Formats without exposure type metadata that default to Light instead of Unknown
EXPOSURE_TYPE_LIGHT_DEFAULT_FORMATS = env.list(
    'EXPOSURE_TYPE_LIGHT_DEFAULT_FORMATS', default=['JPG', 'CR2', 'SER', 'AVI', 'MOV'],
)
# Apply spectrograph suggestions on which run majority and path token agree after each recomputation
# (obs_run/spectrograph_heuristics.py); without override flag, so they stay reviewable
# Off by default: 'both agree' reached only 93 % precision on 3,463 reviewed files (2026-11-05)
SPECTROGRAPH_AUTO_APPLY = env.bool('SPECTROGRAPH_AUTO_APPLY', default=False)
# Image quality check at ingest (obs_run/image_quality.py): over-exposed if at least this fraction of pixels
# is saturated or the median reaches this share of full scale
IMAGE_QUALITY_ENABLED = env.bool('IMAGE_QUALITY_ENABLED', default=True)
IMAGE_QUALITY_SATURATED_FRACTION = env.float('IMAGE_QUALITY_SATURATED_FRACTION', default=0.05)
IMAGE_QUALITY_MEDIAN_LEVEL = env.float('IMAGE_QUALITY_MEDIAN_LEVEL', default=0.9)
# Instruments (regex, case-insensitive) never used as main camera at a spectrograph -> spectrograph 'N'
# (see obs_run/spectrograph.py). ZWO: guiding/solar/planetary only so far. Remove or narrow the ZWO
# pattern when a ZWO camera becomes main camera at a spectrograph (planned for UVEX)!
SPECTROGRAPH_IMAGING_ONLY_INSTRUMENTS = env.list(
    'SPECTROGRAPH_IMAGING_ONLY_INSTRUMENTS', default=[r'qhy\s*600m', r'zwo'],
)

# Observatory Location Configuration for Solar System Object Detection
# These coordinates are used when FITS headers don't contain observatory location information
# Latitude and longitude should be in decimal degrees (latitude: -90 to 90, longitude: -180 to 180)
# Elevation should be in meters above sea level
OBSERVATORY_LATITUDE = env.float('OBSERVATORY_LATITUDE', default=None)
OBSERVATORY_LONGITUDE = env.float('OBSERVATORY_LONGITUDE', default=None)
OBSERVATORY_ELEVATION = env.float('OBSERVATORY_ELEVATION', default=0.0)  # meters

