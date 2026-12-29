from __future__ import annotations

from pathlib import Path
from typing import Optional

from django.core.exceptions import ObjectDoesNotExist
from django.db.models import Q
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework.serializers import (
    ModelSerializer,
    PrimaryKeyRelatedField,
    SerializerMethodField,
)

from objects.api.simple_serializers import ObjectSimpleSerializer
from obs_run.models import DataFile, ObservationRun
from obs_run.search import find_aux_object_search_match
from obs_run.utils import INSTRUMENT_ALIASES, TELESCOPE_ALIASES, normalize_alias
from tags.api.serializers import TagSerializer
from tags.models import Tag

# ===============================================================
#   OBSERVATION RUNS
# ===============================================================


# (RunListSerializer removed; unified into RunSerializer)

    # (legacy alias getters removed)


################################################################################


#   Camera names that do not identify a camera (not shown as photometry instrument)
_NO_CAMERA_NAMES = ('', '-', 'unknown')

#   Files before J2000 carry no usable observation time (start_time/end_time of a run)
_MIN_VALID_HJD = 2451545


def annotate_run_list_fields(queryset):
    """
    Annotate an ObservationRun queryset with everything RunSerializer would otherwise query per run:
    file counts and exposure sums (one GROUP BY), first/last observation date (subqueries) and the
    linked objects (prefetch). The serializer falls back to per-run queries without these annotations.

    Sums use Coalesce(…, 0.0): Sum() of no rows is NULL, which made the serializer load all files of
    the run to arrive at the same 0.0.
    """
    from django.db.models import Count, FloatField, OuterRef, Subquery, Sum, Value
    from django.db.models.functions import Coalesce

    from utilities import get_calibration_exposure_type_filter, get_effective_exposure_type_filter

    valid_files = DataFile.objects.filter(observation_run=OuterRef('pk'), hjd__gt=_MIN_VALID_HJD)
    return queryset.prefetch_related('tags', 'object_set').annotate(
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
        expo_time=Coalesce(
            Sum('datafile__exptime', filter=Q(datafile__exptime__gt=0)),
            Value(0.0), output_field=FloatField(),
        ),
        light_expo_time=Coalesce(
            Sum(
                'datafile__exptime',
                filter=Q(datafile__exptime__gt=0) & get_effective_exposure_type_filter('LI', 'datafile__')
            ),
            Value(0.0), output_field=FloatField(),
        ),
        n_datafiles=Count('datafile'),
        first_obs_date=Subquery(valid_files.order_by('hjd').values('obs_date')[:1]),
        last_obs_date=Subquery(valid_files.order_by('-hjd').values('obs_date')[:1]),
    )


def _run_time_string(obs_date) -> str:
    """ISO-8601 string of a file's obs_date for RunSerializer.start_time/end_time (None: no valid file)."""
    if obs_date is not None:
        try:
            if hasattr(obs_date, 'isoformat'):
                if timezone.is_naive(obs_date):
                    obs_date = timezone.make_aware(obs_date, timezone.get_current_timezone())
                return obs_date.isoformat()
            if isinstance(obs_date, str):
                return obs_date
        except Exception:
            pass
    return '2000-01-01T00:00:00Z'


def runs_instruments(run_ids):
    """
    Instruments of the light frames per run, with the same split as the run's photometry/spectroscopy
    flags (utilities.update_observation_run_photometry_spectroscopy): one query for all runs.

    Returns {run_id: {'photometry': [camera names], 'spectroscopy': [spectrograph codes]}}.
    """
    result = {run_id: {'photometry': set(), 'spectroscopy': set()} for run_id in run_ids}
    rows = (
        DataFile.objects.filter(observation_run_id__in=list(result), exposure_type='LI')
        .values_list('observation_run_id', 'spectrograph', 'instrument_normalized')
        .distinct()
    )
    for run_id, spectrograph, camera in rows:
        if spectrograph and spectrograph != 'N':
            result[run_id]['spectroscopy'].add(spectrograph)
        elif (camera or '').strip().lower() not in _NO_CAMERA_NAMES:
            result[run_id]['photometry'].add(camera)
    return {
        run_id: {kind: sorted(values) for kind, values in kinds.items()}
        for run_id, kinds in result.items()
    }


