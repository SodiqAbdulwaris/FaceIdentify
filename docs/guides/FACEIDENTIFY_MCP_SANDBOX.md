# Sandbox test MCP

This testing-only MCP starts its own packaged backend in a named Sandboxie box. It does not
attach to an existing desktop, control its window, or verify the visual interface. Every connection
creates a new scratch library and state; it never opens the running desktop's library. Keep its
results and all model files local. Sandboxie may permit host read-through: this tool does not
establish comprehensive filesystem isolation.

Install the separate MCP environment with `uv sync --project tools/faceidentify_mcp`. Configure a
local stdio client to run that environment's Python with `tools/faceidentify_mcp/relay.py` as its
argument, using absolute paths. Set these environment variables in the client configuration:

- `FACEIDENTIFY_SANDBOXIE_START`: absolute path to Sandboxie's `Start.exe`.
- `FACEIDENTIFY_MCP_SANDBOX`: the box name.
- `FACEIDENTIFY_MCP_BACKEND`: absolute path to `faceidentify-backend.exe` as seen **inside** the box.
- `FACEIDENTIFY_MCP_SCRATCH_PARENT`: an existing, dedicated local scratch directory as seen inside
  the box, separate from any running app's library and state.

The relay binds an exclusive loopback listener and authenticates its boxed peer. It forwards local
stdio; its secret is per launch and is not placed on the command line. This provides local process
isolation, not protection against a malicious process running as the same Windows user. The server
checks box membership before creating a scratch session; the backend child's box is checked after
it starts, so this is not a pre-execution isolation guarantee. Do not use this as a security boundary.
Sessions are retained, not automatically deleted.
During startup, the boxed relay watches a host process handle whose PID and creation time match its
launcher configuration. If the host exits before the input lifeline starts, the boxed relay exits;
an already started child receives a closed input pipe. A launcher timeout may take additional time to
stop its owned launcher and exit. This
watchdog cannot cover a process stalled before it begins executing Python or before the watchdog
starts. Do not terminate sandbox processes by name.

If the owned backend exits or the connection fails, the MCP does not replay the request or switch
libraries. Restart the MCP client to begin a new scratch session; the previous session files remain
in place. Restarting does not recover an in-flight request or reuse the prior session's models.
Startup errors expose only a fixed category: sandbox membership, scratch configuration, backend
startup, or setup. The host relay writes fixed launcher, boxed-connection, peer-verification or
peer-authentication categories to stderr when those stages fail. Categories do not include paths,
tokens, request bodies or underlying exception text, and cannot explain failures that occurred
before this diagnostic change. A closed client transport may still require a new client session.

A controlled test stopped only its own host relay. The existing client then reported a closed
transport; a new client connected to a separate empty scratch session. The boxed relay and the
descendants observed in that test exited. A fresh Codex session has also connected. To recover
from a closed Codex transport, start a new Codex session; the existing closed client did not
reconnect when its configuration was re-registered. An isolated Codex app-server test also
reconnected the same test thread using its `config/mcpServer/reload` protocol request after its
owned relay exited; whether a particular Codex client exposes that request is not established.
Either recovery starts new scratch roots and does not reuse the previous session's models or
sources. The original transport failure's cause is unknown.

Before sending the backend capability on each new connection, the adapter verifies the peer's
Windows TCP owner against its still-live child. This uses the pinned HTTPX/httpcore pool integration;
if verification is unavailable, it fails closed. A local test in `FaceIdentifyTest` exercised
the lookup with the extracted packaged backend; that does not establish portability to other boxes.

The tools read readiness and model status, download the supported models after explicit acceptance
of their noncommercial research terms, report download progress, show and select the Assisted
recognition policy after explicit confirmation, import a generated image, and
queue or inspect scratch processing. They do not expose arbitrary photo paths, face confirmation,
folder scanning, automatic backfill, or desktop UI control. A cloud-connected client may transmit
anything it receives; use only a client and data consistent with the owner's privacy instructions.

Run the synthetic checks with `uv run --project tools/faceidentify_mcp pytest
tools/faceidentify_mcp/tests -q`. Sandboxie launcher stdio is not inherited directly: the relay is
necessary. In `FaceIdentifyTest`, the extracted backend downloaded and installed the supported
models, reported progress, and completed processing of a generated image in a fresh scratch session.
The actual installer and visual progress screen remain unverified; see the implementation entry.
