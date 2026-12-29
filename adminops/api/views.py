import json
import logging
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from django.conf import settings
from django.db import transaction
from django.db.models import Count, F, Q
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from adminops.classification import UNCHANGED, ClassificationError, update_classification
from adminops.redis_helpers import (
    aux_objects_task_enabled_get as _aux_objects_task_enabled_get,
)
from adminops.redis_helpers import (
    aux_objects_task_enabled_set as _aux_objects_task_enabled_set,
)
from adminops.redis_helpers import (
    plate_solving_task_enabled_get as _plate_solving_task_enabled_get,
)
from adminops.redis_helpers import (
    plate_solving_task_enabled_set as _plate_solving_task_enabled_set,
)
from adminops.watchdog_status import watchdog_errors_reset, watchdog_status_get
from objects.models import Identifier, Object
from obs_run.api.serializers import DataFileSerializer
from obs_run.api.views import DataFilesPagination
from obs_run.models import DataFile, ObservationRun, PlateSolveFailure
from obs_run.plate_solving import (
    PlateSolvingService,
    reset_plate_solve_failures,
    solver_status,
)
from obs_run.tasks import (
    check_data_files,
    cleanup_expired_downloads,
    cleanup_orphan_objects,
    cleanup_orphans_and_hashcheck,
    cleanup_preview_cache,
    enqueue_aux_objects_for_run,
    plate_solve_pending_files,
    process_aux_objects_queue,
    re_evaluate_plate_solved_files,
    reconcile_filesystem,
    scan_missing_filesystem,
    sync_ai_notices,
    unlink_non_light_datafiles_from_objects,
)
from ostdata.openapi import JSON_OBJECT_ACCEPTED, JSON_OBJECT_RESPONSE, EmptyObjectSerializer
from ostdata.permissions import HasPerm, user_has_acl
from ostdata.services.health import gather_admin_health
from utilities import (
    _query_object_variants,
    _query_region_safe,
    annotate_effective_exposure_type,
    evaluate_data_file,
    reanalyse_object_from_simbad,
    update_object_photometry_spectroscopy,
    update_observation_run_photometry_spectroscopy,
)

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
try:
    from ostdata.celery import app as celery_app
except Exception:
    celery_app = None

logger = logging.getLogger(__name__)


def _celery_delay(task: Any, *args: Any, **kwargs: Any) -> Any:
    """Enqueue a Celery task (avoids basedpyright noise on untyped shared_task.delay)."""
    return task.delay(*args, **kwargs)


def _aux_objects_admin_denied_response(request):
    """403 when user lacks acl_runs_aux_objects_admin (superuser bypasses)."""
    if user_has_acl(request.user, 'acl_runs_aux_objects_admin'):
        return None
    return Response(
        {'detail': 'Missing permission users.acl_runs_aux_objects_admin'},
        status=403,
    )


def _ensure_aux_objects_acl_for_staff():
    """Non-destructive: register new ACL codenames and grant staff group any missing defaults."""
    try:
        from users.api.acl_views import _ensure_acl_registry, _sync_missing_acl_to_staff
        _ensure_acl_registry()
        _sync_missing_acl_to_staff()
    except Exception:
        logger.warning('ACL staff sync failed for auxiliary objects admin', exc_info=True)


def _acl_for_override_model(model_type: str) -> str:
    mt = (model_type or '').lower()
    if mt == 'datafile':
        return 'acl_datafiles_clear_overrides'
    if mt == 'run':
        return 'acl_run_detail_clear_overrides'
    if mt == 'object':
        return 'acl_object_admin_edit'
    return ''


def _check_override_acl(request, model_type: str):
    codename = _acl_for_override_model(model_type)
    if not codename or not user_has_acl(request.user, codename):
        return Response({'detail': 'Forbidden'}, status=403)
    return None


_DATAFILE_ADMIN_ACLS = (
    'acl_datafiles_plate_solve', 'acl_datafiles_reevaluate', 'acl_datafiles_clear_overrides',
    'acl_datafiles_exposure_type_user', 'acl_datafiles_spectrograph',
    'acl_datafiles_link_object', 'acl_datafiles_unlink_object',
)


def _has_any_datafile_admin_acl(user) -> bool:
    if getattr(user, 'is_superuser', False):
        return True
    for code in _DATAFILE_ADMIN_ACLS:
        if user_has_acl(user, code):
            return True
    return False


# -------------------- Banner helpers (Redis) --------------------
_BANNER_REDIS_KEY = 'site:banner'

def _get_redis_from_broker():
    try:
        broker = getattr(settings, 'CELERY_BROKER_URL', '')
        if broker.startswith('redis') and _redis:
            u = urlparse(broker)
            host = u.hostname or '127.0.0.1'
            port = int(u.port or 6379)
            db = int((u.path or '/0').lstrip('/') or 0)
            password = u.password
            client = _redis.Redis(host=host, port=port, db=db, password=password, socket_timeout=1.0)
            return client
    except Exception:
        pass
    return None

def _banner_get():
    client = _get_redis_from_broker()
    if not client:
        return None
    try:
        raw = client.get(_BANNER_REDIS_KEY)
        if not raw:
            return None
        try:
            text = raw.decode('utf-8') if isinstance(raw, (bytes, bytearray)) else str(raw)
            return json.loads(text)
        except Exception:
            return None
    except Exception:
        return None

def _banner_set(payload: dict):
    client = _get_redis_from_broker()
    if not client:
        return False
    try:
        client.set(_BANNER_REDIS_KEY, json.dumps(payload))
        return True
    except Exception:
        return False

def _banner_clear():
    client = _get_redis_from_broker()
    if not client:
        return False
    try:
        client.delete(_BANNER_REDIS_KEY)
        return True
    except Exception:
        return False

# -------------------- Admin endpoints --------------------

@extend_schema(summary='Admin system health (admin only)', tags=['Admin'],
    responses=JSON_OBJECT_RESPONSE)
@api_view(['GET'])
@permission_classes([IsAuthenticated, HasPerm('acl_system_health_view')])
def admin_health(request):
    data = gather_admin_health()
    return Response(data, status=200)


@extend_schema(summary='Data directory watchdog status and error counter', tags=['Admin'],
    responses=JSON_OBJECT_RESPONSE)
@api_view(['GET'])
@permission_classes([IsAuthenticated, HasPerm('acl_system_health_view')])
def admin_watchdog_status(request):
    include_errors = str(request.query_params.get('errors', '1')).lower() not in ('0', 'false', 'no')
    return Response(watchdog_status_get(include_errors=include_errors), status=200)


_ATTENTION_CACHE_TTL = 5 * 60


def _attention_datafile_count(params: dict) -> int:
    """Files matching the admin data file filters (same filters as the presets of the data files page)."""
    from django.http import QueryDict

    from adminops.api.filters import AdminDataFileFilter

    query = QueryDict(mutable=True)
    for key, value in params.items():
        query.setlist(key, value if isinstance(value, list) else [value])
    return AdminDataFileFilter(query, queryset=DataFile.objects.all()).qs.count()


# key, label, ACLs (any one grants the item), count function, link, severity
_ATTENTION_ITEMS = (
    ('exposure_review', 'Files with unknown exposure type', ('acl_datafiles_exposure_type_user',),
     lambda: _attention_datafile_count({'effective_exposure_type': ['UK'], 'has_user_type': 'false'}),
     {'path': '/datafiles', 'query': {'preset': 'exposure_review'}}, 'warning'),
    ('disagreement', 'Header type differs from classifier', ('acl_datafiles_exposure_type_user',),
     lambda: _attention_datafile_count({'exposure_disagreement': 'true'}),
     {'path': '/datafiles', 'query': {'preset': 'disagreement'}}, 'warning'),
    ('invalid_combination', 'Invalid exposure type / spectrograph combinations',
     ('acl_datafiles_exposure_type_user', 'acl_datafiles_spectrograph'),
     lambda: _attention_datafile_count({'invalid_combination': 'true'}),
     {'path': '/datafiles', 'query': {'preset': 'invalid'}}, 'warning'),
    ('spectrograph_suggestions', 'Open spectrograph suggestions', ('acl_datafiles_spectrograph',),
     lambda: _attention_datafile_count({'has_spectrograph_suggestion': 'any'}),
     {'path': '/datafiles', 'query': {'preset': 'spectrograph_suggestions'}}, 'warning'),
    ('plate_solve_errors', 'Files with plate solving errors', ('acl_datafiles_plate_solve',),
     lambda: DataFile.objects.exclude(plate_solve_error__isnull=True).exclude(plate_solve_error='').count(),
     {'path': '/admin/plate-solving'}, 'error'),
    ('reduction_errors', 'Observation runs with reduction errors', _DATAFILE_ADMIN_ACLS,
     lambda: ObservationRun.objects.filter(reduction_status=ObservationRun.REDUCTION_FAILED).count(),
     {'path': '/observation-runs', 'query': {'status': ObservationRun.REDUCTION_FAILED}}, 'error'),
    ('file_issues', 'Files with integrity errors', ('acl_maintenance_reconcile',),
     lambda: DataFile.objects.filter(file_issue_level='error').count(),
     {'path': '/admin/maintenance'}, 'error'),
)


@extend_schema(summary='Open admin tasks for the dashboard (counts per task the user may work on)',
    tags=['Admin'], responses=JSON_OBJECT_RESPONSE)
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def admin_dashboard_attention(request):
    """
    Counts of open review/maintenance tasks for the "Needs attention" panel on the start page.
    Only items the user has an ACL for are returned; counts are cached for 5 minutes (not user-specific:
    the admin data file list is not limited by run visibility either).
    """
    from django.core.cache import caches

    cache = caches['shared']  # same counts for all web workers
    items = []
    for key, label, acls, count_fn, link, severity in _ATTENTION_ITEMS:
        if not any(user_has_acl(request.user, acl) for acl in acls):
            continue
        cache_key = f'admin_attention:{key}'
        try:
            count = cache.get(cache_key)
        except Exception:
            count = None
        if count is None:
            try:
                count = count_fn()
            except Exception as e:
                logger.exception('admin_dashboard_attention: counting %s failed: %s', key, e)
                continue
            try:
                cache.set(cache_key, count, timeout=_ATTENTION_CACHE_TTL)
            except Exception:
                pass
        items.append({'key': key, 'label': label, 'count': count, 'to': link, 'severity': severity})

    if user_has_acl(request.user, 'acl_system_health_view'):
        status = watchdog_status_get(include_errors=False)
        if status.get('available'):
            items.append({
                'key': 'watcher_errors', 'label': 'File watcher errors', 'count': status.get('error_count') or 0,
                'to': {'path': '/admin/health'}, 'severity': 'error',
            })
    return Response({'items': items}, status=200)


@extend_schema(summary='Reset data directory watchdog error counter', tags=['Admin'],
    request=None, responses=JSON_OBJECT_RESPONSE)
@api_view(['POST'])
@permission_classes([IsAuthenticated, HasPerm('acl_system_health_view')])
def admin_watchdog_reset_errors(request):
    if not watchdog_errors_reset():
        return Response({'detail': 'Redis not available'}, status=503)
    return Response(watchdog_status_get(include_errors=False), status=200)


@extend_schema(
    summary='Admin audit log (last changes from model history)',
    tags=['Admin'],
    parameters=[
        OpenApiParameter(name='page', type=int, location=OpenApiParameter.QUERY, required=False),
        OpenApiParameter(name='page_size', type=int, location=OpenApiParameter.QUERY, required=False),
        OpenApiParameter(name='model_type', type=str, location=OpenApiParameter.QUERY, required=False),
        OpenApiParameter(name='user_only', type=bool, location=OpenApiParameter.QUERY, required=False),
        OpenApiParameter(
            name='hide_system_datafiles',
            type=bool,
            location=OpenApiParameter.QUERY,
            required=False,
        ),
        OpenApiParameter(
            name='hide_override_fields',
            type=bool,
            location=OpenApiParameter.QUERY,
            required=False,
        ),
        OpenApiParameter(
            name='days',
            type=int,
            location=OpenApiParameter.QUERY,
            required=False,
            description='Limit to last N days (7, 30, or 90).',
        ),
        OpenApiParameter(
            name='action',
            type=str,
            location=OpenApiParameter.QUERY,
            required=False,
            description='Filter by action: created, updated, deleted.',
        ),
        OpenApiParameter(
            name='search',
            type=str,
            location=OpenApiParameter.QUERY,
            required=False,
            description='Search entity, user, reason, and changed fields.',
        ),
    ],
    responses=JSON_OBJECT_RESPONSE)
