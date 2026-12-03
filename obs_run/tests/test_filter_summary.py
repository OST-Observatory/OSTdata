"""Filters of the light frames for the archive views: summaries, filter names, list filter and downloads."""
from django.test import TestCase
from rest_framework.test import APITestCase

from objects.models import Object
from obs_run.datafile_filters import apply_datafile_filters
from obs_run.filter_names import filter_sort_key
from obs_run.filter_summary import (
    filter_names,
    object_filter_summary,
    object_spectra_summary,
    objects_observation_summary,
    runs_filter_summary,
)
from obs_run.models import DataFile, ObservationRun


def _file(run, name, image_filter='', exposure_type='LI', exptime=30.0, spectrograph='N'):
    return DataFile.objects.create(
        observation_run=run, datafile=f'/data/{run.name}/{name}.fits', file_type='FITS',
        exposure_type=exposure_type, exptime=exptime, image_filter=image_filter, spectrograph=spectrograph,
    )


class FilterSummaryTest(TestCase):
    def setUp(self):
        self.run = ObservationRun.objects.create(name='2026-11-20', is_public=True)
        self.v1 = _file(self.run, 'v1', 'V', exptime=30)
        self.v2 = _file(self.run, 'v2', 'v', exptime=60)  # other spelling, same filter
        self.r1 = _file(self.run, 'r1', 'R', exptime=-1)  # unknown exposure time
        self.ha = _file(self.run, 'ha', 'H alpha', exptime=120)
        self.none = _file(self.run, 'none', '', exptime=10)
        _file(self.run, 'flat', 'B', exposure_type='FL')  # calibration: not in the summary
        self.spectrum = _file(self.run, 'spectrum', 'V', spectrograph='D')  # spectrum: not in the summary

    def test_run_summary(self):
        summary = runs_filter_summary([self.run.pk])[self.run.pk]
        self.assertEqual(summary, [
            {'filter': 'V', 'n_files': 2, 'exposure_s': 90.0},
            {'filter': 'R', 'n_files': 1, 'exposure_s': 0.0},
            {'filter': 'Ha', 'n_files': 1, 'exposure_s': 120.0},
            {'filter': '', 'n_files': 1, 'exposure_s': 10.0},
        ])

    def test_object_summary_counts_nights(self):
        other = ObservationRun.objects.create(name='2026-11-21', is_public=True)
        galaxy = Object.objects.create(name='M 31', is_public=True, object_type='GA')
        galaxy.datafiles.add(self.v1, self.v2, _file(other, 'v3', 'V', exptime=30), self.ha)
        self.assertEqual(object_filter_summary(galaxy), [
            {'filter': 'V', 'n_files': 3, 'exposure_s': 120.0, 'n_nights': 2},
            {'filter': 'Ha', 'n_files': 1, 'exposure_s': 120.0, 'n_nights': 1},
        ])

    def test_object_spectra_summary_per_spectrograph_and_camera(self):
        other = ObservationRun.objects.create(name='2026-11-24', is_public=True)
        star = Object.objects.create(name='bet Cyg', is_public=True, object_type='ST')
        spectra = [
            _file(self.run, 's1', spectrograph='B', exptime=300),
            _file(other, 's2', spectrograph='B', exptime=600),
            _file(self.run, 's3', spectrograph='D', exptime=120),
            _file(self.run, 'arc', spectrograph='B', exposure_type='WA'),  # calibration: not counted
            self.v1,  # photometry: not counted
        ]
        DataFile.objects.filter(pk__in=[spectra[0].pk, spectra[1].pk]).update(instrument_normalized='QHY 268M')
        star.datafiles.add(*spectra)
        self.assertEqual(object_spectra_summary(star), [
            {'spectrograph': 'D', 'instrument': '', 'n_files': 1, 'exposure_s': 120.0, 'n_nights': 1},
            {'spectrograph': 'B', 'instrument': 'QHY 268M', 'n_files': 2, 'exposure_s': 900.0, 'n_nights': 2},
        ])

    def test_objects_observation_summary_for_a_page(self):
        galaxy = Object.objects.create(name='M 31', is_public=True, object_type='GA')
        star = Object.objects.create(name='bet Cyg', is_public=True, object_type='ST')
        empty = Object.objects.create(name='M 1', is_public=True, object_type='NE')
        galaxy.datafiles.add(self.v1, self.v2, self.ha, self.none)
        baches = _file(self.run, 's2', spectrograph='B', exptime=300)
        star.datafiles.add(self.spectrum, baches)
        # Cameras per filter/spectrograph: two cameras for V, unknown names left out
        DataFile.objects.filter(pk=self.v1.pk).update(instrument_normalized='QHY 600M')
        DataFile.objects.filter(pk=self.v2.pk).update(instrument_normalized='SBIG ST-8')
        DataFile.objects.filter(pk=self.ha.pk).update(instrument_normalized='Unknown')
        DataFile.objects.filter(pk=baches.pk).update(instrument_normalized='QHY 268M')
        summary = objects_observation_summary([galaxy.pk, star.pk, empty.pk])
        self.assertEqual([f['filter'] for f in summary[galaxy.pk]['filters']], ['V', 'Ha', ''])
        v_entry = summary[galaxy.pk]['filters'][0]
        self.assertEqual((v_entry['n_files'], v_entry['exposure_s'], v_entry['instruments']),
                         (2, 90.0, ['QHY 600M', 'SBIG ST-8']))
        self.assertEqual(summary[galaxy.pk]['filters'][1]['instruments'], [])
        self.assertEqual(summary[galaxy.pk]['spectrographs'], [])
        self.assertEqual(summary[star.pk]['spectrographs'], [
            {'spectrograph': 'D', 'n_files': 1, 'exposure_s': 30.0, 'instruments': []},
            {'spectrograph': 'B', 'n_files': 1, 'exposure_s': 300.0, 'instruments': ['QHY 268M']},
        ])
        self.assertEqual(summary[empty.pk], {'filters': [], 'spectrographs': []})

    def test_filter_names_include_calibration_frames(self):
        names = filter_names(DataFile.objects.filter(observation_run=self.run))
        self.assertEqual(names, [
            {'filter': 'B', 'n_files': 1},
            {'filter': 'V', 'n_files': 3},
            {'filter': 'R', 'n_files': 1},
            {'filter': 'Ha', 'n_files': 1},
        ])

    def test_sort_order(self):
        names = ['', 'Custom', 'Ha', 'V', 'SLOAN-g', 'B']
        self.assertEqual(sorted(names, key=filter_sort_key), ['B', 'V', 'Ha', 'SLOAN-g', 'Custom', ''])

    def test_download_filter_matches_all_spellings(self):
        files = apply_datafile_filters(DataFile.objects.filter(observation_run=self.run), {'image_filter': 'v'})
        self.assertEqual(set(files.values_list('pk', flat=True)), {self.v1.pk, self.v2.pk, self.spectrum.pk})


