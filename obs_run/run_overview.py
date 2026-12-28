"""
Overview of an observation run for the run detail page (RunSerializer.overview, detail view only):

- frames: the files per effective exposure type with their exposure times, filters, binning,
  cameras and sensor temperature, so calibration-only runs (darks, flats, bias) get a useful summary
- telescopes / cameras of the run and the airmass range of its light frames

A few grouped queries; the number of rows does not grow with the number of files.
"""
from __future__ import annotations

from django.db.models import Case, Count, F, FloatField, Max, Min, Sum, When

from obs_run.exposure_type import effective_exposure_type_expression, effective_exposure_type_q
from obs_run.filter_names import filter_sort_key
from obs_run.utils import normalize_telescope

# Display order of the exposure types: science first, then calibration, unknown last
TYPE_ORDER = ('LI', 'WA', 'FL', 'DA', 'BI', 'UK')
# Distinct exposure times listed per type; the count of all distinct values is returned as well
MAX_EXPTIMES = 6
_NO_NAMES = ('', '-', 'unknown', 'none')
# Unknown sensor temperature is stored as -999
_NO_TEMPERATURE = -999


def _named(value):
    return (value or '').strip().lower() not in _NO_NAMES


def _round_exptime(value):
    # Exposure times from headers carry float noise (e.g. 29.999999); 3 decimals are plenty
    return round(float(value), 3)


def _frames(files):
    rows = (
        files.annotate(effective_type=effective_exposure_type_expression())
        .values('effective_type', 'exptime', 'filter_normalized', 'binning_x', 'binning_y', 'instrument_normalized')
        .annotate(
            n_files=Count('pk'),
            exposure_s=Sum(Case(When(exptime__gt=0, then=F('exptime')), default=0.0, output_field=FloatField())),
            temp_min=Min(Case(When(ccd_temp__gt=_NO_TEMPERATURE, then=F('ccd_temp')), output_field=FloatField())),
            temp_max=Max(Case(When(ccd_temp__gt=_NO_TEMPERATURE, then=F('ccd_temp')), output_field=FloatField())),
        )
        .order_by()
    )
    groups = {}
    for row in rows:
        code = row['effective_type'] or 'UK'
        group = groups.setdefault(code, {
            'type': code, 'n_files': 0, 'exposure_s': 0.0, 'exptimes': set(), 'filters': set(),
            'binnings': set(), 'cameras': set(), 'temp_min': None, 'temp_max': None,
        })
        group['n_files'] += row['n_files']
        group['exposure_s'] += float(row['exposure_s'] or 0.0)
        if row['exptime'] is not None and row['exptime'] > 0:
            group['exptimes'].add(_round_exptime(row['exptime']))
        if row['filter_normalized']:
            group['filters'].add(row['filter_normalized'])
        if row['binning_x'] and row['binning_y'] and row['binning_x'] > 0 and row['binning_y'] > 0:
            group['binnings'].add((row['binning_x'], row['binning_y']))
        if _named(row['instrument_normalized']):
            group['cameras'].add(row['instrument_normalized'])
        for key, pick in (('temp_min', min), ('temp_max', max)):
            if row[key] is not None:
                group[key] = row[key] if group[key] is None else pick(group[key], row[key])

    order = {code: index for index, code in enumerate(TYPE_ORDER)}
    frames = []
    for code in sorted(groups, key=lambda c: order.get(c, len(order))):
        group = groups[code]
        exptimes = sorted(group['exptimes'])
        frames.append({
            'type': code,
            'n_files': group['n_files'],
            'exposure_s': round(group['exposure_s'], 1),
            'exptimes': exptimes[:MAX_EXPTIMES],
            'n_exptimes': len(exptimes),
            'filters': sorted(group['filters'], key=filter_sort_key),
            'binnings': [f'{x}x{y}' for x, y in sorted(group['binnings'])],
            'cameras': sorted(group['cameras'], key=str.lower),
            'ccd_temp': (
                {'min': round(group['temp_min'], 1), 'max': round(group['temp_max'], 1)}
                if group['temp_min'] is not None else None
            ),
        })
    return frames


def run_overview(run):
    """{'frames': [...], 'telescopes': [...], 'cameras': [...], 'airmass': {'min', 'max'} | None}."""
    files = run.datafile_set.all()

    telescopes = {
        normalize_telescope(name)
        for name in files.values_list('telescope', flat=True).distinct()
        if _named(name)
    }
    cameras = {name for name in files.values_list('instrument_normalized', flat=True).distinct() if _named(name)}
    airmass = files.filter(effective_exposure_type_q('LI'), air_mass__gt=0).aggregate(
        min=Min('air_mass'), max=Max('air_mass'),
    )

    return {
        'frames': _frames(files),
        'telescopes': sorted(telescopes, key=str.lower),
        'cameras': sorted(cameras, key=str.lower),
        'airmass': (
            {'min': round(airmass['min'], 2), 'max': round(airmass['max'], 2)}
            if airmass['min'] is not None else None
        ),
    }
