# Backfill recognition-policy characterization

- **Date:** 2026-12-14
- **Milestone / tracker IDs:** folder workflows and backfill; no tracker IDs
- **Status:** partial; characterization only, backfill remains blocked
- **Commits:** pending

## What changed

Added synthetic integration characterization using temporary SQLite and USearch state, the existing recognition assessment and the shipped Assisted and Automatic policy presets. It examines how a bounded representation shortlist can hide another identity and how an expanded shortlist changes the reasoner's proposal. It does not implement backfill.

## Why

The [remediation plan](../plans/FOLDER_BACKFILL_REMEDIATION.md) requires selected-policy handling and all relevant competitors before backfill can be enabled. The `complete` flag only reports convergence and dropped candidate revalidation; it is not evidence that the shortlist contains every relevant competitor. Multiple near representations belonging to one identity can occupy the whole shortlist. The current reasoner can propose a match with one group; when a close competing group appears, the automatic preset can instead abstain on margin. The Assisted preset does not automatically match. These are observations about current behavior, not permission to reuse it for historical assignment.

## Decisions

Keep the route guard, existing policy values and production recognition code unchanged. The characterization does not establish complete retrieval, calibrated real-world performance, historical eligibility, or permission to attach an observation. A future backfill design must account for current authoritative evidence, corrections and eligibility at commit time as well as competitor coverage. Application of selected and custom policies to backfill still needs an approved contract.

## Verification

`uv run pytest -q tests/integration/test_recognition_retrieval.py tests/contracts/test_workflow_safety_guard.py --no-cov` passed (45 tests). `uv run ruff format --check .` and `uv run ruff check .` passed; `uv run mypy` reported no issues in 394 source files. No private media, biometric data, libraries, models or policies were used. These checks do not validate backfill or the desktop workflow.

The full `uv run pytest` was stopped at 12% after failures in camera, development-profile and job tests. Targeted `-x --no-cov` reruns found that the development-profile video test and a video-job test could not find the pinned FFmpeg fixture; the real-capture missing-device test returned `AssertionError` instead of `CAMERA_DISCONNECTED`. The full suite was not completed and the camera failure's cause was not established.

## Open issues / follow-ups

The bounded ANN shortlist is not an exhaustive competitor comparison, including when an index has converged. Correction and rejection history is not represented in the existing assessment. Backfill semantics and transactional behavior need design and specification approval; the endpoint remains blocked. Synthetic characterization is not a real-data accuracy evaluation or desktop validation.
