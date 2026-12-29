from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework.serializers import (
    ModelSerializer,
    PrimaryKeyRelatedField,
    SerializerMethodField,
)

from objects.models import Object
from objects.search import find_search_match_via
from objects.solar_system_images import image_info_for_object
from obs_run.utils import INSTRUMENT_ALIASES, TELESCOPE_ALIASES, normalize_alias
from tags.api.serializers import TagSerializer
from tags.models import Tag

# ===============================================================
#   FILE STATISTICS (object list: one query per page instead of ~15 per object and run)
# ===============================================================

#   Files before J2000 carry no usable observation time
_MIN_VALID_HJD = 2451545

#   Columns of the linked files needed for ObjectListSerializer (observation_run, n_light, light_expo_time)
_FILE_STAT_COLUMNS = (
    'observation_run_id', 'file_type', 'annotated_effective_exposure_type', 'exptime', 'air_mass',
    'hjd', 'obs_date', 'instrument', 'instrument_normalized', 'telescope',
)


def _normalize_obs_date(val):
    # Accept datetime or string; normalize to ISO-like string compatible with frontend parser
    try:
        if isinstance(val, datetime):
            # Ensure aware in current timezone for isoformat consistency
            if timezone.is_naive(val):
                val = timezone.make_aware(val, timezone.get_current_timezone())
            return val.isoformat()
    except Exception:
        pass
    # Fallback: string normalization
    try:
        s = str(val).strip()
        if not s:
            return None
        # Convert "YYYY-MM-DD HH:MM:SS" -> "YYYY-MM-DDTHH:MM:SSZ" for unambiguous UTC parse on UI
        if 'T' not in s and ' ' in s:
            s = s.replace(' ', 'T')
        if 'Z' not in s and '+' not in s:
            s = s + 'Z'
        return s
    except Exception:
        return None


def _positive_exptime_sum(files, start):
    """Sum of the positive exposure times (in file order), starting from start (0 or 0.0)."""
    total = start
    for f in files:
        if f['exptime'] and f['exptime'] > 0:
            total += f['exptime']
    return total


def _run_file_stats(files) -> dict:
    """Counts, exposure time, instruments, airmass range and observed time span of an object's files in one run."""
    science = [f for f in files if f['annotated_effective_exposure_type'] == 'LI']

    def n_type(file_type):
        return sum(1 for f in files if f['file_type'] == file_type)

    # Instruments & Telescopes (unique, non-empty) with alias normalization
    instruments = list({
        f['instrument_normalized'] or normalize_alias(f['instrument'], INSTRUMENT_ALIASES)
        for f in files if f['instrument']
    })
    telescopes = list({normalize_alias(f['telescope'], TELESCOPE_ALIASES) for f in files if f['telescope']})

    # Airmass range from science frames
    airmasses = [f['air_mass'] for f in science if f['air_mass'] is not None and f['air_mass'] > 0]

    # Observed start/end from science frames with valid HJD.
    # Note: DataFile.obs_date is a CharField (string), not a datetime. Provide ISO-like strings.
    valid = [f for f in science if f['hjd'] is not None and f['hjd'] > _MIN_VALID_HJD]
    observed_start = observed_end = None
    if valid:
        observed_start = _normalize_obs_date(min(valid, key=lambda f: f['hjd'])['obs_date'])
        observed_end = _normalize_obs_date(max(valid, key=lambda f: f['hjd'])['obs_date'])

    return {
        'n_light': len(science),
        # Exposure time (sum of positive exptimes) on science frames
        'expo_time': _positive_exptime_sum(science, 0),
        # Counts by file type (all files in this run for the object)
        'n_fits': n_type('FITS'),
        'n_img': n_type('JPG') + n_type('CR2') + n_type('TIFF'),
        'n_ser': n_type('SER'),
        'n_flat': sum(1 for f in files if f['annotated_effective_exposure_type'] == 'FL'),
        'n_dark': sum(1 for f in files if f['annotated_effective_exposure_type'] == 'DA'),
        'n_total': len(files),
        'instruments': instruments,
        'telescopes': telescopes,
        'airmass_min': min(airmasses) if airmasses else None,
        'airmass_max': max(airmasses) if airmasses else None,
        'observed_start': observed_start,
        'observed_end': observed_end,
    }