class RunSerializer(ModelSerializer):
    tags = SerializerMethodField()
    tag_ids = PrimaryKeyRelatedField(
        many=True,
        queryset=Tag.objects.all(),
        read_only=False,
        source='tags',
    )
    href = SerializerMethodField()
    reduction_status_display = SerializerMethodField()
    n_datafiles = SerializerMethodField()
    n_fits = SerializerMethodField()
    n_img = SerializerMethodField()
    n_ser = SerializerMethodField()
    # Exposure-type counts (robust fallback)
    n_light = SerializerMethodField()
    instruments = SerializerMethodField()
    filters = SerializerMethodField()
    spectra_summary = SerializerMethodField()
    overview = SerializerMethodField()
    calibration_only = SerializerMethodField()
    n_flat = SerializerMethodField()
    n_dark = SerializerMethodField()
    expo_time = SerializerMethodField()
    light_expo_time = SerializerMethodField()
    start_time = SerializerMethodField()
    end_time = SerializerMethodField()
    objects = SerializerMethodField()
    search_match_via_aux = SerializerMethodField()
    # ObservationRun.added_by was removed; keep API key for compatibility (always null).
    owner = SerializerMethodField()

    class Meta:
        model = ObservationRun
        fields = [
            'pk',
            'name',
            'reduction_status',
            'reduction_status_display',
            'note',
            'photometry',
            'spectroscopy',
            'instruments',
            'filters',
            'spectra_summary',
            'overview',
            'calibration_only',
            'tags',
            'tag_ids',
            'href',
            'owner',
            'n_datafiles',
            'n_fits',
            'n_img',
            'n_ser',
            'n_light',
            'n_flat',
            'n_dark',
            'expo_time',
            'light_expo_time',
            'start_time',
            'end_time',
            'objects',
            'search_match_via_aux',
            'mid_observation_jd',
            'is_public',
            # Override flags (read-only for normal users, editable for admins)
            'name_override',
            'is_public_override',
            'reduction_status_override',
            'photometry_override',
            'spectroscopy_override',
            'note_override',
            'mid_observation_jd_override',
        ]
        read_only_fields = ('pk', 'tags', 'reduction_status_display', 'owner')
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Make override flags read-only for non-admin users
        request = self.context.get('request')
        if request and not (request.user.is_superuser or request.user.has_perm('users.acl_runs_edit')):
            for field_name in ['name_override', 'is_public_override', 'reduction_status_override',
                             'photometry_override', 'spectroscopy_override', 'note_override',
                             'mid_observation_jd_override']:
                if field_name in self.fields:
                    self.fields[field_name].read_only = True

    @extend_schema_field(OpenApiTypes.STR)
    def get_owner(self, obj) -> Optional[str]:
        return None

    @extend_schema_field(OpenApiTypes.STR)
    def get_href(self, obj) -> str:
        # Return SPA route instead of Django reverse (legacy templates removed)
        return f"/observation-runs/{obj.pk}"

    @extend_schema_field(TagSerializer(many=True))
    def get_tags(self, obj) -> list:
        #   This has to be used instead of a through field, as otherwise
        #   PUT or PATCH requests fail!
        tags = TagSerializer(obj.tags, many=True).data
        return tags

    @extend_schema_field(OpenApiTypes.STR)
    def get_reduction_status_display(self, obj) -> str:
        return obj.get_reduction_status_display()

    def _get_annotated_or(self, obj, name, fallback_callable):
        try:
            v = getattr(obj, name, None)
            if isinstance(v, (int, float)) and v >= 0:
                return int(v)
        except Exception:
            pass
        try:
            return int(fallback_callable())
        except Exception:
            return 0

    @extend_schema_field(OpenApiTypes.INT)
    def get_n_datafiles(self, obj) -> int:
        return self._get_annotated_or(obj, 'n_datafiles', lambda: obj.datafile_set.count())

    @extend_schema_field(OpenApiTypes.INT)
    def get_n_fits(self, obj) -> int:
        return self._get_annotated_or(
            obj,
            'n_fits',
            lambda: obj.datafile_set.filter(file_type__exact='FITS').count(),
        )

    @extend_schema_field(OpenApiTypes.INT)
    def get_n_img(self, obj) -> int:
        return self._get_annotated_or(
            obj,
            'n_img',
            lambda: (
                obj.datafile_set.filter(file_type__exact='JPG').count()
                + obj.datafile_set.filter(file_type__exact='CR2').count()
                + obj.datafile_set.filter(file_type__exact='TIFF').count()
            ),
        )

    @extend_schema_field(OpenApiTypes.INT)
    def get_n_ser(self, obj) -> int:
        return self._get_annotated_or(
            obj,
            'n_ser',
            lambda: obj.datafile_set.filter(file_type__exact='SER').count(),
        )

    # Robust exposure-type counters (tolerant to variant values)
    def _count_exptype(self, obj, codes_or_prefixes):
        # Files of an effective exposure type (as the n_light/n_flat/n_dark annotations of
        # RunViewSet). The annotation is used whenever present, also when 0: falling back to the
        # header type there mixed two definitions (e.g. header flats that the classifier calls
        # lights counted as flats, so 'Other' showed 0 instead of the unknown files).
        ann_key = codes_or_prefixes.get('ann')
        value = getattr(obj, ann_key, None) if ann_key else None
        if isinstance(value, (int, float)):
            return int(value)
        try:
            from utilities import get_effective_exposure_type_filter
            q = Q()
            for code in codes_or_prefixes.get('codes', []):
                q |= get_effective_exposure_type_filter(code)
            return obj.datafile_set.filter(q).count()
        except Exception:
            return 0

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_instruments(self, obj) -> dict:
        # List views pass the instruments of the whole page (one query); else query this run
        page = self.context.get('run_instruments')
        if page is not None and obj.pk in page:
            return page[obj.pk]
        return runs_instruments([obj.pk])[obj.pk]

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_filters(self, obj) -> list:
        # Light frames per filter; list views pass the whole page (one query), else query this run
        page = self.context.get('run_filters')
        if page is not None and obj.pk in page:
            return page[obj.pk]
        from obs_run.filter_summary import runs_filter_summary
        return runs_filter_summary([obj.pk])[obj.pk]

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_spectra_summary(self, obj):
        """Spectra per spectrograph and camera (count, exposure time); detail view only."""
        view = self.context.get('view')
        if getattr(view, 'action', None) != 'retrieve':
            return None
        from obs_run.filter_summary import run_spectra_summary
        return run_spectra_summary(obj)

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_overview(self, obj):
        """Frames per exposure type, telescopes, cameras, airmass range; detail view only."""
        view = self.context.get('view')
        if getattr(view, 'action', None) != 'retrieve':
            return None
        from obs_run.run_overview import run_overview
        return run_overview(obj)

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_calibration_only(self, obj) -> bool:
        # Run with files, none of them a light, all of them calibration frames
        counts = [getattr(obj, name, None) for name in ('n_datafiles', 'n_light', 'n_calibration')]
        if any(value is None for value in counts):
            # Not annotated (run serialized outside RunViewSet): count directly
            from utilities import get_calibration_exposure_type_filter, get_effective_exposure_type_filter
            files = obj.datafile_set.all()
            counts = [
                files.count(),
                files.filter(get_effective_exposure_type_filter('LI')).count(),
                files.filter(get_calibration_exposure_type_filter()).count(),
            ]
        n_files, n_light, n_calibration = counts
        return n_files > 0 and n_light == 0 and n_calibration == n_files

    @extend_schema_field(OpenApiTypes.INT)
    def get_n_light(self, obj) -> int:
        return self._count_exptype(obj, {'ann': 'n_light', 'codes': ['LI']})

    @extend_schema_field(OpenApiTypes.INT)
    def get_n_flat(self, obj) -> int:
        return self._count_exptype(obj, {'ann': 'n_flat', 'codes': ['FL']})

    @extend_schema_field(OpenApiTypes.INT)
    def get_n_dark(self, obj) -> int:
        return self._count_exptype(obj, {'ann': 'n_dark', 'codes': ['DA']})

    # (legacy alias getters removed)

    @extend_schema_field(OpenApiTypes.NUMBER)
    def get_expo_time(self, obj) -> float:
        try:
            v = getattr(obj, 'expo_time', None)
            if isinstance(v, (int, float)) and v >= 0:
                return float(v)
        except Exception:
            pass
        data_files = obj.datafile_set.all()
        total_expo_time = 0.0
        for f in data_files:
            expo_time = getattr(f, 'exptime', 0) or 0
            if expo_time > 0:
                total_expo_time += float(expo_time)
        return total_expo_time

    @extend_schema_field(OpenApiTypes.NUMBER)
    def get_light_expo_time(self, obj) -> float:
        """Total exposure time of Light (LI) frames only."""
        try:
            v = getattr(obj, 'light_expo_time', None)
            if isinstance(v, (int, float)) and v >= 0:
                return float(v)
        except Exception:
            pass
        try:
            from utilities import annotate_effective_exposure_type
            total = 0.0
            light_files = annotate_effective_exposure_type(obj.datafile_set.all()).filter(
                annotated_effective_exposure_type='LI'
            )
            for f in light_files.only('exptime'):
                ex = getattr(f, 'exptime', 0) or 0
                if ex > 0:
                    total += float(ex)
            return total
        except Exception:
            return 0.0

    @extend_schema_field(OpenApiTypes.STR)
    def get_start_time(self, obj) -> str:
        # ISO-8601 timestamp of the earliest file; annotated by annotate_run_list_fields, else queried
        if hasattr(obj, 'first_obs_date'):
            return _run_time_string(obj.first_obs_date)
        return _run_time_string(
            obj.datafile_set.filter(hjd__gt=_MIN_VALID_HJD).order_by('hjd')
            .values_list('obs_date', flat=True).first()
        )

    @extend_schema_field(OpenApiTypes.STR)
    def get_end_time(self, obj) -> str:
        # ISO-8601 timestamp of the latest file; annotated by annotate_run_list_fields, else queried
        if hasattr(obj, 'last_obs_date'):
            return _run_time_string(obj.last_obs_date)
        return _run_time_string(
            obj.datafile_set.filter(hjd__gt=_MIN_VALID_HJD).order_by('-hjd')
            .values_list('obs_date', flat=True).first()
        )

    @extend_schema_field(ObjectSimpleSerializer(many=True))
    def get_objects(self, obj) -> list:
        objects = ObjectSimpleSerializer(obj.object_set.all(), many=True).data
        return objects

    @extend_schema_field(OpenApiTypes.STR)
    def get_search_match_via_aux(self, obj) -> Optional[str]:
        aux_search = self.context.get('aux_object')
        if not aux_search:
            return None
        return find_aux_object_search_match(obj, aux_search)


