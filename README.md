# AltiumParser

A Flask application that monitors an Altium workspace component library through the Nexar GraphQL API. It saves snapshots in SQLite and compares them to identify added, removed, updated, and replaced component revisions.

The application includes a browser dashboard, a JSON API, optional authentication, and SMTP email alerts.

## How it works

Running `python run.py` starts the web server and a background monitor. The monitor fetches all component pages immediately, saves a baseline, and repeats after each polling interval (two hours by default). Later snapshots are compared with the previous snapshot.

Comparisons include component names, comments, descriptions, folders, and parameter types and values. Revision detection pairs added and removed components whose names share a prefix and end in a numeric revision, such as `CMP-052-000587-1` and `CMP-052-000587-2`.

Snapshots older than two days are pruned by default. Comparisons describe differences between stored snapshots; intermediate changes between polls are not recorded.

## Local setup

Use Python 3.11 or newer. The Docker image uses Python 3.13. You also need a Nexar access token with access to your Altium workspace.

From the project directory, run these commands in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

If `.env` already exists, edit it instead of copying over it. Set at least:

```dotenv
NEXAR_ACCESS_TOKEN=your-access-token
NEXAR_WORKSPACE_URL=https://your-workspace.365.altium.com/
DATABASE_PATH=data/altium_components.db
HOST=127.0.0.1
PORT=8000
VERIFY_TLS=true
```

Then start the application:

```powershell
.\.venv\Scripts\python.exe run.py
```

On Linux or macOS, use `python3 -m venv .venv`, `.venv/bin/python -m pip install -r requirements.txt`, and `.venv/bin/python run.py`. Copy the configuration with `cp .env.example .env`.

