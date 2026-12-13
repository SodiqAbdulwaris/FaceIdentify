# Synthetic model download retry

- **Date:** 2026-12-13
- **Milestone / tracker IDs:** M8 setup
- **Status:** synthetic backend verification; real desktop recovery remains unverified.

## What changed and why

A focused integration test now exercises a failed model download followed by a successful retry in the same backend session. It uses a synthetic model archive and an in-process HTTP transport; no model weights or network are used.

## Verification

The first request raises a synthetic connection error and returns the expected download failure with no installed package and failed progress. The second request returns the synthetic archive through the same backend, and the test checks a successful response, installed state, completed progress and two requests. The focused test passed; the complete model API module passed 47 tests. Ruff lint and format checks passed for the changed test file.

## Open issues / follow-ups

This does not verify a real network outage or the packaged desktop retry. Sandboxie denied HTTPS and the same-process retry failed after the rule was removed; the cause is unknown. A restarted scratch shell downloaded successfully. Actual screen-reader announcements, complete keyboard traversal, rendered focus contrast and the clean Windows installer lifecycle remain open.
