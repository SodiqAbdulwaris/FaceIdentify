# Extracted shell first-run setup check

- **Date:** 2026-12-13
- **Milestone / tracker IDs:** M8 setup
- **Status:** partial

## What changed and why

Recorded first-run setup checks on the packaged desktop executable launched in a separate Sandboxie box, using a fresh explicit scratch library and local-state root. No application source changed.

## Verification

The shell displayed an empty library and a setup-required notice. Setup identified the separate scratch library, showed the model licence and both download and local-import options, and exposed the labelled checkbox and controls in the accessibility tree. Download was disabled before terms acceptance. Entering a nonexistent absolute path and selecting Install produced the alert “that folder or file does not exist.” After the owner confirmed the research terms in the app, the download started, a named accessibility progress indicator increased, and leaving and reopening Setup continued to show the running transfer (37.6 of 288.6 MB observed). Later observations reached 258.9 MB, then the shell reported the models installed and registered. The verification-stage screen was not observed. In a second fresh scratch library and state, local import of the previously downloaded model files also reported the models installed and registered. The machine remained online during this import. No screen reader was used. The two test-only shells were closed; the existing host and original sandbox app remained running.

## Open issues / follow-ups

The executable was an extracted payload rather than an installation. Recovery after a failed download, offline operation with the network disconnected, complete keyboard navigation, screen-reader behavior, and the clean Windows installer lifecycle remain unverified. No VM was created.