Open [the dashboard](http://localhost:8000/ui) or [the health endpoint](http://localhost:8000/health). The dashboard supports the latest comparison, a lookback in minutes, relative day ranges, absolute date ranges, and manual snapshots. `/ui/settings` saves Nexar settings to the configured environment file and refreshes the running monitor client.

The first snapshot establishes the baseline. A latest comparison requires at least two snapshots; use the dashboard's manual snapshot action to collect another without waiting for the next poll.

## Docker

Install Docker with Compose, create `.env` from `.env.example`, and supply your Nexar token and workspace URL. Use these container settings:

```dotenv
HOST=0.0.0.0
PORT=8000
DATABASE_HOST_DIR=./db
DATABASE_PATH=/var/lib/altium-monitor-db/altium_components.db
```

```sh
docker compose up -d --build
docker compose logs -f
docker compose down
```

Compose mounts `./db` (or `DATABASE_HOST_DIR`) at `/var/lib/altium-monitor-db` and `./data` at `/app/data`. Keep the database inside a mounted directory so snapshots persist when the container is replaced. The port mapping targets container port `8000`; keep `PORT=8000` unless you also adjust the mapping.

The current image does not copy or mount `.env` or `email_recipients.txt`. Environment variables are supplied through Compose's `env_file`. To persist dashboard settings, explicitly mount a writable environment file and set `ENV_FILE_PATH` to its container path. Recreate the container after editing that file so Compose reloads its environment. For email recipients, use `EMAIL_TO` or mount a recipient file and point `EMAIL_TO_FILE` to it.

For Debian-based servers, `bash scripts/setup_server.sh` installs Docker packages if needed, enables Docker, prepares configuration and storage directories, and attempts to start the stack when its placeholder checks pass. It requires administrative privileges and may add your user to the Docker group.

## Configuration

The application loads `.env` from the working directory. Existing process environment variables take precedence. The defaults below come from `app/config.py`; `.env.example` may override them.

| Variable | Default | Purpose |
| --- | --- | --- |
| `NEXAR_ACCESS_TOKEN` | Empty; required | Token used for Nexar requests. |
| `NEXAR_WORKSPACE_URL` | Empty; required | Workspace URL; falls back to `ALTIUM_WORKSPACE_URL`. |
| `DATABASE_PATH` | `data/altium_components.db` | SQLite database location. |
| `PAGE_SIZE` | `100` | Components requested per API page. |
| `POLL_INTERVAL_SECONDS` | `7200` | Delay after each monitor cycle. |
| `SNAPSHOT_RETENTION_DAYS` | `2` | Snapshot history to retain; a negative value disables pruning. |
| `REQUEST_TIMEOUT` | `30` | HTTP timeout in seconds. |
| `VERIFY_TLS` | `false` | TLS verification for Nexar and OIDC discovery requests; set to `true` for normal use. |
| `HOST` / `PORT` | `0.0.0.0` / `8000` | Web server bind address and port. |
| `SECRET_KEY` | `change-me-in-production` | Flask session signing key; replace for deployment. |
| `ENV_FILE_PATH` | `.env` | File read and updated by dashboard settings; does not change the startup dotenv path. |

`NEXAR_CLIENT_ID` and `NEXAR_CLIENT_SECRET` can be saved through settings, but the monitor currently uses `NEXAR_ACCESS_TOKEN` directly. It does not automatically obtain or refresh tokens. Update the access token through settings or restart with an updated environment when it expires.

### Authentication

Browser login and API bearer authentication are configured separately:

- Set `WEB_LOGIN_REQUIRED=true`, `WEB_USERNAME`, and `WEB_PASSWORD` to enable dashboard login. All three are required. Passwords can be plain text or Werkzeug `scrypt:` / `pbkdf2:` hashes.
- Set `AUTH_REQUIRED=true` to enable OIDC bearer validation. Configure `OIDC_ISSUER_URL` for discovery or provide `OIDC_JWKS_URL` directly. Set `OIDC_AUDIENCE` and, if needed, `OIDC_ALGORITHMS` (default `RS256`).
- `AUTH_EXEMPT_PATHS` defaults to `/health,/,/login,/logout,/ui,/static/`. A trailing slash matches a path prefix. The default `/` entry therefore exempts every route from bearer validation. To protect API routes while allowing browser routes, explicitly use `/health,/login,/logout,/ui,/ui/,/static/`; the root redirect will then also require a bearer token.

Protect dashboard access before exposing the settings page, which can update credentials. Keep access tokens and passwords out of version control. The included server is Flask's development server. Importing `run:app` in another server does not start the background monitor; that deployment must explicitly manage monitor startup and avoid starting duplicate polling threads across workers.

### Email alerts

Set `EMAIL_ALERTS_ENABLED=true`, `SMTP_HOST`, `EMAIL_FROM`, and recipients to enable monitor error alerts. Set `EMAIL_DIFF_ALERTS_ENABLED=true` as well to send alerts when component changes are detected.

Recipients come from `EMAIL_TO_FILE` (default `email_recipients.txt`) when it contains addresses, otherwise from comma-separated `EMAIL_TO`. Recipient files accept one address per line or comma-separated addresses; blank lines and lines beginning with `#` are ignored.

Optional settings:

| Variable | Default |
| --- | --- |
| `SMTP_PORT` | `587` |
| `SMTP_USERNAME` / `SMTP_PASSWORD` | Empty |
| `SMTP_USE_TLS` | `true` (STARTTLS) |
| `SMTP_USE_SSL` | `false` (implicit TLS; takes precedence over STARTTLS) |
| `EMAIL_SUBJECT_PREFIX` | `[Altium Monitor]` |
| `EMAIL_DIFF_MAX_DETAILS` | `20` |

## JSON API

| Method | Endpoint | Description |
| --- | --- | --- |
| GET | `/health` | Application status, latest snapshot ID, and monitor state/error. |
| GET | `/snapshots/latest` | Latest snapshot metadata. |
| GET | `/snapshots/latest/raw?limit=10` | Stored rows from the latest snapshot; default limit is 10. |
| GET | `/diff/latest` | Compare the two latest snapshots. |
| GET | `/diff?minutes=10` | Compare the snapshot at or before the lookback time with the latest snapshot. |
| GET | `/diff/range?fromDaysAgo=2&toDaysAgo=0` | Compare snapshots for relative day boundaries. |
| GET | `/diff/range?from=2026-11-08T00:00:00Z&to=2026-11-09T00:00:00Z` | Compare snapshots for absolute time boundaries. |

```powershell
Invoke-RestMethod 'http://localhost:8000/health'
Invoke-RestMethod 'http://localhost:8000/diff/latest'
Invoke-RestMethod 'http://localhost:8000/diff?minutes=120'
```

When bearer authentication is configured and enforced, send `Authorization: Bearer <token>`.

Diff responses contain `summary`, `added`, `removed`, `updated`, and `revisionChanged`, plus snapshot metadata. Updated and revision entries include `before`, `after`, `field_changes`, and `parameter_changes`.

Absolute API timestamps use ISO 8601; timestamps without a timezone are interpreted as UTC. Range comparisons choose the snapshot at or before each boundary, falling back to one after it if necessary. Inspect `resolvedRange` to see which snapshots were selected. These endpoints compare the resolved snapshots rather than aggregating every change within the interval.

Invalid API query values return `400`; missing required snapshot history generally returns `404`. Increase retention if you need older comparisons. `/health` reports `status: "ok"` even when polling fails, so inspect `monitor.last_error` as well.

A Postman collection is available at [postman/altium-monitor.postman_collection.json](postman/altium-monitor.postman_collection.json).

## Project layout

```text
app/
  auth.py           OIDC bearer authentication
  config.py         Environment configuration
  diffing.py        Component and revision comparison
  env_store.py      Dashboard environment-file persistence
  monitor.py        Background polling and monitor state
  nexar_client.py   Nexar GraphQL client and pagination
  notifier.py       SMTP notifications
  runtime.py        Monitor/client lifecycle
  service.py        Snapshot and comparison operations
  storage.py        SQLite persistence and retention
  ui.py             Dashboard, login, and settings routes
  web.py            JSON API routes
  templates/        Flask HTML templates
postman/            API request collection
scripts/            Debian server setup helper
tests/              Unit tests and standalone utility scripts
run.py              Web server and monitor entry point
```

## Tests

Run the application's unit tests from the project root:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_app.py"
.\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_api.py"
```

These suites use temporary databases and test clients. Other files under `tests/` include standalone API and component utilities; inspect their configuration and behavior before running them against a workspace.
