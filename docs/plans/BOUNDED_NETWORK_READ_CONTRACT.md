# Bounded network read: production contract and synthetic acceptance plan

Status: **proposed design**, not an implemented boundary, approved API change or permission to
enable network reads. It serves #174 and reassessment of #293. The existing denial remains active.
This proposal builds on the [design](../implementations/2026-12-20-network-read-boundary-design.md),
the [test-only experiment](../implementations/2026-12-20-synthetic-network-read-experiment.md) and
the [network roots plan](NETWORK_ROOTS_PLAN.md). It does not claim that their open platform
questions have been resolved.

## Scope and current integration point

Only an explicitly requested face-search path is in scope. Uploads, camera search, imports,
exports and network listeners are not changed. The current `search_face` takes one of three
search slots before reading the request; `_read_query` calls `open_local` inside a thread before
`search_picture` obtains recognition resources. A stalled open can hold the slot. The existing
local path code documents a check-to-open race: checking the final handle before reading does not
undo contact already made by an open. Neither a thread timeout nor #293's synchronous share read
is an acceptable isolation boundary.

The boundary must encompass all potentially contacting or blocking discovery, acquisition,
validation and reading, not just `read`. Keep request-body and image size/format/pixel limits,
the existing local-only path behavior, and default denial until a complete change is approved.
No candidate helper receives library, SQLite, index, model, bearer-token or application-state
handles. Process isolation is a containment mechanism, not by itself an OS security sandbox or a
guarantee that the helper cannot access ambient user resources.

