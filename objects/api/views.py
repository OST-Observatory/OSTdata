from typing import Any, cast

from astropy.coordinates import SkyCoord
from django.db import models
from django.db.models import Count, Q, QuerySet, Sum
from django.shortcuts import get_object_or_404
from django.utils.http import http_date
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.filters import OrderingFilter
from rest_framework.generics import GenericAPIView
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated, IsAuthenticatedOrReadOnly
from rest_framework.request import Request
from rest_framework.response import Response

from objects.models import Identifier, Object
from objects.search import (
    IDENTIFIER_LOOKUP,
    IDENTIFIER_PREFETCH,
    annotate_object_name_nospace,
    build_object_search_q,
    normalize_search_term,
)
from obs_run.api.serializers import DataFileSerializer, RunSerializer
from ostdata.custom_permissions import (
    get_allowed_run_objects_to_view_for_user,
    get_allowed_runs_to_view_for_user,
    get_object_for_user_or_404,
)
from utilities import get_effective_exposure_type_filter

from .filter import ObjectFilter
from .serializers import ObjectListSerializer

# ===============================================================
#   OBJECTS
# ===============================================================

# PATCH fields on Object -> ACL codename(s) required (superuser bypasses)
OBJECT_PATCH_FIELD_PERMS = {
    'acl_object_detail_edit_basic': frozenset({'object_type', 'photometry', 'spectroscopy'}),
    'acl_object_detail_edit_notes': frozenset({'note'}),
    'acl_object_detail_edit_tags': frozenset({'tag_ids'}),
    'acl_object_admin_edit': frozenset({
        'name', 'is_public', 'ra', 'dec', 'first_hjd', 'is_main', 'simbad_resolved',
    }),
}
_OBJECT_PATCH_KNOWN_FIELDS = frozenset().union(*OBJECT_PATCH_FIELD_PERMS.values())


def _perms_required_for_object_patch(data_keys):
    keys = set(data_keys)
    required = set()
    for perm, fields in OBJECT_PATCH_FIELD_PERMS.items():
        if keys & fields:
            required.add(perm)
    if keys - _OBJECT_PATCH_KNOWN_FIELDS:
        required.add('acl_objects_edit')
    return required


class ObjectLookupMixin:
    """Typed object lookup for DRF viewsets (avoids pyright Never on get_object())."""

    def _fetch_object(self) -> Object:
        view = cast(GenericAPIView, self)
        queryset = cast(
            QuerySet[Object],
            view.filter_queryset(view.get_queryset()),
        )
        lookup_url_kwarg = view.lookup_url_kwarg or view.lookup_field
        filter_kwargs = {view.lookup_field: view.kwargs[lookup_url_kwarg]}
        obj = get_object_or_404(queryset, **filter_kwargs)
        view.check_object_permissions(view.request, obj)
        return obj


class ObservationSummaryMixin:
    """Object lists: filters and spectrographs of the light frames of a whole page in two queries."""

    def get_serializer(self, *args, **kwargs):
        if kwargs.get('many') and args:
            from obs_run.filter_summary import objects_observation_summary
            objects = list(args[0])
            context = kwargs.setdefault('context', self.get_serializer_context())
            context['object_observations'] = objects_observation_summary([obj.pk for obj in objects])
            args = (objects, *args[1:])
        return super().get_serializer(*args, **kwargs)


class StandardResultsSetPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = 'limit'
    max_page_size = 100

    def get_page_size(self, request):
        if self.page_size_query_param:
            try:
                page_size = int(request.query_params[self.page_size_query_param])
                if page_size == -1:
                    return 10000  # Use a large number instead of None
                return min(page_size, self.max_page_size)
            except (KeyError, ValueError):
                pass
        return self.page_size

    def paginate_queryset(self, queryset, request, view=None):
        return super().paginate_queryset(queryset, request, view)

    def get_paginated_response(self, data):
        return super().get_paginated_response(data)

