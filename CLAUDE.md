# Release status (corrected 2026-11-29)

The security batch (SEC-NEW-1..4) and migrations 0079-0085 were RELEASED on 2026-11-24 (commit 4fc07b4). Migration 0086
(`sanitation_account_type`) was applied in production on 2026-11-29 13:57 through the upgrade/candidate cutover (owner-reported);
the live backend is now at 01299d1, with 0086 as its migration leaf. Notes further down that call this work "LOCAL COMMIT ONLY", "NOT PUSHED/DEPLOYED" or "ON HOLD" describe the
state when each section was written and are historical.

`backend/build.sh` no longer runs a plain `migrate` (the "Render runs migrate in build.sh" notes below are historical). It
runs `cutover_wsgi.py` (procedure: `docs/render-cutover.md`): migrations happen only with `CAPSTONE_BUILD_MODE=upgrade` +
`CAPSTONE_RUNTIME_MODE=candidate`, and only for the exact approved suffix in `cutover_wsgi.APPROVED` (now through 0089; 0087 is committed but NOT yet released, see below; 0088 `resort_starting_price` is on main and, per the 0088 release, live; 0089 `resort_price_up_to` is prepared on a branch, runbook `docs/release-0089-resort-price-up-to.md`, NOT released);
`serve` builds refuse a pending migration. A new migration must be added to that allowlist and its physical-schema check, or
every backend build is refused. Never apply a migration to production by hand.

## Establishment archive instead of delete (0087; committed 2026-12-01, NOT released)

Data is never deleted. `SanitaryEstablishment` gains `is_archived` (db_default false), `archived_at`, `archived_by`
(SET_NULL) and `archive_reason` (db_default ''), written only by `POST /api/sanitation/establishments/<id>/archive/`
(`{reason?}`, max 500) and `.../unarchive/` (`api/services/establishment_archive.py`): admin, Sanitation head and Office
accounts only (`staff_access` admin/head/manager; field and unclassified 403), row lock, idempotent, ActivityLog with the
reason. While archived: 409 `establishment_archived` and nothing written for edits (API and Django admin), new
inspections (web and mobile, checked before any photo upload), draft edit/finalize, renewal create and every renewal PATCH,
tracking-code issue/reset, enforcement stages, front-photo upload and Tourism linking. Viewing everything, deleting a
draft, Unlink and GET reprint stay allowed. Restore unfreezes drafts and renewals. Current lists and counts
(`services/sanitation.py` dashboard/submissions/reports/permits/renewal summary, staff app bootstrap establishments and
their inspections, due notifications, link candidates) leave archived out; the web establishment list, inspections and
renewal rows (with `establishment_is_archived`) stay complete for history. Portal: `permit_status` "closed" with the closed
message (also in `suspended_notice` for APK 1.2.7+17), no validity, no result. Permit verify: 410 "Not valid: establishment
record closed". `DELETE /api/sanitation/renewals/<id>/` now 409 `renewal_deletion_protected`. Release runbook:
`docs/release-0087-establishment-archive.md`. Tests: `api.test_establishment_archive` (SQLite+admin `--unit` runner; the
race and migration classes also on `backend.settings_owner_throttle_test`), `test_cutover`.

## Staff / Inspector Accounts (0086; released 2026-11-29)

Office staff and field accounts share role "sanitation". `UserProfile.sanitation_account_type` (migration 0086, blank default,
no backfill) tells them apart: `office`, `barangay_sanidad`, `establishment_inspector`, `household_surveyor`, or blank =
unclassified. Rules live in `api/services/staff_accounts.py` and check BOTH actor and target: superuser/role admin manage every
sanitation account and may classify any type; role sanitation + office ("manager") manage only field accounts (never office,
unclassified or their own, never role); field accounts get 403 on every staff endpoint; unclassified sanitation accounts keep
the old read-only access. Passwords change only through `POST /api/sanitation/staff/<id>/set-password/` (new, confirm, and the
actor's current password; Django validators against the target; revokes the target's token via SEC-NEW-4). PATCH rejects
`password`, `username`, role and privilege keys. New accounts get `is_staff=False`. Staff responses send `Cache-Control: no-store`.

**Sanitation head (no migration):** head = type `office` AND membership in the Django auth group "Sanitation head" (both;
the group alone never counts, see `staff_accounts.is_head`). Access value `head`: manages office and field accounts (create,
edit, deactivate/activate, set password, move office <-> field), never a head (itself included), unclassified, admin or other
modules (404). Only admin/superuser sends `is_sanitation_head` (PATCH or create; office + active only); anyone else gets 403.
Leaving office or deactivation removes the membership in the same transaction. Every staff write locks the actor's and target's
user rows (id order) and re-decides on the current state (`_locked_authority`), so a demotion committed first wins. The group
must never get permissions; sanitation accounts hold no auth/admin permissions (tested). Tests: `api.test_sanitation_head`
(SQLite+admin: `backend.settings_inspection_write_safety_test --unit`; PostgreSQL race: `backend.settings_owner_throttle_test
api.test_sanitation_head.HeadDemotionRacePostgresTests`).

## Inspection notes visibility (2026-11-29)

