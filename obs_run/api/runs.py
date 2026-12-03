import logging
import os
import tempfile
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path

import environ
from astropy.io import fits
from django.conf import settings
from django.db import transaction
from django.db.models import Count, Max, Q, Sum
from django.http import Http404
from django.utils.http import http_date
from django.utils.timezone import make_aware
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import viewsets
from rest_framework.decorators import action, api_view, parser_classes, permission_classes
from rest_framework.filters import OrderingFilter
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated, IsAuthenticatedOrReadOnly
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from objects.models import Object
from obs_run.filter_summary import runs_filter_summary
from obs_run.image_quality import BAD_FLAGS as BAD_QUALITY_FLAGS
from obs_run.models import DataFile, ObservationRun
from obs_run.utils import (
    INSTRUMENT_ALIASES,
    INSTRUMENT_CATALOG,
    check_and_set_override,
    count_history_created_since,
    get_override_field_name,
    normalize_alias,
)
from ostdata.custom_permissions import (
    get_allowed_runs_to_view_for_user,
    get_run_for_user_or_404,
)
from ostdata.openapi import JSON_OBJECT_RESPONSE
from utilities import (
    annotate_effective_exposure_type,
    get_calibration_exposure_type_filter,
    get_effective_exposure_type_filter,
)

from ..auxil import get_size_dir
from ..plotting import (
    plot_observation_conditions,
    plot_sky_fov,
    plot_sky_fov_with_constellations,
    plot_visibility,
    time_distribution_model,
)
from .filter import RunFilter
from .serializers import RunSerializer, runs_instruments

try:
    from PIL import Image
except Exception:
    Image = None

logger = logging.getLogger(__name__)

# PATCH fields on ObservationRun -> ACL codename(s) required (superuser bypasses; acl_runs_edit grants all)
RUN_PATCH_FIELD_PERMS = {
    'acl_run_detail_edit_obs_type': frozenset({'photometry', 'spectroscopy'}),
    'acl_run_detail_edit_notes': frozenset({'note'}),
    'acl_run_detail_edit_tags': frozenset({'tag_ids'}),
    'acl_runs_edit': frozenset({'name', 'reduction_status', 'mid_observation_jd'}),
}
_RUN_PATCH_KNOWN_FIELDS = frozenset({'is_public'}).union(*RUN_PATCH_FIELD_PERMS.values())


def _perms_required_for_run_patch(data_keys):
    keys = set(data_keys)
    required = set()
    for perm, fields in RUN_PATCH_FIELD_PERMS.items():
        if keys & fields:
            required.add(perm)
    return required


class RunsPagination(PageNumberPagination):
    """
    Pagination aligned with Objects: accepts `limit` (and supports -1 for "All").
    """
    page_size = 10
    page_size_query_param = 'limit'
    max_page_size = 1000

    def get_page_size(self, request):
        raw = request.query_params.get('limit')
        if raw is None:
            raw = request.query_params.get('page_size')
        try:
            page_size = int(raw) if raw is not None else self.page_size
            if page_size == -1:
                return 10000
            return min(page_size, self.max_page_size)
        except (TypeError, ValueError):
            return self.page_size


