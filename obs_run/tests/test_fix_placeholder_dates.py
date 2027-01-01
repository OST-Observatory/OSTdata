"""fix_placeholder_dates: placeholder observation times (1858, 2000-01-01) of existing files -> header time or
unknown; first_hjd of the affected objects recalculated; nothing else written."""
from io import StringIO
from unittest.mock import patch

from astropy.time import Time
from django.core.management import call_command
from django.test import TestCase

from objects.models import Object
from obs_run.models import DataFile, ObservationRun

MJD0 = 2400000.
J2000_MIDNIGHT = Time('2000-01-01T00:00:00').jd
MAY_1 = Time('2024-05-01T00:00:00').jd
VALID = Time('2025-03-01T21:00:00').jd

HEADERS = {
    '/data/date_only.fits': {'DATE-OBS': '2024-05-01'},
    '/data/no_time.fits': {'OBJECT': 'M31'},
}


def _header(self, hdu=0, raise_errors=False):
    if self.datafile not in HEADERS:
        raise OSError('not mounted')
    return HEADERS[self.datafile]


class FixPlaceholderDatesTest(TestCase):
    def setUp(self):
        run = ObservationRun.objects.create(name='2024-05-01')

        def datafile(path, hjd, obs_date, file_type='FITS'):
            return DataFile.objects.create(observation_run=run, datafile=path, file_type=file_type, hjd=hjd,
                                           obs_date=obs_date, exptime=30.0, instrument='QHY268M')

        self.date_only = datafile('/data/date_only.fits', MJD0, '2024-05-01')
        self.no_time = datafile('/data/no_time.fits', MJD0, '1858-11-16 12:00:00.000')
        self.unreadable = datafile('/data/unreadable.fits', MJD0, '2024-05-02')
        self.image = datafile('/data/img.jpg', J2000_MIDNIGHT, '2000-01-01 00:00:00', file_type='JPG')
        self.valid = datafile('/data/valid.fits', VALID, '2025-03-01 21:00:00')
        self.unknown = datafile('/data/unknown.fits', -1., '')

        def obj(name, first_hjd, files, override=False):
            o = Object.objects.create(name=name, ra=10., dec=41., first_hjd=first_hjd, first_hjd_override=override)
            o.datafiles.add(*files)
            return o

        self.gets_header_date = obj('A', MJD0, [self.date_only, self.valid])
        self.override = obj('B', MJD0, [self.date_only], override=True)
        self.only_placeholders = obj('C', MJD0, [self.no_time, self.image])
        self.untouched = obj('D', VALID, [self.valid])

    def _run(self, *args):
        out = StringIO()
        with patch.object(DataFile, 'get_fits_header', _header):
            call_command('fix_placeholder_dates', *args, stdout=out)
        return out.getvalue()

    def _times(self):
        return {
            f.datafile: (f.hjd, f.obs_date)
            for f in DataFile.objects.all()
        }

    def _first(self):
        return dict(Object.objects.values_list('name', 'first_hjd'))

    def test_files_and_objects(self):
        self._run()
        times = self._times()
        self.assertAlmostEqual(times['/data/date_only.fits'][0], MAY_1)
        self.assertEqual(times['/data/date_only.fits'][1], '2024-05-01')
        self.assertEqual(times['/data/no_time.fits'], (-1., ''))
        self.assertEqual(times['/data/unreadable.fits'], (-1., '2024-05-02'))  # real date string kept
        self.assertEqual(times['/data/img.jpg'], (-1., ''))
        self.assertEqual(times['/data/valid.fits'], (VALID, '2025-03-01 21:00:00'))
        self.assertEqual(times['/data/unknown.fits'], (-1., ''))

        first = self._first()
        self.assertAlmostEqual(first['A'], MAY_1)
        self.assertEqual(first['B'], MJD0)  # first_hjd_override
        self.assertEqual(first['C'], 0.)
        self.assertEqual(first['D'], VALID)

    def test_only_time_fields_with_reason(self):
        self._run()
        self.date_only.refresh_from_db()
        self.assertEqual((self.date_only.exptime, self.date_only.instrument), (30.0, 'QHY268M'))
        self.assertEqual(self.date_only.history.latest().history_change_reason, 'task:fix_placeholder_dates')
        self.assertEqual(self.valid.history.count(), 1)
        self.assertEqual(self.unknown.history.count(), 1)

    def test_dry_run_reports_without_writing(self):
        times, first = self._times(), self._first()
        output = self._run('--dry-run', '--list')
        self.assertEqual(self._times(), times)
        self.assertEqual(self._first(), first)
        self.assertIn('Files with a placeholder time: 4 would change', output)
        self.assertIn('Objects: first_hjd would change for 2', output)
        self.assertIn('/data/img.jpg', output)

    def test_second_run_changes_nothing(self):
        self._run()
        output = self._run()
        self.assertIn('Files with a placeholder time: 0 changed', output)
        self.assertIn('Objects: first_hjd changed for 0', output)