@api_view(['GET'])
@permission_classes([IsAuthenticated, HasPerm('acl_admin_audit_log_view')])
def admin_audit_log(request):
    from adminops.audit_log import _parse_bool, _parse_days, get_audit_log_page

    try:
        page = int(request.query_params.get('page', 1))
    except (TypeError, ValueError):
        page = 1
    try:
        page_size = int(request.query_params.get('page_size', 25))
    except (TypeError, ValueError):
        page_size = 25

    model_type = (request.query_params.get('model_type') or '').strip() or None
    user_only = _parse_bool(request.query_params.get('user_only'), default=False)
    hide_system_datafiles = _parse_bool(
        request.query_params.get('hide_system_datafiles'),
        default=True,
    )
    hide_override_fields = _parse_bool(
        request.query_params.get('hide_override_fields'),
        default=False,
    )
    days = _parse_days(request.query_params.get('days'))
    group_batches = _parse_bool(request.query_params.get('group_batches'), default=True)
    action = (request.query_params.get('action') or '').strip() or None
    search = (request.query_params.get('search') or '').strip() or None

    return Response(
        get_audit_log_page(
            page=page,
            page_size=page_size,
            model_type=model_type,
            user_only=user_only,
            hide_system_datafiles=hide_system_datafiles,
            hide_override_fields=hide_override_fields,
            days=days,
            group_batches=group_batches,
            action=action,
            search=search,
        ),
        status=200,
    )

@extend_schema(summary='Set observation date (mid JD) for a run', tags=['Admin'],
    responses=JSON_OBJECT_RESPONSE,
    request=EmptyObjectSerializer)
@api_view(['POST'])
@permission_classes([IsAuthenticated, HasPerm('acl_runs_edit')])
def admin_run_set_date(request, run_id: int):
    payload = request.data if hasattr(request, 'data') else {}
    jd = payload.get('jd', None)
    iso = payload.get('iso') or payload.get('datetime') or payload.get('date')
    try:
        run = ObservationRun.objects.get(pk=run_id)
    except ObservationRun.DoesNotExist:
        return Response({'detail': 'Run not found'}, status=404)
    # Compute jd if not provided
    if jd is None and iso:
        try:
            # Prefer astropy if available (authoritative JD conversion)
            try:
                from astropy.time import Time  # type: ignore
                t = Time(str(iso), format='isot', scale='utc') if 'T' in str(iso) else Time(str(iso), format='iso', scale='utc')
                jd = float(t.jd)  # type: ignore[arg-type]
            except Exception:
                # Fallback: parse as datetime and convert from Unix epoch
                from datetime import datetime, timezone
                s = str(iso).strip().replace(' ', 'T')
                # Ensure timezone-aware UTC
                dt = datetime.fromisoformat(s.replace('Z', '+00:00'))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                unix = dt.timestamp()  # seconds
                jd = unix / 86400.0 + 2440587.5
        except Exception as e:
            return Response({'detail': f'Invalid datetime: {e}'}, status=400)
    if jd is None:
        return Response({'detail': 'jd or iso required'}, status=400)
    try:
        from obs_run.utils import check_and_set_override, get_override_field_name
        old_jd = run.mid_observation_jd
        run.mid_observation_jd = float(jd)
        override_fields = ['mid_observation_jd']
        if check_and_set_override(run, 'mid_observation_jd', run.mid_observation_jd, old_jd):
            override_fields.append(get_override_field_name('mid_observation_jd'))
        from ostdata.history_reason import REASON_ADMIN_RUN_SET_DATE, save_with_reason
        save_with_reason(run, REASON_ADMIN_RUN_SET_DATE, update_fields=override_fields)
        return Response({'pk': run.pk, 'name': run.name, 'mid_observation_jd': run.mid_observation_jd})
    except Exception as e:
        logger.exception("Failed to set mid_observation_jd for run %s: %s", run_id, e)
        return Response({'detail': str(e)}, status=400)

@extend_schema(summary='Recompute observation date (mid JD) from files', tags=['Admin'],
    responses=JSON_OBJECT_RESPONSE,
    request=None)
@api_view(['POST'])
@permission_classes([IsAuthenticated, HasPerm('acl_runs_edit')])
def admin_run_recompute_date(request, run_id: int):
    try:
        run = ObservationRun.objects.get(pk=run_id)
    except ObservationRun.DoesNotExist:
        return Response({'detail': 'Run not found'}, status=404)
    try:
        qs = DataFile.objects.filter(observation_run=run, hjd__gt=2451545)
        a = qs.order_by('hjd').values_list('hjd', flat=True).first()
        b = qs.order_by('-hjd').values_list('hjd', flat=True).first()
        if a is None and b is None:
            run.mid_observation_jd = 0.0
        elif a is None or b is None:
            run.mid_observation_jd = float(a or b or 0.0)
        else:
            run.mid_observation_jd = float(a + (b - a) / 2.0)
        from ostdata.history_reason import REASON_ADMIN_RUN_RECOMPUTE_DATE, save_with_reason
        save_with_reason(run, REASON_ADMIN_RUN_RECOMPUTE_DATE, update_fields=['mid_observation_jd'])
        return Response({'pk': run.pk, 'name': run.name, 'mid_observation_jd': run.mid_observation_jd})
    except Exception as e:
        logger.exception("Failed to recompute mid_observation_jd for run %s: %s", run_id, e)
        return Response({'detail': str(e)}, status=400)

@extend_schema(summary='Clear override flag for a specific field', tags=['Admin'],
    responses=JSON_OBJECT_RESPONSE,
    request=None)
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def admin_clear_override_flag(request, model_type: str, instance_id: int, field_name: str):
    """
    Clear a single override flag for a specific field.
    model_type: 'run', 'datafile', or 'object'
    instance_id: ID of the instance
    field_name: Name of the field (e.g., 'mid_observation_jd')
    """
    denied = _check_override_acl(request, model_type)
    if denied:
        return denied
    
    from obs_run.utils import get_override_field_name
    
    # Map model types
    model_map = {
        'run': ObservationRun,
        'datafile': DataFile,
        'object': Object,
    }
    
    if model_type.lower() not in model_map:
        return Response({'detail': f'Invalid model_type: {model_type}'}, status=400)
    
    model_class = model_map[model_type.lower()]
    
    try:
        instance = model_class.objects.get(pk=instance_id)
    except model_class.DoesNotExist:
        return Response({'detail': f'{model_type} not found'}, status=404)
    
    override_field_name = get_override_field_name(field_name)
    if not hasattr(instance, override_field_name):
        return Response({'detail': f'Override field {override_field_name} does not exist'}, status=400)
    
    try:
        from ostdata.history_reason import REASON_ADMIN_CLEAR_OVERRIDE, save_with_reason
        setattr(instance, override_field_name, False)
        save_with_reason(instance, REASON_ADMIN_CLEAR_OVERRIDE, update_fields=[override_field_name])
        return Response({
            'success': True,
            'model_type': model_type,
            'instance_id': instance_id,
            'field_name': field_name,
            'override_flag': override_field_name,
        })
    except Exception as e:
        logger.exception("Failed to clear override flag: %s", e)
        return Response({'detail': str(e)}, status=400)

@extend_schema(summary='Clear all override flags for an instance', tags=['Admin'],
    responses=JSON_OBJECT_RESPONSE,
    request=None)
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def admin_clear_all_overrides(request, model_type: str, instance_id: int):
    """
    Clear all override flags for a specific instance.
    model_type: 'run', 'datafile', or 'object'
    instance_id: ID of the instance
    """
    denied = _check_override_acl(request, model_type)
    if denied:
        return denied
    
    from obs_run.utils import get_override_field_name
    
    # Map model types and their overrideable fields
    model_configs = {
        'run': {
            'model': ObservationRun,
            'fields': ['name', 'is_public', 'reduction_status', 'photometry', 
                      'spectroscopy', 'note', 'mid_observation_jd'],
        },
        'datafile': {
            'model': DataFile,
            'fields': ['exposure_type', 'spectroscopy', 'spectrograph', 
                      'instrument', 'telescope', 'status_parameters', 'main_target'],
        },
        'object': {
            'model': Object,
            'fields': ['name', 'is_public', 'ra', 'dec', 'first_hjd', 
                      'is_main', 'photometry', 'spectroscopy', 
                      'simbad_resolved', 'object_type', 'note'],
        },
    }
    
    if model_type.lower() not in model_configs:
        return Response({'detail': f'Invalid model_type: {model_type}'}, status=400)
    
    config = model_configs[model_type.lower()]
    model_class = config['model']
    fields = config['fields']
    
    try:
        instance = model_class.objects.get(pk=instance_id)
    except model_class.DoesNotExist:
        return Response({'detail': f'{model_type} not found'}, status=404)
    
    cleared_flags = []
    update_fields = []
    
    for field_name in fields:
        override_field_name = get_override_field_name(field_name)
        if hasattr(instance, override_field_name):
            current_value = getattr(instance, override_field_name, False)
            if current_value:
                setattr(instance, override_field_name, False)
                update_fields.append(override_field_name)
                cleared_flags.append(field_name)
    
    if update_fields:
        from ostdata.history_reason import REASON_ADMIN_CLEAR_ALL_OVERRIDES, save_with_reason
        save_with_reason(instance, REASON_ADMIN_CLEAR_ALL_OVERRIDES, update_fields=update_fields)

    return Response({
        'success': True,
        'model_type': model_type,
        'instance_id': instance_id,
        'cleared_flags': cleared_flags,
        'count': len(cleared_flags),
    })

@extend_schema(summary='List all instances with override flags', tags=['Admin'],
    responses=JSON_OBJECT_RESPONSE)
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def admin_list_override_flags(request):
    """
    List all instances (runs, datafiles, objects) that have any override flags set.
    Returns a summary grouped by model type.
    """
    if not (request.user.is_superuser or request.user.has_perm('users.acl_runs_edit')):
        return Response({'detail': 'Forbidden'}, status=403)
    
    from obs_run.utils import get_override_field_name
    
    # Map model types and their overrideable fields
    model_configs = {
        'run': {
            'model': ObservationRun,
            'fields': ['name', 'is_public', 'reduction_status', 'photometry', 
                      'spectroscopy', 'note', 'mid_observation_jd'],
            'name_field': 'name',
        },
        'datafile': {
            'model': DataFile,
            'fields': ['exposure_type', 'spectroscopy', 'spectrograph', 
                      'instrument', 'telescope', 'status_parameters', 'main_target'],
            'name_field': 'datafile',
        },
        'object': {
            'model': Object,
            'fields': ['name', 'is_public', 'ra', 'dec', 'first_hjd', 
                      'is_main', 'photometry', 'spectroscopy', 
                      'simbad_resolved', 'object_type', 'note'],
            'name_field': 'name',
        },
    }
    
    result = {}
    
    for model_type, config in model_configs.items():
        model_class = config['model']
        fields = config['fields']
        name_field = config['name_field']
        
        # Build Q filter for any override flag being True
        from django.db.models import Q
        override_filters = Q()
        for field_name in fields:
            override_field_name = get_override_field_name(field_name)
            if hasattr(model_class, override_field_name):
                override_filters |= Q(**{override_field_name: True})
        
        # Get instances with any override flags
        instances = model_class.objects.filter(override_filters)[:100]  # Limit to 100 for performance
        
        items = []
        for instance in instances:
            override_fields = []
            for field_name in fields:
                override_field_name = get_override_field_name(field_name)
                if hasattr(instance, override_field_name):
                    if getattr(instance, override_field_name, False):
                        override_fields.append(field_name)
            
            if override_fields:
                items.append({
                    'id': instance.pk,
                    'name': getattr(instance, name_field, str(instance.pk)),
                    'override_fields': override_fields,
                })
        
        result[model_type] = {
            'count': len(items),
            'items': items,
        }
    
    return Response(result)

