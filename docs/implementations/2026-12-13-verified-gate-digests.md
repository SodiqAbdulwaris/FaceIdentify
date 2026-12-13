# Verified gate photograph digests

- **Date:** 2026-12-13
- **Milestone / tracker IDs:** issue #181
- **Status:** partial; the multi-face issue remains open.

## What changed and why

The assisted recognition gate now requires each photograph in a schema 1 or 2 verified
manifest to have a nonempty digest. Previously a missing digest allowed a photograph to be
used while the report described its label as human verified and digest checked. The gate
validates the entries before creating its scratch library or copying runtime files. It still
refuses changed or missing verified photographs and retains the existing handling of
unverified manifests and the hard-negative pool.

The issue's owner decision binds the reviewed face to the photograph's SHA-256. The
operating-point tool already requires a digest for verified entries. No identity decisions,
thresholds, recognition policies, or private photographs were changed.

## Verification

- `uv run pytest -q tests/unit/test_assisted_gate.py`: 58 passed. Synthetic cases exercise both
  supported verified schemas, missing or invalid digests, a missing photograph, a valid
  selected-face entry, and unverified input. No real images or models were used.
- `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy` and
  `uv run mypy --platform linux`: passed.
- Full test suite and model evaluation were not run locally; CI and independent review are pending.

## Open issues / follow-ups

Issue #181 remains open pending a human reviewer using the multi-face workflow and evaluation
on the confirmed set. This change does not verify the quality or authenticity of the review
itself, and does not claim a new recognition result.
