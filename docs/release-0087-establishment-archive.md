# Release runbook: migration 0087 (Establishment archive instead of delete)

Status: prepared, NOT deployed. Running this requires the owner's explicit release approval.
Same shape as the 0086 release (2026-11-29): additive columns with database defaults, so the
maintenance-first step is skipped, but a fresh, test-restored backup is mandatory. The general
procedure, modes and failure handling are in [render-cutover.md](render-cutover.md).

## What 0087 does

- `api_sanitaryestablishment` gains `is_archived` (boolean, NOT NULL, database default `false`),
  `archived_at` (timestamptz, nullable), `archived_by_id` (FK to auth_user, nullable, ON DELETE SET NULL)
  and `archive_reason` (text, NOT NULL, database default `''`), plus index `san_est_archived_idx`.
- No backfill: every existing establishment stays active. The database defaults let the previous
  backend keep inserting establishments while the deploy replaces it.
- `backend/cutover_wsgi.py` APPROVED now ends at `0087_sanitaryestablishment_archive` and checks the four
  columns (types, nullability, defaults `false` / `''::text`), the FK and a valid
  `USING btree (is_archived)` index. Without this every backend build would be refused.
- Reverse drops the four columns and the index (and so every archive decision): avoid it after any
  record was archived; prefer a forward fix or a code-only rollback (the old backend ignores the columns).

## Before (owner)

1. Pin the reviewed backend commit (the B1 commit or later) and record it.
2. Confirm Auto-Deploy is OFF and no deploy is queued; enough pipeline minutes are left.
3. Fresh production backup, then a successful test restore into an isolated database (not production).
   Record backup id/time and the restore check (table counts for `api_sanitaryestablishment`,
   `api_sanitaryinspection`, `api_sanitarypermitrenewal`).
4. Confirm the live migration leaf is `0086_userprofile_sanitation_account_type` (no other pending API
   migration). The gate refuses anything else.
5. Pause the notification scheduler (evaluate_due_notifications) and any import/cleanup job for the window.

## Upgrade (one deploy)

6. Set `CAPSTONE_BUILD_MODE=upgrade`, `CAPSTONE_RUNTIME_MODE=candidate`; keep every key
   (SECRET_KEY, TRACKING_CODE_KEY, TRACKING_CODE_ENCRYPTION_KEY, PORTAL_REQUIREMENT_NOTES_FROM) unchanged.
   Start command stays `gunicorn cutover_wsgi:application ...`.
7. Deploy the pinned commit. The build validates history/schema, requires the pending plan to be exactly
   `0087_sanitaryestablishment_archive`, migrates, re-checks, then collectstatic.
8. Check `GET /cutover/health/` reports application_ready=true. Candidate is default-deny: login and the
   reviewed inspection/requirement-state GETs only.

## Candidate checks (read-only)

9. Staff login works. `GET /api/sanitation/inspections/` and one requirement-state GET answer 200.
10. Protected mutations still answer 503 in candidate (no writes).

## Open

11. Set `CAPSTONE_BUILD_MODE=serve`, `CAPSTONE_RUNTIME_MODE=open`; deploy the SAME commit (no migrations).
12. Checks after opening (no test archive on real records unless the owner approves one):
    - `GET /api/sanitation/establishments/` rows carry `is_archived: false`, `archived_at: null`,
      `archived_by_name: ""`, `archive_reason: ""`; the count equals the count before the release.
    - Dashboard and Permit Monitoring totals equal the values before the release.
    - Establishment Portal and public permit verification answer as before for a known code/permit.
    - Staff app (APK 1.2.7+17): sign in, Establishments list and dashboard load as before.
    - `DELETE /api/sanitation/renewals/<id>/` now answers 409 (renewals are never hard-deleted).
13. Restore the notification scheduler and the paused jobs.
14. Deploy the web (W1: Archive instead of Delete) only after the backend is open; the old web keeps
    working against the new backend (its Delete still answers 409).

## If something fails

- Build refused before migrating (gate): nothing changed; fix the cause, do not bypass the gate.
- Migration failed: Render keeps the previous deploy serving; the database transaction rolled back
  (PostgreSQL DDL is transactional). Investigate before retrying.
- New backend fails to start after migrating: roll back to the previous deploy (code only); it works with
  the new columns (database defaults). Do not reverse 0087.
- Record what happened in PROGRESS.md.
