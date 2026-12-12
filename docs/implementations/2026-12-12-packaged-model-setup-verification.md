# Packaged backend model setup verification

- **Date:** 2026-12-12
- **Milestone / tracker IDs:** M8 setup
- **Status:** partial; installed-shell and clean Windows lifecycle checks remain open.

## What changed and why

Recorded independent real-model setup checks of the packaged backend in separate scratch roots. No application behavior was changed.

## Decisions

The owner accepted the InsightFace pretrained models' non-commercial research terms for scratch testing. During the backend checks, the running host and sandbox applications and their libraries were not stopped or modified. No VM was created.

## Verification

The backend from the build previously recorded in the Sandboxie investigation has SHA-256 `799a6e3e6da143fc680aea1eee449ea90540d3257406b113913134d26ecdf767`, matching the extracted sandbox backend executable. It was started directly on the host with fresh explicit scratch library and state roots and a private launch capability. Its real-profile readiness initially reported DEGRADED, as expected before setup. A download request with false consent returned 422. An accepted request downloaded all 288,621,354 bytes; the authenticated progress endpoint reported increasing byte counts, `verifying_installing`, and finally `completed`. The request returned 201 and reported the pinned models installed; the backend exited 0 on lifeline closure.

In another fresh scratch library and state, an invalid local import returned 400 `MODEL_SOURCE_INVALID`; importing the downloaded supported model files returned 201, the model-status endpoint reported installed, and the backend exited 0. Network isolation was not applied during this local import. No photos or biometric data were used.

A first attempt to run the executable from the sandbox storage was redirected by Sandboxie and did not retain the expected stdout handshake. Two backend processes created by that attempt were identified by PID and their distinct scratch arguments and terminated individually via Sandboxie's process API; the existing host and sandbox app processes were not terminated.

On 2026-12-13, after the owner brought the recovered sandbox shell to the foreground, Setup opened from the navigation and displayed the scratch library, models installed, and current mode Assisted. Its policy-details disclosure showed the Assisted policy; selecting Automatic changed the preview and action label while the current saved mode remained Assisted. Assisted was reselected and saved; the shell displayed “Recognition mode saved: Assisted.” Navigating to Library and back to Setup still showed Assisted. The controls and saved confirmation appeared in the accessibility tree, but no screen reader or keyboard-only navigation was tested. The desktop scratch policy was saved again; no live library was touched.

## Open issues / follow-ups

The download and local-import checks exercised the packaged backend directly. The separate shell check used an extracted payload, not an installed application or a fully isolated Windows machine. Visual progress, screen-reader accessibility, download error and retry in the installed shell, and clean install, upgrade and uninstall remain unverified. The previous sandbox inference results are documented separately. Windows Sandbox was not found as an available executable, and querying its optional-feature state required elevation; no clean Windows environment was established. Scratch model data remains local.