@extend_schema_view(
    list=extend_schema(tags=['Runs']),
    retrieve=extend_schema(tags=['Runs']),
    create=extend_schema(tags=['Runs']),
    update=extend_schema(tags=['Runs']),
    partial_update=extend_schema(tags=['Runs']),
    destroy=extend_schema(tags=['Runs']),
)
class RunViewSet(viewsets.ModelViewSet):
    """
        Returns a list of all observation runs in the database
    """
    permission_classes = [IsAuthenticatedOrReadOnly]
    queryset = ObservationRun.objects.all()
    serializer_class = RunSerializer
    pagination_class = RunsPagination
    filter_backends = (DjangoFilterBackend, OrderingFilter)
    filterset_class = RunFilter
    ordering_fields = ['name', 'mid_observation_jd', 'reduction_status']
    ordering = ['mid_observation_jd']
    request: Request

    def get_queryset(self):
        # Prefetch tags and annotate light-weight aggregates for list views
        qs = ObservationRun.objects.all().prefetch_related('tags').annotate(
            n_fits=Count('datafile', filter=Q(datafile__file_type__exact='FITS')),
            n_img=(
                Count('datafile', filter=Q(datafile__file_type__exact='JPG')) +
                Count('datafile', filter=Q(datafile__file_type__exact='CR2')) +
                Count('datafile', filter=Q(datafile__file_type__exact='TIFF'))
            ),
            n_ser=Count('datafile', filter=Q(datafile__file_type__exact='SER')),
            n_light=Count('datafile', filter=get_effective_exposure_type_filter('LI', 'datafile__')),
            n_flat=Count('datafile', filter=get_effective_exposure_type_filter('FL', 'datafile__')),
            n_dark=Count('datafile', filter=get_effective_exposure_type_filter('DA', 'datafile__')),
            n_calibration=Count('datafile', filter=get_calibration_exposure_type_filter('datafile__')),
            expo_time=Sum('datafile__exptime', filter=Q(datafile__exptime__gt=0)),
            light_expo_time=Sum(
                'datafile__exptime',
                filter=Q(datafile__exptime__gt=0) & get_effective_exposure_type_filter('LI', 'datafile__')
            ),
            n_datafiles=Count('datafile'),
        )
        return get_allowed_runs_to_view_for_user(qs, self.request.user)

    def create(self, request, *args, **kwargs):
        if not self._has(request.user, 'acl_runs_edit'):
            return Response({'detail': 'Forbidden'}, status=403)
        return super().create(request, *args, **kwargs)

    def _has(self, user, codename: str) -> bool:
        try:
            return bool(user and (user.is_superuser or user.has_perm(f'users.{codename}')))
        except Exception:
            return False

    def _check_run_patch_permissions(self, user, data) -> bool:
        if not user or not getattr(user, 'is_authenticated', False):
            return False
        if getattr(user, 'is_superuser', False):
            return True
        keys = set(data.keys())
        if 'is_public' in keys and not self._has(user, 'acl_runs_publish'):
            return False
        if self._has(user, 'acl_runs_edit'):
            return True
        for perm in _perms_required_for_run_patch(keys):
            if not self._has(user, perm):
                return False
        if keys - _RUN_PATCH_KNOWN_FIELDS:
            return False
        return True

    def get_permissions(self):
        return [IsAuthenticatedOrReadOnly()]

    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data)
        serializer.is_valid(raise_exception=True)
        if not self._check_run_patch_permissions(request.user, serializer.validated_data):
            return Response({'detail': 'Forbidden'}, status=403)
        
        # Track changes and set override flags
        override_fields = []
        fields_to_check = ['name', 'is_public', 'reduction_status', 'photometry', 
                          'spectroscopy', 'note', 'mid_observation_jd']
        
        for field_name in fields_to_check:
            if field_name in serializer.validated_data:
                old_value = getattr(instance, field_name, None)
                new_value = serializer.validated_data[field_name]
                if check_and_set_override(instance, field_name, new_value, old_value):
                    override_fields.append(get_override_field_name(field_name))
        
        serializer.save()

        if override_fields:
            instance.save(update_fields=override_fields)

        from ostdata.history_reason import REASON_API_RUN_PATCH, apply_history_reason
        apply_history_reason(instance, REASON_API_RUN_PATCH)

        return Response(serializer.data)

    def partial_update(self, request, *args, **kwargs):
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        if not self._check_run_patch_permissions(request.user, serializer.validated_data):
            return Response({'detail': 'Forbidden'}, status=403)
        
        # Track changes and set override flags
        override_fields = []
        fields_to_check = ['name', 'is_public', 'reduction_status', 'photometry', 
                          'spectroscopy', 'note', 'mid_observation_jd']
        
        for field_name in fields_to_check:
            if field_name in serializer.validated_data:
                old_value = getattr(instance, field_name, None)
                new_value = serializer.validated_data[field_name]
                if check_and_set_override(instance, field_name, new_value, old_value):
                    override_fields.append(get_override_field_name(field_name))
        
        serializer.save()

        if override_fields:
            instance.save(update_fields=override_fields)

        from ostdata.history_reason import REASON_API_RUN_PATCH, apply_history_reason
        apply_history_reason(instance, REASON_API_RUN_PATCH)

        return Response(serializer.data)

    def destroy(self, request, *args, **kwargs):
        if not self._has(request.user, 'acl_runs_delete'):
            return Response({'detail': 'Forbidden'}, status=403)
        return super().destroy(request, *args, **kwargs)

    # (replaced by the combined get_queryset above)

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        aux_object = self.request.query_params.get('aux_object')
        if aux_object:
            from objects.search import normalize_search_term
            ctx['aux_object'] = normalize_search_term(str(aux_object))
        if getattr(self, '_run_instruments', None) is not None:
            ctx['run_instruments'] = self._run_instruments
        if getattr(self, '_run_filters', None) is not None:
            ctx['run_filters'] = self._run_filters
        return ctx

    def get_serializer_class(self):
        return RunSerializer

    @extend_schema(summary='Names of the visible observation runs (choices of run selects), newest first')
    @action(detail=False, methods=['get'], url_path='names', pagination_class=None)
    def names(self, request):
        """
        [{pk, name}] of all runs the user may see: run selects need only the names. The full list
        (counts per run over all data files) took seconds, the select had no choices until then.
        """
        runs = get_allowed_runs_to_view_for_user(ObservationRun.objects.all(), request.user)
        return Response({'results': list(runs.order_by('-mid_observation_jd', '-name').values('pk', 'name'))})

    @extend_schema(
        summary='List observation runs',
        description='Paginated list of observation runs with filtering and ordering.',
        parameters=[
            OpenApiParameter(name='page', description='Page number', required=False, type=int),
            OpenApiParameter(name='limit', description='Items per page', required=False, type=int),
            OpenApiParameter(name='ordering', description='name|mid_observation_jd|reduction_status (prefix with - for desc)', required=False, type=str),
            OpenApiParameter(name='status', description='Filter by reduction status (NE|PR|FR|ER)', required=False, type=str),
            OpenApiParameter(name='aux_object', description='Filter runs whose cached SIMBAD auxiliary objects match this name', required=False, type=str),
        ],
    )
    def list(self, request, *args, **kwargs):
        """
        Validate ordering and gracefully fall back to a safe default to avoid errors.
        Adds ETag and Last-Modified for conditional GETs.
        """
        queryset = self.filter_queryset(self.get_queryset())
        ordering_param = (request.query_params.get('ordering') or '').strip()
        if ordering_param:
            desc = ordering_param.startswith('-')
            field = ordering_param.lstrip('-')
            allowed = set(self.ordering_fields or [])
            alias = {'date': 'mid_observation_jd'}
            if field in alias:
                mapped = alias[field]
                queryset = queryset.order_by(f"{'-' if desc else ''}{mapped}")
            elif field not in allowed:
                queryset = queryset.order_by('mid_observation_jd')
        try:
            from obs_run.models import DataFile, ObservationRun  # local import safe
            latest_run_hist = ObservationRun.history.aggregate(m=Max('history_date'))['m']
            latest_df_hist = DataFile.history.aggregate(m=Max('history_date'))['m']
            count = queryset.count()
            # Include DataFile history in the signature so ETag changes when file counts change
            sig = f"runs:{count}:{str(latest_run_hist)}:{str(latest_df_hist)}:{hash(request.META.get('QUERY_STRING',''))}"
            etag = f"W/\"{abs(hash(sig))}\""
            if_none_match = request.META.get('HTTP_IF_NONE_MATCH')
            if if_none_match and if_none_match == etag:
                return Response(status=304)
        except Exception:
            etag = None
            latest_hist = None
        page = self.paginate_queryset(queryset)
        if page is not None:
            # Photometry cameras / spectrographs of all runs on the page in one query
            self._run_instruments = runs_instruments([run.pk for run in page])
            self._run_filters = runs_filter_summary([run.pk for run in page])
            serializer = self.get_serializer(page, many=True)
            resp = self.get_paginated_response(serializer.data)
            try:
                if etag:
                    resp['ETag'] = etag
                if latest_hist:
                    resp['Last-Modified'] = http_date(int(latest_hist.timestamp()))
                if request.user.is_anonymous:
                    resp['Cache-Control'] = 'public, max-age=60'
            except Exception:
                pass
            return resp
        runs = list(queryset)
        self._run_instruments = runs_instruments([run.pk for run in runs])
        self._run_filters = runs_filter_summary([run.pk for run in runs])
        serializer = self.get_serializer(runs, many=True)
        resp = Response(serializer.data)
        try:
            if etag:
                resp['ETag'] = etag
            # Prefer the latest of run/file histories if available
            try:
                from obs_run.models import DataFile, ObservationRun
                latest_run_hist = ObservationRun.history.aggregate(m=Max('history_date'))['m']
                latest_df_hist = DataFile.history.aggregate(m=Max('history_date'))['m']
                latest_hist_any = max([d for d in [latest_run_hist, latest_df_hist] if d is not None], default=None)
            except Exception:
                latest_hist_any = None
            if latest_hist_any:
                resp['Last-Modified'] = http_date(int(latest_hist_any.timestamp()))
            if request.user.is_anonymous:
                resp['Cache-Control'] = 'public, max-age=60'
        except Exception:
            pass
        return resp

    @extend_schema(summary='Retrieve observation run', description='Get an observation run by ID.')
    def retrieve(self, request, *args, **kwargs):
        instance = self.get_object()
        try:
            hist = instance.history.order_by('-history_date').values_list('history_date', flat=True).first()
            # Also include latest change of any related DataFile to avoid stale detail responses
            from obs_run.models import DataFile
            df_hist = DataFile.history.filter(observation_run=instance).aggregate(m=Max('history_date'))['m']
            latest_any = max([d for d in [hist, df_hist] if d is not None], default=None)
        except Exception:
            latest_any = None
        sig = f"run:{instance.pk}:{str(latest_any)}"
        etag = f"W/\"{abs(hash(sig))}\""
        if_none_match = request.META.get('HTTP_IF_NONE_MATCH')
        if if_none_match and if_none_match == etag:
            return Response(status=304)
        serializer = self.get_serializer(instance)
        resp = Response(serializer.data)
        try:
            if etag:
                resp['ETag'] = etag
            if latest_any:
                resp['Last-Modified'] = http_date(int(latest_any.timestamp()))
        except Exception:
            pass
        return resp


