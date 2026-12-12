# Recognition mode CORS preflight

- **Date:** 2026-12-12
- **Milestone:** section 1 installed-app verification; API contract 5.9
- **Status:** merged as PR #311 after independent review and exact-head CI; installed-app confirmation retest pending.

## What changed and why

The Windows webview sent a browser preflight for the recognition-mode `PUT`, but the backend's
CORS method list omitted `PUT`. This caused the setup action to report that the backend could not
be reached even when the server was listening. Add `PUT` to the explicit allowed methods. The
existing exact-origin restriction and launch-token requirement remain in place. On the owner’s
request, the setup page now confirms a successful mode save and clears that confirmation when a
different choice is selected.

The owner saw the error in a separate Windows test profile after model setup. A local request to
that running backend reproduced HTTP 400 for the `PUT` preflight. A separate `LibraryLockedError`
cleared after the owner closed the other app instance and reopened it; it is not attributed to CORS.

## Verification

The new preflight regression failed with HTTP 400 before the fix. After the change, the CORS and
recognition-mode tests passed (19 tests), and Ruff lint and format checks passed on the changed
Python files. The test also checks that an unapproved origin is refused and the actual `PUT` still
requires the launch token. The owner reported that Assisted saved successfully with a rebuilt candidate installer in the
isolated profile. The confirmation message was added afterward and its setup tests passed (14 tests),
as did frontend typecheck and lint. Follow-up review and exact-head CI passed before merge. An installed
retest of the confirmation remains required. Recognition remains uncalibrated.
