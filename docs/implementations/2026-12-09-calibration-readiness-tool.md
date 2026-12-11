# Calibration readiness diagnostic — 2026-12-09

Independent review identified that a later split must invalidate a prior confirmation even if the face is later returned to the same identity, and that one observation can have representations in multiple spaces. The audit checks splits before comparing identity IDs and counts distinct observations while retaining per-space vectors, with synthetic regression cases.

Equal-timestamp correction, split and merge evidence is treated conservatively because random evidence IDs do not establish causal order. Synthetic tests cover ambiguous equal-time records.

Added a local read-only library audit for explicit current correction evidence, source-file digest verification and aggregate readiness counts. Optional pairwise evaluation uses the identity/photo-disjoint helper. The audit excludes stale and unverified evidence; it does not verify session independence or perform calibration. Local library paths and results remain private.

Four synthetic readiness tests passed, covering source hashes, stale evidence and merge lineage. Scoped Ruff lint and formatting and mypy with explicit package bases passed. Independent representative data and separate search and attachment validation remain necessary.

Run `uv run python -m evaluation.face_calibration_readiness --library 'C:/absolute/library/path'` with the example replaced by the absolute path to a local library, after closing FaceIdentify. The optional `--threshold` measures a raw cosine point and never promotes it.

Fresh independent review found that the library database path can contact a network before it is verified as local. The database connection is now explicitly closed, with a synthetic test; safe race-resistant local-only opening is still required before this diagnostic can be merged or run on untrusted paths.

Preflight checks now reject roots and database paths that the current local-path checker cannot verify before `resolve()` or `sqlite3.connect()`, with a synthetic rejection test. These name-based checks can still race with a junction swap, so they do not prove that no network contact is possible. Retained no-follow handles and an independent race test remain required before merge.

Independent path-safety review confirmed that name-based local checks do not prevent ancestor or sidecar swaps before SQLite opens files. SQLite can open WAL and shared-memory sidecars itself; opening a supposedly immutable database would omit uncheckpointed data. A safe design needs pinned no-follow local handles and a coherent snapshot or a SQLite VFS enforcing the same rule for every open. A conservative closed-library mode may refuse WAL, but must still prove sidecar and ancestor races cannot cause remote contact. This is not implemented or verified; keep the diagnostic unmerged until tests establish the no-network-contact guarantee.

The audit also reopens referenced image artifacts with the existing open_local helper, whose documented name-check/open race can contact a swapped remote target before it rejects the handle. A diagnostic-wide no-network test must cover those artifact reads as well as the database and sidecars.

A Windows synthetic test now rejects a direct UNC library root before the directory-entry helper or SQLite is invoked. Ten focused tests pass. This proves only that direct case; mapped drives, swapped links, SQLite sidecars and photo artifact reads remain unresolved.

A separate, unintegrated Windows handle-walking prototype opens components without following reparse points and keeps their handles alive. Seven synthetic tests pass, including direct UNC and drive-alias refusal, no-follow flags, a simulated reparse point, and sharing conflicts with a live SQLite writer. Ruff and Windows and Linux mypy checks pass. This is preliminary evidence for the primitive only: it does not secure the diagnostic, prove all races or establish a coherent database snapshot. Independent security review and a decision on the audit's operating restrictions are still required.

Preliminary independent review found that opens also needed the Windows no-recall option and that sidecar names must be restricted to single components. The prototype now requests no-recall and rejects unsafe sidecar names; 14 synthetic tests pass. This does not prove behavior with filesystem filters or real offline files. An unrelated process can create a sidecar after an absence check; the held database handle blocks ordinary SQLite writers but is not an atomic snapshot against arbitrary concurrent modification. Real junction and replacement-race tests, failure-path handle-leak tests, and review of the integrated design remain outstanding.

Additional synthetic tests exercised a real local directory symlink and confirmed handle release after a caller exception and a validation failure; 17 prototype tests now pass. Junction replacement races, other failure paths, and actual recall/filter behavior remain untested.

A further synthetic test attempts to rename an already-open parent while walking its child and observes that Windows denies the replacement; 18 tests now pass. This is one controlled interleaving, not exhaustive junction-race or filesystem-filter coverage.

The reviewer confirmed the no-recall and sidecar-name corrections without finding another concrete defect in those changes. Two additional synthetic tests inject stream-conversion failures and check that handles are released; 20 tests pass. The review did not run tests, and the unresolved snapshot and filesystem limits above still apply.

The owner approved the restricted audit: Windows only, absolute local paths without links, with FaceIdentify closed throughout, and no WAL, SHM or journal sidecars. The in-progress implementation captures at most 128 MiB of database bytes through the guarded handle, keeps that handle for the audit, and deserializes a private in-memory copy; the source is unchanged. Memory use can be several times the database size. Referenced photo paths use the same guarded reader. The snapshot and photo hashes are point-in-time checks, not proof against arbitrary unrelated concurrent changes. SQLite and filesystem corner cases still need independent review and further tests; do not merge yet.

Forty-five Windows synthetic tests pass across the audit and native reader. These include sidecars, real local links, UNC and mapped-drive refusal before file opening, an open SQLite writer, an unchanged checkpointed WAL-mode source, several SQLite page sizes, denied ATTACH and extension loading, and input size limits. No real network target or user library was accessed. On non-Windows platforms, the production reader refuses access; the audit's domain-logic tests use synthetic local I/O substitutes there. Full review, exact-head CI and the filesystem-filter and concurrent-sidecar limits remain outstanding.