@extend_schema(
    summary='Visibility plot',
    description='Returns a Bokeh JSON item for visibility given run_id, coordinates and time.',
    tags=['Runs', 'Plots'],
    parameters=[
        OpenApiParameter('run_id', int, OpenApiParameter.QUERY),
        OpenApiParameter('ra', float, OpenApiParameter.QUERY),
        OpenApiParameter('dec', float, OpenApiParameter.QUERY),
        OpenApiParameter('start_hjd', float, OpenApiParameter.QUERY),
        OpenApiParameter('expo_time', float, OpenApiParameter.QUERY),
    ],
    responses=JSON_OBJECT_RESPONSE,
)
@api_view(['GET'])
def get_visibility_plot(request):
    try:
        _run_id = float(request.query_params.get('run_id'))
        ra = float(request.query_params.get('ra'))
        dec = float(request.query_params.get('dec'))
        start_hjd = request.query_params.get('start_hjd')
        expo_time = request.query_params.get('expo_time')
        start_hjd = float(start_hjd) if start_hjd is not None else None
        expo_time = float(expo_time) if expo_time is not None else 0.0
        if start_hjd is None:
            return Response({'error': 'start_hjd required'}, status=400)
        fig = plot_visibility(start_hjd, expo_time or 0.0, ra, dec)
        from bokeh.embed import json_item
        return Response(json_item(fig))
    except Exception as e:
        logger.exception("visibility plot failed: %s", e)
        return Response({'error': 'Plot generation failed'}, status=400)


@extend_schema(
    summary='Observing conditions plot',
    description='Returns a Bokeh JSON item (Tabs) for observing conditions of a run.',
    tags=['Runs', 'Plots'],
    responses=JSON_OBJECT_RESPONSE,
)
@api_view(['GET'])
def get_observing_conditions(request, run_pk):
    try:
        get_run_for_user_or_404(request.user, run_pk)
        tabs = plot_observation_conditions(run_pk)
        from bokeh.embed import json_item
        return Response(json_item(tabs))
    except Http404:
        return Response({'detail': 'Not found'}, status=404)
    except Exception as e:
        logger.exception("observing conditions failed for run %s: %s", run_pk, e)
        return Response({'error': 'Plot generation failed'}, status=400)