class ObjectViewSet(ObservationSummaryMixin, ObjectLookupMixin, viewsets.ModelViewSet):
    """
        Returns a list of all objects in the database
    """

    queryset = Object.objects.all()
    serializer_class = ObjectListSerializer
    pagination_class = StandardResultsSetPagination
    permission_classes = [IsAuthenticatedOrReadOnly]
    request: Request

    filter_backends = (DjangoFilterBackend, OrderingFilter)
    filterset_class = ObjectFilter
    ordering_fields = ['name', 'object_type', 'ra', 'dec']
    ordering = ['name']  # default ordering

    def _has(self, user, codename: str) -> bool:
        try:
            return bool(user and (user.is_superuser or user.has_perm(f'users.{codename}')))
        except Exception:
            return False

    def _check_object_patch_permissions(self, user, data) -> bool:
        if not user or not getattr(user, 'is_authenticated', False):
            return False
        if getattr(user, 'is_superuser', False):
            return True
        for perm in _perms_required_for_object_patch(data.keys()):
            if not self._has(user, perm):
                return False
        return True

    def get_queryset(self):
        queryset = self.queryset.all().prefetch_related('tags', 'observation_run', 'datafiles')
        ordering_param = (self.request.query_params.get('ordering') or '').strip()

        # Handle last_modified sorting using history
        if ordering_param == 'last_modified':
            queryset = queryset.annotate(
                last_modified=models.Subquery(
                    Object.history.filter(
                        id=models.OuterRef('id')
                    ).order_by('-history_date').values('history_date')[:1]
                )
            ).order_by('last_modified')
        elif ordering_param == '-last_modified':
            queryset = queryset.annotate(
                last_modified=models.Subquery(
                    Object.history.filter(
                        id=models.OuterRef('id')
                    ).order_by('-history_date').values('history_date')[:1]
                )
            ).order_by('-last_modified')

        from ostdata.custom_permissions import get_allowed_objects_to_view_for_user
        return get_allowed_objects_to_view_for_user(queryset, self.request.user)

    @extend_schema(
        summary='List objects',
        description='Paginated list of objects with filters and ordering.',
        parameters=[
            OpenApiParameter('page', int, OpenApiParameter.QUERY),
            OpenApiParameter('limit', int, OpenApiParameter.QUERY),
            OpenApiParameter('ordering', str, OpenApiParameter.QUERY),
            OpenApiParameter('object_type', str, OpenApiParameter.QUERY),
            OpenApiParameter('photometry', bool, OpenApiParameter.QUERY),
            OpenApiParameter('spectroscopy', bool, OpenApiParameter.QUERY),
        ],
    )
    def list(self, request, *args, **kwargs):
        # Validate 'ordering' param explicitly to avoid invalid field errors
        ordering_param = (request.query_params.get('ordering') or '').strip()
        if ordering_param:
            field = ordering_param.lstrip('-')
            allowed = set(self.ordering_fields or [])
            if field not in allowed and field not in ('last_modified',):
                return Response({'detail': f'Invalid ordering: {field}'}, status=400)
        # Conditional GET headers (ETag/Last-Modified) for the list
        try:
            from django.db.models import Max

            from objects.models import Object as ObjectModel
            latest_hist = ObjectModel.history.aggregate(m=Max('history_date'))['m']
            # Compute queryset and count for signature (after filters)
            queryset = self.filter_queryset(self.get_queryset())
            count = queryset.count()
            sig = f"objects:{count}:{str(latest_hist)}:{hash(request.META.get('QUERY_STRING',''))}"
            etag = f"W/\"{abs(hash(sig))}\""
            if request.META.get('HTTP_IF_NONE_MATCH') == etag:
                return Response(status=304)
        except Exception:
            etag = None
            latest_hist = None
            queryset = None
        # Let DRF handle pagination/serialization
        response = super().list(request, *args, **kwargs)
        try:
            if etag:
                response['ETag'] = etag
            if latest_hist:
                response['Last-Modified'] = http_date(int(latest_hist.timestamp()))
            if request.user.is_anonymous:
                response['Cache-Control'] = 'public, max-age=60'
        except Exception:
            pass
        return response
    def get_permissions(self):
        # Use authenticated-or-readonly; enforce ACL in handlers for unsafe ops
        return [IsAuthenticatedOrReadOnly()]

    def create(self, request, *args, **kwargs):
        if not self._has(request.user, 'acl_objects_edit'):
            return Response({'detail': 'Forbidden'}, status=status.HTTP_403_FORBIDDEN)
        return super().create(request, *args, **kwargs)

    def perform_create(self, serializer):
        from ostdata.history_reason import REASON_API_OBJECT_CREATE, apply_history_reason
        serializer.save()
        instance = serializer.instance
        instance.exclude_from_orphan_cleanup = True
        instance.save(update_fields=['exclude_from_orphan_cleanup'])
        apply_history_reason(instance, REASON_API_OBJECT_CREATE)

    def update(self, request, *args, **kwargs):
        instance = self._fetch_object()
        serializer = ObjectListSerializer(
            instance,
            data=request.data,
            context=self.get_serializer_context(),
        )
        serializer.is_valid()
        if serializer.errors:
            raise ValidationError(serializer.errors)
        if not self._check_object_patch_permissions(request.user, serializer.validated_data):
            return Response({'detail': 'Forbidden'}, status=status.HTTP_403_FORBIDDEN)
        
        # Track changes and set override flags
        from obs_run.utils import check_and_set_override, get_override_field_name
        override_fields = []
        fields_to_check = ['name', 'is_public', 'ra', 'dec', 'first_hjd', 
                          'is_main', 'photometry', 'spectroscopy', 
                          'simbad_resolved', 'object_type', 'note']
        
        validated = cast(dict[str, Any], serializer.validated_data)
        for field_name in fields_to_check:
            if field_name in validated:
                old_value = getattr(instance, field_name, None)
                new_value = validated[field_name]
                if check_and_set_override(instance, field_name, new_value, old_value):
                    override_fields.append(get_override_field_name(field_name))
        
        serializer.save()

        if override_fields:
            instance.save(update_fields=override_fields)

        from ostdata.history_reason import REASON_API_OBJECT_PATCH, apply_history_reason
        apply_history_reason(instance, REASON_API_OBJECT_PATCH)

        return Response(serializer.data)

    def partial_update(self, request, *args, **kwargs):
        instance = self._fetch_object()
        serializer = ObjectListSerializer(
            instance,
            data=request.data,
            partial=True,
            context=self.get_serializer_context(),
        )
        serializer.is_valid()
        if serializer.errors:
            raise ValidationError(serializer.errors)
        if not self._check_object_patch_permissions(request.user, serializer.validated_data):
            return Response({'detail': 'Forbidden'}, status=status.HTTP_403_FORBIDDEN)
        
        # Track changes and set override flags
        from obs_run.utils import check_and_set_override, get_override_field_name
        override_fields = []
        fields_to_check = ['name', 'is_public', 'ra', 'dec', 'first_hjd', 
                          'is_main', 'photometry', 'spectroscopy', 
                          'simbad_resolved', 'object_type', 'note']
        
        validated = cast(dict[str, Any], serializer.validated_data)
        for field_name in fields_to_check:
            if field_name in validated:
                old_value = getattr(instance, field_name, None)
                new_value = validated[field_name]
                if check_and_set_override(instance, field_name, new_value, old_value):
                    override_fields.append(get_override_field_name(field_name))
        
        # Capture old name before save (for propagating to DataFiles)
        old_name = instance.name
        name_changed = 'name' in validated and validated['name'] != old_name

        serializer.save()

        # Save override flags if any were set
        if override_fields:
            instance.save(update_fields=override_fields)

        # When object name changes, update main_target on all associated DataFiles
        if name_changed:
            from utilities import propagate_object_name_to_datafiles
            propagate_object_name_to_datafiles(instance)

        from ostdata.history_reason import REASON_API_OBJECT_PATCH, apply_history_reason
        apply_history_reason(instance, REASON_API_OBJECT_PATCH)

        return Response(serializer.data)

    def destroy(self, request, *args, **kwargs):
        if not self._has(request.user, 'acl_objects_delete'):
            return Response({'detail': 'Forbidden'}, status=status.HTTP_403_FORBIDDEN)
        return super().destroy(request, *args, **kwargs)

    @action(detail=False, methods=['POST'], permission_classes=[IsAuthenticated])
    def merge(self, request):
        """Merge multiple objects into a target object.
        Body: { target_id: int, source_ids: [int], combine_tags: bool }
        - Moves datafiles, observation_run links, tags, identifiers to target
        - Deletes source objects
        """
        # ACL
        if not self._has(request.user, 'acl_objects_merge'):
            return Response({'detail': 'Forbidden'}, status=status.HTTP_403_FORBIDDEN)
        payload = request.data if hasattr(request, 'data') else {}
        try:
            raw_target = payload.get('target_id')
            if raw_target is None:
                raise ValueError('target_id required')
            target_id = int(raw_target)
        except Exception:
            return Response({'detail': 'target_id required'}, status=400)
        src_ids = payload.get('source_ids') or []
        try:
            src_ids = [int(x) for x in src_ids if str(x).strip().isdigit()]
        except Exception:
            src_ids = []
        src_ids = [i for i in src_ids if i != target_id]
        if not src_ids:
            return Response({'merged': 0, 'moved_datafiles': 0, 'moved_runs': 0, 'moved_identifiers': 0, 'moved_tags': 0}, status=200)
        try:
            target = Object.objects.get(pk=target_id)
        except Object.DoesNotExist:
            return Response({'detail': 'target not found'}, status=404)
        combine_tags = bool(payload.get('combine_tags', True))

        moved_df = 0
        moved_runs = 0
        moved_ids = 0
        moved_tags = 0
        removed = 0

        for sid in src_ids:
            try:
                src = Object.objects.get(pk=sid)
            except Object.DoesNotExist:
                continue
            # DataFiles
            try:
                for df in src.datafiles.all().only('pk'):
                    target.datafiles.add(df)
                    moved_df += 1
            except Exception:
                pass
            # Observation runs
            try:
                for run in src.observation_run.all().only('pk'):
                    target.observation_run.add(run)
                    moved_runs += 1
            except Exception:
                pass
            # Identifiers
            try:
                count = Identifier.objects.filter(obj_id=src.pk).update(obj=target)
                moved_ids += int(count or 0)
            except Exception:
                pass
            # Tags
            if combine_tags:
                try:
                    for tag in src.tags.all().only('pk'):
                        target.tags.add(tag)
                        moved_tags += 1
                except Exception:
                    pass
            try:
                src.delete()
                removed += 1
            except Exception:
                pass
        try:
            target.save()
        except Exception:
            pass
        return Response({
            'merged': removed,
            'moved_datafiles': moved_df,
            'moved_runs': moved_runs,
            'moved_identifiers': moved_ids,
            'moved_tags': moved_tags
        }, status=200)

