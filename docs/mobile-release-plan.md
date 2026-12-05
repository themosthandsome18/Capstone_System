# Consultation mobile release: native registration and approved UI changes

Updated 2026-11-28. Starting source: `9671719ad3d3fa1f910212ed3949f212681f1b14`.

## 1. Correct native Android plugin registration first

The exported APKs 1.2.2+12 and 1.2.3+13 omitted the ignored generated Java
registrant. Package metadata alone is insufficient: `--no-pub` skips the SDK's
platform-tooling regeneration. Do not remove the ignore rule, hand-maintain a
plugin list, bypass preference persistence, or upgrade dependencies as a remedy.

- Preserve all 31 owner entries, signing configuration and keystore hashes.
- Use a fresh outside-repository export and the existing validated resolved lock
  snapshot. Run supported Flutter platform-tooling generation offline with lock
  enforcement in the export only. Reject dependency or lock changes.
  The generation command is `flutter pub get --offline --enforce-lockfile` from
  that export's `mobile` directory. Compare the lock hash and resolved package
  paths before/after; never run resolution in the protected working checkout.
- Check generated native registration before compilation, then check the actual
  APK DEX registrant, registration method and SharedPreferences host channel.
  Source hashes, Dart strings and successful startup alone are insufficient.
  Run `python tools/mobile-release/verify_android_plugins.py <apk-path>` from the
  repository root. It must reject the existing defective APKs. Its static pass
  does not replace a real Android channel smoke test.
- Keep native registration regression tests separate from application UI tests.
- Any diagnostic APK must use a separate, clearly labelled diagnostic identity,
  must not connect to production or read the installed app's data, and must never
  be distributed as the final release. Use it only for authorized native
  verification; replacing the production package requires separate approval.
  Keep 1.2.2+12 and 1.2.3+13 as historical backups, not fallback candidates for
  this blocker: both lack the native registrant.
- Verify the real Android preferences bridge without logging values. Preserve
  the installed production package and its data throughout diagnostics.
- **STOP for owner review after native correction verification.** No approved
  product UI changes are implemented before this gate.

## 2. Public mobile landing shortcuts: independent slice after review

Remove only "Verify a posted permit" and "Track a report" shortcuts from the
public mobile landing page. Preserve underlying functionality, routes, staff
access where applicable, and backend endpoints. Establish RED tests, implement,
then run targeted landing/navigation regressions and runtime acceptance.

## 3. Flutter staff password visibility: independent slice after review

Add an accessible eye/eye-off control to the Flutter staff login password field.
Keep the password hidden by default; preserve its exact text, selection, login
payload and session protections. Test toggling, semantics, keyboard/focus, failed
login handling and default-hidden/reset behavior, then verify the actual UI.

The React web password visibility control is a separate frontend-only task and
deployment. Automatic web refresh / Cleanup #2E is not part of this release work.

## 4. One final mobile release after all gates

Combine only the reviewed native correction and separately verified mobile UI
slices into one final candidate. Reuse still-applicable evidence; run affected
cross-feature regressions and native integration checks. Choose its versionCode
only after checking the installed production package. Preserve package identity,
signing, data and exact notes. Recheck API target, DEX registration, certificate,
version, size and checksum; retain a durable backup and installation receipt.
Use a fresh product export, not the diagnostic export: the final package must
be `com.mauban.sanitation`, never `com.mauban.sanitation.pluginprobe`.

Before an approved in-place update, verify installed identity/signature/version,
backup and saved/synchronized pending work. The owner installs through Google
Drive; the agent must not perform ADB installation. ADB is for necessary runtime
diagnostics only. No uninstall, data clearing, forced
downgrade or diagnostic-to-final substitution. Final physical acceptance covers
private owner-entered login, session restoration, approved landing changes,
password visibility and preserved inspection notes/status preview. Do not create
or finalize production inspections for test purposes.

No Git commit/push, production deployment or final APK distribution is implied
by the native-correction verification gate.

## Native correction verification result (2026-11-28)

- Locked offline generation preserved lock SHA-256
  `b09806939b375d4f6204e99884a4efa700d9d239d221b14e88909bdbd81c45e2`,
  all 122 resolved package paths and registration for 11 native plugins.
