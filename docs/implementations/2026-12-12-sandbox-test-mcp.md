# Sandbox test MCP

- **Date:** 2026-12-12
- **Milestone / tracker IDs:** local testing support
- **Status:** partial; independent review and packaged-backend validation pending

## What changed

Added a separate scratch-only MCP and a local stdio relay for a named Sandboxie box. The relay
authenticates a loopback peer and verifies the connecting process's box; the MCP creates fresh
library and state directories and starts its own packaged backend. It exposes model status and
explicitly confirmed research-model download and progress, Assisted recognition setup,
generated-image import, processing, paged sources and limited status queries. It cannot attach to
the existing desktop or inspect the UI. The older uncommitted MCP in the folder-photos worktree and
its data remain untouched.

## Why and decisions

The existing adapter depends on a desktop handshake absent from the current packaged shell.
Sandboxie's launcher did not pass stdio through, so a local authenticated relay is used. A host
named pipe was inaccessible under the existing box policy; no policy was changed. The user approved
research terms for scratch testing. No changes to application specs or the desktop ownership
contract are made; the standalone backend is a test harness.

## Verification

`uv run --project tools/faceidentify_mcp pytest tools/faceidentify_mcp/tests -q`: 27 passed.
Ruff format and lint checks for the MCP passed. A synthetic process in FaceIdentifyTest exchanged
loopback messages, completed an MCP handshake and listed tools; a separate test observed the boxed
relay and MCP exit after their host relay was terminated. No packaged backend or private data was
used in those probes. The Windows CI workflow also runs the MCP's separate synthetic suite.
Read-only subagent reviews found missing Assisted setup, incomplete pagination, an unverified
reconnecting backend peer and an incorrect network-effects annotation; fixes were added, with
follow-up review pending. A separate read-only Codex CLI review could not inspect the diff because
its Windows sandbox could not start shell processes. Actual packaged-backend checks remain pending.

## Open issues / follow-ups

The backend's box membership is checked after process creation. The box has default read-through;
neither this tool nor the probes establish comprehensive isolation. The relay is not a defense
against a malicious same-user process. Validate startup, shutdown, model download and processing
with isolated scratch data after independent review. The current desktop cannot be controlled by
this MCP; model-progress visuals and installer lifecycle remain unverified.
