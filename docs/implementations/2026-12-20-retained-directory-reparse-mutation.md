# Retained directory reparse mutation characterization

- **Date:** 2026-12-20
- **Milestone / tracker IDs:** folder remediation; no tracker ID
- **Status:** partial; synthetic characterization
- **Commits:** pending

## What changed and why

Added a Windows test that walks and inspects a temporary empty directory with the existing native local-handle primitives, then uses a second handle to set a junction on that same directory. The test exercises the low-level primitives directly because the complete retained-directory traversal boundary is not on main. It uses only a generated local target and nonrecursive junction cleanup. The folder remediation plan calls for mutation and reparse evidence before the boundary can be accepted. No production code, iterator, guard, policy or specification changed.

## Observations and limits

In this test environment, setting the junction succeeded while the initially plain directory handle remained open. Explicitly re-inspecting that same handle then raised `UnsafeLocalFileError`. A subsequent native child open relative to the retained handle failed with Windows error 1921; the generated target file remained unchanged. The test itself performs the reinspection: it does not show that a production traversal rechecks a parent after mutation, nor does the failed open prove that all subsequent operations or other configurations fail safely.

The mutation, subsequent error and cleanup are observations on one local NTFS setup. The test expects these outcomes and may expose a portability or permission difference on another environment; do not weaken it or interpret a different result as safety. It does not establish behavior for nonempty directories, other reparse tags, racing filters, offline recall or arbitrary filesystems. The full directory boundary and folder scan/import, export and backfill guards remain unchanged.

## Verification

On Windows `10.0.26300.0` with a fixed NTFS system temporary drive, `uv run --offline pytest -q -rs tests/unit/test_local_directory_reparse_mutation.py tests/unit/test_local_handle.py tests/contracts/test_workflow_safety_guard.py` passed 28 tests. The synthetic junction target and source were created under `tmp_path`; no user data, driver installation or elevation was used. The test closes retained handles and removes the junction itself with nonrecursive `os.rmdir`.

`uv run --offline ruff format --check .`, `uv run --offline ruff check .`, and mypy on the new test for both Windows and `--platform linux` passed. The full suite and exact-head CI remain outstanding.

## Open issues / follow-ups

Determine the supported filesystem and filter model and design how a future traversal detects or handles mutation across operations. Test additional cases only with synthetic fixtures. This observation does not settle listing identity, retries, recall or safe integration.