class AdminReconcileRequestSerializer(serializers.Serializer):
    dry_run = serializers.BooleanField(required=False, default=True)


@extend_schema(summary='Trigger cleanup of expired downloads', request=None, responses=JSON_OBJECT_ACCEPTED, tags=['Admin'])
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def admin_trigger_cleanup_downloads(request):
    if not (request.user.is_superuser or request.user.has_perm('users.acl_maintenance_cleanup')):
        return Response({'detail': 'Forbidden'}, status=403)
    try:
        res = _celery_delay(cleanup_expired_downloads)
        return Response({'enqueued': True, 'task_id': getattr(res, 'id', None)}, status=202)
    except Exception as e:
        logger.exception("admin_trigger_cleanup_downloads failed: %s", e)
        return Response({'enqueued': False, 'error': str(e)}, status=400)


@extend_schema(summary='Trigger filesystem reconcile', request=AdminReconcileRequestSerializer, responses=JSON_OBJECT_ACCEPTED, tags=['Admin'])
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def admin_trigger_reconcile(request):
    if not (request.user.is_superuser or request.user.has_perm('users.acl_maintenance_reconcile')):
        return Response({'detail': 'Forbidden'}, status=403)
    try:
        dry_run = bool(request.data.get('dry_run', True)) if hasattr(request, 'data') else True
    except Exception:
        dry_run = True
    try:
        res = _celery_delay(reconcile_filesystem, dry_run=dry_run)
        return Response({'enqueued': True, 'task_id': getattr(res, 'id', None), 'dry_run': dry_run}, status=202)
    except Exception as e:
        logger.exception("admin_trigger_reconcile failed: %s", e)
        return Response({'enqueued': False, 'error': str(e)}, status=400)


class AdminOrphansRequestSerializer(serializers.Serializer):
    dry_run = serializers.BooleanField(required=False, default=True)
    fix_missing_hashes = serializers.BooleanField(required=False, default=True)
    limit = serializers.IntegerField(required=False, allow_null=True)


class AdminScanMissingRequestSerializer(serializers.Serializer):
    dry_run = serializers.BooleanField(required=False, default=True)
    limit = serializers.IntegerField(required=False, allow_null=True)


@extend_schema(summary='Trigger orphans cleanup/hashcheck', request=AdminOrphansRequestSerializer, responses=JSON_OBJECT_ACCEPTED, tags=['Admin'])
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def admin_trigger_orphans_hashcheck(request):
    if not (request.user.is_superuser or request.user.has_perm('users.acl_maintenance_orphans')):
        return Response({'detail': 'Forbidden'}, status=403)
    payload = request.data if hasattr(request, 'data') else {}
    try:
        dry_run = bool(payload.get('dry_run', True))
    except Exception:
        dry_run = True
    try:
        fix_missing_hashes = bool(payload.get('fix_missing_hashes', True))
    except Exception:
        fix_missing_hashes = True
    try:
        limit = payload.get('limit', None)
        limit = int(limit) if (limit is not None and str(limit).strip() != '') else None
    except Exception:
        limit = None
    try:
        res = _celery_delay(cleanup_orphans_and_hashcheck, dry_run=dry_run, fix_missing_hashes=fix_missing_hashes, limit=limit)
        return Response({'enqueued': True, 'task_id': getattr(res, 'id', None), 'dry_run': dry_run}, status=202)
    except Exception as e:
        logger.exception("admin_trigger_orphans_hashcheck failed: %s", e)
        return Response({'enqueued': False, 'error': str(e)}, status=400)


@extend_schema(summary='Trigger scan for missing files (ingest new files from filesystem)', request=AdminScanMissingRequestSerializer, responses=JSON_OBJECT_ACCEPTED, tags=['Admin'])
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def admin_trigger_scan_missing(request):
    if not (request.user.is_superuser or request.user.has_perm('users.acl_maintenance_reconcile')):
        return Response({'detail': 'Forbidden'}, status=403)
    payload = request.data if hasattr(request, 'data') else {}
    try:
        dry_run = bool(payload.get('dry_run', True))
    except Exception:
        dry_run = True
    try:
        limit = payload.get('limit', None)
        limit = int(limit) if (limit is not None and str(limit).strip() != '') else None
    except Exception:
        limit = None
    try:
        res = _celery_delay(scan_missing_filesystem, dry_run=dry_run, limit=limit)
        return Response({'enqueued': True, 'task_id': getattr(res, 'id', None), 'dry_run': dry_run, 'limit': limit}, status=202)
    except Exception as e:
        logger.exception("admin_trigger_scan_missing failed: %s", e)
        return Response({'enqueued': False, 'error': str(e)}, status=400)


def _can_check_files(user) -> bool:
    return bool(user.is_superuser or user.has_perm('users.acl_maintenance_reconcile'))


class AdminCheckDataFilesRequestSerializer(serializers.Serializer):
    only_unchecked = serializers.BooleanField(required=False, default=False)
    only_issues = serializers.BooleanField(required=False, default=False)
    limit = serializers.IntegerField(required=False, allow_null=True, min_value=1)


@extend_schema(summary='Trigger data file integrity check', request=AdminCheckDataFilesRequestSerializer,
               responses=JSON_OBJECT_ACCEPTED, tags=['Admin'])
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def admin_trigger_check_data_files(request):
    if not _can_check_files(request.user):
        return Response({'detail': 'Forbidden'}, status=403)
    serializer = AdminCheckDataFilesRequestSerializer(data=request.data or {})
    serializer.is_valid(raise_exception=True)
    options = serializer.validated_data
    try:
        res = _celery_delay(check_data_files, only_unchecked=options['only_unchecked'], limit=options.get('limit'),
                            only_issues=options['only_issues'])
        return Response({'enqueued': True, 'task_id': getattr(res, 'id', None), **options}, status=202)
    except Exception as e:
        logger.exception("admin_trigger_check_data_files failed: %s", e)
        return Response({'enqueued': False, 'error': str(e)}, status=400)


@extend_schema(
    summary='Data files with integrity issues',
    parameters=[
        OpenApiParameter('level', str, description="'error', 'warning' or empty for both"),
        OpenApiParameter('search', str, description='Part of the file path'),
        OpenApiParameter('page', int),
        OpenApiParameter('page_size', int, description='Default 50, max 200'),
    ],
    responses=JSON_OBJECT_RESPONSE, tags=['Admin'],
)
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def admin_file_issues(request):
    """Files whose last integrity check found errors or warnings (errors first)."""
    if not _can_check_files(request.user):
        return Response({'detail': 'Forbidden'}, status=403)
    params = request.query_params
    with_issues = DataFile.objects.exclude(file_issue_level='')
    counts = {
        'error': with_issues.filter(file_issue_level='error').count(),
        'warning': with_issues.filter(file_issue_level='warning').count(),
        'checked': DataFile.objects.filter(file_issues_checked_at__isnull=False).count(),
        'total': DataFile.objects.count(),
    }
    queryset = with_issues.select_related('observation_run')
    level = (params.get('level') or '').strip().lower()
    if level in ('error', 'warning'):
        queryset = queryset.filter(file_issue_level=level)
    search = (params.get('search') or '').strip()
    if search:
        queryset = queryset.filter(datafile__icontains=search)
    # 'error' sorts before 'warning'
    queryset = queryset.order_by('file_issue_level', 'observation_run__name', 'datafile')
    try:
        page_size = max(1, min(int(params.get('page_size', 50)), 200))
        page = max(1, int(params.get('page', 1)))
    except (TypeError, ValueError):
        page_size, page = 50, 1
    total = queryset.count()
    rows = queryset[(page - 1) * page_size: page * page_size]
    results = [
        {
            'pk': df.pk,
            'file_name': Path(df.datafile).name,
            'path': df.datafile,
            'file_type': df.file_type,
            'observation_run': df.observation_run_id,
            'observation_run_name': df.observation_run.name if df.observation_run else None,
            'level': df.file_issue_level,
            'issues': df.file_issues,
            'checked_at': df.file_issues_checked_at,
        }
        for df in rows
    ]
    return Response({'count': total, 'page': page, 'page_size': page_size, 'counts': counts, 'results': results})


def _ai_notice_status_filters(start_jd, enabled):
    """Q per status of the lab course AI notice list (see obs_run/ai_notice.py)."""
    from utilities import get_effective_exposure_type_filter

    active = Q(ai_notice_added_at__isnull=False)
    error = ~Q(ai_notice_error='')
    exempt = Q(ai_notice_exempt=True)
    pending = Q(pk__in=[])
    if enabled:
        pending = (
            get_effective_exposure_type_filter('LI') & Q(hjd__gte=start_jd) & ~Q(spectrograph='N')
            & Q(ai_notice_exempt=False, ai_notice_added_at__isnull=True, ai_notice_error='')
        )
    return {'active': active, 'pending': pending, 'error': error, 'exempt': exempt}


def _ai_notice_row(df, config):
    from obs_run.ai_notice import expires_at

    if df.ai_notice_error:
        status = 'error'
    elif df.ai_notice_added_at:
        status = 'active'
    elif df.ai_notice_exempt:
        status = 'exempt'
    else:
        status = 'pending'
    return {
        'pk': df.pk,
        'file_name': Path(df.datafile).name,
        'path': df.datafile,
        'observation_run': df.observation_run_id,
        'observation_run_name': df.observation_run.name if df.observation_run else None,
        'obs_date': df.obs_date,
        'spectrograph': df.spectrograph,
        'status': status,
        'exempt': df.ai_notice_exempt,
        'added_at': df.ai_notice_added_at,
        'expires_at': expires_at(df, config),
        'error': df.ai_notice_error,
    }


@extend_schema(
    summary='Lab course AI notice: affected data files',
    parameters=[
        OpenApiParameter('status', str, description="'active', 'pending', 'error', 'exempt' or empty for all"),
        OpenApiParameter('search', str, description='Part of the file path'),
        OpenApiParameter('page', int),
        OpenApiParameter('page_size', int, description='Default 50, max 200'),
    ],
    responses=JSON_OBJECT_RESPONSE, tags=['Admin'],
)
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def admin_ai_notice(request):
    """Files with the AI notice keyword, waiting for it, failed, or exempted by an admin."""
    from obs_run.ai_notice import notice_config, window_start_jd

    if not _can_check_files(request.user):
        return Response({'detail': 'Forbidden'}, status=403)
    config = notice_config()
    start_jd = window_start_jd(config)
    filters = _ai_notice_status_filters(start_jd, config['enabled'])
    counts = {name: DataFile.objects.filter(q).count() for name, q in filters.items()}

    params = request.query_params
    status_name = (params.get('status') or '').strip().lower()
    if status_name in filters:
        selected = filters[status_name]
    else:
        selected = filters['active'] | filters['pending'] | filters['error'] | filters['exempt']
    queryset = DataFile.objects.filter(selected).select_related('observation_run')
    search = (params.get('search') or '').strip()
    if search:
        queryset = queryset.filter(datafile__icontains=search)
    queryset = queryset.order_by('-hjd', 'datafile')
    try:
        page_size = max(1, min(int(params.get('page_size', 50)), 200))
        page = max(1, int(params.get('page', 1)))
    except (TypeError, ValueError):
        page_size, page = 50, 1
    total = queryset.count()
    rows = [_ai_notice_row(df, config) for df in queryset[(page - 1) * page_size: page * page_size]]
    return Response({
        'config': config, 'counts': counts, 'count': total, 'page': page, 'page_size': page_size,
        'results': rows,
    })


