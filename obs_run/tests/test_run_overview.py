"""Run overview of the run detail page: frames per exposure type, telescopes, cameras, airmass."""
from rest_framework.test import APITestCase

from obs_run.models import DataFile, ObservationRun
from obs_run.run_overview import MAX_EXPTIMES, run_overview


def _file(run, name, exposure_type, exptime=10.0, **fields):
    return DataFile.objects.create(
        observation_run=run, datafile=f'/data/{run.name}/{name}.fits', file_type='FITS',
        exposure_type=exposure_type, exptime=exptime, **fields,
    )


class RunOverviewTest(APITestCase):
    def setUp(self):
        self.run = ObservationRun.objects.create(name='2023-01-19', is_public=True)

    def test_calibration_run(self):
        for i, exptime in enumerate((60, 60, 120, 29.9999999)):
            _file(self.run, f'dark{i}', 'DA', exptime, instrument='QHY600M', ccd_temp=-10.0 - i,
                  binning_x=1, binning_y=1, telescope='CDK 20')
        _file(self.run, 'flat-v', 'FL', 2.5, image_filter='V', filter_normalized='V', binning_x=2, binning_y=2)
        _file(self.run, 'flat-b', 'FL', 3.0, image_filter='B', filter_normalized='B', binning_x=2, binning_y=2)
        _file(self.run, 'bias', 'BI', -1, ccd_temp=-999, instrument='Unknown')
        # Manual label wins over the header (effective exposure type)
        _file(self.run, 'relabelled', 'LI', 60, exposure_type_user='DA', instrument='QHY600M')

        overview = run_overview(self.run)
        self.assertEqual([f['type'] for f in overview['frames']], ['FL', 'DA', 'BI'])
        flats, darks, bias = overview['frames']
        self.assertEqual(darks['n_files'], 5)
        self.assertEqual(darks['exptimes'], [30.0, 60.0, 120.0])
        self.assertEqual(darks['n_exptimes'], 3)
        self.assertEqual(darks['cameras'], ['QHY 600M'])
        self.assertEqual(darks['ccd_temp'], {'min': -13.0, 'max': -10.0})
        self.assertEqual(flats['filters'], ['B', 'V'])
        self.assertEqual(flats['binnings'], ['2x2'])
        self.assertEqual(flats['exposure_s'], 5.5)
        # Unknown exposure time, temperature and camera are left out
        self.assertEqual(bias['exptimes'], [])
        self.assertIsNone(bias['ccd_temp'])
        self.assertEqual(bias['cameras'], [])
        self.assertEqual(overview['cameras'], ['QHY 600M'])
        self.assertEqual(len(overview['telescopes']), 1)
        self.assertIsNone(overview['airmass'])  # no light frames

    def test_lights_airmass_and_exptime_cap(self):
        for i in range(MAX_EXPTIMES + 2):
            _file(self.run, f'light{i}', 'LI', 10 + i, air_mass=1.2 + i / 10)
        _file(self.run, 'dark', 'DA', 10, air_mass=3.0)  # not a light: airmass ignored
        overview = run_overview(self.run)
        lights = overview['frames'][0]
        self.assertEqual(lights['type'], 'LI')
        self.assertEqual(len(lights['exptimes']), MAX_EXPTIMES)
        self.assertEqual(lights['n_exptimes'], MAX_EXPTIMES + 2)
        self.assertEqual(overview['airmass'], {'min': 1.2, 'max': 1.9})

    def test_detail_view_only(self):
        _file(self.run, 'dark', 'DA')
        detail = self.client.get(f'/api/runs/runs/{self.run.pk}/')
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()['overview']['frames'][0]['type'], 'DA')
        listing = self.client.get('/api/runs/runs/')
        self.assertEqual(listing.status_code, 200)
        self.assertIsNone(listing.json()['results'][0]['overview'])
