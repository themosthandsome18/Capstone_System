# Release runbook: migration 0089 (Resort price range, "Up to")

Status: prepared on branch `tourism/resort-price-range`, NOT deployed. Running this requires the owner's explicit release approval.
Same shape as the 0088 release ([release-0088-resort-starting-price.md](release-0088-resort-starting-price.md)): one additive nullable column, no
backfill, so the maintenance-first step is skipped, but a fresh, test-restored backup is mandatory. The general procedure, modes and failure
handling are in [render-cutover.md](render-cutover.md).

**Never deploy, set a mode or run a restore between 05:30 and 06:30 PHT.** Pick a quiet time outside it.

## What 0089 does

- `api_resort` gains `price_up_to`: `numeric(10,2)`, nullable, **no database default**, no backfill. Every existing destination keeps NULL.
- It is the top of a price range ("₱1,500-₱2,000"); `starting_price` (0088) is the bottom. Staff type one text on the web form ("1500" or
  "1500-2000"); the web sends the two numbers. Validation (server): empty is null; below 0, more than 2 decimals, not a number or too large is a
  400; `price_up_to` without a `starting_price` is a 400 "Set a starting price first."; `price_up_to` below the starting price is a 400 "Must be
  at least the starting price." (equal is allowed). A partial PATCH is checked against the stored value of the other field.
- `backend/cutover_wsgi.py` APPROVED now ends at `0089_resort_price_up_to` and checks the column (`numeric`, nullable, no default). Without this
  every backend build is refused. `test_cutover` has the new cases.
- The previous backend never names the column, so it keeps inserting and updating destinations while the deploy replaces it.
- **Bootstrap payload:** every resort row of the public tourism bootstrap now also carries `"price_up_to"` right after `"starting_price"`
  (19 bytes while null: `"price_up_to":null,`). In the fixed test world (42 resort rows) the bootstrap moves from 25,688 to 26,486 bytes
  (+798). **Live: expected 48,598 -> about 49,396 bytes** (42 rows x 19 = +798) while every value is null.
- Reverse drops the column (and so every upper price entered): prefer a forward fix or a code-only rollback (the old backend ignores it).

## Compatibility

- Installed Tourism apps (1.2.1+11 and older) ignore the extra key and keep working; they show only the starting price until a new Tourism
  APK is installed. A new Tourism APK is a separate, owner-approved step (package `com.mauban.tourism`, certificate `a54f48c7...ac71e`).
- Deploy the web after the backend is open. An old web never sends `price_up_to`; a PATCH without the key keeps the stored value. One caution:
  an old web form that sends only `starting_price` above a stored `price_up_to` is refused with the "at least" message (never silently saved).

## Before (owner)

1. Pin the reviewed backend commit and record it. Confirm the branch is merged to `main` (the deploy builds the pinned commit).
2. Confirm Auto-Deploy is OFF and no deploy is queued.
3. Fresh production backup, then a successful test restore into an isolated database. Scripts: `backup-pre-0089.ps1` and
   `restore-test-pre-0089.ps1` in `C:\Users\RR\Capstone_Release_Backups\scripts\` (PostgreSQL 17.5 client tools; the restore test expects leaf
   `0088_resort_starting_price`).
4. **Confirm the live migration leaf is `0088_resort_starting_price`.** `/cutover/health/` only says mode and readiness; the leaf is proven by the
   backup's restore test. The gate refuses anything else.
5. The notification scheduler is an external caller of `POST /api/notifications/evaluate-due/`; an additive AddField does not need it paused.
6. Note the live bootstrap bytes before (expected 48,598).

## Upgrade (one deploy)

7. Set `CAPSTONE_BUILD_MODE=upgrade`, `CAPSTONE_RUNTIME_MODE=candidate`; keep every key unchanged. Start command stays
   `gunicorn cutover_wsgi:application ...`.
8. Deploy the pinned commit. The build validates history/schema, requires the pending plan to be exactly `0089_resort_price_up_to`, migrates
   (`verbosity=0`: no "Applying" line is printed), re-validates, then collectstatic. The log shows
   `{"approved_pending_api_migrations": ["0089_resort_price_up_to"]}` and "Build successful".
9. `GET /cutover/health/` reports mode candidate and application_ready=true (the process only boots after the schema check, which includes the column).

## Candidate checks (read-only)

10. Unauthenticated: `GET /api/sanitation/inspections/` and one requirement-state GET answer 401 (they pass the gate, no login); the tourism
    bootstrap, `GET /api/resorts/` and a mutation answer 503 (default-deny).
11. Staff login works (owner).

## Open

12. Set `CAPSTONE_BUILD_MODE=serve`, `CAPSTONE_RUNTIME_MODE=open`; deploy the SAME commit (no migrations).
13. Checks after opening: health open/ready; `GET /api/mobile/tourism/bootstrap/` is about 49,396 bytes with `price_up_to: null` on all 42
    resort rows and `starting_price` unchanged; `appContent` present; `GET /api/mobile/tourism/destinations/<id>/` carries the key.
14. Deploy the web only after the backend is open. New Tourism APK only on the owner's explicit approval.

## If something fails

- Build refused before migrating (gate): nothing changed; fix the cause, do not bypass the gate.
- Migration failed: Render keeps the previous deploy serving; the transaction rolled back. Investigate before retrying.
- New backend fails to start after migrating: roll back to the previous deploy (code only); it works with the new column (nullable). Do not
  reverse 0089. Fix a wrong value by editing it on the web form.
- Record what happened in PROGRESS.md.