class getObjectRunViewSet(viewsets.ModelViewSet):
    """
    A ViewSet to get all Observation runs associated with an Object
    """
    queryset = Object.objects.all()
    serializer_class = RunSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]

    def list(self, request, object_pk):
        try:
            obj = get_object_for_user_or_404(request.user, object_pk)
        except Exception:
            return Response({"detail": "Not found"}, status=404)
        # Annotate counts and totals to match RunListSerializer fields
        queryset = (
            obj.observation_run.all()
            .prefetch_related('tags')
            .annotate(
                n_fits=Count('datafile', filter=Q(datafile__file_type__exact='FITS')),
                n_img=Count('datafile', filter=Q(datafile__file_type__exact='JPG'))
                      + Count('datafile', filter=Q(datafile__file_type__exact='CR2'))
                      + Count('datafile', filter=Q(datafile__file_type__exact='TIFF')),
                n_ser=Count('datafile', filter=Q(datafile__file_type__exact='SER')),
                n_light=Count('datafile', filter=get_effective_exposure_type_filter('LI', 'datafile__')),
                n_flat=Count('datafile', filter=get_effective_exposure_type_filter('FL', 'datafile__')),
                n_dark=Count('datafile', filter=get_effective_exposure_type_filter('DA', 'datafile__')),
                expo_time=Sum('datafile__exptime', filter=Q(datafile__exptime__gt=0)),
                n_datafiles=Count('datafile'),
            )
        )
        runs = list(get_allowed_runs_to_view_for_user(queryset, request.user))
        # Instruments and filters of all runs in one query each (instead of one per run)
        from obs_run.api.serializers import runs_instruments
        from obs_run.filter_summary import runs_filter_summary
        run_ids = [run.pk for run in runs]
        context = {'request': request, 'run_instruments': runs_instruments(run_ids),
                   'run_filters': runs_filter_summary(run_ids)}
        serializer = RunSerializer(runs, many=True, context=context)
        return Response(serializer.data)


