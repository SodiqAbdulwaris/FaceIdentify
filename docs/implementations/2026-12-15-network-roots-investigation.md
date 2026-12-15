# Approved network roots investigation

- **Date:** 2026-12-15
- **Milestone / tracker IDs:** issue #174; TST-056
- **Status:** partial: policy clarified; network reading remains unimplemented on main
- **Commits:** `docs: align approved network roots policy`

## What changed

The owner confirmed that approved network shares supersede the older exclusion in API and Contracts
section 12.2, while default deny and bounded, isolated acquisition and I/O remain prerequisites to
enabling reads. A decision note preserves the older wording and reconciles it with section 5.10.
The plan records the investigation and the release dependency between policy and isolation. No
application behavior or security gate changed.

## Findings

The machine-local approvals store is merged; face-search path reads on main still deny network
targets. PR #293 proposes the policy and retained-handle walk but conflicts with main. Its own
implementation record acknowledges that a hung approved share can hold a search thread and slot,
because the bounded read is deferred. This does not meet the locked issue decision's requirement for
bounded, isolatable acquisition and read. The PR's tests use a fake share at the Win32 boundary; real
SMB semantics are unverified. The PR also records that the existing main path has a residual
walk-to-open race; this investigation does not claim to close it.

The safe next step is to design or test a killable, bounded acquisition and read boundary using
synthetic inputs, with default denial still enforced. It must address process cleanup, retries,
unapproved-host contact, and held resources before any approved network read is enabled. Preserve
PR #293 for reassessment against current main and the complete security contract.

## Verification

Read the current plan, API contract, issue #174, PR #293, its implementation record and the current
face-search path. PR #293's checks report success from 2026-11-15 on its old head; they do not verify
the proposed change against current main. No network share or private data was accessed; no runtime
tests were performed for this documentation-only investigation.

## Follow-ups

Independent review and current-head CI are required for future code. Real SMB behavior, timeout and
cancellation, the no-contact guarantee, and the remaining issue acceptance tests remain unverified.