The locked [#174 decision](https://github.com/SodiqAbdulwaris/FaceIdentify/issues/174#issuecomment-6164874318)
also requires trusted-desktop authentication/origin/host controls, signed-in-user credentials
without collecting or forwarding SMB passwords, and a transient query without implicit import,
identity evidence or relink success. The implementation must preserve those requirements.

## Proposed contract for implementation

1. **Admission and deadlines.** One backend-owned coordinator, shared by all search requests,
   reserves a global attempt/ownership slot before starting a child. Admission is nonblocking and
   fails closed when capacity or cleanup health is exhausted. A monotonic absolute deadline covers
   startup, policy, acquisition, read and receipt of the full result. Choose explicit finite
   limits for request deadline, termination grace, payload bytes, concurrently owned children and
   cleanup workers before implementation; do not reuse the experiment's values as policy. A launch
   that has not returned a process handle remains globally charged, including if the launcher
   itself stalls. Ownership must be established atomically or before the child can execute work;
   cancel and reconcile a handle returned after expiry without accepting its result or creating an
   unowned child. Bound launcher workers as well as child processes. If launch and ownership cannot
   be bounded, reject further work and keep network access disabled. Record the selected values,
   rationale and compatibility consequences in the implementation PR.
2. **Separate request completion from ownership.** Every attempt has a unique generation, an
   absolute deadline and one terminal request outcome. Timeout, cancellation and disconnect make
   later replies ineligible. The search admission slot is released exactly once when the request
   exits, even when child cleanup is unconfirmed. The ownership slot remains charged until exit,
   receiver termination and handle cleanup are confirmed. A finite, backend-wide survivor budget
   includes starting, running and cleanup-pending children across all requests; exhausted or
   unknown capacity rejects new attempts. No unbounded background cleanup threads or retries.
   Define shutdown, host crash and restart recovery; restarting must not silently forget surviving
   owned processes or permit an unbounded accumulation. If ownership cannot be recovered or
   reliably bounded after host failure, keep network access disabled.
3. **Authority before contact.** An immutable approval snapshot and generation identify the
   permitted root for an attempt. Lexical classification, local mapping/reparse inspection and a
   reviewed no-follow acquisition design must prevent any contact with an unapproved target,
   including during resolution, lookup, redirects and final open. Final-handle checks are required
   before consuming bytes but cannot prove that no earlier contact occurred. If the effective
   server/share, mapping, reparse tag, provider or redirect cannot be established without an
   unapproved contact, reject before that operation. Fail closed for ambiguous or unsupported
   cases; do not silently broaden an approval via aliases, DFS referrals or nested links.
   The precise identity model and supported Windows/filesystem/filter configuration remain
   unresolved. In particular, [Microsoft describes DFS referral requests through MUP](https://learn.microsoft.com/en-us/windows-hardware/drivers/ifs/mup-and-dfs-interactions);
   this makes pre-contact authorization a platform feasibility gate, not a property of UNC string
   matching. An unsupported configuration must stay denied rather than rely on post-open checks.
4. **Revocation and acceptance.** Proposed conservative rule: the coordinator rejects new work
   after revocation linearizes and cancels matching in-flight attempts. Result acceptance and
   revocation share an atomic linearization point under a short-lived lock: if revocation wins,
   reject the result; if acceptance wins, document the permitted subsequent behavior. A generation
   check followed by an unlocked acceptance is insufficient. Revocation cannot undo contact already
   made; report cancellation truthfully. Define synchronization with durable approval deletion in
   a future API contract, and release the lock before child or network operations. The owner's
   approval is required before this proposed behavior becomes policy.
5. **Bounded result channel.** Use a private, explicitly inherited endpoint with a bounded,
   versioned protocol and an attempt identifier. Validate message type and declared length before
   allocation or accumulation; bound both framing and total bytes to the configured image cap,
   accounting for an over-limit sentinel without unbounded copies. Detect EOF, partial frames,
   multiple frames, oversized lengths, malformed status and stale/late responses. A partially
   delivered transport frame must not indefinitely block the request or exhaust cleanup workers.
   Return only validated bytes or a small sanitized category. Child results are untrusted input:
   continue normal image decoding and pixel/format limits in the existing pipeline.
6. **Process ownership.** Establish ownership before a child can execute potentially contacting
   work, explicitly restrict inherited handles and prevent unintended descendants or breakaway.
   A Windows job object is a candidate, not proof: assignment, nested-job compatibility, lifetime,
   breakaway, host death and termination behavior need verification. Microsoft documents
   [job object process-tree and kill-on-close semantics](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects)
   and [explicit handle inheritance lists](https://learn.microsoft.com/en-us/windows/desktop/ProcThread/inheritance).
   An assignment or containment failure must occur before network work and fail closed. Use a
   verified executable and frozen `freeze_support` entry point; test the actual packaged path,
   not only a development interpreter or launcher. No assumption that terminating a launcher also
   terminates descendants.
7. **Resource ordering and errors.** Do not hold an inference-worker lease, SQLite write
   transaction, global coordinator lock or approval lock while waiting for startup, IPC or network
   I/O. A bounded admission reservation is not a lock held during the wait. Distinguish policy
   denial, unreadable input, too-large input, busy capacity and retryable timeout internally;
   map them to externally visible API errors only after reviewing the existing contract. Keep
   paths, server names, credentials, image bytes and OS exception strings out of ordinary logs,
   errors and telemetry. Do not promise prompt OS termination merely because a timeout response
   was returned.

These are proposed engineering requirements, not a claim that Windows provides the required
pre-contact or termination guarantees. Numeric budgets, supported targets, error mapping,
revocation semantics and the containment mechanism remain decisions for a reviewed implementation.

## Synthetic acceptance matrix

Run only generated data and owned processes in dedicated scratch state. Use event/barrier-controlled
seams, bounded test deadlines and observable process/handle accounting; avoid relying on timing
alone. Instrument the actual controller boundary, not a replacement that merely imitates it.

| Case | Required observation |
| --- | --- |
| Normal and cap boundaries | Empty/valid generated payloads, exact byte cap and cap+1 produce the expected bounded result or rejection; format and pixel limits still apply. |
| Startup, lookup, open and read stalls | Each phase respects the request deadline; the request returns, search slot is released once, and unrelated local search can progress. Cleanup is measured separately. |
| Cancellation, disconnect and shutdown | Cancel at each phase, including before launch returns and during partial IPC; one terminal outcome, no later response accepted, and bounded ownership/cleanup. Verify actual ASGI disconnect behavior rather than assuming cancellation. |
| IPC adversary | Truncated header/body, partial transport write that never completes, invalid type/version, length overflow, oversized frame, duplicate or late frame and child crash fail boundedly without unbounded allocations or blocked receiver accumulation. |
| Cleanup and survivor budget | Inject a launcher that never returns and one returning a process handle after cancellation or deadline; account for unresolved launchers globally and prove late children cannot become unowned. Inject failed termination, late exit, receiver that ignores closure, launch failure and cleanup exceptions. Repeated requests cannot exceed global launcher, owned-process, handle, receiver and cleanup-worker caps; recovery only after confirmed cleanup. Test parent crash/restart and inability to recover ownership. |
| Concurrency and locks | Saturate admission across multiple controller instances and requests. Verify global budget, exactly-once slot accounting, no worker lease, write transaction or global/approval lock while blocked, and successful fresh retry only when capacity is genuinely available. |
| Authorization and revocation | Instrument every potentially contacting operation. Unapproved and ambiguous paths cause zero attempted contacts in the controlled seam. Test approval/revocation races, path swaps, mapped drives, device/pipe names, nested links, aliases, reparse and redirect cases; no byte accepted after revocation wins. |
| Existing contract and isolation | Preserve successful ordinary local files and permitted local links, existing origin/host and bearer protections, worker arbitration with two searches and background processing, and transient query semantics. Assert no managed import, persistent identity evidence or relink success from a path read. |
| Process and packaging | Verify child identity, explicit handle inheritance, descendant containment, teardown, frozen startup and startup failure. Exercise the packaged backend through scratch MCP using generated data and dedicated app state; separately exercise applicable frontend/desktop flows and record owner installed-app checks. |
| Privacy and observability | Force every failure path and verify sanitized responses/logs do not include paths, server names, tokens, credentials or generated image content. |

For each case record the exact build/head, OS/filesystem, fixtures, instrumentation, command, result,
skips, process and handle observations, and unresolved gaps. Fault injection demonstrates behavior
under the injected conditions; it does not prove Windows redirector cancellation, arbitrary filter
behavior, real SMB or global absence of outbound traffic. Real-share tests require a separately
authorized dedicated share and a documented contact-observation method; test unavailable/stalled
servers, referrals and recovery only within that authorization. Packaged-backend, frontend/desktop
and owner installed-app evidence are separate, not substitutes for each other.

## Delivery sequence and gate

1. Review this proposed contract and settle feasibility of pre-contact authorization, target
   identity and ownership recovery; keep #293 draft and current routes denied.
2. Implement the controller and helper behind an unreachable or test-only boundary; use the matrix
   above with generated data. Independently review process/IPC ownership and exact-head CI.
3. Reassess #293's path policy and retained handles against the supported-environment model. Wire
   policy and isolation together only after their contracts, authorization and tests are approved;
   preserve default denial and fail closed for unsupported paths.
4. Obtain separately authorized real-SMB and packaged/integration evidence. Update API contracts,
   generated clients and user-facing error behavior if needed. Keep #174 open until all acceptance
   evidence is reviewed. Owner authorization is required for each merge and for any live data or
   share access.