@extend_schema(
    summary='Sky FOV plot',
    tags=['Runs', 'Plots'],
    parameters=[
        OpenApiParameter('ra', float, OpenApiParameter.QUERY),
        OpenApiParameter('dec', float, OpenApiParameter.QUERY),
        OpenApiParameter('fov_x', float, OpenApiParameter.QUERY),
        OpenApiParameter('fov_y', float, OpenApiParameter.QUERY),
        OpenApiParameter('scale', float, OpenApiParameter.QUERY),
        OpenApiParameter('rotation', float, OpenApiParameter.QUERY),
        OpenApiParameter('constellations', bool, OpenApiParameter.QUERY),
    ],
    responses=JSON_OBJECT_RESPONSE,
)
@api_view(['GET'])
def get_sky_fov(request):
    try:
        ra = float(request.query_params.get('ra'))
        dec = float(request.query_params.get('dec'))
        fov_x = float(request.query_params.get('fov_x'))
        fov_y = float(request.query_params.get('fov_y'))
        scale = float(request.query_params.get('scale', 8.0))
        rotation = float(request.query_params.get('rotation', 0.0))
        show_const = request.query_params.get('constellations', 'false').lower() == 'true'
        if show_const:
            fig = plot_sky_fov_with_constellations(ra, dec, fov_x, fov_y, scale=scale, rotation_deg=rotation, show_constellations=True)
        else:
            fig = plot_sky_fov(ra, dec, fov_x, fov_y, scale=scale, rotation_deg=rotation)
        from bokeh.embed import json_item
        return Response(json_item(fig))
    except Exception as e:
        logger.exception("sky FOV failed: %s", e)
        return Response({'error': 'Plot generation failed'}, status=400)


@extend_schema(
    summary='Time distribution plot',
    tags=['Runs', 'Plots'],
    parameters=[
        OpenApiParameter('model', str, OpenApiParameter.QUERY, description='run|object'),
        OpenApiParameter('label', str, OpenApiParameter.QUERY),
        OpenApiParameter('months', int, OpenApiParameter.QUERY),
    ],
    responses=JSON_OBJECT_RESPONSE,
)
@api_view(['GET'])
def get_time_distribution(request):
    try:
        model = (request.query_params.get('model') or 'run').lower()
        label = request.query_params.get('label') or ('Runs' if model == 'run' else 'Objects')
        months_param = (request.query_params.get('months') or 'all').lower()
        months = None if months_param in ('all', '') else int(months_param)
        # Public aggregates only (shared cache-safe plot data)
        if model == 'run':
            qs = ObservationRun.objects.filter(is_public=True)
            fig = time_distribution_model(ObservationRun, label, months=months, queryset=qs)
        else:
            qs = Object.objects.filter(is_public=True)
            fig = time_distribution_model(Object, label, months=months, queryset=qs)
        from bokeh.embed import json_item
        return Response(json_item(fig))
    except Exception as e:
        logger.exception("time distribution failed: %s", e)
        return Response({'error': 'Plot generation failed'}, status=400)


# Scoped throttling for plots
get_time_distribution.throttle_classes = [ScopedRateThrottle]
get_time_distribution.throttle_scope = 'plots'
get_visibility_plot.throttle_classes = [ScopedRateThrottle]
get_visibility_plot.throttle_scope = 'plots'
get_sky_fov.throttle_classes = [ScopedRateThrottle]
get_sky_fov.throttle_scope = 'plots'
get_observing_conditions.throttle_classes = [ScopedRateThrottle]
get_observing_conditions.throttle_scope = 'plots'


