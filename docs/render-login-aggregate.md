# Temporary Render aggregate login admission

2026-11-24 — implemented locally; owner review pending. No production deployment authorized.

## Approved policy and availability risk

The owner approved a temporary service-wide budget for Render ingress whose client-IP provenance is unverified: five active failed/pending attempts per canonical account and thirty across the service. Sanitation-admin aliases retain their shared account identity. This is an aggregate limit, **not a verified per-IP limit**. An attacker can exhaust the shared budget and temporarily prevent everyone from logging in, including users with valid credentials. No permanent account lockout is introduced.

Pending reservations lease capacity for fifteen minutes from admission. Failed authentication starts a rolling fifteen-minute failure window at finalization. A successful request removes only its own reservation; it does not clear other failures. Expiry uses the database clock. Storage errors, missing/corrupt records, expired reservations and uncertain commit acknowledgments fail closed. A lost final commit acknowledgment may mean a token row committed, but no credential-bearing response is returned.

## Trust and implementation boundary

When the process has `RENDER=true`, `login_source()` selects the internal `RENDER_AGGREGATE` marker before consulting local IP settings. It does not read forwarding headers or `REMOTE_ADDR`. DEBUG, direct-IP settings and test settings cannot enable Render direct-IP trust. Missing, malformed, duplicate, case-varied, underscore-alias, IPv4 and IPv6 forwarding values cannot rotate the aggregate identity.

The marker produces a fixed, HMAC-keyed `g:` identity, distinct from existing `a:` account and `i:` direct-IP identities. It is not a fake address or a request-supplied scope. All workers must share the same database and stable application SECRET_KEY, as existing admission already requires. No new environment variable or secret is needed. Previously permitted local/isolated direct-IP behavior retains its existing restrictions; unsupported non-Render configurations still fail closed.

The existing reservation/finalization transactions, account-before-source lock ordering, database row locks, bounded transaction retries, cleanup and token lifecycle remain in use. Authentication still runs outside admission locks. API response shapes, authorization, generic credential failures, Retry-After, absolute 24-hour token expiry and password-change revocation are preserved. The intended change is that Render credential login can succeed below limits instead of unconditionally returning 503; invalid credentials return 401 and exhausted budgets return 429.

## Verification evidence

- RED before implementation: eleven focused methods; eight assertion failures, two unsupported-scope errors, one passing storage-failure control. Legitimate Render-shaped login returned 503 instead of 200. The old validator rejected `g:` and the source selector was absent.
- GREEN: 103 affected backend tests passed, including the eleven new aggregate methods, existing admission/token lifecycle, web/mobile authentication and inspector authorization. Fourteen connection-free database-safety probes passed. No full-backend, frontend, mobile or production acceptance claim.
- Aggregate PostgreSQL HTTP: 19 cases passed with two independent HTTP worker processes against one owned disposable database. There were 229 credential requests started, 228 responses, plus four authenticated reads. One credential connection was deliberately interrupted in the worker-death case.
- Direct-IP PostgreSQL HTTP: all 16 existing cases passed; 177 credential requests started and 176 responses, with one deliberate worker interruption.
- Both modes observed actual PostgreSQL lock waiting and verified bounded failure/retry, missing/corrupt storage, lost admission/finalization acknowledgment, active cleanup preservation and the exact 900-second boundary. The owned clusters stopped cleanly without manual cleanup.
- The aggregate mixed test held all thirty reservations pending across both workers before outcomes. The next request returned 429. Ten successes released only their own reservations, leaving twenty failures; subsequent success did not erase those failures.
- Actual wire duplicate/case-varied/underscore headers were sent over HTTP. Render-mode valid login, token expiry, token replacement and password-change rejection were exercised through HTTP. Local WSGI workers were used, not Render or Gunicorn production instances; no provider header-provenance claim is made.

Isolated commands, from `backend/`:

```text
venv/Scripts/python.exe -B -m backend.settings_token_lifecycle_test --unit api.test_render_login_aggregate api.test_login_admission api.test_token_lifecycle api.tests.AuthApiTests api.tests.MobileSanitationAuthTests api.tests.MobileTourismAuthTests api.test_inspector_account_authorization
venv/Scripts/python.exe -B -m unittest backend.test_database_safety
venv/Scripts/python.exe -B -m backend.settings_login_throttle_test --aggregate
venv/Scripts/python.exe -B -m backend.settings_login_throttle_test
```

The runners prohibit normal settings and `.env` reads, restrict database connections to newly created/attested disposable targets and HTTP to owned loopback workers. Only disposable migration setup was performed. Neither production data nor credentials were accessed.

## Migration, cutover and recovery requirements

No new schema migration is needed. Migration `0079_login_admission_bucket`, directly depending on `0078_apply_client_requirement_list`, supplies the unique 66-character key, JSON entries, expiry timestamp and expiry index. The `g:` HMAC key fits the existing schema. Its production application state has not been checked.

For a separately authorized release:

1. Review/rehearse the actual migration plan and establish that 0079 exists before new login traffic. `backend/build.sh` applies all pending migrations, not just 0079; this fix does not approve deploying that whole pending chain.
2. Use a coordinated login maintenance/cutover that prevents overlapping old/new credential handlers or cleanup workers. Old deployed code has no current admission protections; the earlier admission implementation cannot validate `g:` keys. A rolling mixed-code window is not accepted as equivalent enforcement.
3. Start the reviewed code with the shared database and stable application key, then perform separately authorized smoke checks before opening login traffic. Do not change direct-IP settings as a workaround.
4. Prefer a forward correction retaining current counters. Recovery may deliberately keep credential login unavailable. Do not restore unthrottled login, delete active reservations or clear shared failures to force availability. Older admission cleanup code is incompatible with aggregate records; do not run it against these records. No rollback execution is authorized here.

Revisit this temporary policy only after client-IP provenance is established for every permitted ingress path and an explicit replacement policy passes spoofing and multi-worker concurrency acceptance. No automatic switch to forwarded-header trust is implemented.

## Worktree isolation

W1 already owns changes to CLAUDE.md, PROGRESS.md and PROJECT_AUDIT.md. This separate persistent record intentionally preserves all thirteen W1 files and all thirty-one unrelated owner entries byte-for-byte. No staging, commit, push, deployment or APK work is part of this task.
