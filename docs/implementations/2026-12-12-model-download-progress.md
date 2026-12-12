# Model download progress

- **Date:** 2026-12-12
- **Milestone / tracker IDs:** M8 setup
- **Status:** Implemented; installed-app verification remains open.

## What changed and why

The setup screen observes a transient authenticated status endpoint while the existing download
request runs. It shows archive bytes received against the pinned size and an indeterminate
verification and installation stage. The operation remains owned by the backend when the page
is left, so reopening setup can show the current stage. Failure permits retry, and no paths or
raw exception details are exposed by progress. Existing download, validation and shutdown rules
remain in place.

An independent review found premature success after publication and a race between local import
and download installation. The screen keeps the operation status visible during preparation and
on failure; a shared lock serializes the full download and local import, including preparation. The
revised code received follow-up review.
The follow-up also found that a failed download could mask a later successful local import;
successful import now clears that failure after preparation, including when setup is reopened.
Another follow-up identified transfer/import ordering and temporary-directory cleanup errors;
terminal download status now follows cleanup while the same lock is held.
An interrupted local-import request retains the lock until its installation thread finishes;
if installation succeeds, the prior download failure is cleared before cancellation propagates.
Backend shutdown also waits for a local installation holding that lock before closing the library.

## Decisions

On 2026-12-12 the owner approved the progress endpoint and its transient lifecycle. Progress is
not a checkpoint and resets when the backend restarts. Hashing of the archive happens while the
bytes arrive; the following stage includes model verification, publication and preparation.

## Verification

Focused synthetic API and frontend tests exercise transfer, failure, retry and presentation.
The model API suite passed 44 tests before the last two cancellation tests were added; those two
also passed separately. A focused coverage run exercised all branches of the two changed backend
modules; its initial worker-cancellation assertion was corrected to match the observed HTTP 500.
The full local backend run stopped at a missing-device camera test: it reported `AssertionError`
instead of `CAMERA_DISCONNECTED` in this checkout without the pinned FFmpeg test setup. Full
checks and an installed application check remain pending. CI results and the final independent
review are recorded on the PR; green exact-head CI is required before merge.

## Open issues / follow-ups

Progress polling cannot guarantee visibility while the backend is unreachable; an interrupted
process can leave temporary files as documented in the installation guide. Installed application
and screen-reader checks have not been performed.
