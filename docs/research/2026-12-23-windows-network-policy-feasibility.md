# Windows destination and share policy: candidate support model

- **Date:** 2026-12-23
- **Scope:** issue #174 and draft PR #293; design and source research only
- **Baseline:** main `5f2335dc8ea68707c18fd471354fc8c1adda5b89`
- **Status:** candidate lab model; **no production environment or enforcement mechanism is approved or verified**. Existing network-path denial remains active. This document does not implement a network client or authorize any contact.

## Decision to preserve

The [locked #174 decision](https://github.com/SodiqAbdulwaris/FaceIdentify/issues/174#issuecomment-6164874318) calls for explicitly approved conventional UNC and mapped network paths, including local symlinks and junctions whose effective target satisfies the same policy. It requires unapproved remote host/share denial before outbound access, bounded acquisition and reads, local trusted-desktop authorization, transient queries and no collected SMB credentials. The [network roots plan](../plans/NETWORK_ROOTS_PLAN.md) keeps reads denied until bounded isolation is ready. PR #293 does not meet that gate. The [bounded-read proposal in #358](https://github.com/SodiqAbdulwaris/FaceIdentify/pull/358) and [feasibility assessment in #359](https://github.com/SodiqAbdulwaris/FaceIdentify/pull/359) are drafts, not existing production contracts.

The existing approval store is a machine-local, text-only list of server/share or folder names. It is useful for intent but is not evidence of a remote server's identity, Windows provider choice, a remote share's filesystem behavior, an enforceable root boundary, or a zero-contact guarantee. Process/job ownership can help bound a workload only with verified lifecycle and global accounting; it does not restrict the network destinations that the OS, redirector or filter may contact.

## Candidate environment to investigate

Begin with an explicitly isolated **test environment**, not an automatic restriction on user installations: a pinned supported 64-bit Windows build and update level, dedicated test user and disposable app state, documented filesystem and filter/provider inventory, a controlled SMB server with generated files and isolated approved/unapproved test endpoints, and independently observable network traffic. Record exact versions and configuration in every test. Keep the application path denied during this work. A Windows build or ordinary NTFS label alone does not prove filter, DFS, redirector, cache or network enforcement behavior. Do not reconfigure the user's host firewall, DFS, existing shares or credentials as part of ordinary app startup.

For a reproducible starting point, the process-only test host reported x64 Windows build
`26300.10251` during the assessment (registry `DisplayVersion` `26H2`, `CurrentBuild` `26300`,
`UBR` `10251`); the patch revision was queried after the test, not captured by pytest itself.
This records the observed test host, **not** a production support certification. A future network
lab must separately pin its server implementation and SMB dialect, trust and identity configuration,
provider/filter versions, network topology and observer; none was selected or tested here. A
controlled first experiment may rule out DFS referrals and alternate providers as lab preconditions,
but it must establish those preconditions rather than assume a hostname or UNC spelling proves them.
It must not silently turn those lab exclusions into a change to #174's product support.

The first candidate target is one **explicitly approved direct SMB server and share** with a separately recorded component-bounded approved directory, using existing signed-in-user access. Approval is local and administrative actions to create or revoke it must be contact-free. This candidate is for a gated feasibility experiment only: a permanent direct-SMB-only product, refusal of mapped drives or links, mandatory domain membership, special network configuration, or new provider restrictions would narrow #174 and needs the owner's informed product decision. Local ordinary files and permitted local links remain governed by their existing contract.

Define the attacker and trust boundary before implementation. The candidate should cover an untrusted path string, concurrent path/mapping changes, an unapproved remote host or share, invalid IPC and untrusted media bytes. Whether a malicious local administrator, kernel driver, trusted filter, compromised server, router/DNS administrator or the signed-in user is outside that boundary is not yet decided. If trusted filters or server behavior are assumed, identify their concrete identities/versions and how unsupported or changing state fails closed. A one-time inventory does not prevent a later filter load or prove its behavior.

## Three separate authorizations

1. **Initial contact:** before any name-based remote operation, establish whether every contact that could be induced by lookup, authentication, mapping, redirects and the actual open is within the expressly approved contact set. Define whether DNS, directory services, DFS namespace/referral servers and administrative bootstrap shares count; do not silently treat an approved file share as approval of arbitrary services. No-contact proof requires observing or enforcing effects at the actual OS boundary, including services/drivers acting on the helper's behalf.
2. **Server and share identity:** distinguish the user's spelling, canonical name, provider, actual endpoint and authenticated server identity; do not equate an IP address, DNS answer, alias or a final-handle string with proof of the approved server. Compare the actual share, not just its server. Approval of `share-A` cannot authorize `share-B` on the same endpoint. Any referral, failover or alias that changes the effective target must either be preauthorized under a separately reviewed rule or fail closed *before* that target is contacted.
3. **Root and object:** enforce the approved directory by components at the actual opened object, across same-server links, junctions/reparse points and concurrent changes. Share-level network filtering cannot enforce a subdirectory root; Windows local path syntax and ASCII-folded text alone do not establish a remote server's name-comparison or link semantics. Final-handle checks can constrain what bytes are consumed but cannot undo a contact or authentication already performed. If a race, reparse tag, filter or server redirect cannot be resolved under the supported model, deny rather than treat a lexical prefix as authority.

Apply authorization to the same attempt and approved-root generation throughout. A conservative proposal is that revocation and acceptance linearize atomically; cancellation/timeout discard late data, and an already-made contact cannot be undone. The exact approval-generation persistence, server identity, contact-set semantics, error mapping and in-flight revocation contract remain unapproved decisions; no lock is held across network I/O. Credentials must not be requested, stored, forwarded or printed by the route. Matching aliases, redirects and approval record changes must not create implicit broader authorization.

## Mechanisms assessed, not adopted

- **UNC/provider layer.** Microsoft documents that [MUP may send a UNC prefix to registered providers](https://learn.microsoft.com/en-us/windows-hardware/drivers/ifs/support-for-unc-naming-and-mup), including SMB and WebDAV, and that [DFS may send a referral request to an IPC share](https://learn.microsoft.com/en-us/windows-hardware/drivers/ifs/mup-and-dfs-interactions). Mapped-drive creation and mapped-drive file operations have distinct routing; a previously created mapping is not proof of safe subsequent access. Endpoint, provider and cache/referral behavior must be measured, including existing connections and redirects. Unknown providers and reparse behavior are deny cases until verified.
- **OS network filtering.** [Windows Firewall](https://learn.microsoft.com/windows/security/operating-system-security/network-security/windows-firewall) supports conditions such as application, service, address, port and interface, and permits outbound traffic by default absent a matching rule. It is a candidate defense-in-depth mechanism, not a demonstrated per-attempt boundary: documentation of application-scoped filtering does not establish attribution of kernel redirector, service, DNS, authentication, cached-session or DFS traffic to the helper. Address/port filtering does not enforce SMB share or directory identity. DNS/FQDN filtering has [documented limitations](https://learn.microsoft.com/en-us/windows/security/operating-system-security/network-security/windows-firewall/dynamic-keywords) including cached IPs, proxy and VPN scenarios. Verify effective rule precedence and actual packet ownership under the exact proposed setup; no system-wide firewall changes are authorized by this document.
- **OS filesystem policy.** Per-component, no-follow handle-relative inspection and final handle/type checks are necessary candidates for preventing path substitution and deciding what data is consumed. [Reparse points](https://learn.microsoft.com/en-us/windows/win32/fileio/reparse-points) are interpreted by associated filesystem filters; no-follow flags and one-time identity checks do not establish arbitrary-filter or remote-server semantics. Prove local swaps, intermediate directory mutation, existing mappings, final identity and same-server escapes under a stated trust model; do not claim the current implementation solves them.
- **Authentication and transport.** [UNC hardening](https://learn.microsoft.com/en-us/windows-server/storage/file-server/smb-interception-defense) can require server authentication and message protection for configured UNC patterns, with compatibility requirements. This is a candidate environment prerequisite, not evidence that it was configured, applies to every redirector or proves pre-contact denial. It does not by itself constrain a root or justify a new credential flow. Name/identity validation must happen at a point that respects the pre-contact policy; rejected authentication may already have caused contact. The relationship of existing cached sessions, alternate names and configuration changes to the proposed authorization requires explicit evidence.
- **Containment.** An isolated owned child with a bounded deadline is required for availability, but neither a job object nor a process timeout is an endpoint/share authorization boundary. AppContainer, Windows Sandbox or Sandboxie may be useful controlled test environments, but their network controls, token/credential compatibility, provider attribution, kernel-mediated traffic and persistence cannot be assumed; establish them with positive and negative controls in the exact setup. A test worktree alone is not access isolation.

### Candidate enforcement architectures

| Candidate | Destination control | Share and root control | Disposition |
| --- | --- | --- | --- |
| Host Windows SMB redirector plus helper-scoped firewall | Not established: MUP, DFS, cached sessions, service/kernel attribution and name-resolution traffic can escape a rule tied only to the helper. | A host/port rule does not select a share or directory; no-follow and final-handle checks need a verified server/filter trust model. | Reject as a sufficient boundary until all relevant contacting paths and mediation are established. |
| Dedicated isolated network environment with an independently enforced egress broker | Potentially limits first contact if *every* network path is mediated, including DNS/authentication, IPv6, referrals, alternate transports and host integration. VM or sandbox use alone does not demonstrate this. | The broker still needs authenticated server and per-share/component-root enforcement; endpoint permission alone is insufficient. A host-mounted share can bypass the proposed mediation. | Research candidate only; deployment, isolation, credentials and #174 compatibility are unverified. Do not modify the user's host firewall or sandbox configuration to make it appear viable. |
| Dedicated direct SMB client with an explicitly controlled transport | May make connection and referral decisions visible to a client-controlled network boundary, but an authenticated identity is not necessarily known before a first packet. Other DNS/authentication contacts still require authority. | Requires a reviewed SMB implementation and root-relative operations that cannot escape through redirects, links or concurrent changes; server identity and current-user authentication need separate proof. | Research candidate only; existing Windows mappings and local links cannot be assumed to work, and client selection, licensing, security and maintenance are unresolved. Do not implement a new SMB stack as part of this assessment. |

The candidate allow rule is **deny by default**: a request may proceed only if a currently valid
approval binds an explicitly permitted contact set, an authenticated server identity, a specific
share and a component-bounded root; every required operation has a demonstrated enforcement point
before it can exceed the relevant authority. Redirects, aliases, referrals, unknown providers and
unverifiable target changes are denied before contact with a new target unless a separately approved
rule safely covers them. Revocation, response acceptance and cleanup follow a reviewed atomic
contract. These are required properties, not evidence that any Windows implementation achieves
them. In particular, the model must state how the initial connection and any DNS/authentication
bootstrap contacts are authorized *before* authenticated server identity is available; if this
cannot be enforced in the supported environment, network reads stay disabled.

A transport-only broker cannot infer a share or subroot merely from an encrypted SMB stream.
That layer needs a trusted SMB-aware endpoint or a separately verified filesystem boundary, with
its own authentication, encryption, privacy and credential-handling review.

## Launch ownership and crash-recovery evidence

On Windows NT 10.0.26300.0 / CPython 3.12.14, a separate detached scratch worktree at draft #359
head `3abc7d5b` ran `uv run --locked pytest -q tests/unit/test_owned_job_probe_synthetic.py
tests/unit/test_synthetic_read_boundary.py`: **13 passed in 20.46s**. The first test observes one
owned child assigned to a private kill-on-close job, a readiness marker, and the child's handle
signaling after the job handle closes. The other 12 are the existing generated-child controller
tests, including a simulated child crash and fresh retry, delayed launch and injected cleanup
failure. They are not a test of application-host crash, process-tree recovery or real SMB.

Two additional crash-probe drafts were independently reviewed **before execution and not run**.
One created a suspended guardian and only then assigned it to a job; the outer supervisor could
die between those calls and leave an unowned suspended process. The other exercised a direct child
exit and retry but did not address host death or production ownership, and had an unbounded
launcher and timing-sensitive readiness. Neither is included in CI or used as positive evidence.

Windows documents [creation-time job-list assignment](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-updateprocthreadattribute)
and Microsoft explains that the job association occurs before the child's initial thread runs,
avoiding a separate post-creation job-assignment step before the child runs ([source](https://devblogs.microsoft.com/oldnewthing/20230209-00/?p=107812)).
That does **not** establish ownership or rollback if the outer creator itself dies inside a stuck
`CreateProcessW` before receiving a handle. An external supervisor that retains a non-inheritable
kill-on-close job and exact process handles is a candidate after confirmed creation and containment;
its host-death, launcher-stall, nested-job, breakaway, restart and redirector-I/O guarantees remain
unverified. A synthetic model or a request timeout cannot establish those OS outcomes.

Sandboxie core 5.74.1 was installed, its service/driver were running, and D: reported as a healthy fixed
NTFS volume. A user-provided historical log shows repeated box-root creation failures
(`SBIE1212`, `C000003B`) and subsequent initialization failures. Read-only inspection found the
configured box-root directories present now; this does not establish why creation failed earlier
or whether a launch would succeed now. Volume, executable-path and box-root directory metadata,
selected box settings and the supplied log were inspected; no D: file contents were read or
modified and no existing box was launched. Sandboxie was not
used for the process checks: box membership and redirected files alone do not establish host-file
or network isolation, and the project [scratch MCP guide](../guides/FACEIDENTIFY_MCP_SANDBOX.md)
explicitly limits its guarantees. No host firewall, sandbox configuration, share, credentials or
private library was changed or contacted.

## Acceptance evidence and unresolved gates

Before allowing a production read, a reviewed implementation must show all of the following, in addition to the bounded read and ownership tests in #358:

1. Synthetic, fail-on-unexpected-contact seams demonstrate classification for mixed case/separators, device/pipe names, alternate streams, UNC, mapped/subst drives, nested local links, link swaps, approved root components and similarly prefixed siblings. Assert the ordering of every modeled lookup and open. These are algorithm tests only; they cannot establish OS-level no-contact.
2. In a separately authorized isolated lab with a generated-data server, independently observe actual connection/authentication attempts and relevant provider activity. Include approved host/approved share, approved host/unapproved share, unapproved host, mapped drive, local-to-remote link, link swap, DFS referral/failover, alternate provider, existing session/cache, IPv4/IPv6, name/alias and policy-change cases. Positive controls must show the observer catches a known attempt; stop and fail closed on gaps or unexpected external contact. No such test is authorized or performed by this document.
3. Demonstrate an enforceable mechanism or supported platform contract for both pre-contact destination control and actual share/subroot confinement, not merely API-call mocks, helper process rules or server ACLs. Record exact Windows build, provider/filter state, server implementation, observer coverage, timing/race controls and failure modes. Explicitly document what other machines or filters are outside the evidence.
4. Preserve #174's user-facing and security contracts, including current local-path and link behavior, authentication/origin/host restrictions, no implicit import or relink, transient search and no credential collection. Complete bounded child ownership, timeout/termination, cancellation and restart gates, packaged scratch MCP/backend, desktop and owner installed-app checks separately.

**Current conclusion:** a general no-unapproved-contact destination/share policy is not yet established by the inspected sources or synthetic tests. Keep #293 draft and network access denied. The next concrete unit is a reviewed synthetic policy model and explicit threat-model/OS-enforcement proposal; it must not create a network capability or treat a restricted experimental profile as approved product scope.
