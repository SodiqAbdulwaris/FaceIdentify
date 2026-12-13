# Folder and backfill assessment

- **Date:** 2026-12-13
- **Milestone / tracker IDs:** folder workflows and backfill; no tracker IDs
- **Status:** blocked; assessment and plan only
- **Commits:** pending

## What changed

Recorded the preserved work's safety blockers and the sequence needed to deliver it in the [remediation plan](../plans/FOLDER_BACKFILL_REMEDIATION.md). No feature route, recognition policy or specification changed.

## Why

The preserved implementation contains uncommitted folder and backfill work that cannot safely be enabled as-is. Main has temporary route guards, not the workflows themselves. The directory and publication boundaries still need design and validation; the distinct backfill algorithm lacks complete competitor comparison, mode handling and validation.

## Decisions

Keep the existing guards. Treat the preserved work and its reported prior tests as evidence to review, not proof that current main implements or validates these workflows. On 2026-12-13 the owner chose the existing selected recognition policy as the starting point for backfill, with uncertain faces unresolved; applying it safely still needs design and validation.

## Verification

Inspected current main, the route guards, the experimental local file handle boundary, applicable contracts and the preserved worktree's plan and backfill record. No user library, media, model or policy was read or modified. `uv run pytest -q tests/contracts/test_workflow_safety_guard.py` passed (4 tests). No feature or desktop validation was performed.

## Open issues / follow-ups

Folder-specific contract details and application of the selected policy to backfill need design and approved spec text. The proposed steps, prerequisites and desktop validation are in the plan. The earlier uncommitted code and review worktrees remain untouched.
