# Sandbox test MCP

- **Date:** 2026-12-12
- **Milestone / tracker IDs:** local testing support
- **Status:** partial; extracted-backend checks passed, installer and desktop UI remain unverified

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
follow-up review finding no additional material issues. A separate read-only Codex CLI review could
not inspect the diff because its Windows sandbox could not start shell processes.

On 2026-12-12 the relay started the previously recorded latest extracted payload inside
`FaceIdentifyTest` using newly created scratch roots. A model download reached 288,621,354 bytes,
reported `verifying_installing` and `completed`, and the model-status tool reported installed. An
explicit Assisted choice and generated-image import succeeded; its processing run reached
`COMPLETED`. After disconnect no MCP-owned backend remained, while the previously running host and
boxed desktop backends were still running. This confirms the tested backend and API path, not a
visual screen, actual installer, recognition accuracy or comprehensive sandbox isolation. No private
media, model files, biometric results or databases were sent to the PR.

The first local full backend run had 4,030 passes, 76 failures and 30 errors; visible errors involved
the absent pinned FFmpeg test setup. A rerun was started with a separately copied and hash-verified
pinned generation; its result is tracked in [PR #315](https://github.com/SodiqAbdulwaris/FaceIdentify/pull/315).
Exact-head CI remains the authoritative CI result.

After that successful run, the configured Codex MCP appeared in the tool list but two readiness
calls returned a generic error. A later standalone reconnect also failed during the relay handshake.
The cause is not yet established. Treat the integration as unreliable until those failures are
diagnosed and fixed; the earlier success does not establish repeatability.

On 2026-12-13, a fresh Codex session made six successful readiness calls and an independent local
client made twelve calls over one connection. Empty scratch roots normally report `DEGRADED` until
their own models and policy are installed; this is separate from a closed transport. The previous
transport failure was not reproduced or explained. Review also found that a stopped backend leaves
the existing session unavailable. The error now directs the operator to restart the MCP client;
requests are not replayed and the previous scratch files remain. A new client creates a new session.
The updated synthetic suite passed 30 tests, including a real stdio client receiving the sanitized
restart guidance. Its first run failed because an existing peer-owner
test expected the previous exception type; that assertion was updated to the new safe tool error,
while retaining the check that a foreign peer receives no token.

Later on 2026-12-13 the branch was rebased after PR #317. Startup failures now report fixed,
sanitized categories through the MCP tool or relay stderr so a future failure can be distinguished
without exposing exception text, paths, tokens or request bodies. This is a diagnostic improvement,
not a demonstrated fix for the earlier closed transport. The earlier failure predates these
categories and remains unexplained. Existing peer and capability verification remains in force.
Ruff format and lint checks passed, and the updated synthetic suite passed 47 tests, including
stdio redaction and injected relay and startup failures.
A fresh local MCP client then completed readiness, model-status, Assisted setup, generated-image
import and listing against a new boxed scratch backend. Models were not installed in that session;
this check does not establish recovery of the previously closed Codex transport.

## Open issues / follow-ups

The backend's box membership is checked after process creation. The box has default read-through;
neither this tool nor the probes establish comprehensive isolation. The relay is not a defense
against a malicious same-user process. The current desktop cannot be controlled by this MCP;
model-progress visuals and installer lifecycle remain unverified.