@extend_schema(summary='Dashboard statistics', tags=['Runs'], responses=JSON_OBJECT_RESPONSE)
@api_view(['GET'])
def getDashboardStats(request):
    """
    Get statistics for the dashboard including file counts, types and object statistics.
    
    Optimized version using aggregation queries (3 queries instead of ~25).
    Cache times: 30 min for stats, 2 hours for storage size.
    """
    from django.core.cache import cache
    
    # Public-only aggregates for shared cache (no private inventory leakage)
    cache_key = 'dashboard_stats_v4_public'
    try:
        cached = cache.get(cache_key)
        if cached:
            return Response(cached)
    except Exception:
        pass
    
    dtime_naive = datetime.now() - timedelta(days=7)
    aware_datetime = make_aware(dtime_naive)

    public_files = DataFile.objects.filter(observation_run__is_public=True)
    public_objects = Object.objects.filter(is_public=True)
    public_runs = ObservationRun.objects.filter(is_public=True)
    
    # === FILES: Single aggregated query ===
    # Annotate with effective_exposure_type for spectra counting
    datafiles_annotated = annotate_effective_exposure_type(public_files)
    file_stats = datafiles_annotated.aggregate(
        total=Count('pk'),
        # Exposure types (using effective exposure type)
        bias=Count('pk', filter=get_effective_exposure_type_filter('BI', '')),
        darks=Count('pk', filter=get_effective_exposure_type_filter('DA', '')),
        flats=Count('pk', filter=get_effective_exposure_type_filter('FL', '')),
        lights=Count('pk', filter=get_effective_exposure_type_filter('LI', '')),
        waves=Count('pk', filter=get_effective_exposure_type_filter('WA', '')),
        # Spectra: Light frames with spectrograph != 'N' (NONE)
        spectra=Count('pk', filter=Q(annotated_effective_exposure_type='LI') & ~Q(spectrograph='N')),
        # File types
        fits=Count('pk', filter=Q(file_type='FITS')),
        jpeg=Count('pk', filter=Q(file_type='JPG')),
        cr2=Count('pk', filter=Q(file_type='CR2')),
        tiff=Count('pk', filter=Q(file_type='TIFF')),
        ser=Count('pk', filter=Q(file_type='SER')),
    )
    files_7d_count = count_history_created_since(
        DataFile.history.filter(observation_run__is_public=True),
        aware_datetime,
    )
    
    # === OBJECTS: Single aggregated query ===
    object_stats = public_objects.aggregate(
        total=Count('pk'),
        galaxies=Count('pk', filter=Q(object_type='GA')),
        star_clusters=Count('pk', filter=Q(object_type='SC')),
        nebulae=Count('pk', filter=Q(object_type='NE')),
        stars=Count('pk', filter=Q(object_type='ST')),
        solar_system=Count('pk', filter=Q(object_type='SO')),
        other=Count('pk', filter=Q(object_type='OT')),
        unknown=Count('pk', filter=Q(object_type='UK')),
    )
    objects_7d_count = count_history_created_since(
        Object.history.filter(is_public=True),
        aware_datetime,
    )
    
    # === RUNS: Single aggregated query ===
    run_stats = public_runs.aggregate(
        total=Count('pk'),
        partly_reduced=Count('pk', filter=Q(reduction_status='PR')),
        fully_reduced=Count('pk', filter=Q(reduction_status='FR')),
        reduction_error=Count('pk', filter=Q(reduction_status='ER')),
        not_reduced=Count('pk', filter=Q(reduction_status='NE')),
    )
    runs_7d_count = count_history_created_since(
        ObservationRun.history.filter(is_public=True),
        aware_datetime,
    )
    
    # === STORAGE SIZE: Cached separately (expensive filesystem operation) ===
    storage_size = None
    try:
        storage_size = cache.get('dashboard_storage_size')
    except Exception:
        pass
    
    if storage_size is None:
        env = environ.Env()
        environ.Env.read_env()
        data_path = env.str("DATA_DIRECTORY", default='/archive/ftp/')
        try:
            storage_size = get_size_dir(data_path) * pow(1000, -4)
        except Exception:
            storage_size = 0
        # Cache storage size for 2 hours (expensive operation)
        try:
            cache.set('dashboard_storage_size', storage_size, timeout=7200)
        except Exception:
            pass
    
    # Build response
    stats = {
        'files': {
            'total': file_stats['total'] or 0,
            'total_last_week': files_7d_count,
            'bias': file_stats['bias'] or 0,
            'darks': file_stats['darks'] or 0,
            'flats': file_stats['flats'] or 0,
            'lights': file_stats['lights'] or 0,
            'waves': file_stats['waves'] or 0,
            'spectra': file_stats['spectra'] or 0,
            'fits': file_stats['fits'] or 0,
            'jpeg': file_stats['jpeg'] or 0,
            'cr2': file_stats['cr2'] or 0,
            'tiff': file_stats['tiff'] or 0,
            'ser': file_stats['ser'] or 0,
            'storage_size': storage_size,
        },
        'objects': {
            'total': object_stats['total'] or 0,
            'total_last_week': objects_7d_count,
            'galaxies': object_stats['galaxies'] or 0,
            'star_clusters': object_stats['star_clusters'] or 0,
            'nebulae': object_stats['nebulae'] or 0,
            'stars': object_stats['stars'] or 0,
            'solar_system': object_stats['solar_system'] or 0,
            'other': object_stats['other'] or 0,
            'unknown': object_stats['unknown'] or 0,
        },
        'runs': {
            'total': run_stats['total'] or 0,
            'total_last_week': runs_7d_count,
            'partly_reduced': run_stats['partly_reduced'] or 0,
            'fully_reduced': run_stats['fully_reduced'] or 0,
            'reduction_error': run_stats['reduction_error'] or 0,
            'not_reduced': run_stats['not_reduced'] or 0,
        }
    }
    
    # Cache stats for 30 minutes
    try:
        cache.set(cache_key, stats, timeout=1800)
    except Exception:
        pass
    
    return Response(stats)

# Throttle dashboard stats modestly
getDashboardStats.throttle_classes = [ScopedRateThrottle]
getDashboardStats.throttle_scope = 'stats'