class getObjectDatafileViewSet(viewsets.ModelViewSet):
    """
    A ViewSet to get all data files associated with an Object
    """
    queryset = Object.objects.all()
    serializer_class = DataFileSerializer
    permission_classes = [IsAuthenticatedOrReadOnly]

    def list(self, request, object_pk):
        try:
            obj = get_object_for_user_or_404(request.user, object_pk)
        except Exception:
            return Response({"detail": "Not found"}, status=404)
        queryset = get_allowed_run_objects_to_view_for_user(
            obj.datafiles.select_related('observation_run')
            .prefetch_related('object_set', 'tags').all(),
            request.user,
        )
        # Optional server-side binning filter from FITS headers
        binning = request.query_params.get('binning')
        if binning:
            try:
                target = str(binning).strip().lower()
                ids = []
                for df in queryset.only('pk'):
                    try:
                        header = df.get_fits_header()
                        bx = header.get('XBINNING') or header.get('XBIN') or header.get('BINX')
                        by = header.get('YBINNING') or header.get('YBIN') or header.get('BINY')
                        if (bx is None or by is None) and header.get('BINNING'):
                            import re
                            parts = [p for p in re.split(r"[^0-9]+", str(header.get('BINNING'))) if p]
                            if len(parts) >= 2:
                                bx = parts[0]
                                by = parts[1]
                        bx = int(str(bx)) if bx is not None else 1
                        by = int(str(by)) if by is not None else 1
                        val = f"{bx}x{by}".lower()
                        if val == target:
                            ids.append(df.pk)
                    except Exception:
                        continue
                queryset = queryset.filter(pk__in=ids)
            except Exception:
                pass
        serializer = DataFileSerializer(queryset, many=True)
        return Response(serializer.data)

