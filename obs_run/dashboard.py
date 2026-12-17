"""
Statistics for the public dashboard on the start page.

Computed from public runs, objects and files only, so the result can be shared by all users via
one cache entry. The Celery task refresh_dashboard_stats and the API view getDashboardStats both use
compute_public_dashboard_stats() and the same cache key; the view only computes on a cache miss.
"""
from datetime import datetime, timedelta, timezone

from django.core.cache import cache
from django.db.models import Count, Q, Sum

from objects.models import Object
from obs_run.models import DataFile, ObservationRun
from obs_run.utils import count_history_created_since
from utilities import annotate_effective_exposure_type, get_effective_exposure_type_filter

DASHBOARD_CACHE_KEY = 'dashboard_stats_v5_public'
#   Longer than the refresh interval of the Celery task (30 min), so a scheduled refresh replaces
#   the entry before it expires
DASHBOARD_CACHE_TTL = 60 * 60

RECENT_DAYS = 30
TOP_OBJECTS = 8
LATEST_RUNS = 6

_JD_UNIX_EPOCH = 2440587.5
#   Runs with a JD outside this range have no usable date (0 = not set)
_JD_MIN = 2440000.0


def jd_to_datetime(jd):
    return datetime.fromtimestamp((jd - _JD_UNIX_EPOCH) * 86400.0, tz=timezone.utc)


def _choice_counts(counts, choices):
    """[{code, label, count}] in the order of the model choices."""
    return [{'code': code, 'label': label, 'count': counts.get(code, 0) or 0} for code, label in choices]


def _runs_per_month(public_runs):
    """
    Number of public runs per calendar month (UTC) of the mid observation time, from the month of
    the first run to the current month; months without runs are included with count 0.
    """
    now = datetime.now(tz=timezone.utc)
    jd_max = now.timestamp() / 86400.0 + _JD_UNIX_EPOCH + 1
    counts = {}
    for jd in public_runs.filter(mid_observation_jd__gt=_JD_MIN, mid_observation_jd__lt=jd_max) \
            .values_list('mid_observation_jd', flat=True):
        dt = jd_to_datetime(jd)
        key = (dt.year, dt.month)
        counts[key] = counts.get(key, 0) + 1
    if not counts:
        return []
    year, month = min(counts)
    series = []
    while (year, month) <= (now.year, now.month):
        series.append({'month': f'{year:04d}-{month:02d}', 'count': counts.get((year, month), 0)})
        month += 1
        if month > 12:
            year, month = year + 1, 1
    return series


def _top_objects(public_objects):
    rows = (
        public_objects
        .annotate(n_runs=Count('observation_run', filter=Q(observation_run__is_public=True), distinct=True))
        .filter(n_runs__gt=0)
        .order_by('-n_runs', 'name')
        .values('pk', 'name', 'object_type', 'n_runs')[:TOP_OBJECTS]
    )
    return list(rows)


def _latest_runs(public_runs):
    runs = list(
        public_runs
        .filter(mid_observation_jd__gt=_JD_MIN)
        .annotate(n_light=Count('datafile', filter=get_effective_exposure_type_filter('LI', 'datafile__')))
        .order_by('-mid_observation_jd')
        .values('pk', 'name', 'mid_observation_jd', 'photometry', 'spectroscopy', 'n_light')[:LATEST_RUNS]
    )
    run_ids = [r['pk'] for r in runs]
    targets = {pk: [] for pk in run_ids}
    for obj in Object.objects.filter(is_public=True, is_main=True, observation_run__in=run_ids) \
            .values('pk', 'name', 'observation_run').order_by('name'):
        if obj['observation_run'] in targets:
            targets[obj['observation_run']].append({'pk': obj['pk'], 'name': obj['name']})
    for run in runs:
        run['targets'] = targets.get(run['pk'], [])
    return runs


def compute_public_dashboard_stats():
    """Dashboard statistics over public data (a few aggregate queries, no file system access)."""
    since = datetime.now(tz=timezone.utc) - timedelta(days=RECENT_DAYS)

    public_files = DataFile.objects.filter(observation_run__is_public=True)
    public_objects = Object.objects.filter(is_public=True)
    public_runs = ObservationRun.objects.filter(is_public=True)

    file_stats = annotate_effective_exposure_type(public_files).aggregate(
        total=Count('pk'),
        storage_bytes=Sum('file_size'),
        light_seconds=Sum('exptime', filter=Q(annotated_effective_exposure_type='LI', exptime__gt=0)),
        **{
            code: Count('pk', filter=Q(annotated_effective_exposure_type=code))
            for code, _label in DataFile.EXPOSURE_TYPE_POSSIBILITIES
        },
    )
    object_counts = dict(public_objects.values_list('object_type').annotate(n=Count('pk')).order_by())
    run_counts = dict(public_runs.values_list('reduction_status').annotate(n=Count('pk')).order_by())

    return {
        'generated_at': datetime.now(tz=timezone.utc).isoformat(),
        'totals': {
            'runs': sum(run_counts.values()),
            'objects': sum(object_counts.values()),
            'files': file_stats['total'] or 0,
            'storage_bytes': file_stats['storage_bytes'] or 0,
            'light_hours': round((file_stats['light_seconds'] or 0) / 3600.0, 1),
        },
        'recent_days': RECENT_DAYS,
        'recent': {
            'runs': count_history_created_since(ObservationRun.history.filter(is_public=True), since),
            'objects': count_history_created_since(Object.history.filter(is_public=True), since),
            'files': count_history_created_since(
                DataFile.history.filter(observation_run__is_public=True), since),
        },
        'objects_by_type': _choice_counts(object_counts, Object.OBJECT_TYPE_CHOICES),
        'files_by_exposure_type': _choice_counts(file_stats, DataFile.EXPOSURE_TYPE_POSSIBILITIES),
        'runs_by_status': _choice_counts(run_counts, ObservationRun.REDUCTION_STATUS_CHOICES),
        'runs_per_month': _runs_per_month(public_runs),
        'top_objects': _top_objects(public_objects),
        'latest_runs': _latest_runs(public_runs),
    }


def refresh_public_dashboard_stats():
    """Compute the statistics and store them in the cache; returns the statistics."""
    stats = compute_public_dashboard_stats()
    cache.set(DASHBOARD_CACHE_KEY, stats, timeout=DASHBOARD_CACHE_TTL)
    return stats


def get_public_dashboard_stats():
    """Cached statistics; computed (and cached) on a cache miss."""
    try:
        cached = cache.get(DASHBOARD_CACHE_KEY)
    except Exception:
        cached = None
    if cached:
        return cached
    stats = compute_public_dashboard_stats()
    try:
        cache.set(DASHBOARD_CACHE_KEY, stats, timeout=DASHBOARD_CACHE_TTL)
    except Exception:
        pass
    return stats
