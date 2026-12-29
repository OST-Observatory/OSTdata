"""
Run and object lists: values computed for the whole page (annotations, page context) and a number of
queries that does not grow with the number of runs, objects or files on the page.
"""
from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APITestCase

from objects.models import Object
from obs_run.models import DataFile, ObservationRun
from obs_run.utils import INSTRUMENT_ALIASES, normalize_alias

RUNS_URL = '/api/runs/runs/?limit=100'
OBJECTS_URL = '/api/objects/?limit=100'
OBJECTS_VUETIFY_URL = '/api/objects/vuetify?limit=100'


def _file(run, name, file_type='FITS', exposure_type='LI', exptime=30.0, hjd=-1, obs_date='',
          air_mass=-1, instrument='', instrument_normalized='', telescope=''):
    return DataFile.objects.create(
        observation_run=run, datafile=f'/data/{run.name}/{name}', file_type=file_type,
        exposure_type=exposure_type, exptime=exptime, hjd=hjd, obs_date=obs_date, air_mass=air_mass,
        instrument=instrument, instrument_normalized=instrument_normalized, telescope=telescope,
    )


class ListQueriesTest(APITestCase):
    def setUp(self):
        cache.clear()  # throttle counters
        self.run_a = ObservationRun.objects.create(name='2023-02-24', is_public=True)
        self.run_b = ObservationRun.objects.create(name='2023-03-01', is_public=True)  # no files
        self.run_c = ObservationRun.objects.create(name='2023-03-05', is_public=True)
        self.l1 = _file(self.run_a, 'l1.fits', exptime=30, hjd=2460000.5, obs_date='2023-02-24 12:00:00',
                        air_mass=1.2, instrument='QHY 600M', instrument_normalized='QHY600M', telescope='CDK20')
        self.l2 = _file(self.run_a, 'l2.fits', exptime=60, hjd=2460000.7, obs_date='2023-02-24 16:48:00',
                        air_mass=1.5, instrument='SBIG STF-8300M', telescope='CDK20')
        # Flat: latest file of the run, but not a science frame of the object
        self.flat = _file(self.run_a, 'flat.fits', exposure_type='FL', exptime=5, hjd=2460000.9,
                          obs_date='2023-02-24 21:36:00', air_mass=3.0)
        # Light without exposure time, airmass and valid HJD
        self.jpg = _file(self.run_a, 'l3.jpg', file_type='JPG', exptime=-1, hjd=2400000.0,
                         obs_date='1858-11-17 00:00:00', air_mass=0)
        self.dark = _file(self.run_c, 'd1.ser', file_type='SER', exposure_type='DA', exptime=10,
                          hjd=2460010.5, obs_date='2023-03-05 00:00:00')
        self.galaxy = Object.objects.create(name='M 31', is_public=True, object_type='GA')
        self.galaxy.observation_run.add(self.run_a, self.run_b, self.run_c)
        self.galaxy.datafiles.add(self.l1, self.l2, self.flat, self.jpg, self.dark)

    # --- runs ---------------------------------------------------------------------------------------

    def _runs_by_pk(self, url=RUNS_URL):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        rows = data['results'] if isinstance(data, dict) else data
        return {row['pk']: row for row in rows}

    def test_run_list_values(self):
        runs = self._runs_by_pk()
        a, b = runs[self.run_a.pk], runs[self.run_b.pk]
        self.assertEqual(a['expo_time'], 95.0)  # all files with a positive exposure time
        self.assertEqual(a['light_expo_time'], 90.0)
        self.assertEqual(a['start_time'], '2023-02-24 12:00:00')  # earliest file with a valid HJD
        self.assertEqual(a['end_time'], '2023-02-24 21:36:00')  # latest file, also a calibration frame
        self.assertEqual(a['objects'], [
            {'pk': self.galaxy.pk, 'name': 'M 31', 'href': f'/objects/{self.galaxy.pk}', 'is_main': True},
        ])
        self.assertEqual((a['n_datafiles'], a['n_fits'], a['n_img'], a['n_light'], a['n_flat']), (4, 3, 1, 3, 1))
        # Run without files: sums 0.0 (not null), default times
        self.assertEqual((b['expo_time'], b['light_expo_time']), (0.0, 0.0))
        self.assertEqual((b['start_time'], b['end_time']), ('2000-01-01T00:00:00Z', '2000-01-01T00:00:00Z'))
        self.assertFalse(b['calibration_only'])
        self.assertTrue(runs[self.run_c.pk]['calibration_only'])

    def test_run_detail_and_object_runs_match_list(self):
        listed = self._runs_by_pk()
        for run in (self.run_a, self.run_b, self.run_c):
            detail = self.client.get(f'/api/runs/runs/{run.pk}/').json()
            for key in ('expo_time', 'light_expo_time', 'start_time', 'end_time', 'objects', 'n_light',
                        'calibration_only'):
                self.assertEqual(detail[key], listed[run.pk][key], (run.name, key))
        object_runs = self._runs_by_pk(f'/api/objects/{self.galaxy.pk}/observation_runs/')
        self.assertEqual(set(object_runs), {self.run_a.pk, self.run_b.pk, self.run_c.pk})
        for pk, row in object_runs.items():
            for key in ('expo_time', 'light_expo_time', 'start_time', 'end_time', 'objects', 'calibration_only'):
                self.assertEqual(row[key], listed[pk][key], (pk, key))

    def test_run_list_queries_do_not_grow_with_runs(self):
        with CaptureQueriesContext(connection) as few:
            self.client.get(RUNS_URL)
        for i in range(5):
            run = ObservationRun.objects.create(name=f'2024-01-0{i + 1}', is_public=True)
            files = [_file(run, f'f{j}.fits', hjd=2460300.5 + j, obs_date='2024-01-01 00:00:00') for j in range(3)]
            obj = Object.objects.create(name=f'Star {i}', is_public=True, object_type='ST')
            obj.observation_run.add(run)
            obj.datafiles.add(*files)
        cache.clear()
        with CaptureQueriesContext(connection) as many:
            self.client.get(RUNS_URL)
        self.assertEqual(len(many), len(few))

    # --- objects ------------------------------------------------------------------------------------

    def _object_row(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        rows = data['results'] if 'results' in data else data['items']  # vuetify list: items
        return next(row for row in rows if row['pk'] == self.galaxy.pk)

    def test_object_list_values(self):
        row = self._object_row(OBJECTS_URL)
        self.assertEqual(row['n_light'], 3)
        self.assertEqual(row['light_expo_time'], 90.0)
        self.assertIsNotNone(row['last_modified'])
        runs = {entry['pk']: entry for entry in row['observation_run']}
        a = runs[self.run_a.pk]
        self.assertEqual(
            {k: a[k] for k in ('n_light', 'expo_time', 'n_fits', 'n_img', 'n_ser', 'n_flat', 'n_dark', 'n_total')},
            {'n_light': 3, 'expo_time': 90.0, 'n_fits': 3, 'n_img': 1, 'n_ser': 0, 'n_flat': 1, 'n_dark': 0,
             'n_total': 4},
        )
        # Normalized name (set by DataFile.save()), else the alias of the header name
        expected = set()
        for f in (self.l1, self.l2, self.flat, self.jpg):
            f.refresh_from_db()
            if f.instrument:
                expected.add(f.instrument_normalized or normalize_alias(f.instrument, INSTRUMENT_ALIASES))
        self.assertEqual(len(expected), 2)
        self.assertEqual(sorted(a['instruments']), sorted(expected))
        self.assertEqual(len(a['telescopes']), 1)
        # Science frames only: the flat (airmass 3.0, latest) and the light without airmass are left out
        self.assertEqual((a['airmass_min'], a['airmass_max']), (1.2, 1.5))
        self.assertEqual((a['observed_start'], a['observed_end']), ('2023-02-24T12:00:00Z', '2023-02-24T16:48:00Z'))
        self.assertEqual(a['href'], f'/observation-runs/{self.run_a.pk}')
        # Run without files of the object
        b = runs[self.run_b.pk]
        self.assertEqual((b['n_total'], b['expo_time'], b['instruments'], b['observed_start']), (0, 0, [], None))
        c = runs[self.run_c.pk]
        self.assertEqual((c['n_light'], c['n_ser'], c['n_dark'], c['airmass_min']), (0, 1, 1, None))

    def test_object_detail_and_vuetify_list_match_list(self):
        listed = self._object_row(OBJECTS_URL)
        vuetify = self._object_row(OBJECTS_VUETIFY_URL)
        detail = self.client.get(f'/api/objects/{self.galaxy.pk}/').json()
        for key in ('observation_run', 'n_light', 'light_expo_time', 'last_modified', 'identifiers'):
            self.assertEqual(vuetify[key], listed[key], key)
            self.assertEqual(detail[key], listed[key], key)

    def test_object_list_queries_do_not_grow_with_objects(self):
        with CaptureQueriesContext(connection) as few:
            self.client.get(OBJECTS_URL)
        for i in range(5):
            run = ObservationRun.objects.create(name=f'2024-02-0{i + 1}', is_public=True)
            obj = Object.objects.create(name=f'NGC {i}', is_public=True, object_type='GA')
            obj.observation_run.add(run, self.run_a)
            obj.datafiles.add(*[_file(run, f'g{j}.fits', hjd=2460350.5 + j) for j in range(3)], self.l1)
        cache.clear()
        with CaptureQueriesContext(connection) as many:
            self.client.get(OBJECTS_URL)
        self.assertEqual(len(many), len(few))
