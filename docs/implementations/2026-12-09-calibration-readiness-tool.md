# Calibration readiness diagnostic — 2026-12-09

Independent review identified that a later split must invalidate a prior confirmation even if the face is later returned to the same identity, and that one observation can have representations in multiple spaces. The audit checks splits before comparing identity IDs and counts distinct observations while retaining per-space vectors, with synthetic regression cases.

Equal-timestamp correction, split and merge evidence is treated conservatively because random evidence IDs do not establish causal order. Synthetic tests cover ambiguous equal-time records.

Added a local read-only library audit for explicit current correction evidence, source-file digest verification and aggregate readiness counts. Optional pairwise evaluation uses the identity/photo-disjoint helper. The audit excludes stale and unverified evidence; it does not verify session independence or perform calibration. Local library paths and results remain private.

Four synthetic readiness tests passed, covering source hashes, stale evidence and merge lineage. Scoped Ruff lint and formatting and mypy with explicit package bases passed. Independent representative data and separate search and attachment validation remain necessary.

Run `uv run python -m evaluation.face_calibration_readiness --library './local-library'` with the example path replaced by a local library. The optional `--threshold` measures a raw cosine point and never promotes it.

Fresh independent review found that the library database path can contact a network before it is verified as local. The database connection is now explicitly closed, with a synthetic test; safe race-resistant local-only opening is still required before this diagnostic can be merged or run on untrusted paths.