@extend_schema(summary='Lab course AI notice: run the sync now', request=None,
               responses=JSON_OBJECT_ACCEPTED, tags=['Admin'])
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def admin_trigger_ai_notice_sync(request):
    if not _can_check_files(request.user):
        return Response({'detail': 'Forbidden'}, status=403)
    try:
        res = _celery_delay(sync_ai_notices)
        return Response({'enqueued': True, 'task_id': getattr(res, 'id', None)}, status=202)
    except Exception as e:
        logger.exception("admin_trigger_ai_notice_sync failed: %s", e)
        return Response({'enqueued': False, 'error': str(e)}, status=400)


class AdminAiNoticeExemptSerializer(serializers.Serializer):
    exempt = serializers.BooleanField()


@extend_schema(summary='Lab course AI notice: exempt a file (removes the keyword) or allow it again',
               request=AdminAiNoticeExemptSerializer, responses=JSON_OBJECT_RESPONSE, tags=['Admin'])
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def admin_ai_notice_exempt(request, pk: int):
    from obs_run.ai_notice import notice_config, sync_notice
    from ostdata.history_reason import REASON_ADMIN_AI_NOTICE_EXEMPT, save_with_reason

    if not _can_check_files(request.user):
        return Response({'detail': 'Forbidden'}, status=403)
    serializer = AdminAiNoticeExemptSerializer(data=request.data or {})
    serializer.is_valid(raise_exception=True)
    try:
        datafile = DataFile.objects.select_related('observation_run').get(pk=pk)
    except DataFile.DoesNotExist:
        return Response({'detail': 'Not found'}, status=404)
    datafile.ai_notice_exempt = serializer.validated_data['exempt']
    save_with_reason(datafile, REASON_ADMIN_AI_NOTICE_EXEMPT, update_fields=['ai_notice_exempt'])
    # Applied right away: the keyword is removed from / written into the file now
    sync_notice(datafile)
    return Response(_ai_notice_row(datafile, notice_config()))


@extend_schema(summary='Preview cache: size per kind and free space', responses=JSON_OBJECT_RESPONSE, tags=['Admin'])
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def admin_preview_cache(request):
    from obs_run.preview_cache import cache_status

    if not _can_check_files(request.user):
        return Response({'detail': 'Forbidden'}, status=403)
    return Response({
        **cache_status(),
        'max_age_days_default': int(getattr(settings, 'PREVIEW_CACHE_MAX_AGE_DAYS', 90)),
        'prerender': bool(getattr(settings, 'SKY_VIEW_PRERENDER', True)),
    })


class AdminPreviewCacheCleanupSerializer(serializers.Serializer):
    max_age_days = serializers.IntegerField(required=False, allow_null=True, min_value=0)
    dry_run = serializers.BooleanField(required=False, default=False)


@extend_schema(summary='Preview cache: optional cleanup', request=AdminPreviewCacheCleanupSerializer,
               responses=JSON_OBJECT_ACCEPTED, tags=['Admin'])
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def admin_trigger_preview_cache_cleanup(request):
    if not _can_check_files(request.user):
        return Response({'detail': 'Forbidden'}, status=403)
    serializer = AdminPreviewCacheCleanupSerializer(data=request.data or {})
    serializer.is_valid(raise_exception=True)
    options = serializer.validated_data
    try:
        res = _celery_delay(cleanup_preview_cache, max_age_days=options.get('max_age_days'),
                            dry_run=options['dry_run'])
        return Response({'enqueued': True, 'task_id': getattr(res, 'id', None), **options}, status=202)
    except Exception as e:
        logger.exception("admin_trigger_preview_cache_cleanup failed: %s", e)
        return Response({'enqueued': False, 'error': str(e)}, status=400)


class AdminOrphanObjectsRequestSerializer(serializers.Serializer):
    dry_run = serializers.BooleanField(required=False, default=True)


@extend_schema(
    summary='Cleanup orphan Objects (no DataFiles)',
    description='Finds and removes Objects that have no associated DataFiles. Also recalculates first_hjd and cleans stale observation_run M2M links.',
    request=AdminOrphanObjectsRequestSerializer,
    responses=JSON_OBJECT_ACCEPTED,
    tags=['Admin']
)
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def admin_trigger_orphan_objects(request):
    if not (request.user.is_superuser or request.user.has_perm('users.acl_maintenance_orphans')):
        return Response({'detail': 'Forbidden'}, status=403)
    payload = request.data if hasattr(request, 'data') else {}
    try:
        dry_run = bool(payload.get('dry_run', True))
    except Exception:
        dry_run = True
    try:
        res = _celery_delay(cleanup_orphan_objects, dry_run=dry_run)
        return Response({'enqueued': True, 'task_id': getattr(res, 'id', None), 'dry_run': dry_run}, status=202)
    except Exception as e:
        logger.exception("admin_trigger_orphan_objects failed: %s", e)
        return Response({'enqueued': False, 'error': str(e)}, status=400)


@extend_schema(
    summary='Unlink non-Light DataFiles from Objects',
    description='Removes Object–DataFile associations for all DataFiles that are not Light frames (flats, darks, bias, etc.).',
    request=AdminOrphanObjectsRequestSerializer,
    responses=JSON_OBJECT_ACCEPTED,
    tags=['Admin']
)
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def admin_trigger_unlink_non_light_datafiles(request):
    if not (request.user.is_superuser or request.user.has_perm('users.acl_maintenance_orphans')):
        return Response({'detail': 'Forbidden'}, status=403)
    payload = request.data if hasattr(request, 'data') else {}
    try:
        dry_run = bool(payload.get('dry_run', True))
    except Exception:
        dry_run = True
    try:
        res = _celery_delay(unlink_non_light_datafiles_from_objects, dry_run=dry_run)
        return Response({'enqueued': True, 'task_id': getattr(res, 'id', None), 'dry_run': dry_run}, status=202)
    except Exception as e:
        logger.exception("admin_trigger_unlink_non_light_datafiles failed: %s", e)
        return Response({'enqueued': False, 'error': str(e)}, status=400)


class AdminBannerSetSerializer(serializers.Serializer):
    enabled = serializers.BooleanField(required=False, default=True)
    message = serializers.CharField(required=False, allow_blank=True, default='')
    level = serializers.ChoiceField(choices=['info', 'success', 'warning', 'error'], required=False, default='warning')


@extend_schema(summary='Admin banner: get current banner', tags=['Admin'],
    responses=JSON_OBJECT_RESPONSE)
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def admin_get_banner(request):
    if not (request.user.is_superuser or request.user.has_perm('users.acl_banner_manage')):
        return Response({'detail': 'Forbidden'}, status=403)
    data = _banner_get() or {'enabled': False, 'message': '', 'level': 'warning'}
    return Response(data)


@extend_schema(
    summary='Admin banner: set banner',
    tags=['Admin'],
    request=AdminBannerSetSerializer,
    responses=JSON_OBJECT_RESPONSE,
)
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def admin_set_banner(request):
    if not (request.user.is_superuser or request.user.has_perm('users.acl_banner_manage')):
        return Response({'detail': 'Forbidden'}, status=403)
    body = request.data if hasattr(request, 'data') else {}
    enabled = bool(body.get('enabled', True))
    message = str(body.get('message', '') or '')
    level = str(body.get('level', 'warning') or 'warning')
    payload = {'enabled': enabled, 'message': message, 'level': level}
    ok = _banner_set(payload)
    if not ok:
        logger.error("Failed to persist banner payload: %s", payload)
        return Response({'error': 'Failed to persist banner'}, status=500)
    try:
        from adminops.audit_events import log_audit_event
        log_audit_event(
            model_type='banner',
            action='updated',
            entity_label='Site banner',
            entity_path='/admin/maintenance',
            change_reason='admin:banner_set',
            user=request.user,
            changes=[{'field': 'banner', 'old': None, 'new': payload}],
            summary=f"Banner {'enabled' if enabled else 'disabled'}",
        )
    except Exception:
        pass
    return Response(payload)


@extend_schema(summary='Admin banner: clear banner', tags=['Admin'],
    responses=JSON_OBJECT_RESPONSE,
    request=None)
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def admin_clear_banner(request):
    if not (request.user.is_superuser or request.user.has_perm('users.acl_banner_manage')):
        return Response({'detail': 'Forbidden'}, status=403)
    ok = _banner_clear()
    if not ok:
        logger.error("Failed to clear banner")
        return Response({'error': 'Failed to clear banner'}, status=500)
    try:
        from adminops.audit_events import log_audit_event
        log_audit_event(
            model_type='banner',
            action='deleted',
            entity_label='Site banner',
            entity_path='/admin/maintenance',
            change_reason='admin:banner_clear',
            user=request.user,
            summary='Banner cleared',
        )
    except Exception:
        pass
    return Response({'cleared': True})


@extend_schema(summary='Public banner info', tags=['Admin'],
    responses=JSON_OBJECT_RESPONSE)
@api_view(['GET'])
@permission_classes([AllowAny])
def banner_info(request):
    data = _banner_get() or {'enabled': False, 'message': '', 'level': 'warning'}
    return Response(data)


@extend_schema(summary='Trigger dashboard stats refresh', responses=JSON_OBJECT_ACCEPTED, tags=['Admin'],
    request=None)
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def admin_trigger_refresh_dashboard_stats(request):
    """
    Manually trigger a background refresh of dashboard statistics.
    The stats are cached for 30 minutes, storage size for 2 hours.
    """
    if not (request.user.is_superuser or request.user.has_perm('users.acl_maintenance_reconcile')):
        return Response({'detail': 'Forbidden'}, status=403)
    try:
        from obs_run.tasks import refresh_dashboard_stats
        res = _celery_delay(refresh_dashboard_stats)
        return Response({'enqueued': True, 'task_id': getattr(res, 'id', None)}, status=202)
    except Exception as e:
        logger.exception("admin_trigger_refresh_dashboard_stats failed: %s", e)
        return Response({'enqueued': False, 'error': str(e)}, status=400)


@extend_schema(summary='Trigger plate solving', responses=JSON_OBJECT_ACCEPTED, tags=['Admin'],
    request=None)
@api_view(['POST'])
@permission_classes([IsAuthenticated, HasPerm('acl_datafiles_plate_solve')])
def admin_trigger_plate_solve_task(request):
    """
    Manually trigger plate solving for pending files.
    """
    try:
        res = _celery_delay(plate_solve_pending_files)
        return Response({'enqueued': True, 'task_id': getattr(res, 'id', None)}, status=202)
    except Exception as e:
        logger.exception("admin_trigger_plate_solve_task failed: %s", e)
        return Response({'enqueued': False, 'error': str(e)}, status=400)


@extend_schema(
    summary='Re-evaluate plate-solved files',
    description='Re-run object association for plate-solved files where header had no coords or WCS differs from header by > threshold.',
    responses=JSON_OBJECT_ACCEPTED,
    tags=['Admin'],
    request=None)
@api_view(['POST'])
@permission_classes([IsAuthenticated, HasPerm('acl_datafiles_reevaluate')])
def admin_trigger_re_evaluate_plate_solved(request):
    """
    Manually trigger re-evaluation of plate-solved files (evaluate_data_file).
    """
    try:
        res = _celery_delay(re_evaluate_plate_solved_files)
        return Response({'enqueued': True, 'task_id': getattr(res, 'id', None)}, status=202)
    except Exception as e:
        logger.exception("admin_trigger_re_evaluate_plate_solved failed: %s", e)
        return Response({'enqueued': False, 'error': str(e)}, status=400)


@extend_schema(
    summary='Delete all aliases (identifiers) for an object',
    description='Removes all non-header-based identifiers (aliases) for the given object.',
    responses=JSON_OBJECT_RESPONSE,
    request=None)
