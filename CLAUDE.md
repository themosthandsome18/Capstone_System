# Running the tests

## Backend (from `backend/`)

### Local database safety (SEC-NEW-2; local implementation, not deployed)

Treat `backend/.env` as production-connected. Do not read or print its credentials. Normal project settings now reject local non-SQLite
databases before Django application initialization, regardless of DEBUG. Every effective database alias is checked after the existing
`test`/`testserver` SQLite override. This also covers `python -m django`, WSGI/ASGI and scripts using normal settings with `django.setup()`.
There is no local production bypass, including for `changepassword`. Deliberate production administration belongs in the authorized Render environment.

PostgreSQL is permitted only when the exact process environment variable `RENDER=true` is present; a value in `.env` does not authorize it.
Render build/runtime commands keep their existing database configuration. Malformed or missing database settings fail safely without
printing connection details. This is accidental-access prevention, not protection against deliberate settings/code changes or forged process variables.

Environment variables in the shell win over `.env`. The SQLite overrides below remain mandatory for local commands: a nonempty
`DATABASE_URL` still takes precedence over `DB_ENGINE=sqlite`, so it must be cleared. The correct local file is `backend/data/local_dev.sqlite3`.

This has already happened: on 13 Nov 2026 migration 0072 was applied to LIVE from the owner's machine, because a plain `migrate` was used.

Do NOT migrate live by hand before a merge. Proven on 13 Nov 2026: Render runs `manage.py migrate` as part of the deploy (it is in `backend/build.sh`).
Migration 0073 was applied to live 26 seconds after the merge of PR #98. So the earlier manual applies (0070 to 0072) were not needed.
0072 was applied from the owner's machine by a plain `migrate` (confirmed). 0070 and 0071 were applied before their merges, which fits the same
cause, but that is not proven. A migration that is added only needs to be merged; the deploy applies it before the new code serves.

Put the override in front of EVERY `runserver`, `migrate`, `makemigrations`, `showmigrations`, `shell` or script that touches the database.

PowerShell (from `backend\`; the variables stay in that terminal until it is closed):

```
$env:DB_ENGINE="sqlite"; $env:SQLITE_DB_PATH="C:/Capstone_System/backend/data/local_dev.sqlite3"; $env:DATABASE_URL=""; .venv\Scripts\python.exe manage.py runserver
```

Bash (from `backend/`):

```
DB_ENGINE=sqlite SQLITE_DB_PATH=C:/Capstone_System/backend/data/local_dev.sqlite3 DATABASE_URL= DEBUG=true SECRET_KEY=x .venv/Scripts/python.exe manage.py runserver
```

Before a `migrate`, prove where it will go (same prefix; this does not connect to anything):

```
.venv/Scripts/python.exe manage.py shell -c "from django.conf import settings; d = settings.DATABASES['default']; print(d['ENGINE'], d.get('NAME'), d.get('HOST'))"
```

It must print `django.db.backends.sqlite3 C:/Capstone_System/backend/data/local_dev.sqlite3`. If it prints `postgresql` or a Supabase host, the
prefix is not in effect: stop.

### The tests

Connection-free SEC-NEW-2 tests (synthetic configuration; no real `.env` reads, database access or network):

```
venv/Scripts/python.exe -m unittest backend.test_database_safety
```

SEC-NEW-1 standalone security runner (in-memory SQLite; no normal settings or `.env` reads):

```
venv/Scripts/python.exe -m backend.settings_default_users_test
```

```
DB_ENGINE=sqlite SQLITE_DB_PATH=C:/Capstone_System/backend/data/local_dev.sqlite3 DATABASE_URL= DEBUG=true SECRET_KEY=x .venv/Scripts/python.exe manage.py test --parallel 8
```

- The local database is `backend/data/local_dev.sqlite3`, not `db.sqlite3`.
- `--parallel` needs `tblib`: `.venv/Scripts/python.exe -m pip install -r requirements-dev.txt`. Without it the run
  crashes within seconds (`TypeError: cannot pickle 'traceback' object`) as soon as one test is red.
- Measured on an 8-core / 16-thread machine with `--parallel 8`: about 3 minutes, against about 11 minutes without it.
- On 12 Nov 2026, on `main` at `eb5daa3`, the whole suite is 1538 tests (the count grows with every new test),
  9 skipped, and 3 red that are not ours:
  `api.test_owner_status_throttle_postgres` (needs Postgres) and two sanitation tests
  (`test_mobile_sanitation_inspection_creates_establishment_inspection`,
  `test_real_http_contract_auth_creation_edit_and_inspection`). Anything else red is new.

## Frontend (from `frontend/`)

```
rm -f .eslintcache node_modules/.cache/.eslintcache
CI=true npx react-scripts test --watchAll=false --maxWorkers=6
```

Delete `.eslintcache` first, every time.

## How to run them

- Do not run the backend and the frontend suites at the same time. Under that load one frontend test
  (`src/sanitation/pages/PublicCommunityReport.test.js`) failed once and passed alone.
- While fixing something, run only the tests it touches. Run the whole suite once, before pushing.