@extend_schema(
    summary='Find matching dark or bias frames',
    request={
        'application/json': {
            'type': 'object',
            'properties': {
                'frame_type': {'type': 'string', 'enum': ['dark', 'bias'], 'default': 'dark',
                               'description': 'Frame type to search (bias: exposure time is ignored)'},
                'exptime': {'type': 'number', 'description': 'Exposure time in seconds (darks only)'},
                'exptime_tolerance': {'type': 'number', 'default': 0, 'description': 'Tolerance for exposure time'},
                'ccd_temp': {'type': 'number', 'description': 'CCD temperature in °C'},
                'temp_tolerance': {'type': 'number', 'default': 2, 'description': 'Tolerance for temperature in °C'},
                'instrument': {'type': 'string', 'description': 'Instrument name'},
                'naxis1': {'type': 'integer', 'description': 'Image width in pixels'},
                'naxis2': {'type': 'integer', 'description': 'Image height in pixels'},
                'gain': {'type': 'number', 'default': -1, 'description': 'Gain (optional)'},
                'egain': {'type': 'number', 'default': -1, 'description': 'EGAIN (optional)'},
                'pedestal': {'type': 'integer', 'default': -1, 'description': 'PEDESTAL (optional)'},
                'offset': {'type': 'integer', 'default': -1, 'description': 'Offset (optional)'},
                'binning_x': {'type': 'integer', 'default': 1, 'description': 'X-binning'},
                'binning_y': {'type': 'integer', 'default': 1, 'description': 'Y-binning'},
                'limit': {'type': 'integer', 'default': 20, 'maximum': 100, 'description': 'Maximum number of results'},
            },
            'required': ['ccd_temp', 'instrument', 'naxis1', 'naxis2'],
        }
    },
    responses=JSON_OBJECT_RESPONSE,
    tags=['Dark Finder'],
)
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def dark_finder_search(request):
    """
    Find matching dark (default) or bias frames based on camera parameters.
    ``frame_type='bias'`` ignores the exposure time; darks require it.
    Uses INSTRUMENT_ALIASES for instrument name normalization.
    """
    try:
        data = request.data if hasattr(request, 'data') else {}

        frame_type = str(data.get('frame_type') or 'dark').strip().lower()
        type_code = {'dark': 'DA', 'bias': 'BI'}.get(frame_type)
        if type_code is None:
            return Response({'error': "frame_type must be 'dark' or 'bias'"}, status=400)

        # Required parameters
        exptime = float(data.get('exptime') or 0)
        if frame_type == 'dark' and exptime <= 0:
            return Response({'error': 'exptime is required for darks'}, status=400)
        ccd_temp = float(data.get('ccd_temp', -999))
        instrument = str(data.get('instrument', '')).strip()
        naxis1 = int(data.get('naxis1', 0))
        naxis2 = int(data.get('naxis2', 0))
        
        # Optional parameters with defaults
        exptime_tolerance = float(data.get('exptime_tolerance', 0))
        temp_tolerance = float(data.get('temp_tolerance', 2))
        gain = float(data.get('gain', -1)) if data.get('gain') is not None else -1
        egain = float(data.get('egain', -1)) if data.get('egain') is not None else -1
        pedestal = int(data.get('pedestal', -1)) if data.get('pedestal') is not None else -1
        offset = int(data.get('offset', -1)) if data.get('offset') is not None else -1
        binning_x = int(data.get('binning_x', 1))
        binning_y = int(data.get('binning_y', 1))
        limit = min(int(data.get('limit', 20)), 100)  # Max 100
        
        # Normalize instrument using INSTRUMENT_ALIASES
        normalized_instrument = normalize_alias(instrument, INSTRUMENT_ALIASES)
        
        # Build query for dark / bias frames (using effective exposure type)
        queryset = annotate_effective_exposure_type(
            DataFile.objects.filter(observation_run__is_public=True).exclude(quality_flag__in=BAD_QUALITY_FLAGS)
        ).filter(annotated_effective_exposure_type=type_code)
        
        # Find all possible instrument variants (alias keys are stored lowercased,
        # DataFile.instrument holds the raw INSTRUME header value, e.g. 'QHY600M')
        possible_instruments = {normalized_instrument, instrument}
        for key, value in INSTRUMENT_ALIASES.items():
            if value == normalized_instrument:
                possible_instruments.add(key)

        # Filter by instrument (canonical name, plus every raw variant for files not yet normalized)
        instrument_q = Q(instrument_normalized=normalized_instrument)
        for name in possible_instruments:
            if name:
                instrument_q |= Q(instrument__iexact=name)
        queryset = queryset.filter(instrument_q)
        
        # Filter by exposure time with tolerance (darks only)
        if frame_type == 'dark':
            if exptime_tolerance > 0:
                queryset = queryset.filter(
                    exptime__gte=exptime - exptime_tolerance,
                    exptime__lte=exptime + exptime_tolerance
                )
            else:
                queryset = queryset.filter(exptime=exptime)
        
        # Filter by CCD temperature with tolerance
        queryset = queryset.filter(
            ccd_temp__gte=ccd_temp - temp_tolerance,
            ccd_temp__lte=ccd_temp + temp_tolerance
        )
        
        # Filter by image dimensions
        queryset = queryset.filter(naxis1=naxis1, naxis2=naxis2)
        
        # Filter by binning
        queryset = queryset.filter(binning_x=binning_x, binning_y=binning_y)
        
        # Optional filters
        if gain > 0:
            queryset = queryset.filter(gain=gain)
        if egain > 0:
            queryset = queryset.filter(egain=egain)
        if pedestal > 0:
            queryset = queryset.filter(pedestal=pedestal)
        if offset > 0:
            queryset = queryset.filter(offset=offset)
        
        # Order by newest first (highest HJD)
        queryset = queryset.order_by('-hjd')[:limit]
        
        # Serialize results
        results = []
        for df in queryset:
            results.append({
                'id': df.pk,
                'frame_type': frame_type,
                'filename': Path(df.datafile).name,
                'observation_run': df.observation_run.name if df.observation_run else None,
                'observation_run_id': df.observation_run.pk if df.observation_run else None,
                'obs_date': df.obs_date,
                'hjd': df.hjd,
                'exptime': df.exptime,
                'ccd_temp': df.ccd_temp,
                'instrument': df.instrument,
                'gain': df.gain,
                'egain': df.egain,
                'pedestal': df.pedestal,
                'offset': df.offset,
                'binning_x': df.binning_x,
                'binning_y': df.binning_y,
                'file_size': df.file_size,
            })
        
        return Response({'results': results, 'count': len(results), 'frame_type': frame_type})
        
    except Exception as e:
        logger.exception("dark_finder_search failed: %s", e)
        return Response({'error': 'Search failed'}, status=400)


