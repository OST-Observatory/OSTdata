"""
Filters of the light frames (DataFile.filter_normalized) for the archive views: chips in the run list,
per-filter tables in the run and object detail, the choices of the filter select of the data file lists.
Spectra (spectrograph set) are left out: their filter keyword says nothing about the data. They get
their own summary per spectrograph and camera (object detail).
"""
from __future__ import annotations

from django.db.models import Case, CharField, Count, F, FloatField, Q, Sum, Value, When

from obs_run.exposure_type import effective_exposure_type_q
from obs_run.filter_names import filter_sort_key


def _imaging_lights(queryset):
    return queryset.filter(effective_exposure_type_q('LI'), spectrograph='N')


def _exposure_sum():
    # Unknown exposure times are stored as -1 (or 0): not counted
    return Sum(Case(When(exptime__gt=0, then=F('exptime')), default=0.0, output_field=FloatField()))


def _entries(rows, with_nights=False):
    entries = []
    for row in rows:
        entry = {'filter': row['filter_normalized'], 'n_files': row['n_files'],
                 'exposure_s': round(float(row['exposure_s'] or 0.0), 1)}
        if with_nights:
            entry['n_nights'] = row['n_nights']
        entries.append(entry)
    return sorted(entries, key=lambda e: filter_sort_key(e['filter']))


def runs_filter_summary(run_ids):
    """{run_id: [{filter, n_files, exposure_s}]} of the light frames of several runs in one query."""
    from obs_run.models import DataFile

    result = {run_id: [] for run_id in run_ids}
    rows = (
        _imaging_lights(DataFile.objects.filter(observation_run_id__in=list(result)))
        .values('observation_run_id', 'filter_normalized')
        .annotate(n_files=Count('pk'), exposure_s=_exposure_sum())
        .order_by()
    )
    per_run = {}
    for row in rows:
        per_run.setdefault(row['observation_run_id'], []).append(row)
    for run_id, run_rows in per_run.items():
        result[run_id] = _entries(run_rows)
    return result


def _is_camera_name(name):
    """Camera names that identify a camera ('Unknown' and '-' do not)."""
    return (name or '').strip().lower() not in ('', '-', 'unknown')


def objects_observation_summary(object_ids):
    """
    {object_id: {'filters': [{filter, n_files, exposure_s, instruments}], 'spectrographs': [{spectrograph,
    n_files, exposure_s, instruments}]}} of the light frames linked to several objects (object list):
    two queries. instruments: the cameras used (sorted, unknown cameras left out).
    """
    from obs_run.models import SPECTROGRAPH_CHOICES, DataFile

    result = {object_id: {'filters': [], 'spectrographs': []} for object_id in object_ids}
    lights = DataFile.objects.filter(effective_exposure_type_q('LI'), object__in=list(result))

    def fold(rows, key):
        """Rows per (object, key, camera) -> {object: {key value: entry with the camera names}}."""
        folded = {}
        for row in rows:
            entry = folded.setdefault(row['object'], {}).setdefault(row[key], {
                key: row[key], 'n_files': 0, 'exposure_s': 0.0, 'instruments': set(),
            })
            entry['n_files'] += row['n_files']
            entry['exposure_s'] += float(row['exposure_s'] or 0.0)
            if _is_camera_name(row['instrument_normalized']):
                entry['instruments'].add(row['instrument_normalized'])
        for entries in folded.values():
            for entry in entries.values():
                entry['exposure_s'] = round(entry['exposure_s'], 1)
                entry['instruments'] = sorted(entry['instruments'], key=str.lower)
        return folded

    filter_rows = (
        lights.filter(spectrograph='N').values('object', 'filter_normalized', 'instrument_normalized')
        .annotate(n_files=Count('pk'), exposure_s=_exposure_sum()).order_by()
    )
    for object_id, entries in fold(filter_rows, 'filter_normalized').items():
        result[object_id]['filters'] = sorted(
            ({'filter': e['filter_normalized'], 'n_files': e['n_files'], 'exposure_s': e['exposure_s'],
              'instruments': e['instruments']} for e in entries.values()),
            key=lambda e: filter_sort_key(e['filter']),
        )

    order = {code: index for index, (code, _) in enumerate(SPECTROGRAPH_CHOICES)}
    spectrograph_rows = (
        lights.exclude(spectrograph='N').values('object', 'spectrograph', 'instrument_normalized')
        .annotate(n_files=Count('pk'), exposure_s=_exposure_sum()).order_by()
    )
    for object_id, entries in fold(spectrograph_rows, 'spectrograph').items():
        result[object_id]['spectrographs'] = sorted(
            entries.values(), key=lambda e: order.get(e['spectrograph'], len(order)),
        )
    return result


def object_filter_summary(obj):
    """[{filter, n_files, exposure_s, n_nights}] of the light frames linked to an object."""
    rows = (
        _imaging_lights(obj.datafiles.all())
        .values('filter_normalized')
        .annotate(n_files=Count('pk'), exposure_s=_exposure_sum(),
                  n_nights=Count('observation_run', distinct=True))
        .order_by()
    )
    return _entries(rows, with_nights=True)


def object_spectra_summary(obj):
    """Spectra linked to an object per spectrograph and camera (spectra_summary)."""
    return spectra_summary(obj.datafiles.all())


def run_spectra_summary(run):
    """Spectra of an observation run per spectrograph and camera (spectra_summary)."""
    return spectra_summary(run.datafile_set.all())


def spectra_summary(datafiles):
    """
    [{spectrograph, instrument, n_files, exposure_s, n_nights}] of the spectra (light frames with a
    spectrograph) in a data file queryset, per spectrograph and camera.
    """
    from obs_run.models import SPECTROGRAPH_CHOICES

    order = {code: index for index, (code, _) in enumerate(SPECTROGRAPH_CHOICES)}
    # Names that do not identify a camera ('Unknown', '-') count as one unknown camera ('')
    camera = Case(
        When(Q(instrument_normalized__iexact='unknown') | Q(instrument_normalized__in=('', '-')), then=Value('')),
        default=F('instrument_normalized'),
        output_field=CharField(),
    )
    rows = (
        datafiles.filter(effective_exposure_type_q('LI')).exclude(spectrograph='N')
        .annotate(camera=camera)
        .values('spectrograph', 'camera')
        .annotate(n_files=Count('pk'), exposure_s=_exposure_sum(),
                  n_nights=Count('observation_run', distinct=True))
        .order_by()
    )
    entries = [
        {'spectrograph': row['spectrograph'], 'instrument': row['camera'] or '', 'n_files': row['n_files'],
         'exposure_s': round(float(row['exposure_s'] or 0.0), 1), 'n_nights': row['n_nights']}
        for row in rows
    ]
    # Spectrographs in the order of the choices, cameras alphabetically, unknown camera last
    return sorted(entries, key=lambda e: (order.get(e['spectrograph'], len(order)), not e['instrument'],
                                         e['instrument'].lower()))


def filter_names(queryset):
    """Filter names occurring in a data file queryset ('' left out), in display order, with counts."""
    rows = (
        queryset.exclude(filter_normalized='').values('filter_normalized')
        .annotate(n_files=Count('pk')).order_by()
    )
    return sorted(
        ({'filter': row['filter_normalized'], 'n_files': row['n_files']} for row in rows),
        key=lambda e: filter_sort_key(e['filter']),
    )


