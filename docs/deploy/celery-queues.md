# Optional: separate Celery queue for long background tasks

Off by default; without `CELERY_BACKGROUND_QUEUE` every task runs on the default queue `celery` as before.

## Why

Celery runs both what users wait for and long maintenance work on one queue:

| Default queue `celery` (users wait) | Background queue (minutes to hours) |
|---|---|
| `build_zip_task` (download ZIPs, polled by the SPA) | plate solving (`plate_solve_pending_files` every 30 min, `plate_solve_selected_files`, `re_evaluate_plate_solved_files`; up to `PLATE_SOLVING_TIMEOUT_SECONDS` per file) |
| `compute_aux_objects_for_run` (run page polls it) | filesystem scans and hash checks (`reconcile_filesystem`, `scan_missing_filesystem`, `cleanup_orphans_and_hashcheck`, …) |
| `refresh_dashboard_stats` | SIMBAD batches with rate-limit pauses (`process_aux_objects_queue`, `retry_simbad_objects`) |
| | nightly cleanups (sessions, audit data, LDAP, preview cache, …) |

The full list is `CELERY_BACKGROUND_TASKS` in `ostdata/settings_base.py`. When plate solving or a scan occupies
all worker processes, a download ZIP waits until one finishes. With two queues and two workers, downloads
always have their own processes.

## Enable

1. `ostdata/.env`: `CELERY_BACKGROUND_QUEUE=background`
2. Default worker: consume only the default queue. In `/etc/systemd/system/celery.service`:

   ```
   ExecStart=/path/to/venv/bin/celery -A ostdata worker -l info -O fair -Q celery -n default@%%h
   ```

3. New unit `/etc/systemd/system/celery-background.service` (copy of `celery.service`, other `ExecStart`):

   ```
   ExecStart=/path/to/venv/bin/celery -A ostdata worker -l info -O fair -Q background -n background@%%h \
             --concurrency 2 --max-tasks-per-child 50 --max-memory-per-child 2000000
   ```

   - `--concurrency 2`: plate solving is CPU-heavy (ASTAP/Watney); leave cores for the web server and the
     watchdog ingest
   - `--max-tasks-per-child 50`, `--max-memory-per-child 2000000` (KiB, ~2 GB): replace a worker process
     after 50 tasks or when it grew beyond ~2 GB (astropy/matplotlib memory is not always returned). The
     running task always finishes first; nothing is lost
   - `-n …@%%h`: distinct worker names (`%%` because systemd needs `%` escaped)

4. `sudo systemctl daemon-reload && sudo systemctl enable --now celery-background && sudo systemctl restart celery celery-beat gunicorn_ostdata`

   **Order matters:** the background worker must run before the setting is active, else background tasks
   queue up without a consumer (they are not lost, they wait).

## Verify

```bash
celery -A ostdata inspect active_queues        # default@… -> celery, background@… -> background
redis-cli -n 0 llen background                 # waiting background tasks (0 or small)
redis-cli -n 0 llen celery                     # waiting user-facing tasks (should stay ~0)
```

Admin → Health lists both workers. Start a plate solving batch from Admin and, meanwhile, a download ZIP:
the ZIP is built immediately.

## Roll back

1. Remove `CELERY_BACKGROUND_QUEUE` from `ostdata/.env`, restart `celery-beat` and `gunicorn_ostdata`
2. Wait until `redis-cli -n 0 llen background` is 0 (the background worker drains it), then
   `sudo systemctl disable --now celery-background`, and remove `-Q celery` from `celery.service` again
