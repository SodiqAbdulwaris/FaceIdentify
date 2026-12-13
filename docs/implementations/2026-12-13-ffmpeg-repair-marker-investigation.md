# FFmpeg repair marker investigation

- **Date:** 2026-12-13
- **Milestone / tracker IDs:** M8 FFmpeg recovery follow-up
- **Status:** blocked; safe attribution and remediation remain unverified

## What was investigated

The attempted backend checks for PR #318 were reported to have touched default app FFmpeg state and
left a repair-attempt marker and temporary directory, as recorded in the
[camera preview profile](2026-12-13-camera-preview-profile.md). A subsequent read-only inspection
found a marker containing `1`, consistent with that test having claimed one of the two automatic
repair attempts. The marker does not identify the process or failure that wrote it, so its current
value alone cannot establish that the whole state belongs to the test.

## Recovery behavior and limits

The repair budget is shared across processes and restarts under the installer lock. Successful use
on paths that record it triggers an attempt to clear the marker under that lock if the app-local
generation used is still selected. The marker can remain if the lock, generation check or reset
fails. Bundled tools do not clear the marker. Explicit retry attempts a locked reset and starts a
new bounded episode only if that reset succeeds; otherwise it reports failure. Resolving the tools
afterward can download FFmpeg. Resolution or version checks can fail after the reset has already
cleared the old budget; resolution can also consume an attempt from the new budget. A failure
response therefore does not establish that the old marker survived. Neither action was invoked for
this investigation.

Qualifying paths include a successful video probe, a successful sampled decode yielding at least
one new frame, a device listing with at least one video device, the first complete camera frame
when media tools are supplied, and a version check after both tools pass.

The safety plan previously stated that successful verified use clears the failure state without
these qualifications. On 2026-12-13 the owner chose to update the plan to match the verified
implementation; its decision note preserves the earlier wording.

Active processes could not all be inspected well enough to establish whether they use the state or
to coordinate a safe reset. No marker, temporary directory, app data or process was changed. Do not
manually reset the marker or remove the temporary directory during incident cleanup until ownership
and safe coordination are proven.
The marker may consume one automatic repair attempt in the meantime.

## Verification

Inspected the repair state and the implementation of the repair counter, successful-use reset and
explicit retry. This was a read-only investigation; no recovery was exercised and no live library
was inspected. The observation does not prove that an application repair was needed or that the
marker is exclusively test-created.
