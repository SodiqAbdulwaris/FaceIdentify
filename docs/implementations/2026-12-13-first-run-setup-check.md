# Extracted shell first-run setup check

- **Date:** 2026-12-13
- **Milestone / tracker IDs:** M8 setup
- **Status:** partial

## What changed and why

Recorded first-run setup checks on the packaged desktop executable launched in a separate Sandboxie box, using a fresh explicit scratch library and local-state root. No application source changed.

## Verification

The shell displayed an empty library and a setup-required notice. Setup identified the separate scratch library, showed the model licence and both download and local-import options, and exposed the labelled checkbox and controls in the accessibility tree. Download was disabled before terms acceptance. Entering a nonexistent absolute path and selecting Install produced the alert “that folder or file does not exist.” After the owner confirmed the research terms in the app, the download started, a named accessibility progress indicator increased, and leaving and reopening Setup continued to show the running transfer (37.6 of 288.6 MB observed). Later observations reached 258.9 MB, then the shell reported the models installed and registered. The verification-stage screen was not observed. In a second fresh scratch library and state, local import of the previously downloaded model files also reported the models installed and registered. The machine remained online during this import. No screen reader was used. A third scratch shell ran in a dedicated Sandboxie box with a backend-specific outbound TCP port 443 block. Its download showed “The models could not be downloaded and verified”; the Download button became available and a second attempt produced the same failure. With that rule still configured, importing the local scratch model folder succeeded; after leaving and reopening Setup, the models were shown installed and the prior error was no longer displayed. This verifies the blocked-HTTPS scenario, not complete network disconnection or a successful download retry. A fourth fresh shell opened Setup from the first-run notice using Tab then Enter; no complete keyboard traversal or screen-reader test was performed. The four test-only shells were closed; the existing host and original sandbox app remained running. The dedicated box and its scratch state were retained locally.

### Retry after removing the HTTPS rule

In a subsequent check using a fresh scratch state with models not installed, the download failed while its
backend-specific outbound TCP port 443 block was configured. The exact rule was then removed, and
both the Sandboxie query and its configuration file no longer listed it. After an attempted retry in the
same shell, the generic download error was visible; no successful download was observed. It is
not known whether the running backend picked up the rule change or started a new download, so this
does not establish restored connectivity. Sandboxie Manager displayed a not-responding state and
desktop accessibility was intermittent during the check.

A separate later check used a new dedicated box and scratch state. With a backend port-443 block configured, the shell reported a download failure and exposed the Download button again. After the exact rule was removed from the box configuration, a retry in the same running shell returned the same error; whether that process retained the rule or encountered another network failure was not established. The test-only shell was then closed and restarted with the same scratch roots. The new backend downloaded the archive and the shell reported the models installed and registered, showing connectivity and recovery after a restart. The verification-stage screen was not observed. A successful same-process retry is not verified. Tab then Enter again opened Setup from the first-run notice. The available computer-audio recording interface rejected capture because this session does not support audio input, so actual Narrator speech was not tested. A source-only contrast calculation for the achromatic light-theme tokens gives approximately 19.79:1 for foreground on background and 17.16:1 for primary-button text on its background. The solid ring token against white calculates to approximately 2.59:1; the button styles also use a partially transparent ring. Actual rendered focus contrast, adjacent colors, visibility, alternate themes and the remaining controls were not measured, so this is a candidate for manual assessment rather than a conformance finding.

## Open issues / follow-ups

The executable was an extracted payload rather than an installation. A successful same-process download retry after restoring connectivity, offline operation with the network fully disconnected, complete keyboard navigation, screen-reader behavior, and the clean Windows installer lifecycle remain unverified. No VM was created.
