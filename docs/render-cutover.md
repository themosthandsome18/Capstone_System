# Render Free cutover: reviewed procedure, NOT deployment authorization

This implementation is pending final owner review. It has not been deployed.
The existing start command `backend.wsgi:application` BYPASSES the cutover gate.
Every phase must use `cutover_wsgi:application` from the backend root:

```
gunicorn cutover_wsgi:application --worker-class gthread --workers 1 --threads 4 --timeout 120
```

Use `bash build.sh` as build command. Mode values below are proposed deployment
configuration, never request/header parameters. Keep Auto-Deploy OFF for both
services. No keys, credentials or production environment values belong in this file.

| Phase | CAPSTONE_BUILD_MODE | CAPSTONE_RUNTIME_MODE | Effect |
| --- | --- | --- | --- |
| Maintenance bridge / recovery | maintenance | maintenance | No Django, collectstatic, migrations, upload processing or database connection |
| Approved upgrade | upgrade | candidate | Validates canonical history/schema and exact pending suffix, migrates through 0089, then collectstatic |
| Candidate acceptance | serve | candidate | Requires schema through 0089; collectstatic only, no migrations |
| Reopen | serve | open | Same reviewed backend; compatible schema required; no migrations |

Missing/invalid build modes/combinations stop the build before pip/Django.
Missing/invalid runtime mode denies application traffic without importing Django.
Candidate/open startup refuses missing/inconsistent schema or unsafe seed/router
configuration. The database must be the single default PostgreSQL database;
production initialization requires the process's RENDER=true marker.

## Runtime contract

`GET/HEAD /cutover/health/` is the explicit cutover liveness/readiness endpoint.
Maintenance reports application_ready=false. Candidate/open report true only after
schema/history checks. Do not use `/api/health/` as proof of migration readiness.
All denied requests return generic503, Retry-After:60 and Cache-Control:no-store
without reading the request body or passing to Django.

Candidate is default-deny, including admin, registration, uploads, cron endpoints,
all inspection mutations and unreviewed GETs. Only these normal existing endpoints
are forwarded, with their existing authentication/permissions unchanged:

- POST/OPTIONS `/api/auth/login/` (the ONLY allowed credential/business POST).
- GET/HEAD/OPTIONS `/api/sanitation/inspections/` and numeric inspection detail.
- GET/HEAD/OPTIONS `/api/sanitation/establishments/<id>/requirement-state/`.

Login intentionally writes bounded account/aggregate admission records and tokens,
last-login/profile metadata as existing code requires. Candidate is not a SQL
read-only database session. USE_SEED_DATA must be false; GET is not assumed safe.
Use only designated authorized existing accounts for separately approved acceptance.
Open forwards the normal app; it does not change authorization, tokens or throttles.
The gate protects HTTP only: stop all separate cleanup/ORM/import/SQL writers.

## Application environment variables (names and meaning only)

- `PORTAL_REQUIREMENT_NOTES_FROM`: an ISO 8601 datetime WITH a timezone (for example the
  release moment). The Establishment Portal shows a requirement's inspection note only when
  the current finalized inspection was finalized at or after this moment; inspections without
  a recorded finalization time never qualify. Unset, empty or invalid: the portal shows no
  notes at all (fail-safe; the value is never logged). Staff web and the staff app always show
  all notes. No migration; changing it needs no cutover, only the normal environment update.

## Exact migration guard and limits

Baseline0078 must be recorded. Pending operations must be exactly a forward suffix
of 0079..0089; other apps' pending migrations, reversals, later API leaves, unknown
API history and recorder/schema mismatches stop execution. The guard checks new
column types/nullability/database defaults, admission key/index, Tourism linkage
FK/unique/provenance and base-inspection FK. No fake, automatic reconciliation,
backfill or reverse migration is performed. Equivalent but differently defined
constraints may be rejected: investigate; do not bypass the guard.