- Native gate regressions: seven failures against a permissive scaffold and one
  positive control; corrected gate 8/8 passing. Actual defective 1.2.2+12 and
  1.2.3+13 APKs are both rejected. Corrected diagnostic APK passes the DEX gate.
- ARM64 diagnostic: package `com.mauban.sanitation.pluginprobe`, version 0.0.0+1,
  label Sanitation Plugin Diagnostic, existing signer. Separate Android UID
  10302; production app UID 10303. No production connection or production data
  access. The diagnostic is installed for internal verification only.
- Real Infinix X6528 smoke PASS: native package identity, preferences getAll,
  synthetic write/reload/read/remove. No registration/channel/crash errors in
  valid PID-filtered logcat. An initial timestamp-filter command was invalid;
  only log reading was retried, not the installation or native operation.
- Production app remains 1.2.3+13 with its original APK hash. Its current login
  blocker is not repaired on-device until the final reviewed product APK is
  built and installed. No production credential login was attempted.
- **Native correction verification complete; STOP for owner review.** Product UI
  slices remain unimplemented. This diagnostic is not the final release.

## Finalization authorization (2026-11-28)

The owner has accepted the native correction and both separately verified UI
slices. Earlier stop gates and unimplemented descriptions above are historical
checkpoints. Finalization now authorizes scoped logical commits, GitHub push and
one product candidate **1.2.4+14**, using build flags without editing pubspec or
signing. It does not authorize installation, Render deployment or API changes.

Use a fresh export of the final committed source, the validated resolved lock
snapshot and unchanged signing setup. Enforce offline generation, unchanged
lock/package resolution, all 11 generated Android plugins and all 11 compiled
registration calls. Run the native verifier and its eight regression tests on
the final artifact. Record package/version/certificate/API target/size/SHA-256
in a durable release receipt. Retain the old defective APKs as historical evidence,
not recovery candidates for native login. Existing debug signing is a known
release limitation and must not be silently changed during this update.

Final physical-device login, session restoration, native-keyboard and TalkBack
acceptance are pending. Installation requires a fresh installed-package/signature/
version check, preserved backup and confirmation that pending work is saved or
synchronized. No uninstall, clearing data or forced downgrade.

### Approved UI evidence

- #3A: five RED failures, 79/79 focused regressions GREEN; three retained landing
  destinations and preserved synthetic permit/report GETs verified. Native
  shortcuts are removed while underlying features remain. Headless screenshots
  have a Staff Sign In test-font artifact; physical typography remains unverified.
- #3B: nine RED failures, 76/76 affected regressions GREEN, final 10/10 focused
  rerun after a test-only deprecation correction. Default-hidden/reset, exact
  password/selection preservation, validation, focus and keyboard activation pass.
  Four baseline analysis style infos remain, with no errors or warnings.
- Running Flutter web preview passes at 320/360/430px with zero API requests;
  browser banner/desktop button sizing differs from native. Native widget tests
  separately cover 48px targets and keyboard insets. No final-product physical
  acceptance is implied. Existing automatic inspection preview remains included.

## Cold-start initialization correction and next product candidate

Actual 1.2.4+14 product startup exposed a binding initialization exception before
login verification, independently of the corrected native plugin registration.
`main_sanitation.dart` must initialize WidgetsFlutterBinding before branding calls
SystemChrome. A plain cold-entrypoint regression reproduces the missing-binding
failure without preinitializing a test binding; external HTTP is forbidden. The
one-line correction passes that regression; affected suites pass 97/97.

Candidate **1.2.5+15** must explicitly use `-t lib/main_sanitation.dart`, the same
offline/enforced lock and signing configuration, and the existing 11-plugin
source/compiled registration gates. Do not use main.dart's alternate Sanitation
branch: its identical ordering issue was identified but is not changed by this
focused fix. Tourism, valid preview and public-only entrypoints do not have the
same pre-binding platform call on their reviewed paths.

Save the verified final artifact as **Sanitation App.apk** in a new version-specific
Capstone_Release_Backups folder. Record source commit, version, SHA-256, size,
signing certificate, API target and native verification results before sharing.
The owner manually installs through Google Drive; no agent ADB installation or
diagnostic build. Keep prior artifacts and application data intact.

