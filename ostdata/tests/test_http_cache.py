"""Conditional GET of run/object API responses: revalidation, code version and linked files in the ETag."""
from unittest.mock import patch

from rest_framework.test import APITestCase

from objects.models import Object
from obs_run.models import DataFile, ObservationRun


class ConditionalGetTest(APITestCase):
    def setUp(self):
        self.run = ObservationRun.objects.create(name='2026-12-01', is_public=True)
        self.galaxy = Object.objects.create(name='M 31', is_public=True, object_type='GA')

    def test_run_detail_is_revalidated_and_answers_304(self):
        url = f'/api/runs/runs/{self.run.pk}/'
        response = self.client.get(url)
        self.assertEqual(response['Cache-Control'], 'no-cache')  # browsers must not reuse it unasked
        etag = response['ETag']
        self.assertEqual(self.client.get(url, HTTP_IF_NONE_MATCH=etag).status_code, 304)

    def test_new_code_version_invalidates_the_etag(self):
        url = f'/api/runs/runs/{self.run.pk}/'
        etag = self.client.get(url)['ETag']
        # Next release: responses may have new fields (e.g. the filters of a run)
        with patch('ostdata.http_cache.api_version', return_value='next-release'):
            self.assertEqual(self.client.get(url, HTTP_IF_NONE_MATCH=etag).status_code, 200)

    def test_object_detail_is_never_served_stale(self):
        # No validators: browsers do not reuse it heuristically, linked files show up at once
        url = f'/api/objects/{self.galaxy.pk}/'
        self.assertFalse(self.client.get(url).has_header('Last-Modified'))
        datafile = DataFile.objects.create(observation_run=self.run, datafile='/data/m31.fits', file_type='FITS',
                                           exposure_type='LI', image_filter='V')
        self.galaxy.datafiles.add(datafile)
        self.assertEqual([f['filter'] for f in self.client.get(url).json()['filter_summary']], ['V'])

    def test_anonymous_lists_may_be_cached_briefly(self):
        response = self.client.get('/api/runs/runs/')
        self.assertEqual(response['Cache-Control'], 'public, max-age=60')
        self.assertEqual(self.client.get('/api/runs/runs/', HTTP_IF_NONE_MATCH=response['ETag']).status_code, 304)