def objects_file_statistics(object_ids) -> dict:
    """
    {object_id: {'runs': {run_id: _run_file_stats}, 'n_light': int, 'light_expo_time': float}} for the
    files linked to several objects, from one query over the needed columns of the linked files.
    """
    from obs_run.models import DataFile
    from utilities import annotate_effective_exposure_type

    files_by_object = {object_id: [] for object_id in object_ids}
    rows = (
        annotate_effective_exposure_type(DataFile.objects.filter(object__in=list(files_by_object)))
        .values('object', *_FILE_STAT_COLUMNS)
        .order_by('pk')
    )
    for row in rows:
        files_by_object[row['object']].append(row)

    result = {}
    for object_id, files in files_by_object.items():
        files_by_run = {}
        for f in files:
            files_by_run.setdefault(f['observation_run_id'], []).append(f)
        lights = [f for f in files if f['annotated_effective_exposure_type'] == 'LI']
        result[object_id] = {
            'runs': {run_id: _run_file_stats(run_files) for run_id, run_files in files_by_run.items()},
            'n_light': len(lights),
            'light_expo_time': _positive_exptime_sum(lights, 0.0),
        }
    return result


def objects_last_modified(object_ids) -> dict:
    """{object_id: date of the latest history entry} for several objects (one query)."""
    from django.db.models import Max

    rows = (
        Object.history.filter(id__in=list(object_ids)).values('id')
        .annotate(last=Max('history_date')).order_by()
    )
    return {row['id']: row['last'] for row in rows}


# ===============================================================
#   OBJECTS
# ===============================================================


