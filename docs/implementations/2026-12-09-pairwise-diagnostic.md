# Pairwise recognition diagnostic — 2026-12-09

Added a diagnostic helper for explicitly confirmed face vectors. It splits identities while keeping identities sharing a photograph in the same partition and compares caller-supplied cosine thresholds on each partition. It rejects incompatible vector spaces and invalid vectors. This helper does not verify the labels, capture-session independence or the representativeness of the supplied faces, and cannot promote a recognition policy.

Three synthetic pair-evaluation tests passed. Scoped Ruff lint and formatting and mypy with explicit package bases passed. No private inputs, vectors or results are included.
