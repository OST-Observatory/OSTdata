"""
Replace placeholder observation times of existing data files by the real time from the FITS header or by
"unknown" (hjd -1, obs_date ''), and recalculate first_hjd of the affected objects.

Files without a usable time used to get hjd 2400000 (1858-11-16) or 2000-01-01 as observation time. New
files get "unknown" since 2026-12 (obs_run/analyze_fits_header.py, analyze_image_and_video_header.py).
"""
from collections import Counter
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db.models import Q

from objects.models import Object
from obs_run.analyze_fits_header import UNKNOWN_HJD, extract_fits_header_info
from obs_run.models import DataFile
from ostdata.history_reason import REASON_TASK_PLACEHOLDER_DATES, save_with_reason
from utilities import MIN_VALID_HJD

FITS_SUFFIXES = {'.fits', '.fit', '.fts'}
#   obs_date strings written together with a placeholder hjd (1858-11-16 12:00:00.000, 2000-01-01 00:00:00,
#   2000-00-00); other strings (e.g. a DATE-OBS without time) are real dates and are kept
PLACEHOLDER_YEARS = ('1858', '2000')


def _is_fits(datafile):
    return (datafile.file_type or '').upper() == 'FITS' or Path(datafile.datafile).suffix.lower() in FITS_SUFFIXES


def _without_header(datafile):
    """(hjd, obs_date) when the file cannot be read again: unknown, a real obs_date string is kept."""
    obs_date = datafile.obs_date or ''
    return UNKNOWN_HJD, '' if obs_date.strip()[:4] in PLACEHOLDER_YEARS else obs_date


def _corrected_time(datafile):
    """(hjd, obs_date, source) for a file with a placeholder time."""
    if not _is_fits(datafile):
        return (*_without_header(datafile), 'not FITS')
    try:
        header = datafile.get_fits_header(raise_errors=True)
    except Exception:
        return (*_without_header(datafile), 'header unreadable')
    info = extract_fits_header_info(header)
    if info['hjd'] <= MIN_VALID_HJD:
        return (*_without_header(datafile), 'no time in header')
    return info['hjd'], info['obs_date'], 'header'


class Command(BaseCommand):
    help = (
        'Replace placeholder observation times (hjd up to J2000.0, e.g. 1858-11-16 or 2000-01-01) of '
        'existing files: FITS files get the time from their header if it has one, all others "unknown" '
        '(hjd -1, obs_date \'\'). Only hjd and obs_date of these files are written (history reason '
        'task:fix_placeholder_dates). Then first_hjd of objects with a placeholder first observation or '
        'with a changed file is recalculated from their valid files (objects with first_hjd_override '
        'are left alone).'
    )

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help='Only show what would change')
        parser.add_argument('--list', action='store_true', help='List every changed file')

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        files = (
            DataFile.objects.filter(hjd__lte=MIN_VALID_HJD)
            .exclude(hjd=UNKNOWN_HJD, obs_date='')
            .order_by('pk')
        )
        sources = Counter()
        years = Counter()
        corrected = {}
        for datafile in files.iterator(chunk_size=500):
            hjd, obs_date, source = _corrected_time(datafile)
            if (hjd, obs_date) == (datafile.hjd, datafile.obs_date):
                continue
            sources[source] += 1
            years[(datafile.obs_date or '')[:4] or '(empty)'] += 1
            corrected[datafile.pk] = hjd
            if options['list']:
                self.stdout.write(
                    f'  #{datafile.pk} {datafile.datafile}: {datafile.hjd} {datafile.obs_date!r} -> '
                    f'{hjd} {obs_date!r} ({source})'
                )
            if not dry_run:
                datafile.hjd, datafile.obs_date = hjd, obs_date
                save_with_reason(datafile, REASON_TASK_PLACEHOLDER_DATES, update_fields=['hjd', 'obs_date'])

        verb = 'would change' if dry_run else 'changed'
        self.stdout.write(f'Files with a placeholder time: {len(corrected)} {verb}')
        for source, count in sources.most_common():
            self.stdout.write(f'  {count:>7}  {source}')
        self.stdout.write('  stored obs_date year:')
        for year, count in years.most_common():
            self.stdout.write(f'  {count:>7}  {year}')

        self._objects(corrected, dry_run)
        if dry_run:
            self.stdout.write(self.style.WARNING('DRY RUN: nothing saved'))

    def _objects(self, corrected, dry_run):
        """Recalculate first_hjd (earliest valid file, 0 without one) of the affected objects; ``corrected``
        holds the new hjd of the changed files (not saved in a dry run)."""
        placeholder = Q(first_hjd__lte=MIN_VALID_HJD) & ~Q(first_hjd=0)
        objects = (
            Object.objects.filter(placeholder | Q(datafiles__pk__in=list(corrected)), first_hjd_override=False)
            .distinct()
            .order_by('pk')
        )
        changed = 0
        for obj in objects.iterator(chunk_size=500):
            times = [
                corrected.get(pk, hjd) for pk, hjd in obj.datafiles.values_list('pk', 'hjd')
            ]
            times = [hjd for hjd in times if hjd > MIN_VALID_HJD]
            first = min(times) if times else 0.
            if first == obj.first_hjd:
                continue
            changed += 1
            if not dry_run:
                obj.first_hjd = first
                save_with_reason(obj, REASON_TASK_PLACEHOLDER_DATES, update_fields=['first_hjd'])
        verb = 'would change' if dry_run else 'changed'
        self.stdout.write(f'Objects: first_hjd {verb} for {changed}')