class ObjectListSerializer(ModelSerializer):

    observation_run = SerializerMethodField()
    tags = SerializerMethodField()
    href = SerializerMethodField()
    object_type_display = SerializerMethodField()
    last_modified = SerializerMethodField()
    ra_hms = SerializerMethodField()
    dec_dms = SerializerMethodField()
    n_light = SerializerMethodField()
    light_expo_time = SerializerMethodField()
    filter_summary = SerializerMethodField()
    spectra_summary = SerializerMethodField()
    observations = SerializerMethodField()
    tag_ids = PrimaryKeyRelatedField(
        many=True,
        queryset=Tag.objects.all(),
        read_only=False,
        source='tags',
    )
    identifiers = SerializerMethodField()
    has_solar_system_image = SerializerMethodField()
    solar_system_image_url = SerializerMethodField()
    search_match_via = SerializerMethodField()

    class Meta:
        model = Object
        fields = [
            'pk',
            'observation_run',
            'name',
            'ra',
            'dec',
            'tags',
            'tag_ids',
            'identifiers',
            'href',
            'is_main',
            'ra_hms',
            'dec_dms',
            'object_type_display',
            'last_modified',
            'simbad_resolved',
            'spectroscopy',
            'photometry',
            'n_light',
            'light_expo_time',
            'filter_summary',
            'spectra_summary',
            'observations',
            'note',
            'is_public',
            'object_type',
            'first_hjd',
            # Override flags (read-only for normal users, editable for admins)
            'name_override',
            'is_public_override',
            'ra_override',
            'dec_override',
            'first_hjd_override',
            'is_main_override',
            'photometry_override',
            'spectroscopy_override',
            'simbad_resolved_override',
            'object_type_override',
            'note_override',
            'exclude_from_orphan_cleanup',
            'has_solar_system_image',
            'solar_system_image_url',
            'search_match_via',
        ]
        read_only_fields = ('pk',)
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Make override flags read-only for non-admin users
        request = self.context.get('request')
        if request and not (
            request.user.is_superuser
            or request.user.has_perm('users.acl_object_admin_edit')
        ):
            for field_name in ['name_override', 'is_public_override', 'ra_override', 'dec_override',
                             'first_hjd_override', 'is_main_override', 'photometry_override',
                             'spectroscopy_override', 'simbad_resolved_override', 'object_type_override',
                             'note_override', 'exclude_from_orphan_cleanup']:
                if field_name in self.fields:
                    self.fields[field_name].read_only = True


    @extend_schema_field(OpenApiTypes.STR)
    def get_search_match_via(self, obj) -> Optional[str]:
        search = self.context.get('search')
        if not search:
            return None
        return find_search_match_via(obj, search)

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_has_solar_system_image(self, obj) -> bool:
        if getattr(obj, 'object_type', None) != 'SO':
            return False
        has_image, _, _ = image_info_for_object(obj, self.context.get('request'))
        return has_image

    @extend_schema_field(OpenApiTypes.URI)
    def get_solar_system_image_url(self, obj) -> Optional[str]:
        if getattr(obj, 'object_type', None) != 'SO':
            return None
        has_image, url, _ = image_info_for_object(obj, self.context.get('request'))
        return url if has_image else None

    def _file_stats(self, obj) -> dict:
        """File statistics of this object (objects_file_statistics); list views pass the whole page."""
        page = self.context.get('object_file_stats')
        if page is not None and obj.pk in page:
            return page[obj.pk]
        return objects_file_statistics([obj.pk])[obj.pk]

    @extend_schema_field({'type': 'array', 'items': {'type': 'object'}})
    def get_observation_run(self, obj) -> list[dict[str, Any]]:
        per_run = self._file_stats(obj)['runs']
        result = []
        for run in obj.observation_run.all():
            stats = per_run.get(run.pk) or _run_file_stats([])
            result.append({
                'pk': run.pk,
                'name': run.name,
                # SPA route to run detail
                'href': f"/observation-runs/{run.pk}",
                'reduction_status': run.reduction_status,
                'reduction_status_display': run.get_reduction_status_display(),
                **stats,
            })
        return result

    @extend_schema_field(TagSerializer(many=True))
    def get_tags(self, obj) -> list:
        tags = TagSerializer(obj.tags, many=True).data
        return tags

    @extend_schema_field({'type': 'array', 'items': {'type': 'object'}})
    def get_identifiers(self, obj) -> list[dict[str, Any]]:
        try:
            items = obj.identifier_set.all()
            out = []
            for it in items:
                out.append({
                    'pk': getattr(it, 'pk', None),
                    'name': getattr(it, 'name', None),
                    'href': getattr(it, 'href', None),
                    'info_from_header': getattr(it, 'info_from_header', False),
                })
            return out
        except Exception:
            return []

    @extend_schema_field(OpenApiTypes.STR)
    def get_href(self, obj) -> str:
        # SPA route to object detail
        return f"/objects/{obj.pk}"

    @extend_schema_field(OpenApiTypes.STR)
    def get_object_type_display(self, obj) -> str:
        return obj.get_object_type_display()

    @extend_schema_field(OpenApiTypes.DATETIME)
    def get_last_modified(self, obj) -> Optional[datetime]:
        # List views pass the latest history date of the whole page (one query)
        page = self.context.get('object_last_modified')
        if page is not None:
            return page.get(obj.pk)
        history = obj.history.order_by('-history_date').first()
        return history.history_date if history else None

    @extend_schema_field(OpenApiTypes.STR)
    def get_ra_hms(self, obj) -> str:
        return obj.ra_hms()

    @extend_schema_field(OpenApiTypes.STR)
    def get_dec_dms(self, obj) -> str:
        return obj.dec_dms()

    @extend_schema_field(OpenApiTypes.INT)
    def get_n_light(self, obj) -> int:
        return self._file_stats(obj)['n_light']

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_filter_summary(self, obj):
        """Light frames per filter (count, exposure time, nights); detail view only (one query per object)."""
        view = self.context.get('view')
        if getattr(view, 'action', None) != 'retrieve':
            return None
        from obs_run.filter_summary import object_filter_summary
        return object_filter_summary(obj)

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_observations(self, obj):
        """Filters and spectrographs of the light frames (object list; computed for the whole page)."""
        page = self.context.get('object_observations')
        return page.get(obj.pk) if page is not None else None

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_spectra_summary(self, obj):
        """Spectra per spectrograph and camera (count, exposure time, nights); detail view only."""
        view = self.context.get('view')
        if getattr(view, 'action', None) != 'retrieve':
            return None
        from obs_run.filter_summary import object_spectra_summary
        return object_spectra_summary(obj)

    @extend_schema_field(OpenApiTypes.NUMBER)
    def get_light_expo_time(self, obj) -> float:
        return self._file_stats(obj)['light_expo_time']