class FilterApiTest(APITestCase):
    def setUp(self):
        self.run = ObservationRun.objects.create(name='2026-11-22', is_public=True)
        self.v = _file(self.run, 'v', 'V')
        self.ha = _file(self.run, 'ha', 'H-Alpha')
        _file(self.run, 'flat', 'B', exposure_type='FL')
        hidden = ObservationRun.objects.create(name='2026-11-23', is_public=False)
        _file(hidden, 'secret', 'OIII')
        self.galaxy = Object.objects.create(name='M 31', is_public=True, object_type='GA')
        self.galaxy.datafiles.add(self.v, self.ha)

    def test_run_list_and_detail_have_filters(self):
        listed = self.client.get('/api/runs/runs/').json()['results']
        run = next(r for r in listed if r['pk'] == self.run.pk)
        self.assertEqual([f['filter'] for f in run['filters']], ['V', 'Ha'])
        detail = self.client.get(f'/api/runs/runs/{self.run.pk}/').json()
        self.assertEqual(detail['filters'], run['filters'])

    def test_run_detail_has_spectra_summary(self):
        spectrum = _file(self.run, 'spectrum', spectrograph='B', exptime=600)
        DataFile.objects.filter(pk=spectrum.pk).update(instrument_normalized='QHY 268M')
        detail = self.client.get(f'/api/runs/runs/{self.run.pk}/').json()
        self.assertEqual(detail['spectra_summary'], [
            {'spectrograph': 'B', 'instrument': 'QHY 268M', 'n_files': 1, 'exposure_s': 600.0, 'n_nights': 1},
        ])
        listed = self.client.get('/api/runs/runs/').json()['results']
        self.assertIsNone(next(r for r in listed if r['pk'] == self.run.pk)['spectra_summary'])

    def test_object_detail_has_filter_summary(self):
        detail = self.client.get(f'/api/objects/{self.galaxy.pk}/').json()
        self.assertEqual([f['filter'] for f in detail['filter_summary']], ['V', 'Ha'])
        self.assertEqual(detail['spectra_summary'], [])
        listed = self.client.get('/api/objects/').json()['results']
        self.assertIsNone(next(o for o in listed if o['pk'] == self.galaxy.pk)['filter_summary'])

    def test_object_lists_have_observations(self):
        for url, key in (('/api/objects/', 'results'), ('/api/objects/vuetify', 'items')):
            listed = self.client.get(url).json()[key]
            galaxy = next(o for o in listed if o['pk'] == self.galaxy.pk)
            self.assertEqual([f['filter'] for f in galaxy['observations']['filters']], ['V', 'Ha'], url)

    def test_run_names_for_selects(self):
        names = self.client.get('/api/runs/runs/names/').json()['results']
        self.assertEqual(names, [{'pk': self.run.pk, 'name': '2026-11-22'}])  # private run left out

    def test_filter_names_of_visible_files(self):
        names = self.client.get('/api/runs/datafiles/filter-names/').json()['results']
        self.assertEqual([n['filter'] for n in names], ['B', 'V', 'Ha'])  # OIII only in a private run
        names = self.client.get('/api/runs/datafiles/filter-names/', {'observation_run': self.run.pk}).json()
        self.assertEqual([n['filter'] for n in names['results']], ['B', 'V', 'Ha'])

    def test_list_filter_and_sorting(self):
        response = self.client.get('/api/runs/datafiles/', {'image_filter': 'Halpha'}).json()
        self.assertEqual([f['pk'] for f in response['results']], [self.ha.pk])
        response = self.client.get('/api/runs/datafiles/', {'observation_run': self.run.pk,
                                                            'ordering': 'filter_normalized'}).json()
        self.assertEqual([f['filter_normalized'] for f in response['results']], ['B', 'Ha', 'V'])