class VuetifyDataTablePagination(PageNumberPagination):
    """
    Custom pagination class specifically designed for v-data-table
    """
    page_size = 10
    page_size_query_param = 'limit'
    max_page_size = 1000

    def get_page_size(self, request):
        if self.page_size_query_param:
            try:
                page_size = int(request.query_params[self.page_size_query_param])
                if page_size == -1:  # Handle "All" option
                    return 10000  # Return a large number to get all items
                return min(page_size, self.max_page_size)
            except (KeyError, ValueError):
                pass
        return self.page_size

    def paginate_queryset(self, queryset, request, view=None):
        self.page_size = self.get_page_size(request)
        return super().paginate_queryset(queryset, request, view)

    def get_paginated_response(self, data):
        return Response({
            'items': data,
            'total': self.page.paginator.count,
            'page': self.page.number,
            'pageCount': self.page.paginator.num_pages,
            'itemsPerPage': self.page_size
        })

class ObjectVuetifyViewSet(ObservationSummaryMixin, ObjectLookupMixin, viewsets.ModelViewSet):
    """
    ViewSet specifically designed for v-data-table integration
    """
    queryset = Object.objects.all()
    serializer_class = ObjectListSerializer
    pagination_class = VuetifyDataTablePagination
    filter_backends = (DjangoFilterBackend, OrderingFilter)
    filterset_class = ObjectFilter
    ordering_fields = ['name', 'object_type', 'ra', 'dec']
    ordering = ['name']
    permission_classes = [IsAuthenticatedOrReadOnly]
    request: Request

    def _has(self, user, codename: str) -> bool:
        try:
            return bool(user and (user.is_superuser or user.has_perm(f'users.{codename}')))
        except Exception:
            return False

    def get_queryset(self):
        queryset = self.queryset.all().prefetch_related('tags', 'observation_run', 'datafiles')
        
        # Handle search parameter (object name + identifier aliases)
        search = self.request.query_params.get('search', None)
        if search:
            s = normalize_search_term(str(search))
            if s:
                try:
                    queryset = annotate_object_name_nospace(queryset)
                    queryset = queryset.filter(build_object_search_q(s))
                    queryset = queryset.prefetch_related(IDENTIFIER_PREFETCH)
                except Exception:
                    queryset = queryset.filter(
                        Q(name__icontains=s)
                        | Q(**{f'{IDENTIFIER_LOOKUP}__name__icontains': s})
                    ).distinct()
        
        # Handle object type filter
        object_type = self.request.query_params.get('object_type', None)
        if object_type:
            queryset = queryset.filter(object_type=object_type)
        
        # Handle observation flags (photometry/spectroscopy)
        def parse_bool(val):
            if val is None:
                return None
            s = str(val).strip().lower()
            if s in ('1', 'true', 'yes', 'on'):
                return True
            if s in ('0', 'false', 'no', 'off'):
                return False
            return None

        photometry = parse_bool(self.request.query_params.get('photometry', None))
        if photometry is not None:
            queryset = queryset.filter(photometry=photometry)

        spectroscopy = parse_bool(self.request.query_params.get('spectroscopy', None))
        if spectroscopy is not None:
            queryset = queryset.filter(spectroscopy=spectroscopy)

        # Handle observation run filter
        observation_run = self.request.query_params.get('observation_run', None)
        if observation_run:
            queryset = queryset.filter(observation_run__pk=observation_run)
        
        # Handle Lights count filter
        n_light_min = self.request.query_params.get('n_light_min', None)
        n_light_max = self.request.query_params.get('n_light_max', None)
        if n_light_min is not None or n_light_max is not None:
            queryset = queryset.annotate(
                num_li=Count('datafiles', filter=get_effective_exposure_type_filter('LI', 'datafiles__'))
            )
            try:
                if n_light_min is not None and str(n_light_min).strip() != '':
                    queryset = queryset.filter(num_li__gte=int(n_light_min))
                if n_light_max is not None and str(n_light_max).strip() != '':
                    queryset = queryset.filter(num_li__lte=int(n_light_max))
            except ValueError:
                pass
        
        # Handle coordinate filter using astropy
        ra = self.request.query_params.get('ra', None)
        dec = self.request.query_params.get('dec', None)
        radius = self.request.query_params.get('radius', None)
        if ra and dec and radius:
            try:
                target = SkyCoord(float(ra), float(dec), unit='deg')
                radius_arcsec = float(radius)
                filtered_ids = []
                for obj in queryset:
                    if obj.ra == -1 or obj.dec == -1:
                        continue
                    obj_coord = SkyCoord(obj.ra, obj.dec, unit='deg')
                    sep = target.separation(obj_coord)
                    if float(sep.arcsecond) <= radius_arcsec:  # type: ignore[arg-type]
                        filtered_ids.append(obj.pk)
                if filtered_ids:
                    queryset = queryset.filter(pk__in=filtered_ids)
                else:
                    queryset = queryset.none()
            except Exception:
                queryset = queryset.none()
        
        # Handle sorting
        sort_by = self.request.query_params.get('sortBy', None)
        sort_desc = self.request.query_params.get('sortDesc', 'false')
        
        if sort_by:
            # Remove any leading '-' as we handle the direction separately
            sort_field = sort_by.lstrip('-')
            if sort_desc.lower() == 'true' or sort_by.startswith('-'):
                sort_field = f'-{sort_field}'
            queryset = queryset.order_by(sort_field)
        
        # Public-only for anonymous; for authenticated without permission, hide private
        from ostdata.custom_permissions import get_allowed_objects_to_view_for_user
        queryset = get_allowed_objects_to_view_for_user(queryset, self.request.user)

        return queryset.distinct()  # Ensure we don't get duplicate objects

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        search = self.request.query_params.get('search')
        if search:
            ctx['search'] = normalize_search_term(str(search))
        return ctx

    @extend_schema(
        summary='List objects (Vuetify table optimized)',
        parameters=[
            OpenApiParameter('page', int, OpenApiParameter.QUERY),
            OpenApiParameter('limit', int, OpenApiParameter.QUERY),
            OpenApiParameter('sortBy', str, OpenApiParameter.QUERY),
            OpenApiParameter('sortDesc', bool, OpenApiParameter.QUERY),
            OpenApiParameter('search', str, OpenApiParameter.QUERY),
        ],
    )
    def list(self, request, *args, **kwargs):
        # Validate sortBy param
        sort_by = request.query_params.get('sortBy', None)
        if sort_by:
            field = str(sort_by).lstrip('-')
            allowed = set(self.ordering_fields or [])
            if field not in allowed:
                return Response({'detail': f'Invalid sortBy: {field}'}, status=400)
        queryset = self.get_queryset()
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            resp = self.get_paginated_response(serializer.data)
            try:
                if request.user.is_anonymous:
                    resp['Cache-Control'] = 'public, max-age=60'
            except Exception:
                pass
            return resp
        serializer = self.get_serializer(queryset, many=True)
        resp = Response(serializer.data)
        try:
            if request.user.is_anonymous:
                resp['Cache-Control'] = 'public, max-age=60'
        except Exception:
            pass
        return resp

    @extend_schema(summary='Retrieve object', description='Get an object by ID.')
    def retrieve(self, request, *args, **kwargs):
        """Detail with conditional GET headers."""
        instance = self._fetch_object()
        try:
            hist = instance.history.order_by('-history_date').values_list('history_date', flat=True).first()
        except Exception:
            hist = None
        sig = f"object:{instance.pk}:{str(hist)}"
        etag = f"W/\"{abs(hash(sig))}\""
        if request.META.get('HTTP_IF_NONE_MATCH') == etag:
            return Response(status=304)
        response = super().retrieve(request, *args, **kwargs)
        try:
            if etag:
                response['ETag'] = etag
            if hist:
                response['Last-Modified'] = http_date(int(hist.timestamp()))
        except Exception:
            pass
        return response
