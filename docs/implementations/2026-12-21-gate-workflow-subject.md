# Assisted gate workflow subject selection

- **Date:** 2026-12-21
- **Milestone / tracker IDs:** issue #181; evaluation follow-up for #294 and #295
- **Status:** partial; synthetic verification only

## What changed

The assisted gate records the occurrence ID of each subject it enrolls, whether it resolved an
unplaced representation or used an existing occurrence, including one it reassigned. The split
workflow uses that ID instead of the first occurrence on the source. The recycle and forget
searches pass the supplied selection for their photograph. A forget search without a matching
subject fails its check; a matching subject with no offered people remains a valid negative.
Unselected photographs retain the existing subject rule.

## Why and decisions

PR #330 identified that these workflow checks could inspect a different face from the one used
for enrollment or scoring. The owner decision for #181 requires a selected face rather than a
largest-face or index heuristic as proof. This change preserves the existing geometry matching
rule and does not alter thresholds, identity policy, annotations or workflow guards. The enrolled
occurrence IDs are kept in the gate's in-memory bookkeeping, not added to its report.

## Verification

- `uv run pytest -q tests/unit/test_assisted_gate.py`: 62 passed. Synthetic fake API cases cover
  smaller selected subjects, resolution, reassignment, split, unmatched and empty-result forget
  searches, and the legacy no-selection path. No real image or model inference was used.
- `uv run ruff format --check .` (427 files) and `uv run ruff check .`: passed.
- The first mypy run found four type errors in the new test fixtures; annotations were fixed.
- `uv run mypy` and `uv run mypy --platform linux` then passed (397 source files each).
- Full suite and real-model workflow evaluation were not run locally; CI and exact-head owner
  review remain required.

## Open issues / follow-ups

Synthetic fake API behavior does not verify the installed application or real face geometry.
The gate still accepts unverified geometry and does not bind later photo reads to preflight bytes;
review provenance is not authenticated. PR #351 separately addresses assisted-gate reporting
claims and is not included in this branch. Issues #181, #294 and #295 remain open; independently
reviewed session-separated labels and real evaluation require owner involvement.
