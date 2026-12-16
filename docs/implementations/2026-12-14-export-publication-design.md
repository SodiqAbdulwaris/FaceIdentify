# Export publication design investigation

- **Date:** 2026-12-14
- **Milestone / tracker IDs:** folder remediation; no tracker ID
- **Status:** partial; documentation and design investigation only
- **Commits:** pending

## What changed

The [remediation plan](../plans/FOLDER_BACKFILL_REMEDIATION.md#export-publication-design-investigation-2026-12-14) records candidate handle-relative staging, no-replace publication and cleanup, plus failure and synthetic test obligations. No production code or route guard changed.

## Why

The preserved export uses pathnames for staging, publication and cleanup, leaving ancestor substitution races. Main's experimental local-file boundary supports reads, not destination publication. The folder guard requires a reviewed safe boundary before export can be enabled.

## Decisions

No product, API or spec decision was made. Microsoft documents candidate operations and their individual limits, linked in the plan. Those descriptions do not establish the complete boundary, crash semantics or behavior under arbitrary filters. The candidate is not an implementation approval.

## Verification

Inspected current main's handle reader, guard, remediation plan, existing synthetic test coverage and the preserved export code read-only. Compared candidate operations with the linked Microsoft documentation. No filesystem race, interruption, atomicity or filter experiment was run; no production safety claim is made. No user media, libraries, model files or private data were used.

## Open issues / follow-ups

Establish a supported local filesystem and filter model, validate the candidate and failure transitions with synthetic Windows fixtures, and define crash residue and recovery. Export behavior still needs an approved contract. Keep the route guarded and preserve the prior worktrees.
