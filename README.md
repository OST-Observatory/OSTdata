# Data archive for the OST observatory

In this Django project we are building a website for the data archive of the 
[OST Observatory](polaris.astro.physik.uni-potsdam.de) of the 
[University of Potsdam](www.uni-potsdam.de).
This project is based on the [Astronomical Observation Tracking System
(AOTS)](https://github.com/vosjo/AOTS), primarily developed by Joris (vosjo).

## Installing Django and dependencies

In the following, we will install OSTdata, Django, and all dependencies using a Python virtual environment to avoid conflicts with other packages and projects. The frontend is built with Vue 3 + Vite, which we will install as well.

### 1. Prerequisites

Create a directory where all files and the required Python modules can be placed:

```
mkdir ostdata
cd ostdata
```

For the rest of this guide, we will assume that this directory is located in the user's home directory.

You need the python-dev package (we assume here a Debian system or one of its derivatives, such as Ubuntu). Moreover you should update pip:

```
sudo apt update
sudo apt install python-dev-is-python3
pip install -U pip
```

### 2. Create the virtual environment

Create a new virtual python environment for OSTdata and activate it (Bash syntax):

```
python -m venv ostdata_env
source ostdata_env/bin/activate
```

On Windows computers, run

```
python -m venv ostdata_env
ostdata_env\Scripts\Activate
```

### 3. Clone OSTdata from GitHub

```
git clone https://github.com/OST-Observatory/OSTdata.git
```

### 4. Install the requirements

```
cd OSTdata
pip install -r requirements.txt
```

### 5. Install Node.js (Debian/Ubuntu)

```
sudo apt install -y nodejs npm
```

### 6. Install frontend dependencies

```
cd OSTdata/frontend
npm ci || npm install
```

## Running OSTdata locally

To run OSTdata locally, using the simple sqlite database and the included server:

### 1. Setup the database

Django migrations are **versioned in this repository** (under each app’s `migrations/` folder). After clone or pull, apply them:

```
python manage.py migrate
```

Run `python manage.py makemigrations` only when you change models locally; commit new migration files with your changes.

For a **fresh local database** (empty schema), remove `db.sqlite3` (or drop the PostgreSQL database) and run `migrate` again. Do **not** delete migration files from the repo unless you are intentionally resetting migration history.

In case you want a fresh start (legacy / advanced — usually unnecessary):

```
find . -path "*/migrations/*.py" -not -name "__init__.py" -delete
find . -path "*/migrations/*.pyc"  -delete
```

and drop the database or remove the db.sqlite3 file.

### 2. Create a admin user

```
python manage.py createsuperuser
>>> Username: admin_user_name
>>> Email address: admin@example.com
>>> Password: **********
>>> Password (again): *********
>>> Superuser created successfully.
```

### 3. Start the backend (Django) server

```
python manage.py runserver
```

### 4. Start the frontend (Vue) server

In a different terminal:

```
cd OSTdata/frontend
npm run dev
```

## Set up PostgreSQL for production

This is only necessary if you want to run in production.

Install PostgreSQL:

```
sudo apt install postgresql
```

Start the psql shell:

```
sudo -u postgres psql
```

Create the database, user and connect them:

```
CREATE DATABASE ostdatadb;
CREATE USER ostdatauser WITH PASSWORD 'password';
ALTER ROLE ostdatauser SET client_encoding TO 'utf8';
ALTER ROLE ostdatauser SET default_transaction_isolation TO 'read committed';
ALTER ROLE ostdatauser SET timezone TO 'UTC';
GRANT ALL PRIVILEGES ON DATABASE ostdatadb TO ostdatauser;
```

List all databases:

```
\l
```

Connect to our database and list all tables:

```
\c ostdatadb
\dt
```

To drop the database and recreate it when you want to completely reset everything (the user does not get deleted in this process):

```
DROP DATABASE ostdatadb;
CREATE DATABASE ostdatadb;
GRANT ALL PRIVILEGES ON DATABASE ostdatadb TO ostdatauser;
```

Exit psql:

```
\q
```

## Running OSTdata in production using a PostgreSQL database

Instructions modified from: https://www.digitalocean.com/community/tutorials/how-to-set-up-django-with-postgres-nginx-and-gunicorn-on-ubuntu-18-04

### 1. Create an .env file

To protect secrets like the postgres database password or the Django security
key they are embedded in OSTdata via environment variables. The environment
variables are defined in the .env file in the OSTdata directory. As an example we
provide .env.example.

```
cp ostdata/.env.example  ostdata/.env
```

### 2. Adjust the .env file

In `.env` specify the secret Django security key, the PostgreSQL database password, the server IP and URL, as well as the hostname of the production machine.

```
SECRET_KEY=generate_and_add_your_secret_security_key_here
DATABASE_NAME=ostdatadb
DATABASE_USER=ostdatauser
DATABASE_PASSWORD=your_database_password
DATABASE_HOST=localhost
DATABASE_PORT=
DEVICE=the_name_of_your_device_used_in_production
DJANGO_ENV=production
ALLOWED_HOSTS=server_url,server_ip,localhostlog
DEFAULT_FROM_EMAIL=example@email.com
# When running under a URL prefix (e.g. /data_archive), ensure STATIC_URL matches:
# If FORCE_SCRIPT_NAME=/data_archive → STATIC_URL=/data_archive/static/
STATIC_URL=/data_archive/static/
```

Instructions on how to generate a secret key can be found here: https://tech.serhatteker.com/post/2020-01/django-create-secret-key/

### 3. Setup the database

Migrations are in the repository. On each deploy (or after pulling schema changes):

```
python manage.py migrate
```

Run `makemigrations` only on a development machine when models change; ship the new migration files with the release.

For a **fresh production database**, create an empty PostgreSQL database and run `migrate` once. Do not delete tracked migration files on the server.


### 4. Create a admin user

```
python manage.py createsuperuser
>>> Username: admin_user_name
>>> Email address: admin@example.com
>>> Password: **********
>>> Password (again): *********
>>> Superuser created successfully.
```

You should use a different username instead of admin to increase security.

### 5. Configure frontend base paths

This is needed in production so that the frontend calls the correct backend and resolves assets under the mounted path.
If the site runs under `/data_archive`, set both variables:

```
cd OSTdata/frontend
cat > .env << 'EOF'
VITE_API_BASE=/data_archive/api
VITE_BASE=/data_archive/
EOF
```

If your site runs at the domain root, you can keep the defaults:

```
VITE_API_BASE=/api
VITE_BASE=/
```

### 6. Build the Vue frontend

```
cd OSTdata/frontend
npm run build
```

This produces a `dist/` folder with static assets.

### 7. Collect static files

```
python manage.py collectstatic
```

## Set up Gunicorn

### 1. Create socket unit

```
sudo nano /etc/systemd/system/gunicorn_ostdata.socket
```

Add the following content to this file (adjust the path as needed):

```
[Unit]
Description=gunicorn socket

[Socket]
ListenStream=/path_to_home_dir/ostdata/run/gunicorn.sock

[Install]
WantedBy=sockets.target
```

Replace 'path_to_app_directory' with the actual application directory.

### 2. Define the service file

```
sudo nano /etc/systemd/system/gunicorn_ostdata.service
```

Add the following content to this file:

```
[Unit]
Description=OSTdata gunicorn daemon
Requires=gunicorn_ostdata.socket
After=network.target


[Service]
User=ostdata
Group=www-data
WorkingDirectory=/path_to_home_dir/ostdata/OSTdata
ExecStart=/path_to_home_dir/ostdata/ostdata_env/bin/gunicorn \--workers 3 \
          --timeout 600 \
          --access-logfile - \
          --error-logfile - \
          --capture-output \
          --log-level info \
          --bind unix:/path_to_home_dir/ostdata/run/gunicorn.sock \
          ostdata.wsgi:application

StandardOutput=journal
StandardError=journal
SyslogIdentifier=gunicorn_ostdata


[Install]
WantedBy=multi-user.target
```

Adjust the directories and the user name as needed.

### 3. Start gunicorn and set it up to start at boot

```
sudo systemctl start gunicorn_ostdata.socket
sudo systemctl enable gunicorn_ostdata.socket
```

Check the Gunicorn status and logs:

```
sudo systemctl status gunicorn_ostdata.socket
sudo journalctl -u gunicorn_ostdata.socket
```

Check that a gunicorn.sock file is created:

```
ls /path_to_home_dir/ostdata/OSTdata/OSTdata/run/
>>> gunicorn.sock
```

When changes are made to the gunicorn.service file run:

```
sudo systemctl daemon-reload
sudo systemctl restart gunicorn_ostdata
```

Check status:

```
sudo systemctl status gunicorn_ostdata
```

## Configure Apache web server

We will deploy the website using the Gunicorn Unix socket defined above on an Apache web server. The Apache reverse proxy functionality will be used for this purpose.

The website should be available on a specific subpage. In our case this is "data_archive". For this to work the variable 'FORCE_SCRIPT_NAME' in 'settings_production.py' is set to '/data_archive'.

### 1. Activate proxy modules

In the first step we will activate the necessary proxy modules.

```
sudo a2enmod proxy
sudo a2enmod proxy_http
```

### 2. Configure the virtual host

The second step is to configure the virtual host. Add the following to your virtual host definition in `/etc/apache2/sites-enabled` (the SSL vHost for your domain).

```
SSLProxyEngine on
SSLProxyVerify none
SSLProxyCheckPeerCN off
SSLProxyCheckPeerName off
ProxyPreserveHost On
# Tell Django the original client scheme (required before enabling SECURE_SSL_REDIRECT / HSTS)
RequestHeader set X-Forwarded-Proto "https"

ProxyPass /data_archive/static/ !

Alias "/data_archive/static/" "/path_to_app_directory/ostdata/OSTdata/static/"
# Serve Vite-built assets at /data_archive/assets/ (files live in static/assets/)
Alias "/data_archive/assets/" "/path_to_app_directory/ostdata/OSTdata/static/assets/"
Alias /data_archive/robots.txt "/path_to_app_directory/ostdata/OSTdata/static/robots.txt"


# Serve the SPA shell for all non-API routes under /data_archive
<IfModule mod_rewrite.c>
  RewriteEngine On
  # Do not rewrite API or static
  RewriteCond %{REQUEST_URI} !^/data_archive/(api|static|assets)/ [NC]
  RewriteCond %{REQUEST_URI} !^/data_archive/robots\.txt$ [NC]
  # Rewrite all other /data_archive routes to the built SPA index.html
  RewriteRule ^/data_archive(?:/.*)?$ /data_archive/static/index.html [PT,L]
</IfModule>

Define SOCKET_NAME /path_to_app_directory/ostdata/run/gunicorn.sock
ProxyPass        /data_archive/api unix://${SOCKET_NAME}|http://%{HTTP_HOST}/data_archive/api
ProxyPassReverse /data_archive/api unix://${SOCKET_NAME}|http://%{HTTP_HOST}/data_archive/api
```

The first block ensures that our Django app trusts the proxy, while the `ProxyPass /data_archive/static/ !` line makes sure requests for static files are not proxied (they are served directly by Apache). The next aliases map static files and `robots.txt`. The final block proxies API requests to Gunicorn via the Unix socket. Replace 'path_to_app_directory' with the actual application directory.

### 3. Serve static files

Since Django itself does not serve files, the static files must be served directly from the Apache server. For this purpose, we create a configuration file in "/etc/apache2/conf-available", which we name "data_archive.conf".

Add the following lines to this file:

```
<Directory "/path_to_app_directory/ostdata/OSTdata/static/">
    Require all granted
    Options -Indexes
    AllowOverride None
    # Long-lived caching for fingerprinted assets; adjust if needed
    ExpiresActive On
    ExpiresDefault "access plus 1 year"
    Header set Cache-Control "public, max-age=31536000, immutable"
    # Prevent MIME sniffing issues
    Header always set X-Content-Type-Options "nosniff"
</Directory>
```

As always, replace 'path_to_app_directory' with the correct path.

Activate this configuration file with:

```
sudo a2enconf data_archive
```

### Compression (recommended)

JavaScript, CSS and the API's JSON compress to roughly 10–30 % of their size (object list, 25 per page: 114 KB → 12 KB with gzip).
Check whether the server already compresses:

```
curl -s -o /dev/null -D - -H 'Accept-Encoding: br, gzip' https://<host>/data_archive/ | grep -i content-encoding
curl -s -o /dev/null -D - -H 'Accept-Encoding: br, gzip' 'https://<host>/data_archive/api/objects/?limit=25' | grep -i content-encoding
```

No `content-encoding: br` or `gzip` in the output: enable `mod_deflate` (and `mod_brotli`, Apache ≥ 2.4.26)

```
sudo a2enmod deflate brotli
```

and add to `data_archive.conf` (or the virtual host):

```
<IfModule mod_brotli.c>
    AddOutputFilterByType BROTLI_COMPRESS text/html text/css text/plain application/javascript text/javascript application/json image/svg+xml
</IfModule>
<IfModule !mod_brotli.c>
    AddOutputFilterByType DEFLATE text/html text/css text/plain application/javascript text/javascript application/json image/svg+xml
</IfModule>
```

Images, FITS files and ZIP downloads are not in the list (already compressed or binary). `application/json`
also covers the proxied API responses; they carry no secrets in the body (the CSRF token is a cookie), so
compressing them is not a BREACH risk.

### 4. Restart the Apache server

Restart the Apache web server so that the changes take into effect:

```
sudo systemctl restart apache2
```

The data archive website should now be up and running.

Notes:

- We deploy the Vue SPA through Django’s static pipeline (`collectstatic`). No separate Apache alias for `frontend/dist` is needed.
- Make sure `robots.txt` is available in `static/robots.txt` so it’s served at `/data_archive/robots.txt`.

### Production deploy checklist

After pulling a new release on the server (typical order):

1. **Dependencies** — `pip install -r requirements.txt` (and rebuild frontend / `collectstatic` if the release includes UI changes).
2. **Environment** — `DJANGO_ENV=production` in `ostdata/.env`; session cookies use `SESSION_COOKIE_PATH` / `CSRF_COOKIE_PATH` under `/data_archive`, and app-specific `SESSION_COOKIE_NAME` / `CSRF_COOKIE_NAME` (see `.env.example`).
3. **Database** — `python manage.py migrate` (applies all pending app migrations from the repo).
4. **ACL permissions** — after releases that add new admin permissions:
   ```
   python manage.py sync_acl_staff
   ```
   This bootstraps ACL codenames and adds missing defaults to the `staff` group (non-destructive).
5. **Re-login** — users should sign out and back in so the SPA picks up new permissions and the session-auth cookies (no API tokens).
6. **Services** — restart Gunicorn/Celery/Apache as needed.

**Symptom:** `relation "adminops_auditlogentry" does not exist` on `/api/admin/audit-log/` → run `python manage.py migrate adminops` (migration `adminops.0001_initial`).

**Verify migrations:** `python manage.py showmigrations` — unapplied rows show `[ ]`.

**Migration history:** App migrations in the repo match the production database history (exported 2026-06). New releases after that baseline add numbered migrations on top (e.g. `users.0003_drop_authtoken` for session-auth cleanup on databases that still have `authtoken_token`).

**Note:** `objects.0007_identifer_name_index` keeps the historical typo in the migration name so production `django_migrations` rows stay aligned.

## Directory watcher (automatic ingest)

This project includes a filesystem watcher that monitors your data root and automatically:

- creates new Observation Runs for new top-level directories
- ingests new files below a run
- updates DB paths and run name when a top-level run directory is renamed
- reacts to file modifications (re-extracts header info and updates stats)

Configure environment in `ostdata/.env`:

```
# Absolute directory to watch
DATA_DIRECTORY=/absolute/path/to/data

# Optional: enable periodic FS/DB reconciliation (Celery Beat)
ENABLE_FS_RECONCILE=false

# Optional: watcher tuning
# Debounce window for modified events (seconds)
WATCH_DEBOUNCE_SECONDS=2.0
# Comma-separated list of ignored file suffixes
WATCH_IGNORED_SUFFIXES=.filepart,.bck,.swp
# Delay before processing newly created files (seconds)
WATCH_CREATED_DELAY_SECONDS=20
# Optional stability window (seconds): file size must remain unchanged
WATCH_STABILITY_SECONDS=0
# Use polling instead of inotify (set to 1 for some network mounts, e.g. NFS/CIFS)
WATCH_USE_POLLING=0
# Polling interval in seconds (only used when WATCH_USE_POLLING=1)
WATCH_POLLING_INTERVAL=1.0
```

Run the watcher (manual):

```
python manage.py watch_data
```

Run the watcher as systemd service (recommended):

```
sudo nano /etc/systemd/system/ostdata-watcher.service
```

```
[Unit]
Description=OSTdata directory watcher
After=network.target

[Service]
Type=simple
User=www-data
Group=www-data
WorkingDirectory=/path/to/OSTdata
Environment=PYTHONUNBUFFERED=1
# Optionally load environment from a file (paths, settings overrides)
# EnvironmentFile=/etc/ostdata/ostdata.env
ExecStart=/path/to/venv/bin/python manage.py watch_data
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

Then:

```
sudo systemctl daemon-reload
sudo systemctl enable ostdata-watcher
sudo systemctl start ostdata-watcher
sudo journalctl -u ostdata-watcher -f
```

Notes:

- Only top-level directories are treated as runs. Subfolders are ignored for run create/delete.
- File modifications are debounced (short delay) to avoid re-processing half-written files.
- File moves update the stored path; top-level run renames also update the run name and all paths under it.

Hash-based recovery of renamed files:

- Each DataFile stores file_size and a SHA-256 content_hash computed at ingest and on modification.
- If a rename/move is missed while the watcher is down, the periodic reconcile task scans the expected run directory for files matching the same size and hash and rewrites DB paths accordingly.
- The watcher’s move handler also attempts a hash-based match when it cannot find the original record.

### One-off rename helper

If a run folder was renamed outside the watcher, fix DB names/paths with:

```
python manage.py rename_run OLD_RUN_NAME NEW_RUN_NAME [--data-root /absolute/data]
```

### Optional periodic reconcile (Celery Beat)

To enable an automated reconciliation (verify/correct stored paths to match the current run name and existing files), set in `ostdata/.env`:

```
ENABLE_FS_RECONCILE=true
```

Ensure Celery Beat is running (see Celery section). The task runs daily at 03:00 by default and logs a summary.

### Dashboard stats pre-computation (Celery Beat)

The dashboard on the start page aggregates statistics across all public files, objects, and runs. To keep it fast, a Celery Beat task pre-computes them every 30 minutes (enabled by default; disable with):

```
ENABLE_DASHBOARD_STATS_REFRESH=false
```

The results are cached for 60 minutes (`obs_run/dashboard.py`). The archive volume is the sum of the stored file sizes (`DataFile.file_size`), so no file system walk is needed. The dashboard endpoint serves the cached data and computes it on demand only if the cache is empty.

### Optional Scan Missing Files & Orphans/Hash-Check (Celery Beat)

These maintenance tasks are listed on Admin → Maintenance and can be triggered manually. To run them automatically via Celery Beat:

- **Scan missing files (ingest)**: Walks the archive to ingest files not yet in the DB. Daily at 02:00 when enabled.
  ```
  ENABLE_SCAN_MISSING_FILESYSTEM=true
  ```
- **Orphans & Hash-Drift Check**: Scans for orphan DataFiles and missing/changed hashes. Daily at 03:30 when enabled.
  ```
  ENABLE_ORPHANS_HASHCHECK=true
  ```
- **Unlink non-Light DataFiles from Objects**: Removes Object–DataFile associations for flats, darks, bias, etc. Daily when enabled (default: 05:00).
  ```
  ENABLE_UNLINK_NON_LIGHT_OBJECTS_CLEANUP=true
  # Optional: configure schedule (default: 5:00)
  UNLINK_NON_LIGHT_OBJECTS_HOUR=5   # 0-23
  UNLINK_NON_LIGHT_OBJECTS_MINUTE=0  # 0-59
  ```

You can trigger a manual refresh via:

- **Admin UI**: Navigate to Admin → Maintenance and click "Refresh now" on the "Refresh Dashboard Stats" card.
- **Admin API**: `POST /api/admin/maintenance/refresh-dashboard-stats/`

### Optional plate solving for Light frames (Celery Beat)

OSTdata can automatically plate solve Light frames (excluding spectra) using the external solvers ASTAP and Watney. Plate solving extracts World Coordinate System (WCS) information from astronomical images, including RA/Dec coordinates, field radius, orientation, pixel scale, and FITS WCS parameters.

**Configuration:**

1. Enable plate solving in `ostdata/.env`:

```
PLATE_SOLVING_ENABLED=true
```

2. Install a solver and configure it. ASTAP is tried first, Watney is the fallback; solvers that are
   not installed are skipped (Admin → Plate Solving shows which solvers are available).

   **ASTAP** (recommended): install the Linux command line version `astap_cli` and a star database
   from https://www.hnsky.org/astap.htm (e.g. D80 or D50; by default installed to `/opt/astap`).
   `astap_cli` only looks for the database next to its own executable; the archive therefore passes
   the database directory with `-d` (`ASTAP_DATABASE_DIR`, or found automatically in the directory
   of `astap_cli` and `/opt/astap`). Check with `astap_cli -h`; the Celery worker user needs read
   access to the database files.

```
# ASTAP-specific settings
ASTAP_PATH=astap_cli  # Path to the astap_cli executable (or name in PATH)
ASTAP_DATABASE_DIR=  # Star database directory (-d); empty: found automatically (directory of astap_cli, /opt/astap)
ASTAP_DATABASE=  # Star database name (-D), e.g. d50; empty: ASTAP's choice
ASTAP_TIMEOUT_SECONDS=120  # Timeout of a single ASTAP call
ASTAP_WORK_DIR=  # Temporary links/copies and ASTAP output; empty: system temp directory

# Watney-specific settings
WATNEY_SOLVE_PATH=watney-solve  # Path to watney-solve executable

# Plate solving parameters
PLATE_SOLVING_TOOLS=astap,watney  # Ordered list of tools to try (fallback if one fails)
PLATE_SOLVING_FOV_MARGIN=0.2  # 20% margin for FOV radius calculation
PLATE_SOLVING_MAX_RADIUS=30.0  # Maximum search radius in degrees
PLATE_SOLVING_MIN_RADIUS=0.1  # Minimum search radius in degrees
PLATE_SOLVING_NEARBY_SEARCH_RADIUS=5.0  # Search radius (deg) for nearby mode when ra/dec known
PLATE_SOLVING_TIMEOUT_SECONDS=600  # Time per file and search mode (ASTAP: all retries together)
PLATE_SOLVING_BATCH_SIZE=10  # Files processed per Celery Beat run

# Re-evaluation of plate-solved files (object association)
PLATE_SOLVING_RE_EVAL_COORD_THRESHOLD_ARCMIN=5.0  # Arcmin: re-eval when WCS differs from header by more
PLATE_SOLVING_RE_EVAL_BATCH_SIZE=50  # Files per re-evaluation run
```

3. Ensure Celery Beat is running (see Celery section). The plate solving task runs every 30 minutes by default and processes up to `PLATE_SOLVING_BATCH_SIZE` files per run, files never attempted first. **Each solver gets one chance per file:** when a solver finds no solution (nearby and blind search), this is recorded (`PlateSolveFailure`) and the solver is not tried on that file again. Files stay in the queue only while an available solver has not failed for them yet, e.g. a newly installed solver. Problems of the installation (executable or star database missing) are not recorded as failures. The reasons of every solver are stored in `plate_solve_error` (e.g. `astap nearby: no solution found; watney blind: ...`).

Admin → Plate Solving shows per solver how many unsolved files it failed for; **Reset failures** lets the solver try them again (e.g. after installing a new version of the solver). API: `POST /api/admin/datafiles/plate-solving/reset-failures/` with `{"tool": "astap"}` (or `"all"`). Triggering plate solving for selected files in the admin or the data file list runs in the background and tries all solvers again.

**How ASTAP is used** (`obs_run/astap_solver.py`): archive files are never modified. ASTAP runs in a temporary directory (`-o`, no `-update`) and the solution is read from its `.wcs` file. Raw unsigned 16-bit frames are only linked there; float data, NaN or negative values (stacks, calibrated frames) get a 16-bit copy without the old WCS, stretched linearly and, if that fails, with an asinh stretch. "No solution" is retried with fewer image stars (`-s 100`, `-s 50`); raw one-shot-colour frames get `-check y`. A solution is only stored if both axes have the same scale and rotation, the image corners map to distinct sky positions and the pixel scale is within 20% of the value expected from the header.

**Admin Control:**

Admins can enable/disable the plate solving task without restarting services:

- **Admin UI**: Navigate to Admin → Maintenance and toggle the "Task enabled" switch on the "Plate Solving" card.
- **Admin API**: 
  - Get status: `GET /api/admin/datafiles/plate-solving/task-enabled/`
  - Set status: `POST /api/admin/datafiles/plate-solving/task-enabled/set/` with `{"enabled": true/false}`

The Redis override takes precedence over the `PLATE_SOLVING_ENABLED` setting. If Redis is unavailable, the setting value is used.

**Manual Processing:**

- **Management Command**: Process files retroactively with rate limiting:
  ```
  python manage.py plate_solve_files --limit 100 --rate 2  # Max 2 files per minute
  python manage.py plate_solve_files --dry-run  # Preview without processing
  python manage.py plate_solve_files --force  # Re-solve already solved files
  python manage.py plate_solve_files --retry-failed  # Also try solvers that already failed for a file
  python manage.py plate_solve_files --tool astap  # Only use one solver
  python manage.py plate_solve_files --tool astap --compare --limit 20  # Re-solve solved files without saving, report the deviation
  ```

  `--compare` prints for each file the offset of the image center and of the corners between the stored solution and the new one plus the pixel scale ratio. A matching center with corners far apart means a mirrored or rotated solution; use it after installing a new solver.

- **Admin UI**: Navigate to Admin → Plate Solving to view unsolved files, trigger solving for specific files, and view statistics.

**Nearby vs. Blind Search:**

When a DataFile has valid RA/Dec coordinates in its header, each solver first tries a faster nearby (localized) search. If that fails, it falls back to blind search. The search radius around the header position is `PLATE_SOLVING_NEARBY_SEARCH_RADIUS` (ASTAP `-r`, Watney `--search-radius`); Watney's `--field-radius` and ASTAP's `-fov` (image height) are derived from the FOV of the header.

**Filtering:**

Plate solving is only applied to:
- Light frames (`effective_exposure_type='LI'`)
- Files without spectrograph (`spectrograph='N'`)
- Files not marked as spectroscopy (`spectroscopy=False`)
- Files without `wcs_override` flag set

**Re-evaluation of Plate-Solved Files:**

A Celery Beat task `re_evaluate_plate_solved_files` runs every 2 hours (when plate solving is enabled) to re-run object association (`evaluate_data_file`) for plate-solved files when:

1. **No header coordinates**: The FITS header had no RA/Dec (ra=-1 or dec=-1). The task uses WCS coordinates from plate solving for object lookup and updates the DataFile's ra/dec accordingly.
2. **WCS differs from header**: The plate-solved center (wcs_ra, wcs_dec) differs from the header coordinates (ra, dec) by more than `PLATE_SOLVING_RE_EVAL_COORD_THRESHOLD_ARCMIN` arcminutes (default: 5). The task updates ra/dec from WCS and re-evaluates.

To avoid double evaluation, the task uses a per-file flag `re_evaluated_after_plate_solve` on DataFile. Only files with this flag `False` are considered; after processing (success or skip), the flag is set to `True`. This is independent of Redis persistence.

Configuration:
- `PLATE_SOLVING_RE_EVAL_COORD_THRESHOLD_ARCMIN` (default 5.0): Arcmin threshold for condition 2.
- `PLATE_SOLVING_RE_EVAL_BATCH_SIZE` (default 50): Max files per run.

Admin API: `POST /api/admin/maintenance/re-evaluate-plate-solved/` to trigger manually.

**WCS Data:**

Solved files store WCS information in the `DataFile` model:
- Position: `wcs_ra`, `wcs_dec`, `wcs_ra_hms`, `wcs_dec_dms`
- Field: `wcs_field_radius`, `wcs_field_width`, `wcs_field_height`
- Orientation: `wcs_orientation`, `wcs_pix_scale`, `wcs_parity`
- FITS WCS: `wcs_cd1_1`, `wcs_cd1_2`, `wcs_cd2_1`, `wcs_cd2_2`, `wcs_crpix1`, `wcs_crpix2`, `wcs_crval1`, `wcs_crval2`, `wcs_cdelt1`, `wcs_cdelt2`, `wcs_crota1`, `wcs_crota2`

## Async Download Jobs (Celery)

This project supports asynchronous preparation of ZIP archives for data files using Celery. You can run tasks synchronously (eager mode, no Redis needed) or with Redis for real async behavior. Production notes included below.

Frontend behavior (Data Files tables):

- Observation Run Detail → Data Files:
  - "Download all" and "Download filtered" automatically use the asynchronous download job when more than 5 files are involved. Otherwise, a direct download is used.
  - Progress is polled in the background; once ready, the ZIP download starts automatically (with authentication).
- Object Detail → Data Files:
  - Same behavior as above; this view uses the bulk job (across runs).
- Note: In eager mode (without Redis) jobs run synchronously and the download is usually available immediately.

### 1) Minimal setup (no Redis, eager mode)

- Install dependencies (in your venv):
  - `pip install -r requirements.txt`
- Configure environment:
  - Set `CELERY_TASK_ALWAYS_EAGER=true` (or in `.env`: `CELERY_TASK_ALWAYS_EAGER=1`).
  - No broker or worker is needed; tasks run synchronously in the Django process.
- Use the API:
  - Create job: `POST /api/runs/runs/{run_id}/download-jobs/` with JSON `{ "ids": [..]?, "filters": {..}? }`
  - Poll status: `GET /api/runs/jobs/{job_id}/status`
  - Download when ready: `GET /api/runs/jobs/{job_id}/download`

### 2) Local async setup (Redis via Docker)

- Start Redis (step-by-step):
  
  1. Install Docker if you don’t have it:
     
     - Windows/macOS: install "Docker Desktop" from the official site and start it (ensure it’s running).
     - Linux (Debian/Ubuntu):
       - `sudo apt update`
       - `sudo apt install -y docker.io`
       - Add your user to the docker group so you can run docker without sudo: `sudo usermod -aG docker $USER` and then log out/in (or reboot) once.
  
  2. Verify Docker works: `docker --version` (should print a version) and `docker run hello-world` (should print a hello message).
  
  3. Start a Redis container locally:
     
     - Command:
       
       ```bash
       docker run --name ost-redis -p 6379:6379 -d --restart unless-stopped redis:7-alpine
       ```
       
       - `--name ost-redis`: names the container so you can manage it easily
       - `-p 6379:6379`: maps Redis’ default port to your machine
       - `-d`: runs in background (detached)
       - `--restart unless-stopped`: auto-start on reboot
  
  4. Check it’s running:
     
     - `docker ps` should show a container named `ost-redis` with `0.0.0.0:6379->6379/tcp`
  
  5. Stop/Start later:
     
     - Stop: `docker stop ost-redis`
     - Start again: `docker start ost-redis`

- Configure environment (e.g. in `.env`):
  
  - `CELERY_TASK_ALWAYS_EAGER=0`
  - `CELERY_BROKER_URL=redis://localhost:6379/0`
  - `CELERY_RESULT_BACKEND=redis://localhost:6379/1`

- Run Celery worker (from `OSTdata/`):
  
  - `celery -A ostdata worker -l info`
  - On macOS/Windows, you may add `-P solo`.

- Use the same API endpoints as above. Jobs will run in the background; poll status and download when done.

### 3) Production configuration

- Redis/Broker (local installation on the same server):
  
  1. Install Redis (Debian/Ubuntu):
     
     - `sudo apt update`
     - `sudo apt install -y redis-server`
  
  2. Enable/Start the service:
     
     - `sudo systemctl enable redis-server`
     - `sudo systemctl start redis-server`
     - Check status: `systemctl status redis-server` (should be active/running)
  
  3. Verify Redis is working:
     
     - `redis-cli ping` → should return `PONG`
  
  4. Recommended config (bind to localhost only):
     
     - Edit `/etc/redis/redis.conf` and ensure:
       - `bind 127.0.0.1 ::1` (or at least `127.0.0.1`)
       - `protected-mode yes`
     - Restart Redis: `sudo systemctl restart redis-server`
  
  5. Django/Celery environment (production):
     
     - Prefer defining environment in the systemd units (Environment or EnvironmentFile). Services do not read `/etc/environment` by default.
     
     - Minimal variables (either in an EnvironmentFile or inline in the unit):
       
       - `CELERY_TASK_ALWAYS_EAGER=0`
       - `CELERY_BROKER_URL=redis://127.0.0.1:6379/0`
       - `CELERY_RESULT_BACKEND=redis://127.0.0.1:6379/1`
     
     - Example EnvironmentFile:
       
       ```ini
       # /etc/ostdata/celery.env
       CELERY_TASK_ALWAYS_EAGER=0
       CELERY_BROKER_URL=redis://127.0.0.1:6379/0
       CELERY_RESULT_BACKEND=redis://127.0.0.1:6379/1
       # Optional app vars also used by gunicorn
       DJANGO_SETTINGS_MODULE=ostdata.settings
       SECRET_KEY=...  
       ```
       
       And in the unit:
       
       ```ini
       EnvironmentFile=/etc/ostdata/celery.env
       ```
     
     - About `.env` vs systemd variables: `settings.py` loads `.env`, but values provided by the process environment (systemd Environment/EnvironmentFile) take precedence. You can keep `.env` for defaults and override in systemd as needed.
  
  6. Apply migrations (only needed once per DB after enabling the results backend):
     
     - From your project directory: `python manage.py migrate`
     - If you already ran migrations after adding `django_celery_results`, you can skip this step.

- Workers (systemd services):
  
  - Run Celery under systemd so it starts on boot and is supervised.
  
  - Example unit file `/etc/systemd/system/celery.service`:
    
    ```ini
    [Unit]
    Description=Celery Worker for OSTdata
    After=network.target redis-server.service
    
    [Service]
    Type=simple
    User=www-data
    Group=www-data
    WorkingDirectory=/path/to/OSTdata
    Environment=PYTHONUNBUFFERED=1
    Environment=CELERY_TASK_ALWAYS_EAGER=0
    Environment=CELERY_BROKER_URL=redis://127.0.0.1:6379/0
    Environment=CELERY_RESULT_BACKEND=redis://127.0.0.1:6379/1
    ExecStart=/path/to/venv/bin/celery -A ostdata worker -l info -O fair
    Restart=always
    RestartSec=5
    
    [Install]
    WantedBy=multi-user.target
    ```
  
  - Reload and start:
    
    - `sudo systemctl daemon-reload`
    - `sudo systemctl enable celery`
    - `sudo systemctl start celery`
    - Check logs: `journalctl -u celery -f`
  
  - Optional: Celery Beat for periodic tasks (e.g., cleanup). Create `/etc/systemd/system/celery-beat.service`:
    
    ```ini
    [Unit]
    Description=Celery Beat for OSTdata
    After=network.target redis-server.service
    
    [Service]
    Type=simple
    User=www-data
    Group=www-data
    WorkingDirectory=/path/to/OSTdata
    Environment=PYTHONUNBUFFERED=1
    Environment=CELERY_TASK_ALWAYS_EAGER=0
    Environment=CELERY_BROKER_URL=redis://127.0.0.1:6379/0
    Environment=CELERY_RESULT_BACKEND=redis://127.0.0.1:6379/1
    ExecStart=/path/to/venv/bin/celery -A ostdata beat -l info
    Restart=always
    RestartSec=5
    
    [Install]
    WantedBy=multi-user.target
    ```

  - Optional: a second worker for long background tasks (plate solving, filesystem scans), so download ZIPs never wait behind them: `docs/deploy/celery-queues.md`

- Storage and cleanup:
  
  - Ensure the worker user has read access to data files and write access to a temp directory for ZIPs.
  
  - Cleanup of old ZIPs:
    
    - Built-in option (recommended): enable the Celery Beat task that deletes ZIPs for jobs past `expires_at` and marks them `expired`.
      
      - In `ostdata/.env`:
        
        ```
        ENABLE_DOWNLOAD_CLEANUP=true
        DOWNLOAD_JOB_TTL_HOURS=72
        DOWNLOAD_JOB_RETENTION_DAYS=30
        ```
      
      - Ensure Celery Beat is running (see service example above). Jobs completed by the worker are given an expiry based on `DOWNLOAD_JOB_TTL_HOURS`. The same task deletes job rows (user, run, selection) `DOWNLOAD_JOB_RETENTION_DAYS` after `expires_at`.
    
    - Alternative: a cron job that deletes ZIPs older than N days in your temp directory. The privacy policy states that ZIPs are deleted after 72 hours, so keep the built-in task enabled in production.

- Data protection / retention (stated in the central privacy policy, landing page `static/datenschutz.html#data-archive`; change both together):
  
  - Enabled by default (`ENABLE_PERSONAL_DATA_RETENTION=true`), needs Celery Beat:
    
    - `users.tasks.clear_expired_sessions` (daily 4:40) deletes expired rows from `django_session`.
    - `adminops.tasks.pseudonymise_old_audit_data` (daily 4:50): change-history rows (`django-simple-history`) and `AuditLogEntry` older than `PERSONAL_DATA_RETENTION_DAYS` (default 730 = 2 years) keep their content but lose the acting user (`history_user` / `user` set to NULL). Audit entries about user accounts (`user_role`) also lose the username and old/new profile values (e-mail, names, note).
  
    - `users.tasks.deactivate_departed_ldap_users` (daily 4:55, no-op without LDAP): active LDAP accounts (no usable local password) whose entry is gone from `LDAP_USER_SEARCH_BASE` / `LDAP_USER_FILTER` are deactivated and lose first name, last name and e-mail; the username stays for history and audit log. Local accounts are never touched. Any LDAP error aborts without changes and fails the task; if more than half of the accounts (and more than 3) would be deactivated at once it stops as well — check the search settings, then run `python manage.py deactivate_departed_ldap_users --force` once by hand. Returning members are reactivated by an admin.
  
  - Preview before the first run: `python manage.py pseudonymise_audit_data --dry-run`.
  - Preview the departed-account check: `python manage.py deactivate_departed_ldap_users --dry-run`.
  - Logs: Gunicorn access log and app logs go to journald; the server keeps the journal for 7 days, as the privacy policy states. If the host changes, set `MaxRetentionSec=7day` in `/etc/systemd/journald.conf` (or a drop-in) again.
  
  - Dashboard stats pre-computation: enabled by default (`ENABLE_DASHBOARD_STATS_REFRESH`); requires Celery Beat. It keeps the start page dashboard served from the cache. In production this is the `shared` cache in Redis (database 2 of the broker's Redis, or `SHARED_CACHE_URL`), so the statistics computed by Celery reach all Gunicorn workers (see `docs/deploy/shared-redis-cache.md`).

- Security:
  
  - Keep Redis bound to `127.0.0.1` unless you explicitly need remote access; otherwise firewall the port.
  - Prefer Redis AUTH (`requirepass`) and use `redis://:password@127.0.0.1:6379/0` for Celery broker/result URLs.
  - Anonymous ZIP jobs require `X-Download-Token` (returned once at job creation; never logged). Authenticated jobs are bound to the owning user (admins with job ACLs can override).
  - Synchronous ZIP URLs return `410 Gone`; use the async download-jobs API only.
  - Production OpenAPI/Swagger/ReDoc require staff/superuser; JSON-only API responses (no browsable API).
  - Behind Apache/nginx, forward HTTPS correctly (`RequestHeader set X-Forwarded-Proto "https"` or equivalent) before enabling `SECURE_SSL_REDIRECT` / HSTS, to avoid redirect loops.
  - Enable HSTS (`SECURE_HSTS_SECONDS`) only after a staging test with a working `X-Forwarded-Proto` path.
  - Production LDAP must use `ldaps://` or `LDAP_START_TLS=true` with certificate verification.

### API summary

- `POST /api/runs/runs/{run_id}/download-jobs/` → `{ job_id, job_token? }`
- `GET /api/runs/jobs/{job_id}/status` (+ optional `X-Download-Token`) → `{ status, progress, bytes_total, bytes_done, url? }`
- `POST /api/runs/jobs/{job_id}/cancel` (+ optional `X-Download-Token`) → `{ status }`
- `GET /api/runs/jobs/{job_id}/download` (+ optional `X-Download-Token`) → ZIP file when ready

Payload example for job creation:

```json
{
  "ids": [1, 2, 3],
  "filters": {
    "file_type": "FITS",
    "main_target": "M67",
    "exposure_type": ["LI"],
    "spectroscopy": false,
    "exptime_min": 10,
    "exptime_max": 600,
    "file_name": "light",
    "instrument": "QHY"
  }
}
```

Notes:

- In eager mode, job creation returns immediately and the resulting ZIP can usually be downloaded right away.
- The ZIP is generated on the server’s filesystem; ensure adequate disk space and permissions.

# LDAP Authentication

## SPA authentication (session cookies)

The Vue SPA uses **Django session cookies** (HttpOnly) instead of DRF API tokens. The browser sends `credentials: include` on API requests; unsafe methods (`POST`, `PUT`, `PATCH`, `DELETE`) require a CSRF token from `GET /api/users/auth/csrf/` (`X-CSRFToken` header). Password changes invalidate the current session (re-login required). After deploy, users must sign in once; token-based API clients are no longer supported.

Production serves the app under `/data_archive`; set `SESSION_COOKIE_PATH` and `CSRF_COOKIE_PATH` accordingly (see `.env.example`).

Cookie names are app-specific (`ostdata_sessionid` / `ostdata_csrftoken`) because several Django projects share this host and the framework defaults (`sessionid` / `csrftoken`) would overwrite each other. They are set in `settings_base.py` and overridable via `SESSION_COOKIE_NAME` / `CSRF_COOKIE_NAME`. `CSRF_COOKIE_NAME` must stay in sync with the SPA build (`frontend/.env`: `VITE_CSRF_COOKIE_NAME`); renaming either cookie invalidates existing browser sessions once. Cookie `Path` is defence in depth only — it is not a security boundary against script access.

OSTdata supports LDAP authentication for user login and group membership. The system supports both `memberOf` (standard LDAP/Active Directory) and `memberUid` (Posix groups) attributes for group membership determination.

## Configuration

Add the following environment variables to your `.env` file:

```bash
# LDAP Server Configuration
LDAP_SERVER_URI=ldap://your-ldap-server:389
# For LDAPS (secure LDAP), use: ldaps://your-ldap-server:636
LDAP_START_TLS=false  # Set to true if using STARTTLS
LDAP_BIND_DN=cn=binduser,dc=example,dc=com  # Optional: DN for bind user
LDAP_BIND_PASSWORD=your_bind_password  # Optional: Password for bind user
LDAP_CONNECT_TIMEOUT=5  # Connection timeout in seconds

# User Search Configuration
LDAP_USER_SEARCH_BASE=ou=users,dc=example,dc=com
LDAP_USER_FILTER=(uid=%(user)s)  # Default filter, adjust as needed

# Group Search Configuration (optional, for group-based searches)
LDAP_GROUP_SEARCH_BASE=ou=groups,dc=example,dc=com

# Group DNs for Role Assignment
# These groups determine user roles (staff, superuser, supervisor, student)
LDAP_GROUP_STAFF_DN=cn=staff,ou=groups,dc=example,dc=com
LDAP_GROUP_SUPERUSER_DN=cn=admins,ou=groups,dc=example,dc=com
LDAP_GROUP_SUPERVISOR_DN=cn=supervisors,ou=groups,dc=example,dc=com
LDAP_GROUP_STUDENT_DN=cn=students,ou=groups,dc=example,dc=com
```

## How It Works

1. **Authentication**: When a user logs in, Django attempts to authenticate against LDAP using the configured server and user search settings.

2. **Group Membership**: The system checks group membership in two ways:
   
   - **Primary method**: Uses `memberOf` attribute (standard LDAP/Active Directory)
   - **Fallback method**: If `memberOf` doesn't match, checks `memberUid` attribute (Posix groups)

3. **Role Assignment**: Based on group membership, users are assigned roles:
   
   - `is_staff`: Set if user is member of `LDAP_GROUP_STAFF_DN`
   - `is_superuser`: Set if user is member of `LDAP_GROUP_SUPERUSER_DN`
   - `is_supervisor`: Set if user is member of `LDAP_GROUP_SUPERVISOR_DN` (custom field)
   - `is_student`: Set if user is member of `LDAP_GROUP_STUDENT_DN` (custom field)

4. **User Attributes**: The following LDAP attributes are mapped to Django user fields:
   
   - `givenName` → `first_name`
   - `sn` → `last_name`
   - `mail` → `email`
   - `uid` → `username` (used for login)

## Testing LDAP Configuration

1. **Health Check**: Navigate to `/admin/health` in the admin interface. The LDAP section shows:
   
   - `configured`: Whether LDAP is configured (server URI is set)
   - `can_import`: Whether the Python `ldap` module is available
   - `bind_ok`: Whether the LDAP bind operation succeeds

2. **LDAP Test Tool**: Use the admin LDAP test tool at `/admin/users`:
   
   - Enter a username to test user search
   - The tool displays user attributes and group membership
   - Shows both `memberOf` and `memberUid` group membership

## Troubleshooting

- **"LDAP not configured"**: Ensure `LDAP_SERVER_URI` is set in your `.env` file and Django has been restarted.

- **"bind_ok: Failed"**: Check:
  
  - LDAP server is reachable
  - `LDAP_BIND_DN` and `LDAP_BIND_PASSWORD` are correct (if required)
  - Firewall rules allow connection to LDAP server

- **Login fails**: Verify:
  
  - User exists in LDAP and matches `LDAP_USER_FILTER`
  - User password is correct
  - `LDAP_USER_SEARCH_BASE` is correct

- **Group membership not working**: Check:
  
  - Group DNs are correct and match your LDAP structure
  - User is actually a member of the groups (check via LDAP test tool)
  - If using `memberUid`, ensure the group has `memberUid` attributes set

## Notes

- After changing LDAP configuration, restart Django (or Gunicorn) for changes to take effect.
- The system creates Django user records automatically on first LDAP login.
- User attributes are synced from LDAP on each login (`AUTH_LDAP_ALWAYS_UPDATE_USER` is enabled).
- Group membership is checked on each login and user roles are updated accordingly.
- Both `memberOf` and `memberUid` group membership methods are supported simultaneously.

# Access Control (ACL) for Admin Features

The project uses a lightweight ACL on top of Django auth to control access to admin features. Superusers bypass all checks. Roles (staff, supervisor, student) are represented by Django Groups, and a set of custom Permissions (codenames) is attached to the `User` content type.

- Permissions (subset):
  
  - Users: `users.acl_users_view`, `users.acl_users_edit_roles`, `users.acl_users_delete`
  - Audit log: `users.acl_admin_audit_log_view` (Admin → Audit log; API `GET /api/admin/audit-log/`)
  - Objects: `users.acl_objects_view_private`, `users.acl_objects_edit`, `users.acl_objects_merge`, `users.acl_objects_delete`
  - Runs: `users.acl_runs_edit`, `users.acl_runs_publish`, `users.acl_runs_delete`
  - Tags: `users.acl_tags_manage`
  - Jobs: `users.acl_jobs_view_all`, `users.acl_jobs_cancel_any`, `users.acl_jobs_ttl_modify`
  - Maintenance: `users.acl_maintenance_cleanup`, `users.acl_maintenance_reconcile`, `users.acl_maintenance_orphans`
  - Banner: `users.acl_banner_manage`
  - System: `users.acl_system_health_view`, `users.acl_system_settings_view`

- Defaults:
  
  - Groups `staff`, `supervisor`, `student` are created automatically together with sensible default permission sets on first access to the ACL endpoint.
  - On login, the system syncs flags (`is_staff`, `is_supervisor`, `is_student`) to membership in the respective Django Groups to keep ACLs consistent.

- Admin API to manage ACL:
  
  - GET `/api/users/admin/acl/` → returns `{ groups, permissions, matrix }`
  - POST `/api/users/admin/acl/set` with `{ matrix: { groupName: [permissionCodenames...] } }`

- UI:
  
  - Admin → Users: includes an “ACL” matrix to set permissions per role.
  - Admin routes are additionally guarded on the frontend:
    - Health requires `acl_system_health_view`
    - Maintenance requires at least one of `acl_maintenance_*` or `acl_banner_manage`
    - Users requires `acl_users_view`
  - Buttons and actions in Jobs, Objects, Runs and Tags are shown/disabled according to the user’s permissions; missing rights show a tooltip “No permission”.

Notes:

- Backend endpoints enforce permissions regardless of UI state.
- Superuser bypasses all ACL checks.
- If you change Group memberships manually (e.g. via Django admin), the changes take effect immediately; on next login the role flags are synced.

# Admin audit log

The admin UI (**Admin → Audit log**) merges `django-simple-history` rows with dedicated `AuditLogEntry` records (ACL changes, banner, download jobs, user roles, etc.).

**Access:** permission `users.acl_admin_audit_log_view` (included in default `staff` and `supervisor` ACL sets). Superusers bypass all checks.

**First-time / upgrade deploy:**

1. Apply migrations (creates `adminops_auditlogentry`):
   ```
   python manage.py migrate adminops
   ```
   (Included in a full `python manage.py migrate`.)
2. Sync ACL codenames and staff defaults:
   ```
   python manage.py sync_acl_staff
   ```
3. **Re-login** — affected users must sign in again so the SPA receives `acl_admin_audit_log_view` in the session user payload.

Grant access manually via Admin → Users → ACL matrix, or assign the user to a group that has `acl_admin_audit_log_view`.

# Acknowledgements

This projects uses code from the following projects:

* The .ser parser from the [PlanetarySystemStacker (PSS)](https://github.com/Rolf-Hempel/PlanetarySystemStacker)