@api_view(['POST'])
@permission_classes([IsAuthenticated, HasPerm('acl_object_delete_aliases')])
def admin_delete_object_aliases(request, object_id):
    """Delete all identifiers where info_from_header=False for the given object."""
    try:
        obj = Object.objects.get(pk=object_id)
    except Object.DoesNotExist:
        return Response({'error': 'Object not found'}, status=404)
    except Exception as e:
        logger.exception(f'Error fetching object {object_id}: {e}')
        return Response({'error': f'Error fetching object: {str(e)}'}, status=500)
    try:
        from ostdata.history_reason import REASON_ADMIN_DELETE_ALIASES, set_instance_change_reason
        deleted_count = 0
        for ident in obj.identifier_set.filter(info_from_header=False):
            set_instance_change_reason(ident, REASON_ADMIN_DELETE_ALIASES)
            ident.delete()
            deleted_count += 1
        return Response({
            'success': True,
            'deleted_count': deleted_count,
            'message': f'Deleted {deleted_count} alias(es).',
        })
    except Exception as e:
        logger.exception(f'Error deleting aliases for object {object_id}: {e}')
        return Response({'error': str(e)}, status=500)


@extend_schema(
    summary='Update object identifiers from SIMBAD',
    description='Query SIMBAD and update identifiers for an object. Supports matching by name or coordinates.',
    request=EmptyObjectSerializer,
    responses=JSON_OBJECT_RESPONSE
)
@api_view(['POST'])
@permission_classes([IsAuthenticated, HasPerm('acl_object_simbad_identifiers')])
def admin_update_object_identifiers(request, object_id):
    """
    Update object identifiers from SIMBAD.
    
    Query parameters:
    - match_method: 'name' or 'coordinates' (default: 'name')
    - dry_run: 'true' or 'false' (default: 'false')
    """
    try:
        obj = Object.objects.get(pk=object_id)
    except Object.DoesNotExist:
        return Response({'error': 'Object not found'}, status=404)
    except Exception as e:
        logger.exception(f'Error fetching object {object_id}: {e}')
        return Response({'error': f'Error fetching object: {str(e)}'}, status=500)
    
    try:
        match_method = request.data.get('match_method', 'name')
        dry_run = request.data.get('dry_run', 'false')
        dry_run = str(dry_run).lower() in ('true', '1', 'yes')
        
        # Get current identifiers (excluding header-based ones)
        try:
            current_identifiers = list(
                obj.identifier_set.filter(info_from_header=False).values_list('name', flat=True)
            )
        except Exception as e:
            logger.exception(f'Error fetching current identifiers for object {object_id}: {e}')
            current_identifiers = []
        
        simbad_table = None
        error_message = None
        
        try:
            if match_method == 'name':
                # Query by object name
                if not obj.name or not obj.name.strip():
                    error_message = 'Object name is empty, cannot query SIMBAD by name'
                else:
                    simbad_table = _query_object_variants(obj.name)
                    if simbad_table is None or len(simbad_table) == 0:
                        error_message = f'No SIMBAD result found for name: {obj.name}'
            elif match_method == 'coordinates':
                # Query by coordinates
                if obj.ra == -1 or obj.dec == -1 or obj.ra == 0 or obj.dec == 0:
                    error_message = 'Invalid coordinates for SIMBAD query'
                else:
                    simbad_table = _query_region_safe(obj.ra, obj.dec, '0d5m0s', row_limit=10)
                    if simbad_table is None or len(simbad_table) == 0:
                        error_message = f'No SIMBAD result found for coordinates: RA={obj.ra}, Dec={obj.dec}'
                    elif len(simbad_table) > 0:
                        # Use first result (closest match)
                        simbad_table = simbad_table[:1]
            else:
                return Response({'error': f'Invalid match_method: {match_method}'}, status=400)
        except Exception as e:
            logger.exception(f'Error querying SIMBAD for object {object_id}: {e}')
            error_message = f'SIMBAD query failed: {str(e)}'
        
        if error_message:
            return Response({
                'error': error_message,
                'current_identifiers': current_identifiers,
                'new_identifiers': [],
                'identifiers_to_delete': current_identifiers,
                'identifiers_to_create': [],
            })
        
        if simbad_table is None or len(simbad_table) == 0:
            return Response({
                'error': 'No SIMBAD results found',
                'current_identifiers': current_identifiers,
                'new_identifiers': [],
                'identifiers_to_delete': current_identifiers,
                'identifiers_to_create': [],
            })
        
        # Extract identifiers from SIMBAD result
        try:
            row = simbad_table[0]
        except (IndexError, KeyError, TypeError) as e:
            logger.exception(f'Error accessing SIMBAD table row for object {object_id}: {e}')
            return Response({
                'error': f'Error processing SIMBAD results: {str(e)}',
                'current_identifiers': current_identifiers,
                'new_identifiers': [],
                'identifiers_to_delete': current_identifiers,
                'identifiers_to_create': [],
            })
        
        # Get main_id first
        main_id = None
        try:
            main_id = row.get('main_id', None)
            if main_id is not None:
                main_id = str(main_id).strip()
        except Exception as e:
            logger.debug(f'Error extracting main_id: {e}')
            pass
        
        # Get all identifiers from IDS field
        aliases_field = None
        try:
            aliases_field = row['IDS']
        except (KeyError, IndexError):
            try:
                aliases_field = row['ids']
            except (KeyError, IndexError):
                try:
                    # Try accessing by index if it's a table row
                    aliases_field = row[3] if len(row) > 3 else None  # IDS is often column 3
                except Exception:
                    aliases_field = None
        
        aliases = []
        if aliases_field is not None:
            try:
                # Handle both string and masked array formats
                aliases_str = str(aliases_field)
                # Split by pipe character and clean up
                aliases = [a.strip() for a in aliases_str.split('|') if a and a.strip()]
            except Exception as e:
                logger.debug(f'Error parsing aliases field: {e}')
                aliases = []
        
        # Add main_id to the list if it's not already there
        if main_id and main_id not in aliases:
            aliases.insert(0, main_id)
        elif not main_id and aliases:
            # If no main_id but we have aliases, use first alias as main
            pass
        
        # Remove duplicates while preserving order
        new_identifiers = []
        seen = set()
        for alias in aliases:
            try:
                alias_clean = alias.strip()
                if alias_clean and alias_clean not in seen:
                    seen.add(alias_clean)
                    new_identifiers.append(alias_clean)
            except Exception as e:
                logger.debug(f'Error processing alias: {e}')
                continue
        
        # Create SIMBAD href
        try:
            object_name = str(main_id) if main_id else (obj.name if obj.name else 'unknown')
            sanitized_name = object_name.replace(" ", "").replace('+', "%2B")
            simbad_href = f"https://simbad.u-strasbg.fr/simbad/sim-id?Ident={sanitized_name}"
        except Exception as e:
            logger.debug(f'Error creating SIMBAD href: {e}')
            simbad_href = None
        
        # Determine what would change
        identifiers_to_delete = current_identifiers
        identifiers_to_create = new_identifiers
        
        if not dry_run:
            # Actually update identifiers
            try:
                with transaction.atomic():
                    from ostdata.history_reason import (
                        REASON_ADMIN_SIMBAD_IDENTIFIERS,
                        set_instance_change_reason,
                    )
                    deleted_count = 0
                    for ident in obj.identifier_set.filter(info_from_header=False):
                        set_instance_change_reason(ident, REASON_ADMIN_SIMBAD_IDENTIFIERS)
                        ident.delete()
                        deleted_count += 1

                    created_count = 0
                    for alias in new_identifiers:
                        try:
                            ident = Identifier(
                                obj=obj,
                                name=alias,
                                href=simbad_href,
                                info_from_header=False,
                            )
                            set_instance_change_reason(ident, REASON_ADMIN_SIMBAD_IDENTIFIERS)
                            ident.save()
                            created_count += 1
                        except Exception as e:
                            logger.exception(f'Error creating identifier "{alias}" for object {object_id}: {e}')
                            # Continue with other identifiers even if one fails
                            continue
                    
                    return Response({
                        'success': True,
                        'message': f'Updated identifiers: deleted {deleted_count}, created {created_count}',
                        'current_identifiers': new_identifiers,
                        'previous_identifiers': current_identifiers,
                        'identifiers_deleted': deleted_count,
                        'identifiers_created': created_count,
                    })
            except Exception as e:
                logger.exception(f'Error updating identifiers for object {object_id}: {e}')
                return Response({
                    'error': f'Error updating identifiers: {str(e)}',
                    'current_identifiers': current_identifiers,
                    'new_identifiers': new_identifiers,
                }, status=500)
        else:
            # Dry-run: just return what would change
            return Response({
                'success': True,
                'dry_run': True,
                'message': f'Would delete {len(identifiers_to_delete)} and create {len(identifiers_to_create)} identifiers',
                'current_identifiers': current_identifiers,
                'new_identifiers': new_identifiers,
                'identifiers_to_delete': identifiers_to_delete,
                'identifiers_to_create': identifiers_to_create,
                'simbad_main_id': main_id if main_id else None,
                'simbad_href': simbad_href,
            })
    except Exception as e:
        logger.exception(f'Unexpected error in admin_update_object_identifiers for object {object_id}: {e}')
        return Response({
            'error': f'Unexpected error: {str(e)}',
        }, status=500)


@extend_schema(
    summary='Re-analyse object from SIMBAD (coordinates)',
    description='Query SIMBAD by object coordinates, update name, object_type, and identifiers. '
                'If classified as star, verifies with extended search (default 10 arcmin). '
                'Propagates name changes to associated DataFiles.',
    request=EmptyObjectSerializer,
    responses=JSON_OBJECT_RESPONSE
)
@api_view(['POST'])
@permission_classes([IsAuthenticated, HasPerm('acl_object_simbad_reanalyze')])
def admin_reanalyse_object(request, object_id):
    """
    Re-analyse object from SIMBAD based on coordinates.
    Updates: name (main_id), object_type, identifiers.
    If object_type is ST, runs star verification (extended search, default 10 arcmin FOV).
    Propagates name changes to associated DataFiles.
    """
    try:
        obj = Object.objects.get(pk=object_id)
    except Object.DoesNotExist:
        return Response({'success': False, 'error': 'Object not found'}, status=404)
    except Exception as e:
        logger.exception(f'Error fetching object {object_id}: {e}')
        return Response({'success': False, 'error': str(e)}, status=500)

    try:
        fixed_radius = request.data.get('fixed_radius_arcmin', 10.0)
        try:
            fixed_radius = float(fixed_radius)
        except (TypeError, ValueError):
            fixed_radius = 10.0
        dry_run = request.data.get('dry_run', False)
        dry_run = str(dry_run).lower() in ('true', '1', 'yes')

        result = reanalyse_object_from_simbad(obj, fixed_radius_arcmin=fixed_radius, dry_run=dry_run)
        if result.get('success'):
            return Response(result)
        return Response(result, status=400)
    except Exception as e:
        logger.exception(f'Reanalyse failed for object {object_id}: {e}')
        return Response({'success': False, 'error': str(e)}, status=500)


@extend_schema(
    summary='Update user-set exposure type',
    parameters=[
        OpenApiParameter('pk', int, OpenApiParameter.PATH),
    ],
    responses=JSON_OBJECT_RESPONSE,
    request=EmptyObjectSerializer)
@api_view(['PATCH'])
@permission_classes([IsAuthenticated, HasPerm('acl_datafiles_exposure_type_user')])
def admin_update_exposure_type_user(request, pk):
    """
    Update the user-set exposure_type_user for a DataFile.

    Body:
    {
        "exposure_type_user": "LI",
        "exposure_type_user_override": true
    }
    """
    try:
        datafile = DataFile.objects.select_related('observation_run').get(pk=pk)
    except DataFile.DoesNotExist:
        return Response({"detail": "Not found"}, status=404)

    override = request.data.get('exposure_type_user_override', False)
    try:
        update_classification(
            [datafile],
            exposure_type_user=request.data.get('exposure_type_user') if 'exposure_type_user' in request.data else UNCHANGED,
            exposure_type_user_override=override if isinstance(override, bool) else None,
        )
    except ClassificationError as e:
        return Response({"detail": str(e)}, status=400)

    datafile.refresh_from_db()
    serializer = DataFileSerializer(datafile)
    return Response(serializer.data)


