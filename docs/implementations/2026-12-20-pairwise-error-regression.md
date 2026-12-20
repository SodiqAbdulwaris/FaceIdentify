# Synthetic pairwise error regression

- **Date:** 2026-12-20
- **Milestone / tracker IDs:** issues #294, #295, #181 (evaluation follow-up)
- **Status:** partial; synthetic diagnostic test only

## What changed

Added a pairwise diagnostic test with four synthetic identities and two orthogonal unit
vectors per identity. Each identity-disjoint split has two missed same-person pairs out of
two and two false matches out of four different-person pairs. The test checks both counts
and rates and that the diagnostic cannot promote a policy.

## Why and decisions

The existing synthetic happy path reported zero errors. Exercising nonzero numerators and
denominators checks the diagnostic's reporting, consistent with the evaluation spec's
separation of software correctness and empirical quality. The arbitrary test threshold and
vectors do not measure a model or recommend an operating point. No dependencies, recognition
policy, thresholds, identity decisions or workflow guards changed.

## Verification

- `uv run pytest -q tests/unit/test_face_pair_evaluation.py`: 4 passed.
- `uv run ruff format --check .`: 427 files already formatted.
- `uv run ruff check .`: passed.
- `uv run mypy` and `uv run mypy --platform linux`: passed (397 source files each).
- Full suite and real-model evaluation were not run locally; CI and owner review remain required.

## Open issues / follow-ups

Real independently reviewed, session-separated labels and evaluation require owner involvement.
The test does not evaluate detector false positives, real imports or search, or face selection
for multi-face images. The assisted gate's unverified geometry, photograph replacement after
preflight hashing and unauthenticated provenance remain unresolved. PR #351 qualified gate
report claims, while the separate operating-point report still makes an unverified-label claim.
PR #354 corrected workflow subject
selection, without authenticating selections or binding later reads to preflight bytes. Issues
#294, #295 and #181 remain open; uncertain cases need owner review.
