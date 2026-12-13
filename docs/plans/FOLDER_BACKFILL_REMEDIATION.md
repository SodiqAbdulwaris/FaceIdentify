# Folder workflows and backfill remediation

## Goal and present state

Deliver safe folder scan and import, photo export and backfill in independently reviewed steps. The intended routes on main are blocked by the [temporary guards](../implementations/2026-12-10-workflow-safety-guards.md); the guarded feature implementations are not on main. Blocking the routes does not validate the preserved implementation. No tracker IDs are assigned to this work.

The uncommitted `feat/folder-photos-export` worktree contains the earlier implementation, its plan and review records. Preserve that worktree and the separate `backfill-review` worktree. Do not copy their changes wholesale: they include unrelated work, proposed spec edits and private-result records. The worktree's folder plan records the owner's 2026-12-07 choices for recursive scanning, skipping and reporting already imported files, an organized ZIP and unconfirmed-photo folder, and batch pause/resume. Reconcile those choices with current contracts when implementing them. This plan does not approve new spec text.

## Constraints and blockers

> **Decision 2026-12-13:** The owner chose the existing selected recognition policy as the starting point for backfill, with uncertain faces left unresolved. Applying it safely to historical evidence and competitors still needs design and validation; this decision does not enable the preserved experimental rule.

- The [source import contract](../specs/API%20and%20Contracts.md) §5.1 separates import from processing and deliberately creates a new Source for a repeated single-file import. Folder-specific behavior needs its own reviewed contract; it must not silently change single-file behavior.
- Path-by-name validation cannot prevent a junction swap between checking and use. The existing `backend/infrastructure/storage/local_handle.py` reads files through retained no-follow handles but describes itself as experimental; it provides neither directory enumeration nor safe destination publication. The guard record requires those boundaries to be implemented and reviewed before the folder routes are enabled.
- The preserved backfill record identifies stale evidence, missing competitors, duplicate placement and a distinct experimental matching rule that bypasses recognition mode. Later checks addressed some cases but the record explicitly says an unconfirmed representation can still be a closer competitor. The experimental policy is not validated. Its endpoint remains blocked regardless of mode.
- [Identity and memory](../specs/identity-and-memory-model-v1.md) §2.5 permits initial unnamed identities for an empty library, but unmatched faces after identities exist remain unresolved. [API and Contracts](../specs/API%20and%20Contracts.md) §5.9 specifies Assisted and Automatic modes. [Processing architecture](../specs/processing-architecture-v1.md) §23 protects the authoritative generation during reprocessing. A new backfill rule must not bypass these contracts or modify the owner's live policy.
- Folder API semantics and how the selected policy applies to backfill are not defined in the current specs. Propose and obtain any necessary decisions and spec approval before implementing behavior that needs them. Do not interpret the guard as permission to enable the preserved algorithm.

## Ordered work

1. Design and review a retained, no-follow local directory boundary for Windows, including handle-relative enumeration. Use synthetic tests for root, intermediate and enumeration-time swaps, unsupported or remote paths, reparse points, and handle cleanup. Establish what can be proven under filesystem filters and recall; fail closed where it cannot. Keep all workflow guards in place.
2. Integrate safe same-handle reads into folder import, verify the consumed bytes, and test replacement, hash mismatch and duplicate-import races. Define explicit batch and processing semantics without changing single-file import.
3. Design and review retained destination handles, exclusive staging and atomic no-replace publication for export, with safe cleanup. Test swaps and failures at every stage with synthetic files, and verify no existing file is overwritten.
4. Redesign backfill around the selected recognition policy, current evidence and all relevant competing representations. Resolve transactional eligibility, corrections, splits and duplicate observations. Validate its application to backfill before enabling it; leave uncertain faces unresolved.
5. Review the full callers and contracts, run appropriate synthetic and integration gates, independently review each PR, and check CI on its exact head. Remove each guard only after its own requirements are met; verify the resulting desktop workflow separately. Keep private media, libraries, biometric data, models and policy local and untouched by tests.

## Definition of done

The relevant contracts and decisions agree, each route has reviewed and tested safe behavior, guarded operations are enabled only after their independent prerequisites pass, and desktop validation and any remaining limitations are recorded. The previous worktrees and user data remain preserved. Until then this work is blocked, not complete.