@extend_schema(
    summary='Update spectrograph property',
    parameters=[
        OpenApiParameter('pk', int, OpenApiParameter.PATH),
    ],
    responses=JSON_OBJECT_RESPONSE,
    request=EmptyObjectSerializer)
@api_view(['PATCH'])
@permission_classes([IsAuthenticated, HasPerm('acl_datafiles_spectrograph')])
def admin_update_spectrograph(request, pk):
    """
    Update the spectrograph property for a DataFile.

    Body:
    {
        "spectrograph": "D",
        "spectrograph_override": true
    }
    """
    try:
        datafile = DataFile.objects.select_related('observation_run').get(pk=pk)
    except DataFile.DoesNotExist:
        return Response({"detail": "Not found"}, status=404)

    override = request.data.get('spectrograph_override', False)
    try:
        update_classification(
            [datafile],
            spectrograph=request.data.get('spectrograph') if 'spectrograph' in request.data else UNCHANGED,
            spectrograph_override=override if isinstance(override, bool) else None,
        )
    except ClassificationError as e:
        return Response({"detail": str(e)}, status=400)

    datafile.refresh_from_db()
    serializer = DataFileSerializer(datafile)
    return Response(serializer.data)


MAX_BULK_CLASSIFICATION_IDS = 10000


@extend_schema(
    summary='Set manual exposure type and/or spectrograph for several files',
    responses=JSON_OBJECT_RESPONSE,
    request=EmptyObjectSerializer)
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def admin_update_classification(request):
    """
    Bulk update of the manual classification. Only keys present in the body are changed.

    Body:
    {
        "ids": [1, 2, 3],
        "exposure_type_user": "DA",          # null clears the manual type (needs acl_datafiles_exposure_type_user)
        "exposure_type_user_override": true,
        "spectrograph": "N",                 # needs acl_datafiles_spectrograph
        "spectrograph_override": true
    }
    """
    data = request.data
    ids = data.get('ids')
    if not isinstance(ids, list) or not ids:
        return Response({'detail': 'ids must be a non-empty list'}, status=400)
    if len(ids) > MAX_BULK_CLASSIFICATION_IDS:
        return Response({'detail': f'At most {MAX_BULK_CLASSIFICATION_IDS} ids per request'}, status=400)

    exposure_keys = {'exposure_type_user', 'exposure_type_user_override'} & set(data)
    spectrograph_keys = {'spectrograph', 'spectrograph_override'} & set(data)
    if not exposure_keys and not spectrograph_keys:
        return Response({'detail': 'Nothing to update'}, status=400)
    if exposure_keys and not user_has_acl(request.user, 'acl_datafiles_exposure_type_user'):
        return Response({'detail': 'Missing permission users.acl_datafiles_exposure_type_user'}, status=403)
    if spectrograph_keys and not user_has_acl(request.user, 'acl_datafiles_spectrograph'):
        return Response({'detail': 'Missing permission users.acl_datafiles_spectrograph'}, status=403)

    def _flag(key):
        value = data.get(key)
        return value if isinstance(value, bool) else None

    datafiles = DataFile.objects.filter(pk__in=ids).select_related('observation_run').prefetch_related('object_set')
    try:
        updated = update_classification(
            datafiles,
            exposure_type_user=data.get('exposure_type_user') if 'exposure_type_user' in data else UNCHANGED,
            exposure_type_user_override=_flag('exposure_type_user_override'),
            spectrograph=data.get('spectrograph') if 'spectrograph' in data else UNCHANGED,
            spectrograph_override=_flag('spectrograph_override'),
        )
    except ClassificationError as e:
        return Response({'detail': str(e)}, status=400)
    return Response({'updated': updated, 'requested': len(ids)})


@extend_schema(
    summary='Spectrograph suggestions: evaluation of the heuristics',
    responses=JSON_OBJECT_RESPONSE)
@api_view(['GET'])
@permission_classes([IsAuthenticated, HasPerm('acl_datafiles_spectrograph')])
def admin_spectrograph_suggestions_evaluation(request):
    """
    Latest evaluation of the spectrograph heuristics (run majority, path tokens) on manually reviewed files,
    plus the number of open suggestions (see obs_run/spectrograph_heuristics.py).
    """
    from obs_run.models import HeuristicReport, SpectrographSuggestion
    from obs_run.spectrograph_heuristics import REPORT_NAME

    report = HeuristicReport.objects.filter(name=REPORT_NAME).first()
    if report is None:
        return Response({'computed_at': None, 'params': {}, 'data': None})
    open_queryset = SpectrographSuggestion.objects.filter(datafile__spectrograph_override=False)
    open_now = {
        'run_majority': open_queryset.exclude(run_majority__isnull=True)
                                     .exclude(run_majority=F('datafile__spectrograph')).count(),
        'path_token': open_queryset.exclude(path_token__isnull=True)
                                   .exclude(path_token=F('datafile__spectrograph')).count(),
        'both': open_queryset.filter(run_majority__isnull=False, run_majority=F('path_token'))
                             .exclude(run_majority=F('datafile__spectrograph')).count(),
    }
    return Response({
        'computed_at': report.computed_at,
        'params': report.params,
        'data': report.data,
        'open_now': open_now,
        'auto_apply': bool(getattr(settings, 'SPECTROGRAPH_AUTO_APPLY', False)),
    })


@extend_schema(
    summary='Spectrograph suggestions: recompute in the background',
    responses=JSON_OBJECT_ACCEPTED,
    request=EmptyObjectSerializer)
@api_view(['POST'])
@permission_classes([IsAuthenticated, HasPerm('acl_datafiles_spectrograph')])
def admin_spectrograph_suggestions_recompute(request):
    """Queue the recomputation of the spectrograph suggestions and their evaluation."""
    from obs_run.tasks import recompute_spectrograph_suggestions

    result = _celery_delay(recompute_spectrograph_suggestions)
    task_id = getattr(result, 'id', None)
    return Response({'queued': True, 'task_id': str(task_id) if task_id else None}, status=202)


@extend_schema(
    summary='Get unsolved plate files',
    parameters=[
        OpenApiParameter('observation_run', int, OpenApiParameter.QUERY, description='Filter by observation run ID'),
        OpenApiParameter('file_name', str, OpenApiParameter.QUERY, description='Filter by file name (case-insensitive partial match)'),
    ],
    responses=JSON_OBJECT_RESPONSE)
@api_view(['GET'])
@permission_classes([IsAuthenticated, HasPerm('acl_datafiles_plate_solve')])
def admin_get_unsolved_plate_files(request):
    """
    Get DataFiles where plate_solved=False.
    Supports filtering by observation_run and file_name.
        Only shows Light frames (effective_exposure_type='LI'), excluding spectra.
    """
    # Base queryset: exclude spectra
    queryset = DataFile.objects.filter(
        spectrograph='N',  # Exclude spectra (only show files without spectrograph)
        spectroscopy=False  # Exclude files marked as spectroscopy
    ).select_related('observation_run')
    
    # Annotate with effective_exposure_type and filter for Light frames only
    queryset = annotate_effective_exposure_type(queryset)
    queryset = queryset.filter(annotated_effective_exposure_type='LI')
    
    # Apply additional filters (after annotation so they work correctly)
    # Filter by observation_run (by ID or name)
    observation_run_id = request.query_params.get('observation_run')
    observation_run_name = request.query_params.get('observation_run_name')
    if observation_run_id:
        try:
            queryset = queryset.filter(observation_run_id=int(observation_run_id))
        except ValueError:
            pass
    elif observation_run_name:
        queryset = queryset.filter(observation_run__name__icontains=observation_run_name)
    
    # Filter by file_name (case-insensitive partial match on datafile path)
    file_name = request.query_params.get('file_name')
    if file_name:
        queryset = queryset.filter(datafile__icontains=file_name)
    
    # Filter by instrument
    instrument = request.query_params.get('instrument')
    if instrument:
        queryset = queryset.filter(instrument__icontains=instrument)
    
    # Filter by file_type
    file_type = request.query_params.get('file_type')
    if file_type:
        queryset = queryset.filter(file_type__iexact=file_type)
    
    # Filter by plate solving status
    # 'solved': plate_solved=True
    # 'unsolved': plate_solved=False
    # 'attempted': plate_solve_attempted_at is not null
    # 'error': plate_solve_error is not null
    status_filter = request.query_params.get('status')
    if status_filter:
        if status_filter == 'solved':
            queryset = queryset.filter(plate_solved=True)
        elif status_filter == 'unsolved':
            queryset = queryset.filter(plate_solved=False)
        elif status_filter == 'attempted':
            queryset = queryset.filter(plate_solve_attempted_at__isnull=False)
        elif status_filter == 'error':
            queryset = queryset.filter(plate_solve_error__isnull=False)
    
    # Legacy: if no status filter, default to unsolved (for backward compatibility)
    if not status_filter:
        queryset = queryset.filter(plate_solved=False)
    
    # Apply sorting (default: pk ascending for reproducible pagination)
    sort_by = request.query_params.get('sort_by', 'pk')
    sort_order = request.query_params.get('sort_order', 'asc')
    
    # Validate sort_by field (prevent SQL injection)
    allowed_sort_fields = ['pk', 'datafile', 'observation_run', 'instrument', 'file_type', 
                          'plate_solve_attempted_at', 'obs_date']
    if sort_by not in allowed_sort_fields:
        sort_by = 'pk'
    
    # Apply sorting
    if sort_order.lower() == 'desc':
        queryset = queryset.order_by(f'-{sort_by}', 'pk')  # Always include pk for stable sorting
    else:
        queryset = queryset.order_by(sort_by, 'pk')  # Always include pk for stable sorting
    
    # Pagination
    paginator = DataFilesPagination()
    page = paginator.paginate_queryset(queryset, request)
    if page is not None:
        serializer = DataFileSerializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)
    
    serializer = DataFileSerializer(queryset, many=True)
    return Response(serializer.data)


@extend_schema(
    summary='Get list of observation runs for plate solving filter',
    parameters=[],
    responses=JSON_OBJECT_RESPONSE)
@api_view(['GET'])
@permission_classes([IsAuthenticated, HasPerm('acl_datafiles_plate_solve')])
def admin_get_observation_runs_for_plate_solving(request):
    """
    Get list of observation runs that have Light frames (for plate solving filter dropdown).
    Only accessible to admin/staff users.
    """
    from django.db.models import OuterRef, Subquery

    # Get the first obs_date from datafiles of each run (for display)
    first_obs_date = DataFile.objects.filter(
        observation_run_id=OuterRef('pk')
    ).order_by('pk').values('obs_date')[:1]

    # Get observation runs that have Light frames (excluding spectra)
    queryset = ObservationRun.objects.filter(
        datafile__spectrograph='N',
        datafile__spectroscopy=False,
        datafile__exposure_type='LI'  # At least header-based Light frames
    ).distinct().annotate(
        obs_date=Subquery(first_obs_date)
    ).order_by('-mid_observation_jd')[:100]

    runs = [{'id': r.pk, 'name': r.name, 'obs_date': getattr(r, 'obs_date', None) or ''} for r in queryset]

    return Response({
        'results': runs
    })


@extend_schema(
    summary='Trigger plate solving for specific files (background task)',
    parameters=[],
    responses=JSON_OBJECT_ACCEPTED,
    request=EmptyObjectSerializer)