################################################################################


class SimpleRunSerializer(ModelSerializer):
    """
   Basic serializer only returning the most basic information
   available for the ObservationRun object
   """

    href = SerializerMethodField()

    class Meta:
        model = ObservationRun
        fields = [
            'pk',
            'name',
            'href',
        ]
        read_only_fields = ('pk',)

    @extend_schema_field(OpenApiTypes.STR)
    def get_href(self, obj) -> str:
        # Return SPA route instead of Django reverse (legacy templates removed)
        return f"/observation-runs/{obj.pk}"


# ===============================================================
#   DATA FILE
# ===============================================================

class DataFileSerializer(ModelSerializer):
    tags = SerializerMethodField()
    exposure_type_display = SerializerMethodField()
    effective_exposure_type = SerializerMethodField()
    effective_exposure_type_display = SerializerMethodField()
    exposure_type_ml_display = SerializerMethodField()
    exposure_type_user_display = SerializerMethodField()
    binning = SerializerMethodField()
    spectrograph_suggestion = SerializerMethodField()
    tag_ids = PrimaryKeyRelatedField(
        many=True,
        queryset=Tag.objects.all(),
        read_only=False,
        source='tags',
    )
    file_name = SerializerMethodField()
    download_url = SerializerMethodField()
    observation_run_name = SerializerMethodField()
    object_ids = SerializerMethodField()
    main_object_id = SerializerMethodField()
    main_object_name = SerializerMethodField()
    ra_hms = SerializerMethodField()
    dec_dms = SerializerMethodField()
    ra_hms = SerializerMethodField()
    dec_dms = SerializerMethodField()

    class Meta:
        model = DataFile
        fields = [
            'pk',
            'observation_run',
            'observation_run_name',
            'spectrograph_suggestion',
            'ml_top_class',
            'spectrograph_ml',
            'quality_flag',
            'quality_flag_override',
            'saturated_fraction',
            'median_level',
            'file_name',
            'download_url',
            'file_type',
            'instrument',
            'instrument_normalized',
            'telescope',
            'binning',
            'image_filter',
            'filter_normalized',
            'exposure_type',
            'exposure_type_display',
            # Name rule (arc lamp names -> WA), ranks above header and classifier
            'exposure_type_rule',
            # Effective exposure type (priority-based)
            'effective_exposure_type',
            'effective_exposure_type_display',
            # ML-based exposure type classification
            'exposure_type_ml',
            'exposure_type_ml_display',
            'exposure_type_ml_confidence',
            'exposure_type_ml_abstained',
            # User-set exposure type
            'exposure_type_user',
            'exposure_type_user_display',
            'exposure_type_user_override',
            'tags',
            'tag_ids',
            # 'added_by',
            'content_hash',
            'file_size',
            'hjd',
            'obs_date',
            'exptime',
            'time_source',
            'time_error',
            'site_source',
            'naxis1',
            'naxis2',
            'main_target',
            'header_target_name',
            'object_ids',
            'main_object_id',
            'main_object_name',
            'ra',
            'dec',
            'ra_hms',
            'dec_dms',
            'status_parameters',
            'spectrograph',
            'spectrograph_header',
            'spectroscopy',
            # Override flags (read-only for normal users, editable for admins)
            'exposure_type_override',
            'spectroscopy_override',
            'spectrograph_override',
            'instrument_override',
            'telescope_override',
            'status_parameters_override',
            # Plate solving fields
            'plate_solved',
            'plate_solve_attempted_at',
            'plate_solve_error',
            'plate_solve_tool',
            'wcs_override',
            'main_target_override',
            # WCS fields
            'wcs_ra',
            'wcs_dec',
            'wcs_ra_hms',
            'wcs_dec_dms',
            'wcs_field_radius',
            'wcs_orientation',
            'wcs_pix_scale',
            'wcs_parity',
            'wcs_field_width',
            'wcs_field_height',
            'wcs_cd1_1',
            'wcs_cd1_2',
            'wcs_cd2_1',
            'wcs_cd2_2',
            'wcs_cdelt1',
            'wcs_cdelt2',
            'wcs_crota1',
            'wcs_crota2',
            'wcs_crpix1',
            'wcs_crpix2',
            'wcs_crval1',
            'wcs_crval2',
        ]
        read_only_fields = (
            'pk',
            'observation_run',
            'content_hash',
            'file_size',
            'instrument_normalized',
            'image_filter',
            'filter_normalized',
            'spectrograph_header',
            'ml_top_class',
            'spectrograph_ml',
            'quality_flag',
            'quality_flag_override',
            'saturated_fraction',
            'median_level',
            'plate_solved',
            'plate_solve_attempted_at',
            'plate_solve_error',
            'plate_solve_tool',
            'wcs_override',
            'main_target_override',
            'wcs_ra',
            'wcs_dec',
            'wcs_ra_hms',
            'wcs_dec_dms',
            'wcs_field_radius',
            'wcs_orientation',
            'wcs_pix_scale',
            'wcs_parity',
            'wcs_field_width',
            'wcs_field_height',
            'wcs_cd1_1',
            'wcs_cd1_2',
            'wcs_cd2_1',
            'wcs_cd2_2',
            'wcs_cdelt1',
            'wcs_cdelt2',
            'wcs_crota1',
            'wcs_crota2',
            'wcs_crpix1',
            'wcs_crpix2',
            'wcs_crval1',
            'wcs_crval2',
            'naxis1',
            'naxis2',
            'hjd',
            'obs_date',
            'exptime',
            'time_source',
            'time_error',
            'site_source',
            'ra',
            'dec',
            'ra_hms',
            'dec_dms',
            'file_type',
            'exposure_type_ml',
            'exposure_type_ml_confidence',
            'exposure_type_ml_abstained',
            'exposure_type_rule',
        )
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Make override flags read-only for non-admin users
        request = self.context.get('request')
        if request and not (request.user.is_superuser or request.user.has_perm('users.acl_runs_edit')):
            for field_name in ['exposure_type_override', 'spectroscopy_override', 'spectrograph_override',
                             'instrument_override', 'telescope_override', 'status_parameters_override',
                             'exposure_type_user_override']:
                if field_name in self.fields:
                    self.fields[field_name].read_only = True

    @extend_schema_field(TagSerializer(many=True))
    def get_tags(self, obj) -> list:
        tags = TagSerializer(obj.tags, many=True).data
        return tags

    @extend_schema_field(OpenApiTypes.STR)
    def get_file_name(self, obj) -> str:
        path = Path(obj.datafile)
        return path.name

    @extend_schema_field(OpenApiTypes.URI)
    def get_download_url(self, obj) -> str:
        return f"/api/runs/datafiles/{obj.pk}/download/"

    @extend_schema_field(OpenApiTypes.STR)
    def get_exposure_type_display(self, obj) -> Optional[str]:
        # Label of the header-based exposure_type (effective: effective_exposure_type_display)
        return obj.get_exposure_type_display()

    @extend_schema_field(OpenApiTypes.STR)
    def get_effective_exposure_type(self, obj) -> Optional[str]:
        # Check for annotated_effective_exposure_type first (used to avoid property conflicts)
        if hasattr(obj, '__dict__') and 'annotated_effective_exposure_type' in obj.__dict__:
            return obj.__dict__['annotated_effective_exposure_type']
        # Check if effective_exposure_type is an annotated field (from QuerySet annotation)
        if hasattr(obj, '__dict__') and 'effective_exposure_type' in obj.__dict__:
            return obj.__dict__['effective_exposure_type']
        # Fall back to property if no annotation exists
        return obj.effective_exposure_type

    @extend_schema_field(OpenApiTypes.STR)
    def get_effective_exposure_type_display(self, obj) -> Optional[str]:
        return obj.get_effective_exposure_type_display()

    @extend_schema_field(OpenApiTypes.STR)
    def get_exposure_type_ml_display(self, obj) -> Optional[str]:
        if obj.exposure_type_ml:
            # Get display value from choices
            for code, label in DataFile.EXPOSURE_TYPE_POSSIBILITIES:
                if code == obj.exposure_type_ml:
                    return label
        return None

    @extend_schema_field(OpenApiTypes.STR)
    def get_exposure_type_user_display(self, obj) -> Optional[str]:
        if obj.exposure_type_user:
            # Get display value from choices
            for code, label in DataFile.EXPOSURE_TYPE_POSSIBILITIES:
                if code == obj.exposure_type_user:
                    return label
        return None

    @extend_schema_field(OpenApiTypes.STR)
    def get_binning(self, obj) -> str:
        # Stored from the FITS header at ingestion (analyze_fits_header); reading
        # the header here opened every file of a list page and made run
        # listings time out.
        bx = getattr(obj, 'binning_x', None) or 1
        by = getattr(obj, 'binning_y', None) or 1
        try:
            return f"{int(bx)}x{int(by)}"
        except (TypeError, ValueError):
            return "1x1"

    @extend_schema_field(OpenApiTypes.STR)
    def get_observation_run_name(self, obj) -> str:
        return obj.observation_run.name

    @extend_schema_field({'type': 'array', 'items': {'type': 'integer'}})
    def get_object_ids(self, obj) -> list[int]:
        """List of object PKs this datafile is associated with."""
        objs = obj.object_set.all()
        return [o.pk for o in objs]

    @extend_schema_field(OpenApiTypes.INT)
    def get_main_object_id(self, obj) -> Optional[int]:
        """
        Object ID for linking when displaying main_target.
        Prefer object whose name matches main_target; else first object if only one.
        """
        objs = list(obj.object_set.all())
        if not objs:
            return None
        main_target = (obj.main_target or '').strip()
        if main_target:
            for o in objs:
                if o.name and str(o.name).strip().lower() == main_target.lower():
                    return o.pk
        if len(objs) == 1:
            return objs[0].pk
        return objs[0].pk if objs else None

    @extend_schema_field(OpenApiTypes.STR)
    def get_main_object_name(self, obj) -> Optional[str]:
        """Name of the object we link to (main_object_id)."""
        objs = list(obj.object_set.all())
        if not objs:
            return None
        main_target = (obj.main_target or '').strip()
        if main_target:
            for o in objs:
                if o.name and str(o.name).strip().lower() == main_target.lower():
                    return o.name
        if len(objs) == 1:
            return objs[0].name
        return objs[0].name if objs else None

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_spectrograph_suggestion(self, obj) -> Optional[dict]:
        """Heuristic spectrograph suggestion (obs_run/spectrograph_heuristics.py), None if there is none."""
        try:
            suggestion = obj.spectrograph_suggestion
        except ObjectDoesNotExist:
            return None
        return {
            'run_majority': suggestion.run_majority,
            'path_token': suggestion.path_token,
            'computed_at': suggestion.computed_at,
        }

    @extend_schema_field(OpenApiTypes.STR)
    def get_ra_hms(self, obj) -> str:
        return obj.ra_hms()

    @extend_schema_field(OpenApiTypes.STR)
    def get_dec_dms(self, obj) -> str:
        return obj.dec_dms()

    def update(self, instance, validated_data):
        """Override update to set override flags for user changes."""
        from obs_run.utils import check_and_set_override, get_override_field_name
        
        # Track changes and set override flags
        override_fields = []
        fields_to_check = ['exposure_type', 'spectroscopy', 'spectrograph', 
                          'instrument', 'telescope', 'status_parameters', 'main_target']
        
        for field_name in fields_to_check:
            if field_name in validated_data:
                old_value = getattr(instance, field_name, None)
                new_value = validated_data[field_name]
                if check_and_set_override(instance, field_name, new_value, old_value):
                    override_fields.append(get_override_field_name(field_name))
        
        # Perform the update
        instance = super().update(instance, validated_data)
        
        # Save override flags if any were set
        if override_fields:
            instance.save(update_fields=override_fields)
        
        return instance

    # Override to_representation to normalize instrument/telescope aliases
    def to_representation(self, instance):
        data = super().to_representation(instance)
        try:
            if 'instrument' in data and data['instrument']:
                # instrument_normalized also resolves generic names (e.g. 'QHYCCD-Cameras-Capture')
                # from the image geometry; the alias map alone cannot
                data['instrument'] = (
                    getattr(instance, 'instrument_normalized', '')
                    or normalize_alias(data['instrument'], INSTRUMENT_ALIASES)
                )
        except Exception:
            pass
        try:
            if 'telescope' in data and data['telescope']:
                data['telescope'] = normalize_alias(data['telescope'], TELESCOPE_ALIASES)
        except Exception:
            pass
        return data
