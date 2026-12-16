# Experimental directory handle enumeration

- **Date:** 2026-12-14
- **Milestone / tracker IDs:** folder remediation; no tracker ID
- **Status:** partial; isolated enumeration primitive
- **Commits:** pending

## What changed and why

Added an experimental Windows iterator that calls `GetFileInformationByHandleEx` on a caller-owned directory handle, restarts enumeration on the first call, continues through subsequent buffers and decodes names using the existing bounded parser. It propagates errors other than end-of-directory. It has no route or production caller. The caller must ensure exclusive use of the handle during enumeration, verify the handle and open each child safely.

## Decisions

The iterator does not establish that a handle is local, prevent filters contacting remote services, provide a snapshot, open children or publish output. It may yield names before a later error; a caller that requires a complete listing must discard partial results on failure. No guard, product behavior or specification changed. These unresolved boundaries must be addressed before the feature can be enabled.

On 2026-12-16 the owner requested that the iterator remain unwired and its docstring clarify
caller responsibilities for exclusive use, partial results, handle validation and safe child opens.
This changes documentation only; it does not add a production caller or supply those guarantees.

## Verification

Synthetic temporary files exercise multiple native buffers, restart on a retained handle, invalid-handle errors, handle retention and unsupported-platform refusal. `uv run coverage run --source=backend.infrastructure.storage.directory_enumeration -m pytest -q tests/unit/test_directory_enumeration.py tests/unit/test_directory_records.py tests/contracts/test_workflow_safety_guard.py` passed 19 tests; the new module had 100% statement and branch coverage. Focused Ruff lint and format checks and `uv run mypy` passed. An initial lint run flagged an overly broad exception assertion; it was corrected. No real user data was used.

Follow-up synthetic checks cover an empty directory and propagation of an access error both before and after a returned batch. The same three focused test modules passed 22 tests, and Ruff lint and format checks passed.

Linux CI type checking found that Windows-only `ctypes` attributes in the tests were not available in Linux type stubs. The tests now bind the Windows-only API through a typed dynamic module reference; the Windows test cases and assertions remain unchanged. The 22 focused tests, focused Ruff check and `uv run --offline mypy --platform linux` (396 files) passed locally. Full exact-head CI remains required.

## Open issues / follow-ups

Review native enumeration, establish a supported filesystem and filter model, and implement and test safe retained-handle traversal and child opens. Enumeration can observe concurrent mutation and is not a snapshot. Safe export publication and end-to-end guarded workflows remain separate work.