@api_view(['POST'])
@permission_classes([IsAuthenticated, HasPerm('acl_datafiles_plate_solve')])
def admin_trigger_plate_solve(request):
    """
    Queue plate solving of specific DataFiles as a Celery task (one file can take minutes with several
    solvers and retries). Poll the result with admin_plate_solve_trigger_status (file_ids, queued_at).

    Body:
    {
        "file_ids": [1, 2, 3]
    }
    """
    file_ids = request.data.get('file_ids', [])
    if not file_ids or not isinstance(file_ids, list):
        return Response({"detail": "file_ids must be a non-empty list"}, status=400)
    try:
        file_ids = sorted({int(pk) for pk in file_ids})
    except (TypeError, ValueError):
        return Response({"detail": "file_ids must be integers"}, status=400)

    try:
        files = DataFile.objects.filter(
            pk__in=file_ids,
            wcs_override=False,
            spectrograph='N',  # Exclude spectra
            spectroscopy=False  # Exclude files marked as spectroscopy
        )
        if files.count() != len(file_ids):
            return Response({"detail": "Some files not found, have wcs_override=True, or are spectra (spectrograph != 'N' OR spectroscopy=True)"}, status=400)

        service = PlateSolvingService()
        if not service.solvers:
            return Response({"detail": "No plate solving tools available"}, status=503)

        from obs_run.tasks import plate_solve_selected_files

        # Before enqueueing: with eager Celery (tests) the task runs inside delay()
        queued_at = timezone.now()
        res = plate_solve_selected_files.delay(file_ids)
        return Response({
            'enqueued': True,
            'task_id': getattr(res, 'id', None),
            'file_ids': file_ids,
            'queued_at': queued_at.isoformat(),
        }, status=202)
    except Exception as e:
        logger.exception(f'Unexpected error in admin_trigger_plate_solve: {e}')
        return Response({'error': f'Unexpected error: {str(e)}'}, status=500)


@extend_schema(
    summary='State of files queued for plate solving',
    parameters=[
        OpenApiParameter('ids', str, description='Comma-separated DataFile ids'),
        OpenApiParameter('since', str, description='queued_at of the trigger response (ISO 8601)'),
    ],
    responses=JSON_OBJECT_RESPONSE)
@api_view(['GET'])
@permission_classes([IsAuthenticated, HasPerm('acl_datafiles_plate_solve')])
def admin_plate_solve_trigger_status(request):
    """
    Per file: done once a plate solving attempt finished after `since` (the trigger time), with the
    result of that attempt. 'done' is true when all files are done.
    """
    from django.utils.dateparse import parse_datetime

    try:
        ids = sorted({int(pk) for pk in request.query_params.get('ids', '').split(',') if pk.strip()})
    except ValueError:
        return Response({'detail': 'ids must be comma-separated integers'}, status=400)
    since = parse_datetime(request.query_params.get('since', '') or '')
    if not ids or since is None:
        return Response({'detail': 'ids and since are required'}, status=400)
    if timezone.is_naive(since):
        since = timezone.make_aware(since)

    files = []
    for datafile in DataFile.objects.filter(pk__in=ids).only(
        'pk', 'plate_solved', 'plate_solve_attempted_at', 'plate_solve_error', 'plate_solve_tool',
    ):
        done = bool(datafile.plate_solve_attempted_at and datafile.plate_solve_attempted_at >= since)
        files.append({
            'file_id': datafile.pk,
            'done': done,
            'success': done and datafile.plate_solved and not datafile.plate_solve_error,
            'tool': datafile.plate_solve_tool if done and datafile.plate_solved else None,
            'error': datafile.plate_solve_error if done else None,
        })
    return Response({'files': files, 'done': all(f['done'] for f in files)})


@extend_schema(
    summary='Get plate solving statistics',
    parameters=[],
    responses=JSON_OBJECT_RESPONSE)
@api_view(['GET'])
@permission_classes([IsAuthenticated, HasPerm('acl_datafiles_plate_solve')])
def admin_plate_solve_stats(request):
    """
    Get plate solving statistics.
    Only accessible to admin/staff users.
    """
    try:
        # Count unsolved files (Light frames only, excluding spectra)
        queryset = DataFile.objects.filter(
            wcs_override=False,
            spectrograph='N',  # Exclude spectra
            spectroscopy=False  # Exclude files marked as spectroscopy
        )
        queryset = annotate_effective_exposure_type(queryset)
        queryset = queryset.filter(annotated_effective_exposure_type='LI')
        
        stats = queryset.aggregate(
            total_light=Count('pk'),
            solved=Count('pk', filter=Q(plate_solved=True)),
            unsolved=Count('pk', filter=Q(plate_solved=False)),
            attempted=Count('pk', filter=Q(plate_solve_attempted_at__isnull=False)),
        )
        stats['solved_by_tool'] = {
            row['plate_solve_tool'] or 'unknown': row['count']
            for row in queryset.filter(plate_solved=True).values('plate_solve_tool').annotate(count=Count('pk'))
        }
        # Unsolved files each solver found no solution for (it is not tried on them again)
        unsolved = queryset.filter(plate_solved=False)
        stats['failed_by_tool'] = {
            row['tool']: row['count']
            for row in PlateSolveFailure.objects.filter(datafile__in=unsolved.values('pk'))
            .values('tool').annotate(count=Count('pk'))
        }
        stats['solvers'] = solver_status()
        available = [solver['name'] for solver in stats['solvers'] if solver['available']]
        # Unsolved files no available solver will try any more
        stats['exhausted'] = unsolved.annotate(
            failed_solvers=Count('plate_solve_failures', filter=Q(plate_solve_failures__tool__in=available)),
        ).filter(failed_solvers__gte=len(available)).count() if available else 0

        return Response(stats)
    except Exception as e:
        logger.exception(f'Error getting plate solve stats: {e}')
        return Response({'error': f'Unexpected error: {str(e)}'}, status=500)


@extend_schema(
    summary='Forget the recorded plate solving failures of a solver',
    parameters=[],
    responses=JSON_OBJECT_RESPONSE,
    request=EmptyObjectSerializer)
@api_view(['POST'])
@permission_classes([IsAuthenticated, HasPerm('acl_datafiles_plate_solve')])
def admin_reset_plate_solve_failures(request):
    """
    Body: {"tool": "astap"} (or "all"). The solver is tried again on the files it failed for, e.g.
    after installing a new version; the automatic plate solving picks them up in its next runs.
    """
    tool = str(request.data.get('tool') or '').strip()
    if not tool:
        return Response({'detail': 'tool is required ("all" for every solver)'}, status=400)
    deleted = reset_plate_solve_failures(None if tool == 'all' else tool)
    return Response({'tool': tool, 'reset': deleted})


@extend_schema(
    summary='Get plate solving task enabled status',
    parameters=[],
    responses=JSON_OBJECT_RESPONSE)
@api_view(['GET'])
@permission_classes([IsAuthenticated, HasPerm('acl_datafiles_plate_solve')])
def admin_get_plate_solving_task_enabled(request):
    """Get plate solving task enabled status. Redis override takes precedence over settings."""
    redis_value = _plate_solving_task_enabled_get()
    enabled = redis_value if redis_value is not None else getattr(settings, 'PLATE_SOLVING_ENABLED', False)
    return Response({
        'enabled': enabled,
        'source': 'redis' if redis_value is not None else 'settings',
    })


@extend_schema(
    summary='Set plate solving task enabled status',
    parameters=[],
    responses=JSON_OBJECT_RESPONSE,
    request=EmptyObjectSerializer)
@api_view(['POST'])
@permission_classes([IsAuthenticated, HasPerm('acl_datafiles_plate_solve')])
def admin_set_plate_solving_task_enabled(request):
    """Set plate solving task enabled status in Redis. Admins can toggle without restart."""
    enabled = request.data.get('enabled', False)
    if not isinstance(enabled, bool):
        return Response({'detail': 'enabled must be a boolean'}, status=400)
    success = _plate_solving_task_enabled_set(enabled)
    if success:
        return Response({'enabled': enabled, 'message': 'Plate solving task status updated'})
    return Response({'detail': 'Failed to update (Redis unavailable)'}, status=500)


@extend_schema(
    summary='List all DataFiles (admin)',
    parameters=[
        OpenApiParameter('page', int, description='Page number'),
        OpenApiParameter('limit', int, description='Page size (-1 for all)'),
        OpenApiParameter('ordering', str, description='Sort field, prefix with - for desc'),
    ],
    responses=JSON_OBJECT_RESPONSE)
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def admin_list_all_datafiles(request):
    """
    List all DataFiles with filtering (admin tooling; unrestricted by run visibility).
    Requires at least one data-file admin ACL.
    """
    if not _has_any_datafile_admin_acl(request.user):
        return Response({'detail': 'Forbidden'}, status=403)
    from adminops.api.filters import AdminDataFileFilter

    queryset = (DataFile.objects.select_related('observation_run', 'spectrograph_suggestion')
                .prefetch_related('object_set', 'tags').all())
    filterset = AdminDataFileFilter(request.query_params, queryset=queryset, request=request)
    queryset = filterset.qs

    # Ordering
    ordering = request.query_params.get('ordering', '-pk')
    allowed_sort = ['pk', 'datafile', 'observation_run', 'file_type', 'instrument', 'main_target',
                    'exposure_type', 'exptime', 'obs_date', 'plate_solved', 'plate_solve_attempted_at',
                    'exposure_type_ml', 'exposure_type_ml_confidence', 'exposure_type_user', 'spectrograph',
                    'filter_normalized']
    if ordering.lstrip('-') in allowed_sort:
        queryset = queryset.order_by(ordering, 'pk')
    else:
        queryset = queryset.order_by('-pk', 'pk')

    paginator = DataFilesPagination()
    page = paginator.paginate_queryset(queryset, request)
    if page is not None:
        serializer = DataFileSerializer(page, many=True, context={'request': request})
        return paginator.get_paginated_response(serializer.data)

    serializer = DataFileSerializer(queryset, many=True, context={'request': request})
    return Response(serializer.data)


def _do_re_evaluate_datafiles(queryset):
    """
    Re-evaluate plate-solved DataFiles (WCS-based). Returns dict with evaluated, skipped, errors, total.
    """
    import astropy.units as u
    from astropy.coordinates import SkyCoord

    threshold_arcmin = getattr(settings, 'PLATE_SOLVING_RE_EVAL_COORD_THRESHOLD_ARCMIN', 5.0)
    evaluated = 0
    skipped = 0
    errors = 0

    for datafile in queryset:
        try:
            condition1 = (datafile.ra in (-1, None) or datafile.dec in (-1, None))
            condition2 = False
            if not condition1:
                c_header = SkyCoord(ra=datafile.ra * u.deg, dec=datafile.dec * u.deg)
                c_wcs = SkyCoord(ra=datafile.wcs_ra * u.deg, dec=datafile.wcs_dec * u.deg)
                sep_arcmin = float(c_header.separation(c_wcs).arcmin)  # type: ignore[arg-type]
                condition2 = sep_arcmin > float(threshold_arcmin)

            if condition1 or condition2:
                if datafile.observation_run and datafile.wcs_ra is not None and datafile.wcs_dec is not None:
                    evaluate_data_file(
                        datafile,
                        datafile.observation_run,
                        skip_if_object_has_overrides=True,
                    )
                    update_observation_run_photometry_spectroscopy(datafile.observation_run)
                    for obj in datafile.object_set.all():
                        update_object_photometry_spectroscopy(obj)
                    evaluated += 1
                else:
                    skipped += 1
            else:
                skipped += 1
            DataFile.objects.filter(pk=datafile.pk).update(re_evaluated_after_plate_solve=True)
        except Exception as e:
            errors += 1
            logger.warning('Re-evaluation failed for datafile %s: %s', datafile.pk, e)
            DataFile.objects.filter(pk=datafile.pk).update(re_evaluated_after_plate_solve=True)

    total = evaluated + skipped + errors
    return {'evaluated': evaluated, 'skipped': skipped, 'errors': errors, 'total': total}


def _do_re_evaluate_run_all(queryset):
    """
    Re-evaluate DataFiles via evaluate_data_file.
    For plate-solved files with valid wcs_ra/wcs_dec: uses WCS coordinates for object lookup.
    For other files: uses header-derived ra/dec.
    Returns dict with evaluated, skipped, errors, total.
    """
    evaluated = 0
    skipped = 0
    errors = 0

    for datafile in queryset:
        try:
            if not datafile.observation_run:
                skipped += 1
                continue
            evaluate_data_file(
                datafile,
                datafile.observation_run,
                skip_if_object_has_overrides=True,
            )
            update_observation_run_photometry_spectroscopy(datafile.observation_run)
            for obj in datafile.object_set.all():
                update_object_photometry_spectroscopy(obj)
            evaluated += 1
        except Exception as e:
            errors += 1
            logger.warning('Re-evaluation failed for datafile %s: %s', datafile.pk, e)

    total = evaluated + skipped + errors
    return {'evaluated': evaluated, 'skipped': skipped, 'errors': errors, 'total': total}


