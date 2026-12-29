"""Public dashboard statistics (start page) and the admin "needs attention" counts."""
from datetime import datetime, timezone

from django.contrib.auth import get_user_model
from django.core.cache import caches
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APITestCase

from objects.models import Object
from obs_run.dashboard import (
    DASHBOARD_CACHE_KEY,
    compute_public_dashboard_stats,
    get_public_dashboard_stats,
)
from obs_run.models import DataFile, ObservationRun
from obs_run.tasks import refresh_dashboard_stats
from obs_run.tests.test_visibility_acl import _grant

User = get_user_model()


def _jd(year, month, day):
    return datetime(year, month, day, 12, tzinfo=timezone.utc).timestamp() / 86400.0 + 2440587.5


def _file(run, exposure_type='LI', exptime=60.0, file_size=1000, **kwargs):
    count = DataFile.objects.count()
    return DataFile.objects.create(
        observation_run=run, datafile=f'/archive/{run.name}/f{count}.fit', file_type='FITS',
        exposure_type=exposure_type, exposure_type_ml=exposure_type, exptime=exptime, file_size=file_size,
        **kwargs,
    )


class DashboardStatsTest(TestCase):
    def setUp(self):
        caches['shared'].clear()
        self.run_old = ObservationRun.objects.create(
            name='run_old', is_public=True, mid_observation_jd=_jd(2024, 1, 10), reduction_status='FR')
        self.run_new = ObservationRun.objects.create(
            name='run_new', is_public=True, mid_observation_jd=_jd(2024, 3, 5), reduction_status='ER',
            spectroscopy=True)
        self.run_nodate = ObservationRun.objects.create(name='run_nodate', is_public=True, mid_observation_jd=0)
        self.run_private = ObservationRun.objects.create(
            name='run_private', is_public=False, mid_observation_jd=_jd(2024, 2, 1))

        self.m67 = Object.objects.create(name='M67', is_public=True, object_type='SC')
        self.m67.observation_run.add(self.run_old, self.run_new, self.run_private)
        self.ngc = Object.objects.create(name='NGC 7000', is_public=True, object_type='NE')
        self.ngc.observation_run.add(self.run_new)
        self.hidden = Object.objects.create(name='Hidden', is_public=False, object_type='GA')
        self.hidden.observation_run.add(self.run_private)

        _file(self.run_old, 'LI', exptime=1800)
        _file(self.run_new, 'LI', exptime=1800)
        _file(self.run_new, 'FL', exptime=2)
        _file(self.run_private, 'LI', exptime=3600, file_size=10**9)

    def test_only_public_data_is_counted(self):
        stats = compute_public_dashboard_stats()
        totals = stats['totals']
        self.assertEqual(totals['runs'], 3)
        self.assertEqual(totals['objects'], 2)
        self.assertEqual(totals['files'], 3)
        self.assertEqual(totals['storage_bytes'], 3000)
        self.assertEqual(totals['light_hours'], 1.0)

        by_type = {row['code']: row['count'] for row in stats['objects_by_type']}
        self.assertEqual(by_type['SC'], 1)
        self.assertEqual(by_type['NE'], 1)
        self.assertEqual(by_type['GA'], 0)
        by_exposure = {row['code']: row['count'] for row in stats['files_by_exposure_type']}
        self.assertEqual(by_exposure['LI'], 2)
        self.assertEqual(by_exposure['FL'], 1)
        by_status = {row['code']: row['count'] for row in stats['runs_by_status']}
        self.assertEqual(by_status['ER'], 1)
        self.assertEqual(by_status['FR'], 1)

    def test_runs_per_month_fills_gaps_and_ignores_runs_without_date(self):
        series = compute_public_dashboard_stats()['runs_per_month']
        self.assertEqual([(r['month'], r['count']) for r in series[:3]],
                         [('2024-01', 1), ('2024-02', 0), ('2024-03', 1)])  # private run not counted
        now = datetime.now(tz=timezone.utc)
        self.assertEqual(series[-1]['month'], f'{now.year:04d}-{now.month:02d}')
        self.assertEqual(sum(row['count'] for row in series), 2)

    def test_monthly_series_has_files_light_hours_and_first_observed_objects(self):
        series = compute_public_dashboard_stats()['runs_per_month']
        jan, feb, mar = series[:3]
        self.assertEqual((jan['files'], jan['light_hours'], jan['new_objects']), (1, 0.5, 1))  # M67
        # February only has the private run: its files and the hidden object are not counted
        self.assertEqual((feb['files'], feb['light_hours'], feb['new_objects']), (0, 0, 0))
        # NGC 7000 is first observed in March, M67 was already counted in January; the flat is not light
        self.assertEqual((mar['files'], mar['light_hours'], mar['new_objects']), (2, 0.5, 1))

    def test_top_objects_count_public_runs_only(self):
        top = compute_public_dashboard_stats()['top_objects']
        self.assertEqual([(o['name'], o['n_runs']) for o in top], [('M67', 2), ('NGC 7000', 1)])

    def test_latest_runs_newest_first_with_targets(self):
        latest = compute_public_dashboard_stats()['latest_runs']
        self.assertEqual([r['name'] for r in latest], ['run_new', 'run_old'])
        self.assertEqual([t['name'] for t in latest[0]['targets']], ['M67', 'NGC 7000'])
        self.assertEqual(latest[0]['n_light'], 1)
        self.assertTrue(latest[0]['spectroscopy'])

    def test_task_and_view_share_the_cache_entry(self):
        refresh_dashboard_stats.apply()
        cached = caches['shared'].get(DASHBOARD_CACHE_KEY)
        self.assertIsNotNone(cached)
        ObservationRun.objects.create(name='later', is_public=True)
        # Served from the cache filled by the task, not recomputed
        self.assertEqual(get_public_dashboard_stats()['totals']['runs'], cached['totals']['runs'])

    def test_view_returns_stats(self):
        resp = self.client.get('/api/runs/dashboard/stats/')
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.json()['totals']['runs'], 3)


class DashboardAttentionTest(APITestCase):
    url = '/api/admin/dashboard/attention/'

    def setUp(self):
        caches['shared'].clear()
        run = ObservationRun.objects.create(name='r1', is_public=False, reduction_status='ER')
        _file(run, 'UK')
        _file(run, 'LI', plate_solve_error='no solution')
        self.user = User.objects.create_user(username='curator', password='pw')

    def test_requires_login(self):
        self.assertIn(self.client.get(self.url).status_code, (401, 403))

    def test_user_without_acl_gets_no_items(self):
        self.client.force_authenticate(self.user)
        resp = self.client.get(self.url)
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertEqual(resp.json()['items'], [])

    def test_items_follow_acls(self):
        _grant(self.user, 'acl_datafiles_exposure_type_user')
        self.client.force_authenticate(self.user)
        items = {i['key']: i for i in self.client.get(self.url).json()['items']}
        self.assertEqual(items['exposure_review']['count'], 1)
        self.assertEqual(items['exposure_review']['to'], {'path': '/datafiles', 'query': {'preset': 'exposure_review'}})
        # Any data file ACL shows run reduction errors (also of private runs)
        self.assertEqual(items['reduction_errors']['count'], 1)
        self.assertNotIn('plate_solve_errors', items)
        self.assertNotIn('spectrograph_suggestions', items)

    def test_plate_solve_errors(self):
        _grant(self.user, 'acl_datafiles_plate_solve')
        self.client.force_authenticate(self.user)
        items = {i['key']: i for i in self.client.get(self.url).json()['items']}
        self.assertEqual(items['plate_solve_errors']['count'], 1)
        self.assertNotIn('exposure_review', items)
