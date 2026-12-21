# Retained directory reparse mutation characterization

- **Date:** 2026-12-20
- **Milestone / tracker IDs:** folder remediation; no tracker ID
- **Status:** partial; synthetic characterization
- **Commits:** PR #352: `test(storage): characterize retained junction mutation`, `test(storage): bound junction test assumptions`, `test(storage): verify retained parent before mutation`

## What changed and why

Added a Windows test that walks and inspects a temporary empty directory with the existing native local-handle primitives, then uses a second handle to set a junction on that same directory. The test exercises the low-level primitives directly because the complete retained-directory traversal boundary is not on main. It uses only a generated local target and nonrecursive junction cleanup. The folder remediation plan calls for mutation and reparse evidence before the boundary can be accepted. No production code, iterator, guard, policy or specification changed.

## Observations and limits

In this test environment, setting the junction succeeded while the initially plain directory handle remained open. Explicitly re-inspecting that same handle then raised `UnsafeLocalFileError`. A subsequent native child open relative to the retained handle failed with Windows error 1921; the generated target file remained unchanged. The test itself performs the reinspection: it does not show that a production traversal rechecks a parent after mutation, nor does the failed open prove that all subsequent operations or other configurations fail safely.

The mutation, subsequent error and cleanup are observations on one local NTFS setup. A separate temporary junction capability probe now skips the test only for specific unsupported-operation or permission errors before the retained-handle experiment begins. Unexpected probe errors fail. A positive control first opens and inspects a temporary child using the same retained parent, then removes it before mutation. After a successful probe, mutation or reinspection failures still fail the test; the relative child open must fail with a Windows error, which is recorded by pytest. The exact error 1921 was observed locally, not established as a universal Windows contract. An open that succeeds is a test failure. These checks do not establish behavior for nonempty directories, other reparse tags, racing filters, offline recall or arbitrary filesystems. The full directory boundary and folder scan/import, export and backfill guards remain unchanged.

## Verification

On Windows `10.0.26300.0` with a fixed NTFS system temporary drive, `uv run --offline pytest -q -rs tests/unit/test_local_directory_reparse_mutation.py tests/unit/test_local_handle.py tests/contracts/test_workflow_safety_guard.py` passed 28 tests. The synthetic junction target and source were created under `tmp_path`; no user data, driver installation or elevation was used. The test closes retained handles and removes the junction itself with nonrecursive `os.rmdir`.

The capability probe, positive control and platform-specific error handling were added after review. The focused suite was rerun on the same NTFS host: 28 passed with no skips. A separate one-test JUnit run recorded error 1921. Focused Ruff and both Windows- and Linux-targeted mypy checks passed. Initial Ruff and Linux mypy checks found assertion formatting and platform typing errors; both were corrected before the final run. The capability-unavailable skip was not exercised locally. The full suite and exact-head CI remain outstanding.

## Open issues / follow-ups

Determine the supported filesystem and filter model and design how a future traversal detects or handles mutation across operations. Test additional cases only with synthetic fixtures. This observation does not settle listing identity, retries, recall or safe integration.
