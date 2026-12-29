"""Optional background queue for long Celery tasks (CELERY_BACKGROUND_QUEUE)."""
import importlib

from django.conf import settings
from django.test import SimpleTestCase, override_settings

from ostdata.celery import app


class CeleryQueuesTest(SimpleTestCase):
    def test_background_tasks_exist(self):
        # A renamed task would silently fall back to the default queue
        for module in {name.rsplit('.', 1)[0] for name in settings.CELERY_BACKGROUND_TASKS}:
            importlib.import_module(module)
        missing = [name for name in settings.CELERY_BACKGROUND_TASKS if name not in app.tasks]
        self.assertEqual(missing, [])

    def test_interactive_tasks_stay_on_the_default_queue(self):
        for name in ('obs_run.tasks.build_zip_task', 'obs_run.tasks.compute_aux_objects_for_run',
                     'obs_run.tasks.refresh_dashboard_stats'):
            self.assertNotIn(name, settings.CELERY_BACKGROUND_TASKS)

    def test_routes_only_when_a_background_queue_is_configured(self):
        if not settings.CELERY_BACKGROUND_QUEUE:
            self.assertEqual(settings.CELERY_TASK_ROUTES, {})

    def test_router_sends_background_tasks_to_the_queue(self):
        routes = {name: {'queue': 'background'} for name in settings.CELERY_BACKGROUND_TASKS}
        with override_settings(CELERY_TASK_ROUTES=routes):
            app.conf.task_routes = routes
            try:
                router = app.amqp.Router()
                self.assertEqual(router.route({}, 'obs_run.tasks.reconcile_filesystem')['queue'].name, 'background')
                self.assertEqual(router.route({}, 'obs_run.tasks.build_zip_task')['queue'].name, 'celery')
            finally:
                app.conf.task_routes = settings.CELERY_TASK_ROUTES