@extend_schema(
    summary='Parse FITS header from uploaded file',
    request={
        'multipart/form-data': {
            'type': 'object',
            'properties': {
                'file': {'type': 'string', 'format': 'binary', 'description': 'FITS file'},
            },
        }
    },
    responses=JSON_OBJECT_RESPONSE,
    tags=['Dark Finder'],
)
@api_view(['POST'])
@parser_classes([MultiPartParser, FormParser])
@permission_classes([IsAuthenticated])
def parse_fits_header(request):
    """
    Parse FITS header from uploaded file and extract camera parameters.
    Security: Only reads header (first ~30KB), does not store file.
    """
    MAX_FILE_SIZE = 100 * 1024 * 1024  # 100MB (increased for larger FITS files)
    # FITS headers are 2880 bytes per block, read at least 3 blocks (8640 bytes) to be safe
    MAX_HEADER_SIZE = 3 * 2880  # 8640 bytes
    
    tmp_path = None
    try:
        if 'file' not in request.FILES:
            return Response({'error': 'No file provided'}, status=400)
        
        uploaded_file = request.FILES['file']
        
        # Check file size
        if uploaded_file.size > MAX_FILE_SIZE:
            return Response({'error': f'File too large (max {MAX_FILE_SIZE} bytes)'}, status=400)
        
        # Read only the FITS header portion (2880-byte blocks), not the full file
        uploaded_file.seek(0)
        read_size = min(uploaded_file.size, MAX_HEADER_SIZE)
        file_bytes = uploaded_file.read(read_size)
        
        if len(file_bytes) < 80:  # Minimum FITS header card size
            return Response({'error': 'File too small or invalid'}, status=400)
        
        # Validate FITS signature (first 8 bytes should be "SIMPLE  " or "SIMPLE=T")
        if not (file_bytes.startswith(b'SIMPLE  ') or file_bytes.startswith(b'SIMPLE=T')):
            # Try to decode first bytes for better error message
            try:
                first_bytes = file_bytes[:80].decode('ascii', errors='replace')
            except Exception:
                first_bytes = 'binary data'
            return Response({
                'error': f'Invalid FITS file signature. First bytes: {first_bytes[:20]}...'
            }, status=400)
        
        header = None
        # Try to use BytesIO first (more efficient, no temp file)
        try:
            file_obj = BytesIO(file_bytes)
            # Read header directly from BytesIO
            header = fits.getheader(file_obj, 0, ignore_missing_simple=True)
            logger.debug("Successfully read FITS header using BytesIO")
        except Exception as bytesio_error:
            # Fallback to temporary file if BytesIO doesn't work
            logger.warning("BytesIO approach failed, using temp file: %s", bytesio_error)
            with tempfile.NamedTemporaryFile(delete=False, suffix='.fits', mode='wb') as tmp_file:
                tmp_file.write(file_bytes)
                tmp_path = tmp_file.name
            
            try:
                # Read header from temp file
                header = fits.getheader(tmp_path, 0, ignore_missing_simple=True)
                logger.debug("Successfully read FITS header from temp file")
            except Exception as header_error:
                logger.exception("Failed to parse FITS header from temp file: %s", header_error)
                # Clean up temp file before returning error
                if tmp_path:
                    try:
                        os.unlink(tmp_path)
                    except Exception:
                        pass
                return Response({
                    'error': 'Failed to parse FITS header'
                }, status=400)
            finally:
                # Clean up temp file
                if tmp_path:
                    try:
                        os.unlink(tmp_path)
                    except Exception:
                        pass
        
        if header is None:
            return Response({
                'error': 'Failed to read FITS header: unknown error'
            }, status=400)
        
        try:
            # Extract parameters using existing function
            from obs_run.analyze_fits_header import (
                detect_instruments,
                disambiguate_instrument,
                extract_fits_header_info,
            )
            header_data = extract_fits_header_info(header)
            
            # Detect all possible instruments from chip parameters (primary method)
            possible_instruments = detect_instruments(
                header_data.get('naxis1', -1),
                header_data.get('naxis2', -1),
                header_data.get('pixel_size', -1),
                header_data.get('binning_x', 1),
                header_data.get('binning_y', 1),
            )

            header_instr = header_data.get('instrument', '') or ''
            
            # Determine final instrument
            detected_instrument = None
            if len(possible_instruments) == 1:
                # Single match from parameters - use it
                detected_instrument = possible_instruments[0]
            elif len(possible_instruments) > 1:
                # Multiple matches - try to disambiguate using header instrument
                disambiguated = disambiguate_instrument(possible_instruments, header_instr)
                if disambiguated:
                    detected_instrument = disambiguated
                elif header_instr:
                    # If disambiguation fails but header has instrument, use header
                    detected_instrument = header_instr
                else:
                    # No header instrument and multiple matches - use first match
                    detected_instrument = possible_instruments[0]
            elif header_instr:
                # No match from parameters, but header has instrument - use header
                detected_instrument = header_instr
            # else: no instrument detected and no header instrument - leave empty
            
            # Return in same format as dark_finder_search request
            result = {
                'exptime': header_data.get('exptime', -1),
                'ccd_temp': header_data.get('ccd_temp', -999),
                'instrument': detected_instrument or '',  # Detected/recognized instrument
                'header_instrument': header_instr,  # Original instrument from FITS header
                'naxis1': int(header_data.get('naxis1', 0)),
                'naxis2': int(header_data.get('naxis2', 0)),
                'gain': header_data.get('gain', -1),
                'egain': header_data.get('egain', -1),
                'pedestal': header_data.get('pedestal', -1),
                'offset': header_data.get('offset', -1),
                'binning_x': header_data.get('binning_x', 1),
                'binning_y': header_data.get('binning_y', 1),
                'pixel_size': header_data.get('pixel_size', -1),
            }
            
            return Response(result)
            
        except Exception as extract_error:
            logger.exception("Failed to extract header info: %s", extract_error)
            return Response({
                'error': 'Failed to extract header information'
            }, status=400)
                
    except Exception as e:
        logger.exception("parse_fits_header failed: %s", e)
        return Response({
            'error': 'Upload failed'
        }, status=400)