**Mandatory acceptance gate:** after manual installation, the owner must confirm
actual cold startup, private staff login, session restoration after safe restart,
landing/toggle/inspection preview and notes behavior. Check sanitized startup logs
through ADB only when necessary. Source/tests, static native checks and a successful
build do not constitute physical-device acceptance. Do not mark the release fully
accepted until the owner confirms the results. Never create/finalize production
inspection records for test purposes.

## Release 1.2.6+16: Establishment Portal checklist and result (2026-11-29)

Source cd7be1e (Flutter portal; backend a033cd6 adds `inspection_result`). Same procedure as 1.2.5+15: fresh
committed export, validated lock snapshot, `flutter pub get --offline --enforce-lockfile`, then
`flutter build apk --release --no-pub --flavor sanitation -t lib/main_sanitation.dart --build-name=1.2.6
--build-number=16 --dart-define=APP_MODULE=sanitation --dart-define=API_BASE_URL=https://capstone-backend-stzr.onrender.com/api`.

- Lock SHA-256 and 122 resolved package paths unchanged; 11 generated plugins; 11 compiled registry calls.
- APK: package `com.mauban.sanitation`, versionName 1.2.6, versionCode 16, 81,669,720 bytes,
  SHA-256 `abd88746883904ef579c46ac5d8ce915425c42e692188fcf6fcc08fbcf8d2db2`, certificate SHA-256
  `98214ff2f499cbb6bd5f18938e6a50dac789a26143dd3ca39011e8e44c01c86b` (existing debug signer, unchanged).
- Native verifier PASS; verifier regressions 8/8; defective 1.2.2+12 and 1.2.3+13 still rejected.
- Saved as `Sanitation App.apk` in `Capstone_Release_Backups/portal-1.2.6+16-cd7be1e-abd88746` with its receipt.
- Owner installs through Google Drive; no agent ADB installation. Physical-device acceptance is PENDING.
  Deploy backend a033cd6 for the result card to appear (without it the card is hidden).

## Release 1.2.7+17: groupmate findings #1-#6 (2026-11-30)

Source d99748f (pushed). Same procedure as 1.2.6+16: fresh committed export, validated lock snapshot,
`flutter pub get --offline --enforce-lockfile`, then `flutter build apk --release --no-pub --flavor sanitation
-t lib/main_sanitation.dart --build-name=1.2.7 --build-number=17 --dart-define=APP_MODULE=sanitation
--dart-define=API_BASE_URL=https://capstone-backend-stzr.onrender.com/api`.

- Contains: inspection notes visible (9703bec), household status/members buttons (b4802d5), Community Report
  layout (ee9f50f), read-only household remarks (6fd325c), Sitio removed (d99748f). Confirmed by compiled
  strings in arm64-v8a, armeabi-v7a and x86_64 libapp.so (none present in 1.2.6+16).
- Lock SHA-256 and 122 resolved package paths unchanged; 272 exported committed files verified after the build;
  registrant identical to 1.2.6+16 (11 plugins); 11 compiled registry calls.
- APK: package `com.mauban.sanitation`, versionName 1.2.7, versionCode 17, 81,669,724 bytes,
  SHA-256 `15fd5abeec617015c973faa9a8bd031f46f90358f44d03f81de6ea021a675ce0`, certificate SHA-256
  `98214ff2f499cbb6bd5f18938e6a50dac789a26143dd3ca39011e8e44c01c86b` (existing debug signer, unchanged).
- Native verifier PASS; verifier regressions 8/8; defective 1.2.2+12 and 1.2.3+13 still rejected.
- Saved as `Sanitation App.apk` in `Capstone_Release_Backups/groupmates-1.2.7+17-d99748f-15fd5abe` with its receipt.
- Owner installs through Google Drive; no agent ADB installation. Physical-device acceptance is PENDING.
  Read-only remarks appear once backend 3659acd is deployed (no Render deployment done by the agent).

## Release 1.2.8+18: defense build (2026-12-05)