0080's existing atomic migration owns catalogue conflict detection. Earlier0079
can remain committed if0080 aborts. Never describe the whole batch as one transaction.
0084 stays frozen (SHA256 09d560752d00d4fd388a08b89e1cc707e6d864b3c7e1e991aab51b73d28c5b6a);
its external application/sharing history remains UNKNOWN.
0085 has no persistent database default for base_inspection_known_empty. The old
INSERT fails23502 after upgrade; do not add a default or fabricate historical bases.
The preflight is not a concurrent DBA lock: exclusive release ownership is required.
0086 (2026-11-29) adds only `api_userprofile.sanitation_account_type` varchar(32) NOT NULL with a persistent
database default ('' , checked by the gate as `''::character varying`), so the previous backend can keep
inserting profiles while a deploy replaces it. No backfill; its reverse drops the column.
0087 (Establishment archive, prepared 2026-11-30, not deployed) adds to `api_sanitaryestablishment`
`is_archived` bool NOT NULL default `false`, `archived_at` timestamptz NULL, `archived_by_id` int4 NULL
(FK auth_user, checked) and `archive_reason` text NOT NULL default `''::text`, plus a valid
`san_est_archived_idx` btree index (checked). Release runbook: [release-0087-establishment-archive.md](release-0087-establishment-archive.md).
0088 (Resort starting price, prepared 2026-12-07, not deployed) adds to `api_resort` one column, `starting_price`
numeric(10,2) NULL with no database default (checked as `numeric`, nullable, no default). No backfill; reverse drops the column.
Release runbook: [release-0088-resort-starting-price.md](release-0088-resort-starting-price.md).
0089 (Resort price range, prepared 2026-12-07, not deployed) adds to `api_resort` one more column, `price_up_to`
numeric(10,2) NULL with no database default (checked as `numeric`, nullable, no default). No backfill; reverse drops the column.
Release runbook: [release-0089-resort-price-up-to.md](release-0089-resort-price-up-to.md).


## Controlled sequence (separate explicit owner release approval required)

1. Establish actual production history/schema/catalogue compatibility, a recent
   private backup and successful isolated restore; complete client/regression gates.
   Pin approved code SHA/configuration and record a recovery artifact. Confirm
   Auto-Deploy OFF, no queued deployments and enough included pipeline capacity.
2. Pause notification scheduler and all independent database/cleanup writers.
   Announce a backend outage; do not promise unrelated API reads during migration.
3. Deploy maintenance/maintenance FIRST using the gate start command. This build
   performs no migrations. Old requests may finish before closure. Confirm explicit
   maintenance health and503s across login, web/mobile writes, admin and scheduler.
4. WAIT for actual previous-instance retirement. Render documents60seconds before
   SIGTERM, then the configured shutdown delay (default30seconds, configurable).
   Live status alone is insufficient. Require old-process exit and in-flight work
   drained/terminated; if shutdown evidence is unavailable, STOP before migrations.
   Check no other writers remain. Recheck schema/history evidence at this boundary.
5. With maintenance the serving predecessor, deploy upgrade/candidate. Retain stable
   application/tracking keys. Never permit old/new login or cleanup workers together.
   A failed build/start must leave maintenance serving, not the pre-security backend.
6. Require schema readiness and separately approved candidate login/read smoke tests.
   Confirm protected mutations still503 with no DML/uploads, no history/permit changes.
   Deploy compatible React while inspection writes remain closed. Resolve mobileM1/R1
   and old-APK handling before opening inspection writes.
7. Reopen with serve/open, SAME reviewed code and compatible schema. No migrations.
   Complete approved write/permission/token smoke tests, then restore schedulers.
   All mode changes are deployments, not instant kill switches. Do not migrate
   during their draining window. Existing in-flight writes may already have committed.

## Failure and recovery

-0080 abort: remain in maintenance; inspect committed history and atomic rollback;
 never modify the catalogue automatically.0079 may already exist.
-New backend startup failure: maintenance stays serving. Database changes remain.
-Login storage failure: fail closed; preserve reservations/keys. Never clear counters,
 trust unverified forwarding headers, or restore unthrottled authentication.
-Unexpected writes: stop progression, retain receipts; do not blindly retry requests
 with unknown commit acknowledgement.
-After opening: restore the VERIFIED database-independent maintenance artifact and
 wait for candidate retirement before any repair. Prefer a reviewed forward fix.
 NO destructive reverse migrations and NO rollback directly to old backend after0085.

Render rollback restores target artifact/start command/environment, skips build,
and does not reverse the database. Free retains only two previous deploys: ensure
maintenance recovery remains available; if not, deploy its pinned reviewed commit
with maintenance/maintenance (no migrations). Verify the recovery target's config;
never blindly choose Previous Deploy. A failed recovery is an outage, not permission
for old incompatible code to write. No paid maintenance mode/shell/predeploy job is assumed.

## Local verification scope

`venv/Scripts/python.exe -B -m unittest test_cutover` is connection-free.
Separate outside-repository receipts cover owned loopback PostgreSQL and independent
WSGI HTTP processes. Those simulate controlled retirement/recovery; they do NOT
prove Render's actual process lifecycle, Gunicorn behavior, dashboard configuration,
production schema, backup restore or device acceptance.

Official references: https://render.com/docs/deploys,
https://render.com/docs/free, https://render.com/docs/rollbacks,
https://render.com/docs/maintenance-mode.