@extend_schema(
    summary='Get list of available instruments',
    tags=['Dark Finder'],
    responses=JSON_OBJECT_RESPONSE,
)
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_instruments(request):
    """
    Get list of unique instrument names from DataFile, normalized via INSTRUMENT_ALIASES.
    """
    try:
        # Get all unique, non-empty instrument values
        instruments_raw = DataFile.objects.exclude(
            instrument__isnull=True
        ).exclude(
            instrument=''
        ).values_list('instrument', 'instrument_normalized').distinct()
        
        # Prefer the geometry-resolved canonical name; deduplicate
        instruments_normalized = set()
        for inst, canonical in instruments_raw:
            instruments_normalized.add(canonical or normalize_alias(inst, INSTRUMENT_ALIASES))
        
        # Sort alphabetically
        instruments_sorted = sorted(instruments_normalized)
        
        return Response({'instruments': instruments_sorted})
        
    except Exception as e:
        logger.exception("get_instruments failed: %s", e)
        return Response({'error': 'Failed to load instruments'}, status=400)


@extend_schema(
    summary='Get instrument catalog with dimensions',
    tags=['Dark Finder'],
    responses=JSON_OBJECT_RESPONSE,
)
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_instrument_catalog(request):
    """
    Get instrument catalog with pixel dimensions for auto-filling.
    Returns the same catalog used by detect_instrument().
    """
    try:
        # Use centralized instrument catalog from utils
        catalog = INSTRUMENT_CATALOG
        
        # Return simplified catalog for frontend
        catalog_simple = [
            {
                'name': item['name'],
                'width': item['w'],
                'height': item['h'],
                'pixel_size_um': item['px_um']
            }
            for item in catalog
        ]
        
        return Response({'catalog': catalog_simple})
        
    except Exception as e:
        logger.exception("get_instrument_catalog failed: %s", e)
        return Response({'error': 'Failed to load instrument catalog'}, status=400)


def _get_run_for_aux_objects(request, pk: int) -> ObservationRun | None:
    try:
        return get_run_for_user_or_404(request.user, pk)
    except Http404:
        return None


@extend_schema(
    summary='SIMBAD auxiliary objects for observation run',
    description=(
        'Return cached auxiliary objects in the field or compute them on demand. '
        'Use ?refresh=1 to force a new SIMBAD lookup.'
    ),
    tags=['Runs'],
    parameters=[
        OpenApiParameter('pk', int, OpenApiParameter.PATH),
        OpenApiParameter('refresh', bool, OpenApiParameter.QUERY, description='Force recompute'),
    ],
    responses=JSON_OBJECT_RESPONSE,
)
@api_view(['GET'])
def get_run_aux_objects(request, pk):
    from obs_run.aux_objects import (
        build_aux_objects_payload,
        compute_aux_objects,
        pending_is_stale,
        save_aux_objects_result,
    )

    run = _get_run_for_aux_objects(request, pk)
    if run is None:
        return Response({'detail': 'Not found'}, status=404)

    if not run.photometry:
        return Response({'detail': 'Auxiliary objects are only available for photometry runs'}, status=400)

    force = str(request.query_params.get('refresh', '')).lower() in ('1', 'true', 'yes')

    if (
        not force
        and run.aux_objects_status == ObservationRun.AUX_STATUS_READY
        and run.aux_objects_computed_at
    ):
        return Response(build_aux_objects_payload(run))

    if run.aux_objects_status == ObservationRun.AUX_STATUS_PENDING and not pending_is_stale(run):
        return Response(build_aux_objects_payload(run))

    if getattr(settings, 'AUX_OBJECTS_ENABLED', False):
        from obs_run.tasks import enqueue_aux_objects_for_run
        enqueued = enqueue_aux_objects_for_run(run.pk, force=force)
        if enqueued:
            run.refresh_from_db()
            return Response(build_aux_objects_payload(run))

    with transaction.atomic():
        run = ObservationRun.objects.select_for_update().get(pk=pk)
        if (
            not force
            and run.aux_objects_status == ObservationRun.AUX_STATUS_READY
            and run.aux_objects_computed_at
        ):
            return Response(build_aux_objects_payload(run))
        if run.aux_objects_status == ObservationRun.AUX_STATUS_PENDING and not pending_is_stale(run):
            return Response(build_aux_objects_payload(run))

        from obs_run.aux_objects import mark_aux_objects_pending
        mark_aux_objects_pending(run)

    try:
        result = compute_aux_objects(run)
        save_aux_objects_result(
            run,
            objects=result['objects'],
            meta=result['meta'],
            status=ObservationRun.AUX_STATUS_READY,
        )
        run.refresh_from_db()
        return Response(build_aux_objects_payload(run))
    except Exception as exc:
        logger.exception('aux objects compute failed for run %s: %s', pk, exc)
        save_aux_objects_result(
            run,
            objects=[],
            meta={},
            status=ObservationRun.AUX_STATUS_ERROR,
            error=str(exc),
        )
        run.refresh_from_db()
        payload = build_aux_objects_payload(run)
        return Response(payload, status=400)

