# Release runbook: migration 0088 (Resort starting price)

Status: prepared on branch `tourism/resort-starting-price`, NOT deployed. Running this requires the owner's explicit release
approval. Same shape as the 0087 release ([release-0087-establishment-archive.md](release-0087-establishment-archive.md)): one additive
nullable column, no backfill, so the maintenance-first step is skipped, but a fresh, test-restored backup is mandatory. The general
procedure, modes and failure handling are in [render-cutover.md](render-cutover.md).

**Never deploy, set a mode or run a restore between 05:30 and 06:30 PHT** (the daily window the owner keeps clear). Pick a quiet time
outside it, and not while a demonstration is running.

## What 0088 does

- `api_resort` gains `starting_price`: `numeric(10,2)`, nullable, **no database default**, no backfill. Every existing destination keeps
  NULL ("not set"); the screens then show nothing (never 0).
- It is the lowest price a visitor pays at the destination, in pesos. Staff write it on the web "Edit destination" form (optional
  input "Starting price (₱)"); the Tourism phone app reads it (home cards, destination details). Validation: empty is null, below 0 is
  a 400, more than 2 decimals is a 400, too large for the column is a 400.
- `backend/cutover_wsgi.py` APPROVED now ends at `0088_resort_starting_price` and checks the column (`numeric`, nullable, no default).
  Without this every backend build would be refused. `test_cutover` has the new cases.
- Because the column has no NOT NULL and no default, the previous backend (which never names it) keeps inserting and updating
  destinations while the deploy replaces it.
- **Bootstrap payload:** every resort row of the public tourism bootstrap (`referenceTables.resorts`, `destinations`,
  `featuredDestinations`, `hiddenGems`) now carries `"starting_price"` (22 bytes while null: `"starting_price":null,`). In the fixed
  test world (42 resort rows) the bootstrap moved from 24,764 to 25,688 bytes (+924). The live size grows by about 22 bytes per resort
  row while prices are null, plus the digits of a price once set (e.g. `"1500.00"`). The standing live measurement must be re-based
  after the release (the live bytes before the appContent key move by exactly this much; nothing else may move).
- Reverse drops the column (and so every price entered): avoid it once prices exist; prefer a forward fix or a code-only rollback (the
  old backend ignores the column).

## Compatibility

- Installed Tourism apps (built before this change) ignore the extra key: `Destination.fromJson` reads only the keys it names. They
  keep working; they simply do not show the price until the new Tourism APK is installed.
- The web must be deployed after the backend is open (an old web never sends or shows the price; it is harmless against the new
  backend: a PATCH without the key keeps the stored price).
- A new Tourism APK is a separate, owner-approved step. Its package is `com.mauban.tourism`; it must be signed with the same
  key as the installed app to update in place (the Tourism APK found on the release laptop carries certificate
  `a54f48c7…ac71e`, the same as this machine's debug key).

## Before (owner)

1. Pin the reviewed backend commit and record it. Confirm the branch is merged to `main` (the deploy builds the pinned commit).
2. Confirm Auto-Deploy is OFF and no deploy is queued; enough pipeline minutes are left.
3. Fresh production backup, then a successful test restore into an isolated database (not production). The laptop has PostgreSQL 17.5
   client tools under `C:\Program Files\PostgreSQL\17\bin` (`pg_dump`, `pg_restore`, `psql`, `initdb`, `pg_ctl`; not on PATH). Record
   backup id/time and the restore check (row counts for `api_resort`, `api_touristrecord`, `api_feedbackentry`).
4. Confirm the live migration leaf is `0087_sanitaryestablishment_archive` (no other pending API migration). The gate refuses
   anything else. If 0087 is NOT yet live, run its release first: the gate applies only the exact pending suffix.
5. Pause the notification scheduler (evaluate_due_notifications) and any import/cleanup job for the window.
6. Note the live bootstrap bytes (standing live measurement) before the deploy.

## Upgrade (one deploy)

7. Set `CAPSTONE_BUILD_MODE=upgrade`, `CAPSTONE_RUNTIME_MODE=candidate`; keep every key (SECRET_KEY, TRACKING_CODE_KEY,
   TRACKING_CODE_ENCRYPTION_KEY, PORTAL_REQUIREMENT_NOTES_FROM) unchanged. Start command stays `gunicorn cutover_wsgi:application ...`.
8. Deploy the pinned commit. The build validates history/schema, requires the pending plan to be exactly
   `0088_resort_starting_price` (or `0087` then `0088` if 0087 was still pending), migrates, re-checks, then collectstatic.
9. Check `GET /cutover/health/` reports application_ready=true. Candidate is default-deny: login and the reviewed inspection and
   requirement-state GETs only.

## Candidate checks (read-only)

10. Staff login works. `GET /api/sanitation/inspections/` and one requirement-state GET answer 200.
11. Protected mutations still answer 503 in candidate (no writes).

## Open

12. Set `CAPSTONE_BUILD_MODE=serve`, `CAPSTONE_RUNTIME_MODE=open`; deploy the SAME commit (no migrations).
13. Checks after opening (no test price on real destinations unless the owner approves one):
    - `GET /api/mobile/tourism/bootstrap/`: every resort row has `starting_price: null`; the bytes grew by about 22 per resort row and
      nothing else moved; `appContent` is still present.
    - `GET /api/resorts/` (staff) rows carry `starting_price: null`; the count equals the count before the release.
    - Destination count, arrivals, ratings and the Tourism dashboard totals equal the values before the release.
    - Installed Tourism app (old build): home, destinations and details load as before.
14. Restore the notification scheduler and the paused jobs.
15. Deploy the web (Starting price input and details line) only after the backend is open.
16. New Tourism APK only on the owner's explicit approval, built from the merged commit (separate runbook step, not part of this one).

## If something fails

- Build refused before migrating (gate): nothing changed; fix the cause, do not bypass the gate.
- Migration failed: Render keeps the previous deploy serving; the database transaction rolled back (PostgreSQL DDL is
  transactional). Investigate before retrying.
- New backend fails to start after migrating: roll back to the previous deploy (code only); it works with the new column (nullable).
  Do not reverse 0088.
- Fix-forward is the default for a wrong price or a display problem: staff edit the value on the web form; the column is never dropped.
- Record what happened in PROGRESS.md.
