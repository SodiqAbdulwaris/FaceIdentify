# Network boundary feasibility: pre-contact policy and process ownership

- **Date:** 2026-12-22
- **Scope:** #174 / #293; assessment and synthetic fixtures only
- **Baseline:** main `5f2335dc8ea68707c18fd471354fc8c1adda5b89`; proposed contract in draft [#358](https://github.com/SodiqAbdulwaris/FaceIdentify/pull/358)
- **Disposition:** neither prerequisite is established for production; retain default network denial.

## Pre-contact authorization

The present `open_local` verifies the final handle before returning file bytes, but its own
documentation acknowledges a check-to-open substitution can contact a remote target before that
verification. Do not interpret no bytes read as proof of no contact. A helper with a deadline
contains waiting; it does not constrain which server or share the OS contacts.

The [MUP and DFS documentation](https://learn.microsoft.com/en-us/windows-hardware/drivers/ifs/mup-and-dfs-interactions)
describes a DFS referral request to an IPC share while resolving some UNC names. Microsoft's
[SimRep sample](https://learn.microsoft.com/en-us/samples/microsoft/windows-driver-samples/simrep-file-system-minifilter-driver/)
illustrates a filesystem filter redirecting opens. These sources establish reasons not to infer
zero unapproved contact from a lexical UNC check or a final handle; they do not by themselves
demonstrate a particular redirect on this machine. Aliases, mapping, links, providers, filters,
referrals and host/share identity need a supported-environment and trust model. Restricting a
network endpoint alone would not establish that a specific share or subroot on it is approved.

Assessment: **not established for general UNC, mapped drives and linked targets**. Before
enabling, propose an enforceable destination and effective-root policy, determine whether the
needed pre-contact guarantee is achievable for each supported path/provider, and fail closed for
unresolved cases. A proposal to disable or rely on a provider/filter requires a verifiable platform
contract and separate controlled evidence; a string prefix or an after-open check is insufficient.
The owner's locked #174 decision includes conventional approved UNC, mapped paths and links; a
reduced supported subset is a product/compatibility decision, not approved by this assessment.

## Ownership and cancellation

Windows [job objects](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects),
suspended process creation and explicit handle inheritance are candidates for owning a helper.
However, job assignment can fail, and terminating a parent does not automatically terminate its
children. [TerminateProcess](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-terminateprocess)
is asynchronous when called on another process; completion requires observation, and pending I/O
can delay exit. A deadline response is not evidence that a process or its I/O has terminated.
Handle inheritance, job breakaway/nesting, an unreturned launch, host death and restart recovery
need explicit treatment. The existing synthetic controller's ownership slot is per instance and an
unexpected cleanup exception can leave its guard occupied indefinitely; it is not a global budget.

Assessment: **plausible for a controlled child but not established as a production boundary**.
The next design must demonstrate containment before contacting work, globally bounded unresolved
launches and survivors, bounded request completion, and fail-closed behavior when cleanup or
ownership cannot be confirmed. A job object and a stopped request alone do not prove prompt
termination of a Windows redirector or recovery after a host crash.

## Synthetic checks

On Windows NT 10.0.26300.0 with CPython 3.12.14 and baseline `5f2335dc`, separate dedicated
worktrees and generated fixtures were used. No real share, user media or application library was
accessed.

- `uv run --locked pytest -q tests/unit/test_local_path.py::test_network_and_device_forms_are_refused_before_any_probe tests/unit/test_local_path.py::test_a_mapped_network_drive_is_refused_before_any_probe tests/unit/test_local_path.py::test_a_subst_drive_over_a_mapped_drive_is_refused_before_any_probe tests/unit/test_local_directory_handle.py::test_remote_and_alias_refused_before_open`: **16 passed**. These use controlled seams and synthetic mappings; they do not observe redirector, DFS, filter or outbound traffic and do not eliminate the documented swap-to-open race.
- `uv run --locked pytest -q tests/unit/test_synthetic_read_boundary.py`: **12 passed**. The generated-child experiment covers injected stalls, failure and cleanup paths, but does not prove global survivor accounting, Windows job containment, blocked transport cancellation or real SMB behavior.
- `uv run --locked pytest -q tests/unit/test_owned_job_probe_synthetic.py`: **1 passed**. An owned local child is created suspended, assigned to a private kill-on-close job, resumed and observed writing a temporary readiness marker. Its process handle is nonsignaled just before the job handle is closed and signals within the five-second wait after closure. The fixture uses bounded waits and reports unconfirmed termination; it does not establish an end-to-end cleanup bound or retain survivors as production would. An independent review ran the probe in a separate scratch worktree and observed **1 passed**; normal and direct `python -O` invocations also completed successfully. `python -O -m pytest` itself did not run the test because pytest's optimization warning was treated as an error.

The last observation is consistent with kill-on-close on this machine, not conclusive proof of
causation: the child could fail between the alive check and closure. It does not test descendants,
host crash during creation or assignment, a stuck launcher, inherited job handles, pending I/O or
the Windows redirector. The fixture reports unconfirmed cleanup as a failure; it is not a
production survivor-ownership policy. Independent review also reran the 16 denial cases with an
additional fail-on-unexpected-entry seam: **16 passed**; that still observes only its seams.

## Next gates

Keep #293 draft and do not wire its path to production. Review the proposed #358 contract and run
separately scoped synthetic feasibility work for launch ownership, containment, host death and
restart, partial transport and global admission. Define how to establish pre-contact authorization
for the supported Windows environment before designing integration. A separately authorized test
share, outbound contact observation, packaged backend, desktop and owner installed-app checks are
still needed; synthetic tests cannot replace them. No recognition, API, approval policy or
workflow guard changes are made by this assessment.
