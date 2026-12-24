# Approved network roots for face search by path (issue #174)

_Status: A built; B proposed in PR #293 but not merged; C and D not built._

**Goal.** Under the owner's decision of 2026-10-14 (locked, on issue #174) and the direction of
2026-11-14: a picture named by path in face search may live on a network share the user approved by
name, and only there. Default deny stays. Scope: face search by path only. Out of scope: referenced
import from a share (#179), cameras, and any listener on a LAN interface.

**Steps** (each its own PR, one at a time):

> **Decision 2026-12-15:** The owner confirmed approved-share access over the older network-path
> exclusion in API and Contracts section 12.2, with default deny and bounded, isolated acquisition
> and I/O required before reads are enabled. B and C may be developed separately behind the existing
> denial, but enabling B before C meets that requirement is not an acceptable intermediate state.

| Step | Content | State |
|---|---|---|
| A | Approvals store (machine-local file `network-roots.json` under the local state root) and `GET`/`POST`/`DELETE /api/v1/settings/network-roots`; approving contacts nothing | built, [entry](../implementations/2026-11-14-approved-network-roots-store.md) |
| B | Policy in the path check: a UNC path, mapped drive, link or junction whose effective target is inside an approved root is allowed; the walk-to-open race closed | proposed in [PR #293](https://github.com/SodiqAbdulwaris/FaceIdentify/pull/293), not merged; requires reassessment |
| C | Isolation and deadlines: network reads in a killable helper process with a deadline, retryable failure, no lease, transaction or lock held while waiting | not started |
| D | Settings screen to review, add and revoke approved locations | not started |

PR #293 conflicts with current main and enables reads without C's bounded isolation. Its synthetic
share tests do not establish real SMB behavior. Preserve it for investigation; do not enable its
read path as-is. A small next step is a synthetic, independently reviewed design or test of a
killable read boundary while the existing default denial remains in force. Validate no contact with
unapproved targets, timeout and termination, retry, resource cleanup, and the absence of held
worker leases, write transactions and global locks; cover acquisition as well as reading. Real SMB
behavior remains a separate unverified acceptance condition.

> **Decision 2026-11-14 (agent, delegated by the owner's brief):** the approvals live in a
> machine-local JSON file, not in the library database, so a library copied to another computer does
> not carry its owner's network approvals with it; the recognition policy file is the precedent.

**Serves:** issue #174's acceptance tests (listed in the issue); TST-056.

## Candidate isolation boundary

The [bounded-read design](../implementations/2026-12-20-network-read-boundary-design.md)
describes a synthetic validation plan and its limits. It does not enable network access or prove
Windows SMB behavior. Implementing the boundary and satisfying the issue's acceptance tests remain
open.

An unwired test-only experiment explores a generated-data child and controller; see the
[experiment](../implementations/2026-12-20-synthetic-network-read-experiment.md). Its choices are
not production contracts and step C remains unbuilt.

The [proposed production boundary contract and synthetic acceptance plan](BOUNDED_NETWORK_READ_CONTRACT.md)
details the outstanding authorization, ownership, deadline and failure requirements. It does not
approve a policy change, enable network reads, or establish real SMB behavior.