Source 93b2178 (pushed). Same procedure as 1.2.7+17: fresh committed export, validated lock snapshot,
`flutter pub get --offline --enforce-lockfile`, then `flutter build apk --release --no-pub --flavor sanitation
-t lib/main_sanitation.dart --build-name=1.2.8 --build-number=18 --dart-define=APP_MODULE=sanitation
--dart-define=API_BASE_URL=https://capstone-backend-stzr.onrender.com/api`.

- Contains everything in 1.2.7+17 plus Households search/filters and staff in-app notifications (N3), both
  93b2178. Confirmed by compiled strings in arm64-v8a, armeabi-v7a and x86_64 libapp.so (the new strings are
  absent from 1.2.7+17; every 1.2.7+17 string is still present).
- Lock SHA-256 and 122 resolved package paths unchanged; 278 exported committed files verified after the build;
  registrant identical to 1.2.7+17 (11 plugins); registrant DEX section identical, 11 compiled registry calls.
- APK: package `com.mauban.sanitation`, versionName 1.2.8, versionCode 18, 81,784,816 bytes,
  SHA-256 `65f3f9f0156481b8ee9873ac95492467c07caf982637e2911cdfbd4dd26528c9`, certificate SHA-256
  `98214ff2f499cbb6bd5f18938e6a50dac789a26143dd3ca39011e8e44c01c86b` (existing debug signer, unchanged).
- Native verifier PASS; verifier regressions 8/8; defective 1.2.2+12 and 1.2.3+13 still rejected.
- Saved as `Sanitation App.apk` in `Capstone_Release_Backups/defense-1.2.8+18-93b2178-65f3f9f0` with its receipt.
- Owner installs through Google Drive; no agent ADB installation. Physical-device acceptance is PENDING.
  Notifications need backend 33d97a0 (with N1 11c4746 and e6f2b65) deployed; no Render deployment done by the agent.
- Note: the 1.2.7+17 folder now holds that APK as `Mauban Sanitation.apk` (same SHA-256 15fd5abe…), not
  `Sanitation App.apk` as recorded above; the file was found under that name when this build was compared.

## Release 1.2.9+19: defense build (2026-12-05)

Source 8370c78 (pushed; app code 5ba03ac). Same procedure as 1.2.8+18: fresh committed export, validated lock
snapshot, `flutter pub get --offline --enforce-lockfile`, then `flutter build apk --release --no-pub --flavor sanitation
-t lib/main_sanitation.dart --build-name=1.2.9 --build-number=19 --dart-define=APP_MODULE=sanitation
--dart-define=API_BASE_URL=https://capstone-backend-stzr.onrender.com/api`.

- Contains everything in 1.2.8+18 plus the assignment notice -> map with details and the Community Reports map
  fix (details sheet over the map), both 5ba03ac. Confirmed by compiled strings in arm64-v8a, armeabi-v7a and
  x86_64 libapp.so (the new strings are absent from 1.2.8+18, except `establishment_name`, already used there;
  every 1.2.8+18 and 1.2.7+17 string is still present).
- Lock SHA-256 and 122 resolved package paths unchanged; 280 exported committed files verified after the build;
  registrant identical to 1.2.7+17 (11 plugins); registrant DEX section identical to 1.2.8+18, 11 registry calls,
  SharedPreferences registered.
- APK: package `com.mauban.sanitation`, versionName 1.2.9, versionCode 19, 81,866,872 bytes,
  SHA-256 `a5a425448baf0d849f2fa8218fdc2b598f70338ceea1cb5ecf3bcd77368ba61f`, certificate SHA-256
  `98214ff2f499cbb6bd5f18938e6a50dac789a26143dd3ca39011e8e44c01c86b` (existing debug signer, unchanged).
- Native verifier PASS; verifier regressions 8/8; defective 1.2.2+12 and 1.2.3+13 still rejected.
- Saved as `Sanitation App.apk` in `Capstone_Release_Backups/defense-1.2.9+19-8370c78-a5a42544` with its receipt.
- Owner installs through Google Drive; no agent ADB installation. Physical-device acceptance is PENDING.
  Assignment notices need backend 4a64723 deployed (the backend at HEAD; see PROGRESS.md for the full list);
  no Render deployment done by the agent.
