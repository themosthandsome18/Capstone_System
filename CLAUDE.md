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

## SEC-NEW-3 local login throttling (UNCOMMITTED; production ingress BLOCKED)

The dedicated `api_login_admission_bucket` table is independent of DatabaseCache. Migration `0079_login_admission_bucket` depends on `0078_apply_client_requirement_list`; it adds only the table and expiry index. The policy is 5 failed attempts per canonical account and 30 per verified client IP per 900 seconds. Sanitation administrator aliases share a key; ordinary case-sensitive username behavior is preserved.

Admission reserves both buckets in a committed transaction before credential checking, using ordered inserts/row locks. Password verification runs outside admission locks. A failure lives 900 seconds from finalization; a pending reservation has a 900-second lease. Success removes only its own reservation. Late, missing or corrupt reservations and unavailable storage fail with generic 503; capacity produces generic 429 and Retry-After. Only confirmed transaction aborts are retried, once. Unknown commit results do not return a successful login/token response; a server-side token row can nevertheless exist after a lost finalization COMMIT acknowledgement. Do not claim that an uncertain commit was rolled back.

`cleanup_login_admission --limit 100` removes only wholly expired buckets with bounded, locked cleanup; login traffic also performs bounded cleanup. No active counters are evicted. With no traffic, expired data is finite and remains until explicit cleanup. Database exhaustion fails closed; there is no arbitrary global-size bound for unlimited distinct identities. HMAC identities use the application secret: all workers need the same secret. Rotating it starts a new counter namespace, so coordinate rotation without a mixed-secret login window; raw identities are not available to rehash old buckets.

Local SQLite and the isolated PostgreSQL runner use socket REMOTE_ADDR and ignore forwarded headers. Normal settings do not enable production header trust. On Render, credential login deliberately returns 503 while ingress trust is unverified. DO NOT PUSH/DEPLOY this implementation as a working production login feature. SEC-NEW-2 is unchanged; never spoof RENDER to run local PostgreSQL through normal settings.

Owned PostgreSQL + real two-process HTTP verification, from `backend/`:

```
venv/Scripts/python.exe -m backend.settings_login_throttle_test
```

This standalone runner never loads normal settings/.env, creates a fresh owned loopback cluster and synthetic data, attests PostgreSQL PID/data directory/listener and each connection, and starts two independently owned HTTP processes. It shuts down owned processes and retains its temporary evidence folder. Do not substitute an existing database or the ordinary manage.py environment. SQLite focused tests use `venv/Scripts/python.exe -m backend.settings_default_users_test api.test_login_admission`; SEC-NEW-2 probes remain `venv/Scripts/python.exe -m unittest backend.test_database_safety`.

Before production IP trust can be reviewed, obtain non-secret dashboard details only: service type and compute plan, native/Docker runtime and start command/bound ports, public/custom-domain proxy paths, private-network reachability and environment isolation, and which services can reach the backend's internal HTTP port. Do not share environment values, credentials or private connection strings. Render's public-edge CF-Connecting-IP guidance alone does not prove that private/direct ingress is trusted. SEC-NEW-4 is not implemented by this change.
