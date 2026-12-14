# Backfill correction evidence characterization

- **Date:** 2026-12-14
- **Milestone / tracker IDs:** folder workflows and backfill; no tracker IDs
- **Status:** partial; synthetic characterization only
- **Commits:** pending

## What changed and why

A synthetic integration test assesses an indexed representation, applies a user correction that
moves its occurrence to another identity, then compares the earlier assessment with a fresh one.
The earlier assessment remains a proposal for the former owner even though the index is converged;
the fresh assessment sees the current owner. The correction and reassessment share a session, so
this is not a concurrent transaction test. A saved proposal alone therefore cannot establish
eligibility for historical placement at action time.

## Decisions

This characterizes the existing recognition and correction paths; it does not perform backfill,
change a policy or threshold, introduce a correction constraint, or approve a contract. A correction
does not create a general cannot-link rule. Backfill remains guarded, and uncertain faces must stay
available for user review. Any future design must account for authoritative corrections and current
eligibility in the write transaction, as well as competitor coverage and selected policy semantics.

## Verification

`uv run pytest -q tests/integration/test_backfill_correction_evidence.py tests/contracts/test_workflow_safety_guard.py --no-cov` passed (5 tests). `uv run ruff format --check .` and `uv run ruff check .` passed; `uv run mypy` reported no issues in 395 source files. No private media, biometric data, models, library or policy was used.

`uv run pytest -x -q` stopped after 374 passes at `test_the_real_capture_reports_a_missing_device`: it reported `AssertionError` instead of `CAMERA_DISCONNECTED`. The same test failed on an isolated `--no-cov` rerun. The cause was not established in this checkout and the full suite did not complete. This matches a failure recorded in PR #334's local run; that PR later passed the camera file after supplying the pinned FFmpeg fixture, which does not establish this checkout's cause. CI and independent review are separate, pending gates.

## Open issues / follow-ups

This scenario does not prove exhaustive candidate retrieval, protect a future backfill transaction,
or validate recognition accuracy. The contract for applying the selected or custom policy to
historical evidence remains undecided; design and specification approval are needed before enabling
backfill. The independent review and exact-head CI of this change remain pending.
