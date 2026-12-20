# Verified duplicate digest regression

- **Date:** 2026-12-20
- **Milestone / tracker IDs:** issue #181; evaluation follow-up for #294 and #295
- **Status:** partial; synthetic test only

## What changed

Added a synthetic assisted-gate test for verified schema 1 and 2 manifests. A valid
entry is followed by a duplicate, either the same path or another path with identical
bytes. The duplicate lacks a digest or has a mismatched digest. Each case must stop before
the scratch library or report is created, even though its bytes were already listed.

## Why and decisions

The existing missing-digest tests used a single entry. The new cases exercise validation of
every verified entry before content deduplication, preventing that optimization from hiding
an invalid later entry. This is a software regression, not a model or recognition-quality
measurement. No recognition policy, identity labels, geometry rules or guards changed.

## Verification

- `uv run pytest -q tests/unit/test_assisted_gate.py`: 66 passed with synthetic fixtures.
- `uv run ruff format --check .`: passed (427 files); the first run identified formatting in
  the new test, which was corrected before the passing run.
- `uv run ruff check .`: passed.
- `uv run mypy` and `uv run mypy --platform linux`: passed (397 source files each).
- Full suite and real-model evaluation were not run locally; CI and owner review remain required.

## Open issues / follow-ups

The gate's preflight digest check does not prevent photograph replacement before later reads.
Unverified geometry and provenance claims also remain unresolved. PR #354 corrected workflow
subject selection; it does not authenticate selections or bind later reads to preflight bytes.
This test does not establish that annotations are authentic
or that real recognition is accurate. Independently reviewed session-separated labels and real
evaluation require owner involvement; issues #294, #295 and #181 remain open.