Three note types: per-requirement `SanitaryInspectionChecklistItem.notes`, `SanitaryInspection.findings` ("General
Findings") and `SanitaryInspection.remarks` ("Follow-up Instructions"). Staff web and the staff app show all three wherever
inspections are viewed. The Establishment Portal (`POST /api/mobile/sanitation/establishment-status/`) carries only the
per-requirement note, as an additive `note` on each checklist item (exact text or null), and only when the current
finalized inspection's `finalized_at` is not null and is at or after the environment variable
`PORTAL_REQUIREMENT_NOTES_FROM` (ISO 8601 datetime with timezone). Unset, empty or invalid: every portal note is null
(nothing sensitive logged). Findings and follow-up instructions never reach the portal. The staff requirement-state
endpoint carries no notes. Tests: `api.test_inspection_notes_visibility` (isolated checklist runner, real HTTP).

## Household risk by barangay and report print layout (2026-12-18; frontend only)

High-risk Households by Barangay = Needs Assistance (household status `violation`) as a percentage of THAT barangay's
surveyed households; per-record risk_score/risk_level are unchanged. Helper: `frontend/src/sanitation/utils/householdRiskShare.js`
(whole-percent labels, rounded independently so a row may sum to 99/101; bar widths and sorting use exact shares; sort:
share desc, then count desc, then name). Household Records panel: one segmented bar per barangay (Needs Assistance / For
Compliance / Good Standing), highest first; the Priority Area badge uses the barangay's own total. Report & Analytics: the
"Households per Barangay" chart is 100% stacked, top 8 by Needs Assistance %; the breakdown table sorts by Needs
Assistance % by default (Sort by control). Both lists show 10 surveyed barangays per page and fold barangays with no
survey into one collapsible block (`frontend/src/sanitation/components/BarangayListControls.js`); print shows all rows and
the no-survey names on one line. CSV export is unchanged.

Household Report & Analytics print: named page `household-report` (A4 portrait, 12 mm margins, only this report). On
`beforeprint` every chart is redrawn at its printed card width, at `afterprint` back to screen size
(`frontend/src/sanitation/utils/householdReportPrint.js`; its constants must match the print block at the end of
`HouseholdReportAnalytics.css`). Fixed table columns with nowrap values, header repeated on each page, rows, cards and
heading-with-table never split, signatures last. Screen layout unchanged.

Known, not fixed: `src/tourism/pages/BookingManagement.instant.test.js` fails intermittently on origin/main too (likely
date-dependent); Priority Households lines start with ", " (shared `SanitaryVisualAnswer`); some household status pills
("Needs Assistance", "For Compliance") print without colour.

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

## SEC-NEW-3 local login throttling (locally committed; production ingress BLOCKED)

The dedicated `api_login_admission_bucket` table is independent of DatabaseCache. Migration `0079_login_admission_bucket` depends on `0078_apply_client_requirement_list`; it adds only the table and expiry index. The policy is 5 failed attempts per canonical account and 30 per verified client IP per 900 seconds. Sanitation administrator aliases share a key; ordinary case-sensitive username behavior is preserved.

Admission reserves both buckets in a committed transaction before credential checking, using ordered inserts/row locks. Password verification runs outside admission locks. A failure lives 900 seconds from finalization; a pending reservation has a 900-second lease. Success removes only its own reservation. Late, missing or corrupt reservations and unavailable storage fail with generic 503; capacity produces generic 429 and Retry-After. Only confirmed transaction aborts are retried, once. Unknown commit results do not return a successful login/token response; a server-side token row can nevertheless exist after a lost finalization COMMIT acknowledgement. Do not claim that an uncertain commit was rolled back.

`cleanup_login_admission --limit 100` removes only wholly expired buckets with bounded, locked cleanup; login traffic also performs bounded cleanup. No active counters are evicted. With no traffic, expired data is finite and remains until explicit cleanup. Database exhaustion fails closed; there is no arbitrary global-size bound for unlimited distinct identities. HMAC identities use the application secret: all workers need the same secret. Rotating it starts a new counter namespace, so coordinate rotation without a mixed-secret login window; raw identities are not available to rehash old buckets.

Local SQLite and the isolated PostgreSQL runner use socket REMOTE_ADDR and ignore forwarded headers. Normal settings do not enable production header trust. On Render, credential login deliberately returns 503 while ingress trust is unverified. DO NOT PUSH/DEPLOY this implementation as a working production login feature. SEC-NEW-2 is unchanged; never spoof RENDER to run local PostgreSQL through normal settings.

Owned PostgreSQL + real two-process HTTP verification, from `backend/`:

```
venv/Scripts/python.exe -m backend.settings_login_throttle_test
```

This standalone runner never loads normal settings/.env, creates a fresh owned loopback cluster and synthetic data, attests PostgreSQL PID/data directory/listener and each connection, and starts two independently owned HTTP processes. It shuts down owned processes and retains its temporary evidence folder. Do not substitute an existing database or the ordinary manage.py environment. SQLite focused tests use `venv/Scripts/python.exe -m backend.settings_default_users_test api.test_login_admission`; SEC-NEW-2 probes remain `venv/Scripts/python.exe -m unittest backend.test_database_safety`.

Before production IP trust can be reviewed, obtain non-secret dashboard details only: service type and compute plan, native/Docker runtime and start command/bound ports, public/custom-domain proxy paths, private-network reachability and environment isolation, and which services can reach the backend's internal HTTP port. Do not share environment values, credentials or private connection strings. Render's public-edge CF-Connecting-IP guidance alone does not prove that private/direct ingress is trusted.

## SEC-NEW-4 token lifecycle (local implementation; UNCOMMITTED)

DRF tokens expire absolutely at `created + 24 hours`, including the exact boundary. Authenticated requests never extend that timestamp. Credential login reuses a valid token or replaces an expired one after reauthentication. Password changes revoke the account's shared token across devices; logout also revokes that shared token. Django cookie sessions retain Django's own session policy.

`ApiConfig.ready()` installs the runtime User save adapter in `api.services.token_lifecycle`. It locks the User row, persists the password and deletes its token in one transaction. Signals alone would leave an autocommit gap. Login issuance takes the same row lock and checks that the authenticated password hash still matches persisted state. Ordinary unrelated saves and equivalent automatic password-hash upgrades preserve tokens; stale upgrades cannot overwrite a newer password. A concurrent equivalent upgrade can conservatively reject a login, requiring another attempt. Supported paths include sanitation/resort staff APIs, Django admin password forms and `changepassword`.

Raw SQL, `QuerySet.update`, bulk writes, `save_base`/raw fixtures and historical migration models bypass this runtime adapter. They are unsupported password-management paths and require explicit token revocation. Requests authenticated before revocation are not retroactively cancelled. A token issued before a racing password change can reach the client already revoked; the next authenticated request returns 401. A stale credential snapshot returns explicit login 401 after finalization rolls back, retaining its conservative admission reservation. Database uncertainty never returns a token-bearing success, but an unknown COMMIT outcome is not proof of rollback.

React and Flutter clear rejected current tokens on protected 401 responses and permit re-login without retry loops. Delayed responses must not clear a replacement session. Permission 403 and storage/outage 503 responses retain valid sessions. Existing client token storage mechanisms are unchanged.

Standalone verification from `backend/` (never substitute normal settings):

```
venv/Scripts/python.exe -m backend.settings_token_lifecycle_test --unit
venv/Scripts/python.exe -m backend.settings_token_lifecycle_test
```

The first uses disposable SQLite and blocks new network connections, with bounded attested local IPC for Windows async tests. The second owns and attests a fresh loopback PostgreSQL cluster and two HTTP worker processes, then stops them. Both derive authentication classes from source syntax without importing normal settings or reading `.env`. HTTP clock/race controls exist only in the isolated harness, never production URLs or settings.

No SEC-NEW-4 migration is required. Eventual deployment immediately rejects existing tokens aged 24 hours or more; password changes invalidate all devices sharing the token. Rollback to stock DRF authentication would restore acceptance of retained expired tokens. SEC-NEW-3 migration 0079 and its production ingress gate remain separate release prerequisites. Production credential login still returns HTTP 503; do not deploy this batch until ingress verification and a separately approved trust configuration/rollout are complete. Local verification receipts are in PROGRESS.md and PROJECT_AUDIT.md.


## Inspection draft preservation and Pool / Resort (2026-11-20; LOCAL COMMIT ONLY, NOT PUSHED/DEPLOYED)

Release coupling: 0080 depends on security migration 0079, which exists only in unpushed local security commits (origin/main is
c7fdb29). This checklist work cannot be released without SEC-NEW-1..4, including the SEC-NEW-3 production login 503 gate, so it is
ON HOLD with the security batch. Do not reparent 0080 to 0078 (divergent leaves) or cherry-pick without a separate owner decision.

Saved draft checklist rows are historical evidence. React restores saved row IDs, exact names, compliance and notes without catalogue replacement, including duplicates and empty lists. The backend locks the inspection for PUT/PATCH, rejects omitted/renamed/foreign/repeated saved rows, and updates retained rows in place. Unique exact names support older callers; ambiguous duplicates require row IDs. New inspections and explicit new observations still use the current catalogue. Manual overall status remains unchanged. Empty drafts can be saved but the existing nonempty-observation finalization rule remains.

Migration 0080 depends on 0079_login_admission_bucket. It adds only missing Pool / Resort requirements (11 each for SP/Large), preserves existing type attributes/IDs and all visit/renewal history, and aborts on conflicting catalogue data. Its reverse is a no-op. This equivalence is owner-approved; independent Sanitation client confirmation remains pending. Do not manually apply it to production. No Flutter production code or APK change is required for this server catalogue addition alone; an installed APK was not verified.

Safe focused runner from backend/, without normal settings or .env:

```
venv/Scripts/python.exe -m backend.settings_inspection_checklist_test
```

It owns disposable SQLite files, blocks normal settings/environment-file reads and external connections, and allows only its owned loopback listeners. Its tests include actual migration-graph rehearsal and real HTTP; no production resources are used. Verification counts and browser evidence are in PROGRESS.md. No security or Tourism integration changes are part of this task.


## Tourism-Sanitation Phase 1: read-only Tourism Resorts list (2026-11-21; LOCAL COMMIT ONLY, NOT PUSHED/DEPLOYED)

Added `GET /api/sanitation/tourism-resorts/` (`backend/api/views/sanitation_tourism_resorts.py`): read-only (other methods 405), `module_required("sanitation")` so only sanitation and admin roles get 200. Field allowlist: `resort_id`, `resort_name`, `type`, `location`, `is_active`. Placeholder and fallback Resort rows are never returned; active only unless `include_inactive=true`. It does not run Tourism reference seeding and never reads tourist records. The "Establishment Records" sidebar item is now an expandable group: "Establishments" (unchanged route/page) and "Tourism Resorts" (new page, `/sanitation/tourism-resorts`). The page notice reads: "These are resorts registered in the Tourism System. Tourism registration is not a sanitary permit and does not mean the resort passed sanitation."

No migration and no model change, so no new release coupling beyond the existing 0079/0080 one; the unreleased security batch is still on hold. Tourism code, the Resort model, `mobile.py` and `mobile/lib` are untouched. Known caveats: staff-created Resort rows with non-resort types (for example "Private Residence / Others") can appear because `Resort.type` is free text; the fix belongs at the Tourism source (archive or correct them). There are no Sanitation record, permit status or action columns yet.

Focused backend run, from backend/ (isolated, loopback-only HTTP):

```
venv/Scripts/python.exe -m backend.settings_inspection_checklist_test api.test_sanitation_tourism_resorts
```

The real-HTTP case needs this runner; `backend.settings_default_users_test` blocks all sockets, so that case fails there by design. Planned phases (NOT started), verification counts and the open backlog are in PROGRESS.md.


## Tourism-Sanitation Phase 2: link storage, migration 0081 (2026-11-21; LOCAL COMMIT ONLY, NOT PUSHED/DEPLOYED)

Migration `0081_sanitary_establishment_tourism_link` depends only on 0080 (plus Django's automatic swappable user dependency). It is additive, nullable and reversible, with no data migration, and changes only `api_sanitaryestablishment`: `tourism_resort` (nullable one-to-one to Resort, PROTECT, related_name `sanitation_establishment`), `tourism_linked_by` (FK to the user model, SET_NULL), `tourism_linked_at`, and CheckConstraint `san_est_tourism_link_provenance` (linked_by/linked_at only while a resort is linked; any future unlink must clear all three together). The Resort model/table is unchanged.

The new fields are NOT exposed by the establishment serializer, the mobile establishment payload or the Tourism Resorts endpoint (key-set tests). Django admin shows them read-only. `sync_seed_resorts` now skips linked resorts (one-line change in a Tourism-owned file; the Tourism owner was informed by the project owner). No endpoint or UI reads or writes the link yet. 0081 inherits the 0079/0080 release coupling; the release stays on hold. Do not apply 0081 to production by hand.

Focused run, from backend/:

```
venv/Scripts/python.exe -m backend.settings_inspection_checklist_test api.test_sanitary_establishment_tourism_link
```

The isolated runners do not install `django.contrib.admin`, so admin-dependent tests (for example `test_admin_single_bulk_and_direct_hooks`) error there for that reason only. Verification, the SQLite-only rehearsal and the baseline of two long-standing red tests are in PROGRESS.md.


## Tourism-Sanitation Phase 3: explicit link/unlink endpoints (2026-11-21; LOCAL COMMIT ONLY, NOT PUSHED/DEPLOYED)

Backend only, no migration. `POST /api/sanitation/tourism-resorts/<resort_id>/link/` (body `{"establishment_id": <int>, "confirm": true}`) and `POST /api/sanitation/tourism-resorts/<resort_id>/unlink/` (body `{"confirm": true}`), sanitation and admin only (`module_required("sanitation")`). `confirm` must be the JSON value true; anything else is 400. Only a visible resort (not placeholder/fallback; active or inactive) and an existing establishment can be linked; otherwise 404. Conflicts return 409 with `code` `already_linked`, `resort_already_linked`, `establishment_already_linked`, `not_linked`, or `busy` (SQLite "database is locked" only).

Each request is one transaction: lock the resort, then the establishment; then one conditional `QuerySet.update()` that writes only `tourism_resort`, `tourism_linked_by`, `tourism_linked_at` (link) or clears all three together (unlink). It never calls the model's `save()` override and runs no permit/compliance logic; `updated_at` is intentionally unchanged. `IntegrityError` is caught outside the atomic block and mapped to 409. One ActivityLog entry per link/unlink via `log_activity`. The Tourism Resorts list now returns `sanitation_establishment`: null or `{id, business_name, compliance_status, permit_status, linked_at}`, read from Sanitation data only.

By design: any business type may be linked (staff judgment; Phase 4's picker will show the type and a soft warning for non-resort types). `SanitaryEstablishment` has no archived/inactive flag; an establishment in any compliance, permit or enforcement state can be linked and none of those values change. Focused run, from backend/:

```
venv/Scripts/python.exe -m backend.settings_inspection_checklist_test api.test_sanitation_tourism_resort_link
```

Its real concurrent-request test must not let client threads touch the database (Windows then cannot delete the disposable test DB). Verification and limits are in PROGRESS.md.


## Tourism-Sanitation Phase 4a: establishment candidates search (2026-11-21; LOCAL COMMIT ONLY, NOT PUSHED/DEPLOYED)

Backend only, read-only, no migration. `GET /api/sanitation/tourism-resorts/establishment-candidates/?q=<text>[&limit=<n>]`, sanitation and admin only; other methods 405. Manual search only: `q` must be at least 2 characters after trimming (else 400); plain case-insensitive contains on `business_name` or `permit_number`; ordered by business name then id; `limit` default 20, values above 50 clamped to 50, non-integer or < 1 -> 400. Only `q` and `limit` are read, so it never takes a resort id/name and never ranks or suggests by similarity.

Each result has exactly `id, business_name, business_type (name), barangay, permit_number, permit_status, compliance_status, is_resort_type, linked_resort` (null or `{resort_id, resort_name}`). `is_resort_type` is true only for `RESORT_BUSINESS_TYPE_NAMES` ("Resort / Picnic Ground", "Pool / Resort", defined in `backend/api/views/sanitation_tourism_resorts.py`); it flags, never filters. Already-linked establishments are still returned so the UI can disable them. `barangay` is a plain text field on the establishment. Focused run, from backend/:

```
venv/Scripts/python.exe -m backend.settings_inspection_checklist_test api.test_sanitation_establishment_candidates
```

Phase 4b (UI) is planned, not started; see PROGRESS.md.


## Tourism-Sanitation Phase 4b-1: linking UI (2026-11-21; LOCAL COMMIT ONLY, NOT PUSHED/DEPLOYED)

Frontend only; no backend change, no migration. The Tourism Resorts page (`frontend/src/sanitation/pages/TourismResorts.js`) has columns Resort name / Type / Location / Tourism status / Sanitation record / Permit status / Action. "Set up sanitation record" opens a modal: manual search from 2 characters (debounced, stale responses ignored); already-linked establishments are shown but disabled ("Already linked to <resort>"); a soft, NON-blocking warning for non-resort business types; confirmation checkbox "Linking does not issue a permit or indicate sanitary compliance."; link sends exactly `{establishment_id, confirm: true}`; server 409/404/400 messages are shown in the modal. "Unlink" asks for confirmation and sends `{confirm: true}`. "View sanitation record" navigates to `/sanitation/establishments?search=<name>&establishment=<id>`; a 12-line effect in `EstablishmentRecords.js` opens that record's existing detail modal (loading/filtering unchanged).

`frontend/src/sanitation/utils/permitStatus.js` maps permit-status codes to labels and the existing `.permit-status` chip classes; the labels now exist in two places (also EstablishmentRecords.js), a small duplication to consolidate later. Page tests render inside a router because the page navigates (react-router-dom via the CJS build, same as other suites).

Run the src/sanitation suite with no local dev/demo servers running: under extra load some household/GIS suites hit Jest's 5000 ms default timeout (pre-existing; see PROGRESS.md).


## Tourism-Sanitation Phase 4b-2a: registration form refactor (2026-11-21; LOCAL COMMIT ONLY, NOT PUSHED/DEPLOYED)

REFACTOR ONLY: no behavior change, frontend only, no backend, no migration. `RegisterEstablishmentModal` (Register New and Edit) now lives in `frontend/src/sanitation/components/RegisterEstablishmentModal.js` (default export). The create/validation/payload helpers live in `frontend/src/sanitation/utils/establishmentForm.js`: `initialForm`, `toApiValues`, `buildCreatePayload`, `buildNewPermitState`, `validatePayload(payload, editingEstablishment)`, `validateNewPermit`, `sitioSelectionError`, `nextEstablishmentForm`, `submitNewEstablishment(form, createEstablishment)` (returns the created record), plus `OFFICIAL_MAUBAN_BARANGAYS`, `generatePermitNumber`, `addOneYear`. `EstablishmentRecords.js` (2230 -> 1487 lines) re-exports `OFFICIAL_MAUBAN_BARANGAYS`, `addOneYear`, `generatePermitNumber` so existing importers/tests are unchanged. Edit mode, the `useRecordSession` guard, saving/feedback and the post-create refresh stay in the page.

Note for reuse (4b-2b): the form's styles come from `EstablishmentRegistration.css`, which only the Establishments page imports; another page that renders the form must import it too.


## Tourism-Sanitation Phase 4b-2b: create a new establishment from the link modal (2026-11-21; LOCAL COMMIT ONLY, NOT PUSHED/DEPLOYED)

Frontend only; no backend change, no migration. The "Set up sanitation record" modal (`frontend/src/sanitation/pages/TourismResorts.js`) has a "Create new establishment" button: a real outlined button, ALWAYS visible, disabled until a search of 2 or more characters has finished for the current text (hint `#tourism-create-hint` linked via `aria-describedby`), hidden after one creation in a modal session. It opens the shared `RegisterEstablishmentModal` (create only, loaded with `React.lazy`) on top. Only the business name is pre-filled (editable, with a note), plus a read-only Tourism name/type/location reference; no permit, type, barangay or address pre-fill. A soft, NON-blocking exact-name duplicate warning (trimmed, case-insensitive; the establishment list is refreshed when the form opens). After create the new record is preselected and tagged "Newly created", the confirmation checkbox stays unticked, and linking still needs staff confirmation (body exactly `{establishment_id, confirm: true}`, never automatic). On a link failure the server message plus "The establishment was created and is in Establishment Records..." is shown; no auto-retry and no second create. `RegisterEstablishmentModal` gained an optional `notice` prop; the Tourism Resorts page imports `EstablishmentRegistration.css`.

Tests: `TourismResorts.create.test.js` (10 tests). Its `openCreateForm()` helper waits until the Create button is enabled before clicking (the button is present but disabled until the search finishes, so an early click was ignored; proven with a delayed search mock). Run `src/sanitation` with no other apps/servers running, or add `--testTimeout=30000`: household, GIS-freshness and PublicCommunityReport suites can hit Jest's 5000 ms default under load (also on unmodified HEAD). Known limitation: the Tourism Resorts page is not usable at phone width (UI-NEW-4, see PROGRESS.md). Phase 4b-3 (browse list of unlinked resort-type establishments) is planned, NOT started.


## Tourism-Sanitation Phase 4b-3a: candidates browse mode and offset (2026-11-21; LOCAL COMMIT ONLY, NOT PUSHED/DEPLOYED)

Backend only; no migration, no frontend change. `GET /api/sanitation/tourism-resorts/establishment-candidates/` now has an optional `q`. Missing, empty or whitespace-only `q` = BROWSE mode: only business types in `RESORT_BUSINESS_TYPE_NAMES` ("Resort / Picnic Ground", "Pool / Resort") that are NOT linked, ordered by `Lower(business_name)` then id; no similarity or ranking, no dependence on any resort id/name; `linked_resort` is always null. `q` of exactly 1 character (after trimming) is still 400. `q` of 2+ characters = SEARCH mode, unchanged (all business types, linked rows included, ordered by business_name then id). New parameter `offset` (integer >= 0, default 0; invalid/negative -> 400 in the same DRF style as `limit`), applied in both modes; `limit` unchanged (>= 1, default 20, max 50); LIMIT/OFFSET applied in SQL. The response is still a BARE JSON list with the same item keys (no new key, envelope or header).

"More rows" convention for clients: request `limit = page_size + 1` and show `page_size` rows; receiving `page_size + 1` rows means another page exists (also in the view docstring). Paging is offset-based: rows can shift if establishments are linked or created between page requests, so the client should refresh the list after a link or create. Ordering and paging are verified on SQLite only (SQLite `LOWER` folds ASCII only).

Focused run, from backend/:

```
venv/Scripts/python.exe -m backend.settings_inspection_checklist_test api.test_sanitation_establishment_candidates api.test_sanitation_establishment_candidates_browse
```

Phase 4b-3b (the frontend browse list in the link modal) is planned, NOT started; see PROGRESS.md.


## Sanitation UI tweaks: Tourism Resorts table and Business Types & Requirements (2026-11-22; LOCAL COMMIT ONLY, NOT PUSHED/DEPLOYED)

Frontend only; no backend change, no migration. Tourism Resorts (`TourismResorts.js`): the Tourism status "Active" chip is green (same colours as the Active permit chip), "Inactive" grey; on linked rows "Unlink" lives in a "More actions" ⋯ menu (`MoreActionsMenu`, rendered into `document.body` with fixed positioning so the table's scroll area cannot clip it) that opens the unchanged unlink confirmation (body `{confirm: true}`); Tourism status and Action columns are centred, and unlinked rows reserve an invisible ⋯ slot so the main buttons line up. Business Types & Requirements (`TypesAndRequirements.js`): the SP (Small)/Large toggle is gone and the page shows the SP list, because SP and Large are identical for every type (migrations 0077/0078); the page is display-only and inspections still use the establishment's own permit size.

REL-20 release blockers found in a partial read-only run (details in PROGRESS.md): Render Auto-Deploy is ON and deploys run `migrate`, so pushing main deploys the held batch immediately; with SEC-NEW-3 production login returns 503 and with SEC-NEW-4 everyone is logged out within 24 hours. Three backend tests fail because of the batch (`test_login_is_not_throttled`, the 0055 rollback test, the Phase 3 link race test on the documented settings). Do not push main until these are resolved.


## SAN-25a: encrypted, reprintable owner tracking codes (2026-11-22; LOCAL COMMIT ONLY, NOT PUSHED/DEPLOYED)

Backend only. Adds migration `0082_sanitaryestablishment_tracking_code_encrypted` (depends on 0081; one nullable field `tracking_code_encrypted`, `editable=False`) and the dependency `cryptography==50.0.2`. The keyed hash still serves the portal lookup; the Fernet-encrypted copy only serves reprinting. Key: `TRACKING_CODE_ENCRYPTION_KEY` (MultiFernet; comma-separated list, the first key encrypts), separate from `TRACKING_CODE_KEY` and `SECRET_KEY`. Startup never needs it; without it print/reset answer 503 and the portal lookup is unaffected; there is never a plaintext fallback.

Endpoints (sanitation + admin; `Cache-Control: no-store` on every answer; ActivityLog never contains a code): `GET /api/sanitation/establishments/<id>/tracking-code/` reprints the same code (409 `no_reprintable_code`, 503 not configured / `encryption_key_mismatch`); `POST` on the same URL issues as before, also stores the copy and returns `reprintable`; `POST .../tracking-code/reset/` with `{"confirm": true}` replaces the code. Command: `python manage.py regenerate_tracking_codes [--apply] [--yes] [--batch-size N]` (dry run by default; refuses without `--yes`, without working keys, or on a non-SQLite database outside Render; regenerates ALL establishments; never prints codes).

Focused run, from backend/:

```
venv/Scripts/python.exe -m backend.settings_inspection_checklist_test api.test_tracking_code_reprint
```

Release: set `TRACKING_CODE_ENCRYPTION_KEY` in Render BEFORE the deploy and keep a safe offline copy (losing it makes every stored copy unreadable). OPEN before release: how to run the command on Render (the free plan may have no Shell). Details in PROGRESS.md.


## SAN-25b: single establishment Print with the permanent tracking code (2026-11-22; LOCAL COMMIT ONLY, NOT PUSHED/DEPLOYED)

Frontend only; no backend change, no migration. Needs the SAN-25a backend and `TRACKING_CODE_ENCRYPTION_KEY` (held release batch). The establishment detail panel has one Print (the "Print Owner's Slip" button and the per-row key icon are gone). Print opens the window on the click, then calls `GET /api/sanitation/establishments/<id>/tracking-code/`: 200 prints the record plus the code, a QR whose payload is exactly the plain code, the PRIVATE warning and the app steps; 409 `no_reprintable_code` closes the window and asks to Generate (reset, then print); 503 closes it and offers a record-only print marked "Tracking code not included"; other errors close it and print nothing. "Reset tracking code" (admin/sanitation) confirms first and cannot double submit. React no longer calls the old POST issue endpoint (`fetchOwnerTrackingCode` / `resetOwnerTrackingCode` in `sanitationApi.js`; the backend POST remains until SAN-25d). The code is never kept in state, storage, the URL, the console or a window title. The public verification QR is no longer printed (still on screen). The printout shows the real Business Type and a separate Business Category.


## SAN-25c: Scan QR on the owner permit-status screen (2026-11-22; LOCAL COMMIT ONLY, NO APK, NOT DEPLOYED)

Mobile only; no backend change, no migration. `OwnerPortalView` takes an optional `scanCode` callback; only the main Sanitation app passes one (opens `QrScannerScreen`), so the public build shows no button. `parseOwnerTrackingCodeQr` (owner_formatting.dart) accepts only `MBN` + 8 characters from `23456789ABCDEFGHJKMNPQRSTUVWXYZ` (same as backend `tracking_codes.py`; the scanner requires the prefix). A valid scan fills the field and checks once; anything else shows "This QR is not a tracking code…"; nothing is logged or stored. `QrScannerScreen` shows "Camera access is off. Allow it in Settings, or type the code." when the camera permission is denied.

Flutter full suite: 3 failures beyond SYS-11 already fail on unmodified HEAD (household remarks create/update, reports 401 session test; likely SEC-NEW-4 tests not updated). They BLOCK building any APK from local main until triaged. Always run Flutter commands with `--no-pub` (mobile/pubspec.lock is an owner file).

LAN phone demo (outside the repo): `local-dev\run_backend_lan.cmd` serves on 0.0.0.0:8000 and adds the PC's private LAN IPv4; the Wi-Fi profile must be Private; run the app with `flutter run --no-pub --flavor sanitation -t lib/main_sanitation.dart --dart-define=API_BASE_URL=http://<LAN-IP>:8000/api` (without the define it talks to production). See PROGRESS.md.


## SAN-28 shared requirement state + automatic inspection status — owner decisions 2026-11-22 (overrides earlier client decisions)

DECISIONS ONLY: nothing in this section is implemented, pushed or deployed at the time of recording (base cb3a1b6).

Decision record:

> **2026-11-22, owner decision, overrides earlier client decisions.** (a) One requirement state per establishment is shared by web inspections, mobile inspections and the Establishment Portal. A new inspection starts pre-filled from it; finalized inspections are immutable snapshots. (b) Inspection status is computed by the server from the checklist: all = Good Standing, some = For Completion, none = Non-Compliant (stored value `violation`, formerly labelled "Violation"); the manual "Status After Inspection" choice is removed. This supersedes "checklists start unchecked" and "status is the inspector's judgement" (PROGRESS.md:1151, 1183, 1311; PROJECT_AUDIT.md:2779-2812, 3441; CLAUDE.md "Manual overall status remains unchanged").

Design (a) and rules:

- **Current state:** an establishment's current requirement state is the checklist of its latest FINALIZED inspection, ordered by `inspection_date`, `COALESCE(finalized_at, created_at)`, `id`, all descending. No new table. `finalized_at` does not exist yet (planned in B2).
- **History:** finalized inspections are immutable snapshots.
- **Pre-fill:** new inspections (web and mobile) start pre-filled from the current state.
- **Portal:** the Establishment Portal shows the shared state only. Renewal `submitted_requirements` stays staff paperwork.
- **Status, computed by the server:** every current requirement checked -> `good_standing` (Good Standing); some -> `for_completion` (For Completion); none -> stored value `violation`, label "Non-Compliant" (label-only rename). "All" means every current requirement.
- **No manual status:** "Status After Inspection" is removed on web and mobile. A manual status sent by a client is ignored.
- **Zero-requirement business types:** finalizing an inspection is BLOCKED with a clear message until requirements are configured.
- **Permit:** the automatic status NEVER changes the permit status. Active/Conditional/Suspended stay staff-controlled via renewal/suspension.
- **Installed old APK:** once `base_inspection_id` is mandatory (R1), its inspections that are not the establishment's first are rejected with an "Update the app" message. The new APK ships the same day.
- **Existing data:** existing establishment statuses are left as they are until the next inspection. A dry-run report is produced before release.
- **Other writers:** other manual compliance writers become read-only or closed (B7).
- **Upcoming:** no longer produced as an inspection result; legacy values are kept.
- **Dates:** future-dated inspections, and inspections older than the current one, are rejected.

Planned steps (each plan -> build -> verify -> separate commit):

- **B1:** block changes to finalized inspections (fixes SAN-23: non-draft saves delete and recreate checklist rows).
- **B2:** `finalized_at` migration, one "current inspection" selector, establishment lock and narrow writes.
- **B3:** read-only requirement-state endpoint.
- **B4:** automatic status, no permit change, zero-requirement block, SYS-12 fixtures.
- **B5:** `base_inspection_id` conflict check when sent, draft and date rules.
- **B6:** the portal reads the shared state.
- **B7:** close the other compliance writers.
- **W1:** web pre-fill, remove the status choice, send the base id, fix the latest-inspection tie-break.
- **W2:** colours by status code, then the "Non-Compliant" label.
- **M0:** triage MOB-NEW-2.
- **M1:** mobile pre-fill, remove the status choice, send the base id, labels; new APK.
- **R1:** make the base id mandatory, full suites, PostgreSQL rehearsal.
- **Release rule: B4 must never be released without B5, W1, M1 and R1.**

Definitions:

- **SAN-24:** "mobile blocks Good Standing with unchecked items, web does not". Superseded by automatic status.
- **MOB-NEW-2:** the 3 failing Flutter tests (`sanitation_household_remarks_test` create and update, `sanitation_reports_map_api_test` 401), diagnosed by reading as stale tests (not yet fixed or re-run).

Findings:

- The web picks the "latest" inspection by date without a tie-break (`frontend/src/sanitation/pages/InspectionManagement.js:60-65`, `frontend/src/sanitation/pages/PermitMonitoring.js:143-150`).
- SYS-12's two backend tests are stale fixtures: they submit requirement names that are not in any catalogue.


## SAN-28 B1: finalized inspections are immutable (2026-11-22; LOCAL COMMIT ONLY, NOT PUSHED/DEPLOYED)

Backend only; no migration, no frontend or mobile change. Code commit b773a5f04b2e4cd212a78e465b0b0a92007fafde. `PUT`, `PATCH` and `DELETE` on `/api/sanitation/inspections/<id>/` return 409 `{"code": "inspection_finalized", "detail": ...}` when the inspection is finalized, checked before validation, writes, re-sync and logging (401/403/404 still come first). DELETE now takes the row lock, as PUT/PATCH already did. Drafts are unchanged in the API (edit, delete, finalize). SAN-23 is closed for the API.

Django admin: finalized inspections and their checklist rows are read-only (no change, no delete); rows cannot be added or moved into a finalized inspection; inspections cannot be added in admin (superusers included); `is_draft` is read-only, so admin cannot finalize a draft. Inspections are created and finalized only through the app endpoints. Drafts can otherwise still be edited and deleted in admin.

Callers verified by reading: no React or Flutter screen edits or deletes a finalized inspection. Three existing tests now expect 409 (`test_put_patch_and_reassignment_revalidate_evidence`, `test_status_change_validates_existing_evidence_but_metadata_preserves_history`, `test_web_put_patch_finalization_preserves_permit_and_notification`); the first two names are now slightly misleading.

Focused run, from backend/:

```
venv/Scripts/python.exe -m backend.settings_inspection_checklist_test api.test_inspection_finalized_immutable
```

That runner has no `django.contrib.admin`, so the 29 admin tests of the 52 skip there; they need an isolated runner that also installs admin (the one used for B1 is a scratch wrapper outside the repo, not committed). Verified with admin: 52/52, combined 213/213.

NOT verified: PostgreSQL locking (SQLite ignores row locks), full backend suite, React, Flutter. Open: `backend/api/seeders.py:456-470` can overwrite finalized inspections when `USE_SEED_DATA` is on and a table is empty (default off; check the Render value before release); shell, raw ORM and SQL writes are not blocked.


## SAN-28 B2: current inspection, finalized_at and safe sync (2026-11-22; LOCAL COMMIT ONLY, NOT PUSHED/DEPLOYED)

Backend only; no frontend or mobile change. Code commit a5a26acdeac86c11b4eb34506d4072703cfa8b21. Migration `0083_sanitaryinspection_finalized_at` (depends on 0082; one nullable column, no backfill, reversible; do not apply it to production by hand). `finalized_at` is server time, set once when an inspection becomes finalized (web/mobile create, or draft finalization), NULL for drafts and older rows, never taken from or exposed to clients.

One selector in `api/services/sanitation.py` (`current_inspection`, `finalized_inspections_newest_first`): finalized only, ordered by `inspection_date`, `COALESCE(finalized_at, created_at)`, `id`, all DESC. Use it for any "latest inspection" decision. The sync applies only the current inspection: finalizing an older-date inspection changes no establishment field and notifies nobody. The sync locks and re-reads the establishment and saves only `compliance_status`, `permit_status`, `updated_at` (`permit_status` must stay listed: `save()` forces "suspended" on it during an enforcement suspension). Status/permit mapping is unchanged until B4. Visible change: "Needs attention" dates now ignore drafts and use the tie-break.

Lock order for inspection writes: establishment(s) by id, THEN the inspection; never the reverse. It covers web/mobile create, draft edit, finalize, draft delete (`lock_inspection_for_write`; creates lock in the serializer's `validate_establishment`) and the admin inspection/row change and delete forms. Exceptions, which never lock an establishment after an inspection: admin bulk delete and admin row add. Compatible with Tourism link (resort, then establishment), tracking-code reset and enforcement (establishment only) and renewal (renewal, then establishment). `regenerate_tracking_codes` locks batches not in id order: a theoretical deadlock only against a simultaneous draft move between two establishments.

RELEASE RULES: B2 must NOT be released without B5 (a future-dated finalized inspection would stay current and block later syncs). Check production for future-dated inspections before release.

Not changed yet: due notifications, schedule/"upcoming", adviser "latest failed", history lists, seeder; the portal is B6; the web tie-break is W1. Stale full-row writers that can still overwrite a synced status (B7): renewal release, resolve overdue, admin establishment form. `finalized_at` depends on the app server's clock.

Focused run, from backend/ (admin tests need an isolated runner with admin; the 7 concurrency tests need an owned disposable PostgreSQL, see `backend.settings_owner_throttle_test`):

```
venv/Scripts/python.exe -m backend.settings_inspection_checklist_test api.test_current_inspection
```

Test-isolation issue: an existing upload test writes synthetic images into `backend/resorts/` during wider runs on the isolated runners; check `git status` afterwards.


## SAN-28 B3: read-only requirement state (2026-11-23; LOCAL COMMIT ONLY, NOT PUSHED/DEPLOYED)

Backend only; no migration, no frontend or mobile change. Code commit 966bdafe8eee7c1504331c470c6d59fd5ba000b2. `GET /api/sanitation/establishments/<id>/requirement-state/` (sanitation and admin; the same token auth serves web and the mobile staff app) returns `{establishment_id, base_inspection_id, base_inspection_date, zero_requirements, requirements: [{requirement_id, name, is_complied, from_base}]}` for pre-fill: today's catalogue, ticked from `current_inspection()`. Drafts are ignored, new requirements are unchecked (`from_base` false), retired rows are omitted, and notes, inspector and findings are never returned. It writes nothing, never seeds, and uses a fixed number of queries.

`current_requirement_catalogue(establishment)` in `api/services/requirements.py` is the one catalogue definition (business type + permit size, no fallback); the inspection validator uses it (pure refactor). Names match after strip(), case-sensitively, keeping repeats; repeats pair with base rows in saved order, and B4 must count the same way. The portal still differs until B6 (other-size fallback, case- and space-insensitive, de-duplicated, lists submitted extras, reads renewal paperwork).

Evidence: 35 new tests (RED first; GREEN on SQLite and disposable PostgreSQL); combined 304 (297 pass, 7 skipped); affected 382 with only the 2 known SYS-12 failures; Tourism 55/55; no existing test edited. NOT run: full backend suite, React, Flutter, browser.

Before B4 release: on local data, 4 of 5 inspected establishments would change status at their next inspection if the pre-fill is submitted unchanged, mostly because the catalogue has grown since their last inspection. The dry-run report on production data is required.

Seeder finding: the local launcher (`local-dev/local_backend.py`, outside the repo) had `USE_SEED_DATA=true`; it is now false. `backend/api/seeders.py` can overwrite finalized inspections and establishment statuses when seeding is on and one of its trigger tables is empty. Check the Render value before release.

Existing edge (by reading): the shared permission check creates a profile for a superuser without one on first module request (one row write); not changed.

Focused run, from backend/:

```
venv/Scripts/python.exe -m backend.settings_inspection_checklist_test api.test_requirement_state
```


## SAN-28/SAN-29 decisions (owner, 2026-11-23)

DECISIONS AND INVESTIGATION FINDINGS ONLY: nothing in this section is implemented, pushed or deployed at the time of recording (base 8154a99).

Matching and catalogue rules:

- **Matching rule:** requirements match inspection rows by NAME (strip, case-sensitive, repeats paired in saved order) in one shared function used by the validator, B3 and B4.
- **Saving a name:** will reject duplicates that differ only by case or spaces.
- **Fixed name:** a requirement name is "Fixed" once used (any checklist row including drafts, or any renewal). To reword a used item, deactivate it and add a new one; the new one starts unchecked for everyone. Re-adding a retired name = Reactivate.
- **SP/Large:** edited together as one logical requirement (type + name), both rows in one transaction, with a "SP and Large differ" warning instead of guessing. CHK-07 (drop size) comes later: it needs a de-duplication migration, portal, renewal and seeder changes, and a new APK on every phone.
- **Drafts:** provisional computed status, displayed as "Draft" (W1). Old drafts get an explicit "Add current requirements" action in W1.
- **Type name and size on past inspections:** snapshot in a separate later step.
- **Notification wording:** "Sanitary Violation" -> "Non-Compliant", with W2.

Order of steps:

1. B4a, B4b, B4c, B4d (separate commits).
2. B5 (including 409 `requirements_changed`), B6, B7.
3. W1, W2 + B4e, M0, M1.
4. R1 + a production report: zero-requirement types, SP/Large drift, status changes, future-dated inspections, `USE_SEED_DATA`.
5. SAN-28 release.
6. SAN-29:
   - **S0:** seeder and importer create-only, Django admin catalogue read-only; deploy with S2.
   - **S1:** migration. Business type `is_active`, `display_category`, `updated_at`; requirement `is_active`, `is_standard`, `position`, `updated_at`; ActivityLog `details` JSON (shared table: tell the Tourism owner).
   - **S2:** API `/api/sanitation/catalogue/...`, audit, impact preview, advisory lock.
   - **S3:** page.

B4 split (failing-test counts from an in-memory simulation over 395 tests; B4a and B4e were not simulated):

| Step | Content | Existing tests expected to fail |
|---|---|---|
| B4a | Shared matcher refactor | 0 expected |
| B4b | Zero-requirement block + SYS-12 fixtures | 22 |
| B4c | Automatic status + manual ignored + draft rule | 14 |
| B4d | Inspection never changes the permit | 2 |
| B4e | "Non-Compliant" label, with W2 | not simulated |

SAN-29 owner decision:

- Sanitation staff and admin may add, edit and deactivate business types, standard requirements and additional requirements.
- No hard deletes.
- Frequency changes affect future inspections only.
- Deactivating a type hides it from new registrations only.
- The last active requirement of a type in use cannot be deactivated.

Warnings (from the investigation):

- **Do NOT edit the catalogue in production Django admin before the release:** one extra Resort / Picnic Ground row makes migration 0080 abort and fails the deploy.
- `backend/api/seeders.py` and `import_sanitary_permits.py` undo staff catalogue edits and must become create-only before SAN-29.
- The installed APK's parser needs every establishment's type in the list, and `permit_size` on requirement rows: keep inactive types in the API, and keep size for now.
- Finalized inspections show the CURRENT type name and size.
- Pool / Resort is Monthly while Resort / Picnic Ground is Annual: the client is to confirm. "Drug Store" and "Commercial Non Food" frequencies are also still "Depends".
- `is_required` is ignored by the validator.
- Standard requirements are copies per type and size, identified only by a hard-coded name list in `frontend/src/sanitation/pages/TypesAndRequirements.js`.

Fixed business type names (24 real types):

- **Seeder (13):** Water Refilling Station; Agro-industrial Establishment (Poultry / Piggery Farm); Restaurant / Food Establishment; Public Market Stall; Drug Store; Sub-contractor; Resort / Picnic Ground; Boatman; Massage / Physical Therapy; Funeral Parlor; Burial Ground; Private Laboratory & Clinic; Karaoke / Video Bar / CSW.
- **Importer (11 more):** Food Establishment; Commercial Non Food; Pool / Resort; Industrial Establishment; Agricultural / Industrial Establishment; Ambulant Food Vendor; Public Transport; Food / Commercial; Fishing Vessel / Boat; Commercial Service Worker; Tiange.

Reserved legacy aliases (5): Poultry Farm; Restaurant / Food Service; Barbershop / Salon; Gasoline Station; Motorshop.


## SAN-28 B4a: one shared requirement matcher (2026-11-23; LOCAL COMMIT ONLY, NOT PUSHED/DEPLOYED)

Backend only; no migration, no behaviour change. Code commit 68c3a4d38537f3bfa5762d4e5f75ed48a4e4441b. `match_rows_to_catalogue(catalogue, rows)` in `backend/api/services/requirements.py` is the one matching rule (name after strip(), case-sensitive, repeats paired in saved order). It returns each catalogue item's row (or none) and the unmatched rows. The inspection validator and the B3 requirement state use it; B4 must use it too. `_retain_draft_rows` is deliberately separate: it identifies the edited saved row by id or exact untrimmed name.

Proofs of no behaviour change:

- Differential probe, before vs after: 18,000 validations + 600 B3 outputs byte-identical, including 64,669 SQL statements.
- Exhaustive old vs new comparison over a small alphabet: identical (4,927,450 validator and 1,596,221 B3 cases).
- Sensitivity check: the probe detects a deliberately wrong matcher.
- Correction: the earlier B3 3,840-case SQL claim was recorded with a probe limited by Django's 9,000-entry query log. It was re-verified with a fixed probe against the pre-B3 code and holds (7,380 statements).

Tests (isolated runners): matcher 17/17, requirement state 35/35, combined 321 (314 pass, 7 skipped). No existing test edited. NOT run: full backend suite, React, Flutter, browser.

CHK-07 plan: the M1 APK must not depend on `permit_size` in requirement/catalogue payloads (tolerate it missing); after the new APK is on all staff phones, CHK-07 removes SP/Large from requirements (de-dup migration, portal/renewal/seeder changes).

Focused run, from backend/:

```
venv/Scripts/python.exe -m backend.settings_inspection_checklist_test api.test_requirement_matcher api.test_requirement_state
```


## SAN-28 B4b: zero-requirement finalization block and SYS-12 fix (2026-11-23; LOCAL COMMIT ONLY, NOT PUSHED/DEPLOYED)

Backend only; no migration. Code commit d8f494c5445361a0c204e722d830909770844155. Finalizing an inspection (web create, mobile create, draft finalization) answers 400 `{"code": "no_requirements_configured", "detail": "No sanitary requirements are configured for <type>. Ask the Sanitation Section to add them before finalizing this inspection."}` when the current catalogue (business type + permit size) is empty.

- Judged on the catalogue only: retired draft rows do not bypass it. The block runs before the row checks, so a stale form gets this code instead of "unknown observations".
- Drafts are unaffected. Status, permit and labels are unchanged (B4c/B4d/B4e).
- A rejection writes nothing, including no photo upload: the mobile photo upload now happens after this check, so this rejection cannot leave an orphaned upload. Other validation failures on that endpoint still upload the photo first and can still leave an orphan.

SYS-12 CLOSED: both stale fixtures were fixed by adding real catalogue rows, with the checklists and assertions unchanged (`MobilePublicApiTests.test_mobile_sanitation_inspection_creates_establishment_inspection`, `EstablishmentRetentionHTTPTests.test_real_http_contract_auth_creation_edit_and_inspection`).

Existing tests edited (owner-approved), besides those two:

- **20 tests got a requirement row in the fixture and a submitted checklist row**, because an existing rule requires at least one row when a catalogue exists:
  - `InspectionNextDueDateTests` (6): `test_annual_adds_one_year`, `test_quarterly_adds_three_months`, `test_monthly_adds_one_month`, `test_unknown_frequency_suggests_nothing`, `test_explicit_next_due_date_wins`, `test_month_end_rolls_back_to_a_real_date` (through the class's shared helpers, which its draft test also uses).
  - `InspectionStatusRequiredTests` (2): `test_a_final_with_a_status_is_accepted`, `test_the_mobile_client_still_works_because_it_always_sends_one`.
  - `NotYetInspectedStatusTests` (1, two rows): `test_the_first_final_inspection_replaces_the_status`.
  - `InspectionLargePhotoTests` (1): `test_a_large_inspection_photo_is_saved`.
  - `SuspensionProtectionTests` (2): `test_web_mobile_inspections_preserve_suspension_and_findings`, `test_violation_notifications_still_fire`.
  - `MobileInspectionAttributionTests` (1): `test_client_cannot_attribute_alices_inspection_to_bob`.
  - `MobileInspectionAttributionCompatibilityTests` (7): `test_omitted_name_uses_authenticated_full_name`, `test_legacy_alias_cannot_override_authenticated_identity`, `test_ordinary_matching_name_is_preserved`, `test_whitespace_full_name_falls_back_to_username`, `test_full_name_is_trimmed`, `test_multipart_submission_uses_authenticated_identity`, `test_admin_role_remains_authorized`. Their shared assertion "no rows" became "exactly the submitted row".
- **2 tests that asserted a zero-requirement success now expect the 400:** `InspectionEvidenceHTTPTests.test_unconfigured_empty_final_and_incomplete_draft_preserved` (its count 2 became 1) and `WebInspectionAttributionTests.test_ordinary_matching_name_and_multipart_creation_remain_valid` (its inspector-name check went, because a 400 has no name).
- **1 test now expects the new code** instead of the `checklist_items` error: `ClientListHTTPTests.test_food_types_get_standard_and_stool_in_api_and_mobile_save`.

Evidence (isolated runners): 30 new tests (16 RED first; GREEN 30/30 on SQLite and disposable PostgreSQL); affected classes 441 (430 pass, 11 skipped, 0 fail); combined 351 (344 pass, 7 skipped, 0 fail); Tourism 55/55; no migration detected.

What staff see (by reading; not run):

- Web: the message is shown and Save Draft still works.
- Installed APK (origin/main code): a snackbar cut at 160 characters, no draft option, and a now-false warning "this inspection may be submitted without requirements evidence". M1 must remove that warning, disable Submit for zero-requirement types and offer a way to keep the visit.

RELEASE CHECK: list production business types (both sizes) with zero requirements before the release; their inspections will be blocked.

NOT run: full backend suite, React, Flutter, browser.

Focused run, from backend/:

```
venv/Scripts/python.exe -m backend.settings_inspection_checklist_test api.test_zero_requirement_finalization
```


## SAN-28 B4c: automatic inspection status (2026-11-23; LOCAL COMMIT ONLY, NOT PUSHED/DEPLOYED)

Backend only; no migration. Code commit 62518fcf01c0ef4bda20165c0fa7d6307c7c65b1. **RELEASE RULE: B4c must NEVER be released without B4d.** Reproduced: until B4d, all ticked makes a manually suspended or no-permit establishment Active, and some ticked makes Active -> Conditional.

As built:

- `compute_inspection_status(catalogue, rows)` in `backend/api/services/requirements.py`: all current requirements ticked = `good_standing`, some = `for_completion`, none = `violation`. An item without a row counts as unticked and retired rows never count. Label changes wait for B4e.
- One serializer method applies it once per request, after the rows are saved and in the same transaction: web create, mobile create, draft edit and draft finalization. The catalogue is read once (a mobile photo upload first makes a separate yes/no existence check).
- Status is read-only for clients: any value sent is ignored. The "Select the status…" rule is removed.
- Drafts store a provisional status and never sync or notify. A zero-requirement draft gets `for_completion`.
- Inspections no longer produce Upcoming, No Permit or Not Yet Inspected. Legacy values are untouched.
- Other writers of an inspection status, not changed: seeder (S0); Django admin draft form and draft row edit (B7; finalization recomputes); shell, ORM and SQL.
- Notifications: an alert fires whenever an establishment becomes Violation, to every active admin and sanitation user. This includes first inspections with nothing ticked, which alert all staff.
- Until W1/M1, web and the APK still ask staff to choose a status that is ignored.

Correction to B2: the adviser's "latest failed" value is computed and never used.

Existing tests changed (owner-approved patch, 24 tests; current names, former names in brackets).

Group A, failing after B4c (17):

| Class | Test | Change | Meaning |
|---|---|---|---|
| FinalizedAtTests | `test_a_failed_finalization_does_not_set_it` | Empty checklist in the payload | Same, another failure cause |
| SyncSafetyTests | `test_edit_between_load_and_sync_survives_on_every_endpoint` | Fixture ticks follow the status | Same |
| SyncSafetyTests | `test_newer_and_same_date_later_inspections_still_apply` | Fixture ticks, second requirement | Same |
| SyncSafetyTests | `test_reassigned_draft_syncs_only_its_new_establishment` | Fixture ticks | Same |
| CurrentInspectionPostgresTests | `test_waiting_finalization_keeps_a_committed_edit` | Fixture ticks | Same |
| CurrentInspectionPostgresTests | `test_draft_reassigned_while_waiting_syncs_its_new_establishment` | Fixture ticks | Same |
| CurrentInspectionPostgresTests | `test_inspection_tracking_reset_and_tourism_link_do_not_deadlock` | Fixture ticks | Same |
| HistoricalDraftPreservationTests | `test_finalization_retains_saved_historical_evidence` | Fixture ticks one current item | Same |
| HistoricalDraftHTTPTests | `test_real_http_finalization_keeps_saved_historical_rows` | Fixture ticks one current item | Same |
| InspectionEvidenceHTTPTests | `test_partial_observations_optional_and_false_grade_status` [`test_partial_observations_optional_and_false_do_not_grade_status`] | Assertion, rename | Reversed |
| InspectionEvidenceHTTPTests | `test_draft_finalization_needs_no_inspector_selected_status` [`test_draft_finalization_still_requires_explicit_inspector_selected_status`] | Assertion, rename | Reversed |
| InspectionEvidenceHTTPTests | `test_authentication_role_rejections_have_no_writes_and_unsupported_status_is_ignored` [`test_authentication_role_and_unsupported_status_rejections_have_no_writes`] | Last assertion, rename | Reversed for that part |
| ViolationPermitPreservationTests | `test_other_inspection_mappings_are_unchanged` | Payload ticks, second requirement | Narrowed: no Upcoming case |
| SuspensionProtectionTests | `test_web_mobile_inspections_preserve_suspension_and_findings` | Payload ticks, second requirement | Narrowed: no Upcoming case |
| ConfiguredUnaffectedTests | `test_a_missing_status_does_not_hide_the_code` [`test_a_missing_status_keeps_its_own_message`] | Assertion, rename | Reversed |
| InspectionStatusRequiredTests | `test_web_final_without_status_gets_the_computed_one` [`test_web_final_without_status_is_rejected`] | Payload, assertions, rename | Reversed |
| NotificationViolationTriggerTests | `test_inspection_violation_triggers_notifications_and_prevents_duplicates` | Payload unticked | Same |

Group B, passing but hollow (7):

| Class | Test | Change | Meaning |
|---|---|---|---|
| SyncSafetyTests | `test_older_date_violation_notifies_nobody` | Fixture ticks | Restored |
| CurrentInspectionPostgresTests | `test_concurrent_creates_do_not_deadlock_and_current_wins` | Fixture ticks, second requirement | Restored |
| CurrentInspectionPostgresTests | `test_same_date_finalizations_end_on_the_current_one` | Fixture ticks, second requirement | Restored |
| SuspensionConcurrentHttpTests | `test_suspension_races_with_inspection_renewal_and_general_edit` | Requirement row and submitted row | Restored. B4b miss: this PostgreSQL race was hollow since B4b (the inspection got 400 and nothing raced) |
| InspectionStatusRequiredTests | `test_mobile_final_without_status_gets_the_computed_one` [`test_mobile_final_without_status_is_rejected`] | Payload, assertions, rename | Reversed |
| InspectionStatusRequiredTests | `test_a_final_inspection_is_computed_when_the_draft_key_is_absent` [`test_a_final_inspection_defaults_to_nothing_when_the_key_is_absent`] | Payload, assertions, rename | Reversed |
| InspectionStatusRequiredTests | `test_finalizing_a_draft_without_a_status_gets_the_computed_one` [`test_finalizing_a_draft_without_a_status_is_rejected`] | Payload, assertions, rename | Reversed |

Evidence (isolated runners): 45 new tests (42 RED first; GREEN 45/45 on SQLite and disposable PostgreSQL); affected 486 (475 pass, 11 skipped, 0 fail); combined 396 (389 pass, 7 skipped, 0 fail); PostgreSQL inspection set 244 (209 pass, 33 skipped, the 2 known admin-app errors); Tourism 55/55; no migration detected. NOT run: full backend suite, React, Flutter, browser.

Focused run, from backend/:

```
venv/Scripts/python.exe -m backend.settings_inspection_checklist_test api.test_automatic_inspection_status
```


## SAN-28 B4d: inspections never change the permit (2026-11-23; LOCAL COMMIT ONLY, NOT PUSHED/DEPLOYED)

Backend only; no migration. Code commit 727b8c8665343834539af5022f13e77b983bac61. This is the step B4c's release rule requires: release B4c and B4d together.

As built:

- `sync_establishment_after_inspection` writes only `compliance_status` (from the current inspection) and `updated_at`. Notifications are unchanged.
- In the app, the permit changes only through renewal release, resolve overdue, enforcement/suspension and staff edits. Outside it, the permit importer, the seeder and raw writes can still set it.
- `SanitaryEstablishment.save()` override: it still locks and re-reads the row, and still forces `suspended` on any write that includes the permit (full saves, or `update_fields` with `permit_status`). With the sync's `update_fields` it writes no permit, so the sync cannot lift a suspension.
- The sync no longer repairs a raw-written row with a "suspension" stage and another permit.

Five existing tests edited (they pinned the old inspection-result -> permit mapping):

| Class | Test | Before | After |
|---|---|---|---|
| SyncAndNotificationTests | `test_the_sync_gets_the_computed_status` | All ticked -> `active`, some -> `conditional` | Both keep `renewal_due` |
| SyncAndNotificationTests | `test_only_the_current_inspection_syncs` | Ends `active` | Keeps `renewal_due` |
| SyncSafetyTests | `test_sync_writes_only_the_fields_it_owns` | Writes compliance, permit, `updated_at` | Writes compliance, `updated_at` |
| SyncSafetyTests | `test_status_and_permit_behaviour_is_unchanged` -> renamed `test_status_is_applied_and_the_permit_is_never_changed` | Five of seven cases expected a changed permit | All seven keep the starting permit |
| ViolationPermitPreservationTests | `test_other_inspection_mappings_are_unchanged` -> renamed `test_other_inspection_results_preserve_the_permit` | Starts `conditional`, ends `active`/`conditional` | Starts and ends `renewal_due` |

The B4c section above refers to the old name `test_other_inspection_mappings_are_unchanged`.

Cleanup (owner-approved): the dead `PERMIT_STATUS_BY_COMPLIANCE` was removed. Its hollow test `NotYetInspectedStatusTests.test_it_is_not_mapped_to_a_permit_status` became the real `test_leaving_it_does_not_change_the_permit` (it fails against the old sync).

Evidence (isolated runners): 27 new tests (RED first: 15 failed on SQLite, 16 on PostgreSQL; GREEN: SQLite 26 pass + 1 skipped, disposable PostgreSQL 27/27); affected 513 (501 pass, 12 skipped, 0 fail); combined 423 (415 pass, 8 skipped); PostgreSQL inspection set 271 (236 pass, 33 skipped, the 2 known admin-app errors); Tourism 55/55; no migration detected. NOT run: full backend suite, React, Flutter, browser.

Release notes:

- Conditional and Renewal Due permits no longer have an automatic source (staff edit; also the importer for Renewal Due). Brief staff and list the current counts in the pre-release report (local: 2 Conditional, 3 Renewal Due).
- Renewals still override the computed status (B7): resolve overdue turns Violation into Good Standing, and a renewal release turns For Completion into Good Standing.

Focused run, from backend/:

```
venv/Scripts/python.exe -m backend.settings_inspection_checklist_test api.test_inspection_never_changes_permit
```

## SAN-28 B5: draft provenance and stale-state protection (2026-11-23, local only)

New drafts capture the actual current finalized inspection under the establishment lock. Their base and expected catalogue never rebase on resume. `base_inspection_id` plus server-owned `base_inspection_known_empty` distinguish known-existing, known-empty and unknown legacy provenance; the read response exposes these and the expected catalogue. Client metadata cannot overwrite them. Captured drafts cannot be reassigned, including through Django admin. Unknown historical drafts keep NULL/False/NULL without invented history. Until R1, direct final submissions omitting a base and unknown legacy drafts retain compatibility; they cannot provide full stale-form/catalogue guarantees. Known stale finalizations return 409 `inspection_state_changed`; clearing/replacing a draft's provenance returns 400.

Migration `0084_sanitaryinspection_base_inspection` is permanently frozen at SHA-256 `09d560752d00d4fd388a08b89e1cc707e6d864b3c7e1e991aab51b73d28c5b6a`. Its external application/sharing history remains UNKNOWN. Additive `0085_sanitaryinspection_draft_provenance` depends directly on 0084 and adds only the Boolean (False) and nullable JSON fields. No historical backfill. NULL catalogue means unknown; a captured version-1 object with `requirements: []` means known empty. The snapshot records business-type ID, permit size, and sorted requirement ID/raw-name/is_required triples. Addition, removal, rename or classification changes return 409 `requirements_changed` on captured-draft finalization. The existing zero-catalogue 400 `no_requirements_configured` gate retains precedence, including when the last requirement is removed. Missing checkbox rows remain unchecked under B4c, independently of catalogue identity.

On PostgreSQL, every inspection write takes `LOCK TABLE api_sanitaryrequirement IN SHARE MODE` before establishment row locks (ID order), then the inspection lock, and holds these until transaction completion. Catalogue admin, ORM and seeder INSERT/UPDATE/DELETE automatically take conflicting ROW EXCLUSIVE locks, including phantom additions; no catalogue-writer cooperation or in-process mutex is required. Finalizers for different establishments may share the catalogue lock. Catalogue DML can wait behind inspection transactions. Unexpected transaction failures/deadlocks abort; there is no silent success or automatic rebasing/retry. Never hold these locks during photo upload.

Future dates use Asia/Manila. Earlier inspection dates are rejected. After saving a final candidate inside its transaction, the authoritative `(inspection_date, COALESCE(finalized_at, created_at), id)` descending selector must choose it; otherwise 400 `older_than_current` rolls everything back, including exact timestamp/lower-ID ties or clock regression. No artificial timestamps. Finalized records remain immutable, historical checklist IDs/names/values/notes survive, and inspections never change sanitary permits.

Verification commands, from backend (no normal settings or `.env`):

```
venv/Scripts/python.exe -m backend.settings_inspection_write_safety_test --unit
venv/Scripts/python.exe -m backend.settings_inspection_write_safety_test
```

The first creates owned disposable SQLite and enables admin regression coverage. The second creates and attests a fresh loopback PostgreSQL cluster and two independent HTTP worker processes, prohibits `.env` and normal settings, allows only owned DB/HTTP endpoints, and stops its processes afterwards. Harness-only barriers, synthetic catalogue writer, fixed clock and fake upload exist only in its private URLconf/worker patches; production routes/settings have no test switches. Model migration dry-run checks and 0084/0085 forward/reverse row-preservation tests are included. Reversing 0085 discards its new provenance metadata: prefer code rollback retaining the additive columns; no rollback or release is authorized here.

The five preserved-WIP regressions were RED (all returned 200) and are GREEN: known-empty stale finalization 409, base clearing 400, invalid reassignment 400, catalogue removal 409, exact timestamp/lower-ID finalization 400. Affected B1-B4d/B5 SQLite: 354 run, 344 pass, 10 PostgreSQL-specific skips. Real PostgreSQL HTTP: 11 cases, 52 requests, two workers, six observed database lock waits; stale losers 409, catalogue serialization in both directions, ordering 400, history/permit preservation and no partial writes verified. This is not a full backend, React or Flutter-suite claim. Earlier tests that accepted obsolete older-date writes now assert 400/no effects; late-finalization selector tests use explicit unknown-legacy fixtures. The catalogue read assertion still enforces one full list plus the photo precheck EXISTS, now including snapshot columns.

Final extended PostgreSQL run also passed both existing B5 thread races and both migration-preservation tests: 4/4, no skips/failures/errors, in addition to 11/11 HTTP cases. Receipt: Windows Temp `capstone-login-owned-yfwveht8/b5-verification-evidence.json`; HTTP workers 15848 and 6872, owned cluster stopped. The harness flushes only its owned database between HTTP fixtures and TransactionTestCase tests. Initial guard-connection/fixture-isolation issues in the new harness were corrected without weakening assertions.

Mobile's unlocked pre-upload gate can reject already-invalid date/base/configuration before storage, but state can change during upload. The HTTP harness reproduced an owned fake orphan object with a later 409 and no inspection writes. No universal orphan-prevention claim. Catalogue conflicts retain the old draft and evidence: record a new inspection after reviewing current requirements; do not silently rebase. The authoritative `claude/MASTER_CHECKLIST.md` is absent and was not recreated. B6/B7/W1/R1 and later release work remain separate; unreleased 0079-0085 need coordinated approved migration/deployment review. Render Auto-Deploy OFF is owner-reported, production APK safe-copy verification is pending. No production access, commit, push, deployment or APK action occurred.

## SAN-28 B6: public portal shared requirement state (2026-11-23; local, uncommitted)

`owner_requirements_checklist()` in `api/services/tracking_codes.py` now projects `build_requirement_state()` into the existing public `{name, submitted}` rows. The legacy field name `submitted` now means **compliance recorded by the current finalized inspection**, not renewal paperwork. The 14 top-level keys and nullable-Boolean item shape remain unchanged. With no finalized inspection (including draft-only), configured names have `submitted: null` and the owner-approved note "No finalized inspection recorded yet." This is neutral, not failed compliance. Zero configured requirements return `[]` and "No requirements set yet", even with historical rows or renewal paperwork.

The projection preserves the shared exact type/size catalogue, ordering, trimmed case-sensitive matching and repeated-name pairing. No other-size fallback, deduplication, renewal-derived ticks or retired submitted extras remain. No separate overall compliance calculation/field is added. Public permit status, expiry and notices remain independent and unchanged. Internal IDs, dates, provenance, expected catalogue snapshots, inspector data, notes, findings and photographs are not projected. Tracking-code hashing, encryption, QR, lookup, endpoint permissions and throttling are unchanged; no finalization/synchronization/model/migration changes.

RED: the original 9 new unit methods produced 10 failing assertions across 8 methods; the privacy/read-only control passed. An initial duplicate-name fixture violated the existing exact-name uniqueness constraint; using a whitespace-distinct name exercised the shared duplicate-matching rule correctly. Confirmed RED had no errors. GREEN combined runner: 206 tests, 205 passed, 1 existing PostgreSQL-only permit-race skip. Includes 13 new B6 methods (9 unit, 4 actual loopback HTTP), plus tracking format/generation/reprint, 27 existing public portal tests, requirement-state/matcher, automatic status and permit-independence regressions. Five existing portal checklist tests were updated for the approved source/neutral/fallback changes; no security/expiry/privacy assertions were disabled.

Real HTTP: 50 requests using disposable SQLite, synthetic tracking keys/staff token and existing guarded standalone settings. Verified authenticated shared-state/public agreement, draft exclusion, finalization then public reload, contradictory renewal immunity, neutral/empty states, code scoping, generic wrong/replaced/identifier-only 404s, protected state endpoint 401, missing-key 503, no-store and 429 with Retry-After. Public lookups compare all model rows before/after; history/checklist IDs/notes and permit fields were preserved. Existing authenticated finalization may update compliance as designed; the public projection itself writes nothing. No browser/Flutter UI/device or production acceptance claimed.

From backend (never normal settings or `.env`):

```
venv/Scripts/python.exe -m backend.settings_inspection_checklist_test api.test_owner_requirement_state api.tests.TrackingCodeFormatTests api.tests.TrackingCodeGenerateTests api.tests.EstablishmentStatusTests api.test_tracking_code_reprint api.test_requirement_state api.test_requirement_matcher api.test_automatic_inspection_status api.test_inspection_never_changes_permit
```

Receipt: Windows Temp `capstone-checklist-tests-7n_zj256/receipt.json`; confirmed RED receipt `capstone-checklist-tests-pyjjv89j/receipt.json`. The runner prohibits normal settings, `.env` access, unowned database connections and non-owned networking; only its disposable test schema is initialized. No migration files generated/changed or non-test migrations run. Master Checklist remains absent.

**Release hold:** existing Flutter labels "Submitted" / "Missing" and its old renewal-oriented model comment are now misleading. Corresponding public-client wording updates and acceptance are REQUIRED release dependencies, not completed B6 work. No React/Flutter changes or APK built. The 14-key shape is compatible, but its checklist semantics have intentionally changed. B7/W1/M1/R1 and the coordinated unreleased migration/release gates remain separate. No staging, commit, push, deployment or production access in this implementation task; Auto-Deploy OFF remains owner-reported.

## SAN-28 B7.1: close API/admin/renewal compliance writers (2026-11-23; local, uncommitted)

Normal establishment create/PUT/PATCH now treats `compliance_status` as read-only and ignores supplied values, including legacy form values, consistently with the inspection serializer's existing read-only-status convention. The field remains in responses. New records use the model default `not_yet_inspected`; existing values are preserved until an authorized inspection finalization. Permit registration fields and existing permissions/validation are unchanged. The registration regression's one obsolete `no_permit` compliance assertion now expects `not_yet_inspected`; every permit assertion is retained.

Django Admin displays compliance read-only. On save, it also locks and rereads the current establishment and copies that compliance value into the form instance before saving, so an earlier-loaded instance or forged input cannot restore stale compliance. New admin records use the model default. This is targeted compliance preservation, not general optimistic locking of every editable admin field. Existing enforcement/suspension checks remain in place.

Overdue resolution/validity extension no longer assigns compliance and saves only permit expiry/status/updated_at. Release synchronization saves only has_permit/number/issue date/expiry/status/updated_at. It no longer assigns compliance. Narrow writes prevent cached renewal-related establishments from reverting newer inspection results or unrelated remarks. Existing renewal stage, payment, audit, permit validity and suspension behavior is retained. No model-wide prohibition or authoritative-finalization change; inspection sync, catalogue/establishment locks, shared state, stage advancement and renewal progress functions remain unchanged. Existing caller transaction boundaries remain: PATCH is atomic; this slice does not redesign the previously non-atomic renewal-creation workflow.

RED: 12 focused methods, 20 failing assertions across 11 methods (API create and PATCH/PUT, admin manual/create/read-only/stale saves, overdue/release mutations, stale full-row renewal writes and unrelated-field clobber). Authorization/rejected-request control passed; no test errors. Focused GREEN: 12/12. Original production source copies are retained in Windows Temp `capstone-b71-review-8qins5pd/original`.

Final affected regression selection: 364 run, 353 passed, 11 existing PostgreSQL-specific skips, zero failures/errors; receipt Windows Temp `capstone-checklist-tests-qvlk6yjq/receipt.json`. Includes establishment create/update/defaults, admin/suspension, renewal payment/stages/audit, B1 immutability, B2 selector, B4 automatic status/permit independence, B5 stale-state rules, B6 public HTTP and B3 state. B6's 50 loopback HTTP requests remain GREEN. The first broad run had only the obsolete registration `no_permit` compliance assertion; correcting that approved contract expectation yielded this GREEN rerun without changing permit checks or suppressing tests. No full backend/React/Flutter claim.

Real PostgreSQL HTTP: 13/13 cases, 36 actual requests, two independent attested workers (27244/2836), three observed PostgreSQL lock waits. Earlier-loaded admin/release/overdue operations survived a later inspection commit; fully committed-inspection-first cases also passed; inspection-held-lock cases forced real waiters. Existing admin HTML GET and form POST use real session authentication and CSRF middleware; synthetic admin sessions are provisioned directly in the owned test database (admin credential-login/browser UI is not tested). Forged status fields, valid edits, 400/401/403/409 zero-write rejection, permit changes, suspension retention and historical rows/notes were verified. Barriers exist only in the private test runner, never production routes/settings.

Run from backend, never normal settings or `.env`:

```
venv/Scripts/python.exe -m backend.settings_compliance_write_authority_test --unit
venv/Scripts/python.exe -m backend.settings_compliance_write_authority_test
```

The unit path reuses the owned SQLite/admin runner. Default mode owns a fresh loopback PostgreSQL cluster and two HTTP workers, reuses existing connection/file/network guards, and stops its processes. PostgreSQL evidence: Windows Temp `capstone-login-owned-ttfzri0q/b71-verification-evidence.json`. Existing schema initialization is limited to disposable test databases; no project migration files/schema change or production database access. Master Checklist absent, not recreated.

**B7 is NOT complete. B7.2 remains an open integrity/release risk:** conditional seeder compliance/history upserts, permit importer `upcoming` assignment and mock utility status writes are untouched. No seeder/import/mock changes, historical backfill, W1/later work, UI/APK changes, staging, commit, push or deployment. Production remains ON HOLD, including B6 wording and existing coordinated release gates; Auto-Deploy OFF is owner-reported.


## SAN-28 B7.2 importer, seeder and disposable utilities (2026-11-23; local, uncommitted)

Supersedes the earlier OPEN B7.2 writer inventory. Permit import and ordinary seeding exclude inspection compliance from updates; new real establishments use `not_yet_inspected`. Import has an atomic command-batch boundary, with nested protection for direct `import_file` callers. Ambiguous permit matching still fails and rolls back; missing files keep their warning/skip behavior. Input columns, permit/renewal rules and suspension protection remain unchanged.

Ordinary seeding never creates or updates inspections/checklists, including missing historical items and multiple same-day inspections. Reference/catalogue/type/size, renewal and complaint functionality remains. Seed mutations are atomic; readiness is published on commit. PostgreSQL catalogue synchronization takes SHARE ROW EXCLUSIVE before establishment reassignment, consistently preceding B5 establishment locks and conflicting with finalization's SHARE lock. Broader catalogue policy is unchanged (SAN-29 deferred). Authoritative finalization, models/migrations, API authorization and B6 projection are unchanged.

Historical definitions remain in `api/seed_data.py`. Explicit replacement workflow, from `backend/`:

```
venv/Scripts/python.exe -m mock_scripts.disposable_launcher
venv/Scripts/python.exe -m mock_scripts.disposable_launcher --utility add_mock_data
venv/Scripts/python.exe -m mock_scripts.disposable_launcher --utility update_all_mock_data
```

Each invocation provisions its own fresh PostgreSQL 17 cluster/database, attests live process/listener/data-directory ownership, installs connection/file/network guards, initializes only that disposable schema from existing migrations, and stops the cluster on exit. Synthetic data and receipts remain in its temporary folder outside the repo. No existing database/path arguments, normal settings, DEBUG/SQLite/environment-only authorization or production credentials. Requires local PostgreSQL 17 binaries; no unsafe fallback. This is a disposable fixture workflow, not a production administration interface or application server.

Fixture hydration preserves declared synthetic relationships/scenarios on creation. Any matching existing inspection (including duplicate dates) is skipped completely, without filling missing items. Historical finalized_at, base and expected catalogue remain unknown/NULL; no provenance is fabricated. Ordinary requests cannot hydrate history. Mocks are harmless on import and refuse direct execution before Django setup. Their whole bodies, including Tourism and deletion paths, require a live launcher capability and one transaction. Retention stays enabled: attempted cleanup of retained establishments aborts and rolls back. Each utility needs a fresh launcher; existing demo databases cannot be adopted. Unique mock renewal/complaint IDs avoid random collisions; the invalid synthetic `non_compliant` choice was replaced with the existing `violation` value.

Verification:

- RED: 15 methods produced 15 assertion failures plus one duplicate-date MultipleObjectsReturned error; subtests account for multiple failures. Demonstrated importer/seeder/history/mock initialization bypasses.
- GREEN: 18 new focused B7.2 methods. Final focused plus Ambulant catalogue compatibility run: 25/25. Affected B5/B6/B7.1, requirements, history, suspension and related regressions: 422 run, 411 passed, 11 PostgreSQL-specific skips.
- Additional API run: 62 run, 61 passed, one pre-existing mobile checklist failure (400 != 201). The identical failure was reproduced from an unchanged HEAD `6bd1e62c` export using isolated disposable settings. No assertion weakened or test skipped to hide it.
- PostgreSQL acceptance: 8/8 cases, 15 actual HTTP requests, two independent workers, four verified lock waits covering importer/finalizer and seeder/finalizer in both orders. Committed compliance/history and expected permit behavior preserved. Actual command/reimport, request seeding, fixture idempotency/unknown provenance, injected command/mock rollback, expired capability and retention checks passed.
- Launcher runs: fixtures 13 establishments/4 inspections/15 items; add mock 63/4/15; update mock 13/304/15. Owned clusters stopped. Real direct scripts refuse with unowned SQLite/PostgreSQL environment settings; arbitrary database launcher arguments are rejected before provisioning.

Commands: `venv/Scripts/python.exe -m backend.settings_seed_import_write_safety_test --unit` and `venv/Scripts/python.exe -m backend.settings_seed_import_write_safety_test`. Existing isolated SQLite/admin runner supplies the unit path; default owns PostgreSQL and two loopback HTTP workers. No ordinary manage.py. Receipts: Windows Temp `capstone-login-owned-jp5apz4o/b72-verification-evidence.json`, `capstone-checklist-tests-zgu_h3rb/receipt.json`, `capstone-checklist-tests-oujcd0zw/receipt.json`; logs `capstone-b72-*.log`.

B7.2 implementation is ready for owner/local commit review, not committed or production-complete. Production remains ON HOLD with existing migration, ingress, client and coordinated-release gates; Auto-Deploy OFF is owner-reported. Full backend/React/Flutter/browser/device acceptance is not claimed. Master Checklist absent, not created. No schema changes, existing-database migration execution, project/live database access, .env reads, staging, commit, push, deployment, APK or later SAN-28 work. All 31 unrelated owner entries preserved.


### B7.2 targeted cleanup correction (2026-11-23; uncommitted)

Supersedes the earlier unconditional statement that the disposable cluster always stops on exit. Final review blocked the commit; no commit was made. The launcher now attempts connection closure and cluster cleanup independently and reports failures without forwarding raw exception/connection details. Shared `backend/settings_login_throttle_test.py` also required correction: launcher-only finally blocks cannot repair stop() failures used by the other isolated PostgreSQL runners. Added `backend/test_disposable_cluster_cleanup.py`; the proposed B7.2 manifest is now 15 files (original 13 plus shared helper and cleanup tests). No login/token policy, production settings, database guard, importer/seeder behavior or migration files changed in this correction.

Shutdown requires retained launch evidence (same process object/native Windows handle, creator process, original descriptor, root/data directory identities and binary path) plus current postmaster/listener attestation. A transient failure is retried once. PostgreSQL fast shutdown may fall back to immediate shutdown only after verification succeeds again; there is no terminate/kill/taskkill, PID-only targeting, DROP or directory removal. Immediate mode is restricted to disposable test clusters; retained data may require PostgreSQL crash recovery before any authorized reuse. Process waiting and owned log closure are independently attempted. Repeated cleanup is safe; recovered failures still produce sanitized diagnostics and a non-success result rather than being silently swallowed.

If identity cannot be re-established, cleanup refuses to target the process, closes safe owned resources, and reports a candidate PID/retained directory plus manual-verification instructions. Failure to attest is uncertainty, not proof that the process belongs to someone else. No automatic force-kill is permitted. An initdb timeout also reports bootstrap-child ownership as unknown/manual verification required; it must not falsely claim that all possible children were cleaned up. Do not kill by PID/name alone: independently verify the original launcher, process executable/data directory and ownership before PostgreSQL shutdown. Existing databases and unrelated processes are never adopted or cleaned. Temporary synthetic directories are retained, not recursively deleted.

Verification commands from backend:

```
venv/Scripts/python.exe -B -m unittest -v backend.test_disposable_cluster_cleanup
venv/Scripts/python.exe -B -m backend.test_disposable_cluster_cleanup --real
```

Initial RED: 12 methods, eight assertion failures and four error outcomes (including subtests); supplementary initdb-timeout RED: one error. GREEN: 14 connection-free cleanup tests. Real disposable acceptance: nine cases covering normal/repeated cleanup, failure after real process startup, graceful control error/timeout, transient and persistent attestation failures, missing launch evidence, log-close failure/retry and connection-close failure. Retained OS observation handles verify postmaster/observed child exits and prevent PID reuse from invalidating the checks. Refusal cases verify no shutdown invocation while evidence is withheld, then restore original evidence and safely stop the owned instance. No forced termination of an unknown process is tested or allowed.

B7.2 reruns: 18 focused methods and eight PostgreSQL HTTP cases pass (15 requests, two workers, four lock waits). Both authorized mock launchers succeed with fixture relationships/counts retained. Shared-helper compatibility runs pass: login throttling 16 cases; token lifecycle 11; inspection HTTP 11 plus four PostgreSQL race/migration-preservation tests; B7.1 compliance/admin/renewal HTTP 13. Previous 411 passed/11 skips and 61 passed/one independently reproduced baseline mobile failure remain recorded, not claimed as new full-suite runs. No assertions weakened. All owner-file hashes and unchanged importer/seeder/fixture/mock sources checked against the earlier receipt. Production and all existing client/ingress/release blockers remain ON HOLD. No staging, commit, push, merge, deployment or production/.env access.

Cleanup logs: Windows Temp `capstone-b72-cleanup-*.log`; real acceptance writes an owned `capstone-cleanup-real-*/cleanup-evidence.json`. No full backend, frontend, Flutter, browser or device acceptance claim.


## Individual Establishment Report: backend ordering metadata (2026-11-23; local only)

Owner-approved prerequisite only: SanitaryInspectionSerializer exposes finalized_at as an explicitly read-only, nullable ISO 8601 response field. The existing server-generated value and all other inspection fields are preserved. No writer, finalization/date/status/locking/ordering logic, permissions, schema or migration changes. The earlier B2 response-absence assertion is superseded by this approved private read contract; client-input rejection and finalized-history immutability assertions remain.

The existing authenticated sanitation/admin list/detail, web bootstrap, dashboard/schedule and create/update responses using this serializer inherit the field, as does the authorized mobile inspection submission response. Mobile staff bootstrap uses its separate manual serializer and is unchanged. Public tracking-code lookup retains its exact 14-key allowlist, requirement-item shape and no-store behavior; finalized_at is not public. Anonymous and unauthorized roles remain denied.

Wire example under the existing Asia/Manila timezone: `2026-03-10T10:00:00.123456+08:00`. UTC representation is `2026-03-10T02:00:00.123456Z`. Nonzero fractions retain six microsecond digits; zero fractions may be omitted. The offset represents the active serialization timezone and the same stored instant, not reconstruction of an original input timezone. Legacy finalized rows and drafts may return JSON null; never manufacture a finalization timestamp from updated_at or the retrieval time.

Future React navigation must use only finalized inspections and match the unchanged server order: inspection_date DESC, COALESCE(finalized_at, created_at) DESC, numeric ID DESC. Parse timezone-aware instants into integer epoch microseconds (for example, BigInt whole-second values plus the separately parsed fractional digits). JavaScript Date alone loses sub-millisecond precision; raw offset-bearing ISO strings must not be compared lexically. Use created_at only when finalized_at is null, and never use updated_at as a substitute. React navigation/layout and print/export redesign are NOT implemented by this prerequisite.

Confirmed RED: 19 tests, 11 expected assertion failures, no errors. Focused GREEN 19/19; affected regressions 293 passed and one existing PostgreSQL-specific skip (294 run). Three new actual loopback HTTP cases covered 14 requests: serialized precision/NULL values, client-assignment resistance, 409 immutability, 401/403 permissions and unchanged public projection. Authenticated report GETs produced no DML and no model changes under isolated settings with USE_SEED_DATA=False; existing seed hooks are unchanged. Full backend/frontend/mobile/browser/device acceptance is not claimed.

Verification command: `venv/Scripts/python.exe -B -m backend.settings_inspection_write_safety_test --unit api.test_inspection_ordering_metadata api.test_current_inspection.FinalizedAtTests` from backend. Broader selected labels are recorded in Windows Temp `capstone-checklist-tests-zrxn9d1k/receipt.json`; HTTP receipt `capstone-ordering-metadata-http-_39mib8h/receipt.json`; source hashes/results `capstone-ordering-metadata-review-1xwu2qw6/verification.json`. Final commit review confirmed executable hashes unchanged, so tests were not rerun for documentation-only additions. All 31 owner entries preserved. Production release remains ON HOLD; no production/.env access, push, merge or deployment. The actual React redesign still requires separate approval, implementation and owner review in a local browser.

## Individual Establishment Report redesign (2026-11-24; owner UI review pending)

- Inline green report now shows one finalized inspection at a time. Left Older / right Newer, oldest=1, latest=N; no wrapping. Selection uses establishment/inspection IDs, survives successful refresh/new insertions, and announces missing-record recovery. Draft/unknown counts and historical evidence remain.
- Screen ordering uses inspection_date, COALESCE(finalized_at, created_at) as timezone-normalized integer microseconds, then numeric ID. Missing/invalid finalized ordering metadata fails closed; deploy the authenticated finalized_at prerequisite with this UI. Legacy NULL falls back to created_at. Existing print date/ID chronology is unchanged.
- Shared inspection rendering preserves fields, checklist values and notes. Both individual and page-level printing retain ALL finalized inspections; CSV logic unchanged. Narrow screens use stacked profile sections, a two-row navigator and horizontally scrollable tables. Permit standing remains distinct from inspection results; no data writes.
- RED: five expected failures, eleven controls passed. GREEN: 31/31 across five focused/report/CSV regression suites. Optimized React build compiled successfully; existing Browserslist-age/fs.F_OK warnings retained without dependency updates. No full frontend/backend/Flutter suite claim.
- Actual built React app on synthetic loopback HTTP passed 15 browser acceptance checks at verified 1440px and 360px CSS viewports, including keyboard, refresh/removal, loading/error/retry, incomplete-data print blocking, PDF and CSV. Earlier harness timing/zoom issues were corrected and the final sequence rerun. No Django/database/production calls. PDFs and screenshots are under Windows Temp capstone-individual-report-negjbpa2/artifacts; native print-dialog/printer and physical-device acceptance not done.
- Local preview: http://127.0.0.1:50217/preview.html (synthetic data only). Owner must review the actual UI before commit. Production remains ON HOLD. No staging, commit, push, merge, deployment, backend/schema or Flutter changes; all 31 unrelated owner entries preserved.

### Compact tabbed report revision (2026-11-24; previous design rejected, owner approval pending)

- Owner rejected the expanded layout above. Reused its ordering, ID selection, data validation and print work; replaced the screen body with Overview / Checklist / Renewals tabs and one bounded, keyboard-focusable scrolling panel. Overview contains concise complete profile/permit cards and selected-inspection findings; Checklist follows that same inspection; Renewals remains establishment-level. Only the active tab is rendered on screen. No values truncated or data writes added.
- Left Older / right Newer and microsecond/timezone/numeric-ID ordering remain. Fresh synthetic selection at both widths selects ID 12, 3 of 3, Newer disabled; Older twice selects ID 10, 1 of 3. The prior screenshot's navigation state cannot be reconstructed; 1 means oldest, not latest. No oldest-first initialization reproduced.
- New RED: two expected tab/accessibility failures with five existing controls passing. Final GREEN: 33/33 across the same five focused/report/CSV suites; optimized build exited successfully. Actual built React browser checks passed at real 1440px/360px CSS widths, including 1/3/43 inspections, tabs, internal vertical/horizontal scrolling, selected-inspection consistency, keyboard arrows/Home/End/Tab/PageDown and zero application writes. No full-suite/backend/device acceptance claim.
- Complete report heights: desktop 1096px for 1/3/43 inspections; mobile 1582px for one and 1604px for 3/43 (label wrapping only). Panels are 460px/420px at the tested viewport heights. Screenshots show the COMPLETE selected-establishment section, with panel scrolling rather than cropped details. Mobile remains a vertically stacked header and viewer; owner visual acceptance is still required.
- Separate unbounded print rendering includes all history regardless of active tab. Browser PDFs generated with Renewals active contain three inspections exactly once in legacy order, all 60 checklist rows/708 stress-note phrases, all 40 renewal records and end markers: individual 18 pages, page-level 22. CSV bytes identical to prior verified output. Native printer-dialog/printer acceptance not performed.
- Preview moved to http://127.0.0.1:56823/preview.html (synthetic only). Evidence: Windows Temp capstone-individual-report-negjbpa2/artifacts/tabs-* and tabs-verification.json. Same ten-file proposed manifest; no stage/commit/push/merge/deploy, production/.env/database/backend/Flutter changes. Production remains ON HOLD; 31 owner entries preserved.

### Report typography finalization (2026-11-24; layout approved, typography review pending)

- Owner approved compact tabs and navigation. Investigated the font concern: the earlier Temp export omitted tailwind.config.js and postcss.config.js. Its computed dashboard/body font was Times New Roman 16px/400 while the report declared its own Public Sans/Segoe UI/Arial stack. Earlier screenshots did not represent the complete application typography pipeline; the same logic tests remain valid.
- Corrected ONLY the disposable export by copying the unchanged real Tailwind/PostCSS config files. Rebuilt actual React entrypoint with both global dashboard stylesheets. Repository change is report-scoped: inherit the application font and explicitly preserve approved 700-weight headings under Tailwind preflight. Global fonts/config/source unchanged. Public Sans loaded from the existing official Google Fonts import; no production application was accessed.
- Real-app computed typography: dashboard/report body share Public Sans, Segoe UI Variable, Segoe UI, sans-serif at 16px/400. Existing analytics heading is 25.5px/800; report heading is 24px/700; report tabs 13px/700. Runtime font-face/CDP evidence confirms a loaded custom Public Sans font. No live-production visual comparison claimed.
- Fresh final verification: 33/33 tests across five suites; optimized build exit 0; real 1440px/360px browser acceptance repeats all tab/navigation/keyboard/internal-scroll/print/CSV checks. Default is ID 12, 3 of 3. Report height stays unchanged from 3 to 43 inspections (about 1080px desktop, 1582px narrow; panels 460px/420px). No API writes. PDFs remain 18/22 pages with three histories, 60 rows/708 stress-note phrases and 40 renewals; CSV identical.
- Updated screenshots/PDFs and receipts: Windows Temp capstone-individual-report-negjbpa2/artifacts/typography-*. Preview remains http://127.0.0.1:56823/preview.html. Final typography visual approval and local commit review are pending; no staging/commit. Production remains ON HOLD. Release assessment is read-only and does not resolve ingress, SAN-28 client/R1, rollout/migration/test or APK safe-copy gates. No full-suite, physical-device or native-printer acceptance claim.

### Final report local-commit review (2026-11-24)

Owner authorized one report-only local commit after final gates. Reviewed all ten candidate files against the typography verification receipt: hashes matched, 33/33 tests and optimized build/browser/PDF/CSV evidence remain applicable; no executable changes or reruns. Report inherits the actual dashboard Public Sans stack, with no global typography or Tailwind/PostCSS repository changes. All 31 owner hashes remain unchanged. This supersedes earlier pending-review notes for the local commit gate only. Production stays ON HOLD for the separately recorded ingress/login, SAN-28 client/R1, migration/release-test and production-APK safe-copy gates. No push, merge, deployment, migration or APK action authorized or performed.


## SAN-28 W1: React inspection workflow (2026-11-24; UNCOMMITTED, owner UI review pending)

Inspection Management now reads the authenticated requirement-state endpoint for new forms; it sends an explicit base ID (including known-empty null), never copies historical notes, and never submits a manual result. New saves create a draft first so the backend captures its read-only expected catalogue; finalization PATCHes that same draft with returned checklist row IDs. Catalogue IDs/names are checked against the form before proceeding. A failed finalization retains the created draft. Context refresh is background-only to keep the form mounted. Existing drafts preserve their original base, catalogue, exact checklist names, duplicate row IDs, values and notes; there is no automatic rebasing. Unknown legacy base/catalogue drafts can save evidence but must start a separate inspection to finalize safely. History can explicitly resume a selected draft; separate-new keeps it in history.

Both 409 codes (inspection_state_changed / requirements_changed) retain the open form and disable blind retries, with directions to copy unsaved notes before starting separately. Finalized selection uses inspection_date DESC, finalized_at ?? created_at DESC with microsecond precision, numeric ID DESC; drafts are excluded from current compliance. Server results are displayed, with stored violation labelled Non-Compliant only in this workflow. Checklist checked percentage is not a compliance result. Zero configured rows allow drafts only; date errors remain server-enforced. No backend writer, permission, schema, permit operation, report redesign or mobile code changed.

Verification: ten original workflow RED failures against HEAD in an outside-repository export; separate ordering and display-label regressions also reproduced. Final affected React: 144/144 across 11 suites; optimized build PASS. Expanded React run: 2948 passed, 2 failed (BookingManagement.instant.test.js); the unchanged Tourism baseline export reproduces those same 2 failures (13/15 pass). No full-suite PASS claim. Actual React dashboard + real Django endpoints: 43 API requests, 10 inspection-only writes (5 draft POST 201, 3 finalization PATCH 200, 2 conflict PATCH 409), two independent tabs, exact save/reload notes, three automatic results, historical snapshot and permit preservation. No JS runtime errors. Desktop/360px final visual checks show non-overlapping notes and no form horizontal overflow; font inherits Public Sans. Synthetic catalogue setup is separate harness traffic.

Outside-repository evidence: Windows Temp capstone-w1-04e067e048854ef7b04b1795030dded4 (browser-receipt.json, visual-result.log, screenshots, app/build.log, tested-source-hashes.json). Backend uses standalone isolated settings with normal settings/.env reads and outbound connections blocked; disposable tables were created directly, without running migrations. No production access, migration execution, staging, commit, push, deployment or APK action. W1 visual approval is pending; M1/R1, ingress/login 503, migration rehearsal and APK backup/device/release gates remain separate. The server catalogue is not client-writable: it is captured at draft creation, not claimed to be a transactional snapshot at initial GET. A lost create acknowledgement has no client-side idempotency guarantee; no automatic retry is performed.


## SAN-28 Flutter M1 finalized locally — Batch 5 (2026-11-24)

- Authoritative GET prefill is read-only. Explicit draft creation captures the server catalogue and known-empty/existing base; resume keeps original provenance, stable row IDs and exact notes. No initial-GET epoch is fabricated and no silent rebasing or destructive retry is performed.
- Manual overall status selection is removed; final results come from the backend. Zero-requirement visits can save drafts but cannot finalize. Unknown legacy provenance remains readable/saveable and requires a separate known-provenance inspection for finalization. Both 409 paths retain open-form input, block blind retries and warn to copy unsaved notes before leaving.
- Finalized history stays read-only and sorts by inspection_date DESC, finalized_at ?? created_at DESC at microsecond precision, numeric ID DESC. Recorded inspector attribution and absent recorded due dates remain factual. Existing session protection and permit independence are preserved.
- Establishment violation displays Non-Compliant; public portal labels are Complied / Not Complied / Not yet observed. Storage codes, household conditions and enforcement concepts are unchanged. Legacy submission helper remains for compatibility; the new inspection screen uses the strict draft API.
- Reused unchanged-source evidence: 1,991/1,991 full Flutter tests passed; 62 typed API/shared-state/session tests; final workflow/checklist selection 19 passed (overlapping counts are not summed). Six real isolated PostgreSQL HTTP cases passed: 30 requests, two independent workers, six verified lock waits; actual Flutter API acceptance passed one test/four requests. History/permit fingerprints, exact notes/IDs, duplicate matching and access denials were preserved. No successful full suite repeated in Batch 5.
- Owner Batch 5 consultation decision supersedes earlier R1 release-dependency wording: defer mandatory-base enforcement, permanent verified per-IP policy, further hardening and non-critical baseline defects. Existing transactional admission, temporary 30-attempt aggregate/five-attempt account limits, token lifecycle and B5 integrity protections remain. Legacy clients omitting a base do not receive the same stale-base guarantee as compatible clients; do not claim otherwise. Prefer the compatible web workflow until updated mobile device acceptance. No R1/security implementation or production activation occurs here.
- Production remains ON HOLD pending actual schema/catalogue evidence, current backup/isolated restore, stable private keys, controlled old-worker retirement and approved cutover. Installed APK identity/device acceptance is not verified by source/unit/HTTP tests. Preserve uncertain-save/upload evidence and inspect saved records before repeating an unacknowledged write. No new idempotency guarantee is introduced.

Evidence: Windows Temp capstone-mobile-m1-batch4-c1s6gdw6; Batch 5 review/build/browser artifacts: capstone-batch5-z9057_fg. All 31 unrelated owner hashes, including mobile/pubspec.lock, were preserved before staging.


## SAN-28 React W2 consultation compatibility — Batch 5 (2026-11-24)

- React dashboard, records, permits, submissions, analytics and GIS consistently label establishment violation as Non-Compliant, retaining existing stored codes and red status classes. Search/CSV/print display labels follow that semantic change; no report layout, inspection writer, permit state or global branding/font change. Household/enforcement violation concepts remain separate.
- Reused matching-source evidence: 342 distinct affected React tests passed. One initial five-second registration timeout passed unchanged in its 83-test file rerun. Batch 5 optimized React build PASS, with existing Browserslist/fs.F_OK notices and one non-critical unused complianceLabel import warning in GIS; no suppression or dependency changes.
- Actual optimized React + new guarded disposable Django/SQLite backend: six affected pages checked at 1440px and 360px (12 page/viewport checks), authoritative prefill, exact multiline draft notes after save/reload/resume, and server Non-Compliant finalization. Opening and page navigation were read-only; only POST draft 201 and PATCH finalize 200 occurred. Historical checklist/inspection and permit snapshots stayed unchanged; no application page exceptions. A hidden-option locator was corrected in the external browser harness only. Fonts and map-tile requests were intentionally blocked, so external font/tile rendering is not acceptance evidence; existing narrow-screen tables retain horizontal scrolling.
- Owner-approved consultation deferrals are recorded in the preceding M1 section. No permanent per-IP policy, extra hardening, mandatory-base R1 or non-critical baseline work was added. Production activation, installed-APK replacement, push and deployment remain separately gated. All 31 owner hashes remain preserved.

Browser screenshots/receipt and isolated build evidence: Windows Temp capstone-batch5-z9057_fg. Existing successful full suites were not repeated. No production/.env access or production migration occurred.


## Mark as complied: closing an enforcement case (2026-12-07; no migration)

`POST /api/sanitation/establishments/<id>/enforcement-stage/complied/` with `{expected_previous_stage, note}` (admin and
sanitation; `services/enforcement.mark_enforcement_complied`). Only Warning to NOV 3, and only when the establishment's
`compliance_status` is `good_standing`; Suspension is final. The note is required, at most 150 characters (it is stored in
the 255-character ActivityLog label). Archived 409, stale stage 409. The stage returns to blank (next issuance is Warning)
and the permit status is never changed. One ActivityLog row (`new_stage` "complied") and a staff notice; the establishment
is not told. Web: Permit Monitoring button and dialog. Tests: `api.test_sanitation_enforcement_complied`,
`PermitMonitoring.complied.test.js`.


## Reinstatement: lifting a Suspension from the establishment edit (2026-12-07; no migration)

An edit (PATCH/PUT `/api/sanitation/establishments/<id>/`) that changes a suspended establishment's `permit_status` to
`active`, `renewal_due` ("Active - Renewal Due") or `conditional` lifts the Suspension when it carries
`reinstatement_reason` (required, at most 150 characters) and `compliance_status` is `good_standing`
(`services/enforcement.reinstate_suspension`). The stage returns to blank (next issuance is Warning), with one ActivityLog
row (`action` "reinstated") and a staff notice. Any other target status, or a missing reason or Good Standing, is a 400 and
nothing is saved; archived 409. Direct writes of `enforcement_stage` stay refused, and the model `save()` backstop and
Django admin still block plain writes that would un-suspend. In Permit Monitoring the "Issue ..." actions are real
outlined buttons. Tests: `api.test_sanitation_reinstatement`, `EstablishmentRecords.reinstatement.test.js`.