@extend_schema(
    summary='Re-evaluate selected DataFiles',
    request=EmptyObjectSerializer,
    responses=JSON_OBJECT_RESPONSE)
@api_view(['POST'])
@permission_classes([IsAuthenticated, HasPerm('acl_datafiles_reevaluate')])
def admin_re_evaluate_datafiles(request):
    """
    Run evaluate_data_file for selected DataFiles (all files, uses header-derived ra/dec).
    Body: { "ids": [1, 2, 3] }
    """
    ids = request.data.get('ids', [])
    if not ids or not isinstance(ids, list):
        return Response({'detail': 'ids must be a non-empty list'}, status=400)

    queryset = DataFile.objects.filter(
        pk__in=ids,
    ).select_related('observation_run')

    return Response(_do_re_evaluate_run_all(queryset))


@extend_schema(
    summary='Re-evaluate all DataFiles of an Observation Run',
    tags=['Admin'],
    responses=JSON_OBJECT_RESPONSE,
    request=None)
@api_view(['POST'])
@permission_classes([IsAuthenticated, HasPerm('acl_run_datafiles_bulk_admin')])
def admin_re_evaluate_run(request, run_id: int):
    """
    Re-evaluate ALL DataFiles belonging to the given Observation Run.
    Independent of plate-solving: uses evaluate_data_file with header-derived ra/dec.
    Useful for testing object detection / evaluation logic changes.
    Returns { evaluated, skipped, errors, total }.
    """
    try:
        run = ObservationRun.objects.get(pk=run_id)
    except ObservationRun.DoesNotExist:
        return Response({'detail': 'Run not found'}, status=404)

    queryset = DataFile.objects.filter(
        observation_run=run,
    ).select_related('observation_run')

    return Response(_do_re_evaluate_run_all(queryset))


@extend_schema(
    summary='Link DataFiles to an Object',
    request=EmptyObjectSerializer,
    responses=JSON_OBJECT_RESPONSE)
@api_view(['POST'])
@permission_classes([IsAuthenticated, HasPerm('acl_datafiles_link_object')])
def admin_link_datafiles_to_object(request):
    """
    Associate selected DataFiles with an existing Object.
    Body: { "datafile_ids": [1, 2, 3], "object_id": 123 }
    """
    datafile_ids = request.data.get('datafile_ids', [])
    object_id = request.data.get('object_id')

    if not datafile_ids or not isinstance(datafile_ids, list):
        return Response({'detail': 'datafile_ids must be a non-empty list'}, status=400)
    if object_id is None:
        return Response({'detail': 'object_id is required'}, status=400)

    try:
        obj = Object.objects.get(pk=object_id)
    except Object.DoesNotExist:
        return Response({'detail': 'Object not found'}, status=404)

    datafiles = DataFile.objects.filter(pk__in=datafile_ids).select_related('observation_run')
    linked = 0
    already_linked = 0

    for datafile in datafiles:
        if obj.datafiles.filter(pk=datafile.pk).exists():
            already_linked += 1
            continue
        obj.datafiles.add(datafile)
        if datafile.observation_run and not obj.observation_run.filter(pk=datafile.observation_run.pk).exists():
            obj.observation_run.add(datafile.observation_run)
        # Manual choice: show the object as target and protect it (and the association) from
        # header re-analysis and automatic object re-evaluation
        datafile.main_target = obj.name[:50]
        datafile.main_target_override = True
        from ostdata.history_reason import REASON_ADMIN_LINK_DATAFILES, save_with_reason
        save_with_reason(
            datafile, REASON_ADMIN_LINK_DATAFILES, update_fields=['main_target', 'main_target_override'],
        )
        linked += 1

    # Update photometry/spectroscopy flags
    try:
        update_object_photometry_spectroscopy(obj)
        if obj.observation_run.exists():
            for run in obj.observation_run.all():
                update_observation_run_photometry_spectroscopy(run)
    except Exception as e:
        logger.warning('Photometry/spectroscopy update after link failed: %s', e)

    return Response({'linked': linked, 'already_linked': already_linked})


@extend_schema(
    summary='Unlink DataFiles from Objects',
    request=EmptyObjectSerializer,
    responses=JSON_OBJECT_RESPONSE)
@api_view(['POST'])
@permission_classes([IsAuthenticated, HasPerm('acl_datafiles_unlink_object')])
def admin_unlink_datafiles_from_objects(request):
    """
    Remove Object–DataFile associations for the given DataFiles.
    Body: { "datafile_ids": [1, 2, 3] }
    """
    datafile_ids = request.data.get('datafile_ids', [])

    if not datafile_ids or not isinstance(datafile_ids, list):
        return Response({'detail': 'datafile_ids must be a non-empty list'}, status=400)

    datafiles = DataFile.objects.filter(pk__in=datafile_ids).select_related('observation_run')
    unlinked = 0
    objects_updated = set()
    runs_updated = set()

    for datafile in datafiles:
        objects = list(datafile.object_set.only('pk').all())
        for obj in objects:
            obj.datafiles.remove(datafile)
            unlinked += 1
            objects_updated.add(obj.pk)
        if objects:
            # Manual choice: fall back to the header name and keep automatic re-evaluation
            # from linking the file again
            datafile.main_target = datafile.header_target_name or '-'
            datafile.main_target_override = True
            from ostdata.history_reason import REASON_ADMIN_UNLINK_DATAFILES, save_with_reason
            save_with_reason(
                datafile, REASON_ADMIN_UNLINK_DATAFILES, update_fields=['main_target', 'main_target_override'],
            )
        for obj in objects:
            try:
                update_object_photometry_spectroscopy(obj)
            except Exception as e:
                logger.warning('Photometry/spectroscopy update after unlink failed for Object #%s: %s', obj.pk, e)
        for obj in objects:
            for run in obj.observation_run.only('pk'):
                try:
                    update_observation_run_photometry_spectroscopy(run)
                    runs_updated.add(run.pk)
                except Exception:
                    pass

    return Response({
        'unlinked': unlinked,
        'objects_updated': len(objects_updated),
        'runs_updated': len(runs_updated),
    })


@extend_schema(summary='Auxiliary objects statistics', tags=['Admin'],
    responses=JSON_OBJECT_RESPONSE)
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def admin_aux_objects_stats(request):
    _ensure_aux_objects_acl_for_staff()
    denied = _aux_objects_admin_denied_response(request)
    if denied:
        return denied
    from obs_run.aux_objects import _light_fits_filter_q

    photometry_qs = ObservationRun.objects.filter(photometry=True)
    with_wcs_qs = photometry_qs.filter(_light_fits_filter_q(require_plate_solved=True)).distinct()
    eligible_qs = with_wcs_qs
    stats = {
        'enabled': bool(getattr(settings, 'AUX_OBJECTS_ENABLED', False)),
        'photometry_runs': photometry_qs.count(),
        'with_wcs': with_wcs_qs.count(),
        'ready': eligible_qs.filter(aux_objects_status=ObservationRun.AUX_STATUS_READY).count(),
        'pending': eligible_qs.filter(aux_objects_status=ObservationRun.AUX_STATUS_PENDING).count(),
        'error': eligible_qs.filter(aux_objects_status=ObservationRun.AUX_STATUS_ERROR).count(),
        'missing': eligible_qs.exclude(
            aux_objects_status=ObservationRun.AUX_STATUS_READY,
            aux_objects_computed_at__isnull=False,
        ).count(),
    }
    return Response(stats)


@extend_schema(summary='Trigger auxiliary-object SIMBAD lookups', tags=['Admin'],
    responses=JSON_OBJECT_ACCEPTED,
    request=EmptyObjectSerializer)
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def admin_trigger_aux_objects(request):
    """
    Enqueue auxiliary-object computation for observation runs.

    Body:
      mode: missing | all | selected
      force: bool (refresh existing results when mode=all)
      require_wcs: bool (default true)
      run_ids: list[int] (required for mode=selected)
    """
    _ensure_aux_objects_acl_for_staff()
    denied = _aux_objects_admin_denied_response(request)
    if denied:
        return denied
    from obs_run.aux_objects import query_runs_for_aux_objects

    if not getattr(settings, 'AUX_OBJECTS_ENABLED', False):
        return Response({'detail': 'AUX_OBJECTS_ENABLED is false in settings'}, status=400)

    mode = str(request.data.get('mode') or 'missing').strip().lower()
    force = bool(request.data.get('force', False))
    require_wcs = bool(request.data.get('require_wcs', True))
    run_ids = request.data.get('run_ids')

    if mode == 'selected':
        if not run_ids or not isinstance(run_ids, list):
            return Response({'detail': 'run_ids must be a non-empty list for mode=selected'}, status=400)
        qs = query_runs_for_aux_objects(
            mode='selected',
            require_wcs=require_wcs,
            force=force,
            run_ids=[int(x) for x in run_ids],
        )
    elif mode in ('missing', 'all'):
        qs = query_runs_for_aux_objects(mode=mode, require_wcs=require_wcs, force=force)
    else:
        return Response({'detail': 'mode must be missing, all, or selected'}, status=400)

    enqueued = 0
    skipped = 0
    for run in qs.iterator(chunk_size=200):
        if enqueue_aux_objects_for_run(run.pk, force=force or mode == 'all'):
            enqueued += 1
        else:
            skipped += 1

    return Response({
        'mode': mode,
        'force': force,
        'require_wcs': require_wcs,
        'candidates': enqueued + skipped,
        'enqueued': enqueued,
        'skipped': skipped,
    }, status=202)


@extend_schema(summary='Trigger auxiliary-objects queue processor', tags=['Admin'],
    responses=JSON_OBJECT_ACCEPTED,
    request=None)
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def admin_trigger_aux_objects_queue(request):
    _ensure_aux_objects_acl_for_staff()
    denied = _aux_objects_admin_denied_response(request)
    if denied:
        return denied
    try:
        res = _celery_delay(process_aux_objects_queue)
        return Response({'enqueued': True, 'task_id': getattr(res, 'id', None)}, status=202)
    except Exception as e:
        logger.exception('admin_trigger_aux_objects_queue failed: %s', e)
        return Response({'enqueued': False, 'error': str(e)}, status=400)


@extend_schema(summary='Get auxiliary-objects beat task enabled status', tags=['Admin'],
    responses=JSON_OBJECT_RESPONSE)
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def admin_get_aux_objects_task_enabled(request):
    denied = _aux_objects_admin_denied_response(request)
    if denied:
        return denied
    redis_value = _aux_objects_task_enabled_get()
    enabled = redis_value if redis_value is not None else getattr(settings, 'AUX_OBJECTS_ENABLED', False)
    return Response({
        'enabled': enabled,
        'source': 'redis' if redis_value is not None else 'settings',
    })


@extend_schema(summary='Set auxiliary-objects beat task enabled status', tags=['Admin'],
    responses=JSON_OBJECT_RESPONSE,
    request=EmptyObjectSerializer)
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def admin_set_aux_objects_task_enabled(request):
    _ensure_aux_objects_acl_for_staff()
    denied = _aux_objects_admin_denied_response(request)
    if denied:
        return denied
    enabled = request.data.get('enabled', False)
    if not isinstance(enabled, bool):
        return Response({'detail': 'enabled must be a boolean'}, status=400)
    success = _aux_objects_task_enabled_set(enabled)
    if success:
        return Response({'enabled': enabled, 'message': 'Auxiliary objects task status updated'})
    return Response({'detail': 'Failed to update (Redis unavailable)'}, status=500)

