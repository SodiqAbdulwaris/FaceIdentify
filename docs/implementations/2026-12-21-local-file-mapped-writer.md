# Preexisting mapped writer characterization

- **Date:** 2026-12-21
- **Milestone / tracker IDs:** folder remediation; no tracker ID
- **Status:** partial; synthetic characterization
- **Commits:** pending

## What changed and why

Added a synthetic Windows test of an existing writable file view when the experimental `open_local_file` reader attempts to open the same file. Previous ordinary write-open tests do not characterize a view created before the reader. This is evidence for the folder remediation plan's same-handle consumption work; no production code, iterator, guard, policy or specification changed.

## Observations and limits

On the tested local NTFS environment, a writable view remained writable after both its original file handle and mapping-object handle were closed. The reader failed to open the fixture with Windows sharing error 32 while the view remained mapped. After writing through and unmapping the view, the reader opened the file and read the changed bytes. Cleanup unmaps the view and closes any remaining handles, even on failure.

The test expects the observed sharing error. Another filesystem, filter, Windows build or mapping configuration may differ; this test does not establish behavior for mappings created after a reader, every kind of existing writer, recall or safe complete traversal. It does not exercise folder enumeration or claim a stable snapshot. [Microsoft documents](https://learn.microsoft.com/en-us/windows/win32/api/memoryapi/nf-memoryapi-unmapviewoffile) that a mapped view can keep a corresponding file open after the file handle is closed; the particular reader outcome is the fixture observation, not a general platform guarantee.

The current `directory_names` decoder and experimental iterator return names, not listed file identities. Microsoft's [directory record documentation](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/ntifs/ns-ntifs-_file_id_both_dir_information) says its 64-bit file IDs may be reused or change over time. [Handle information](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/ns-fileapi-by_handle_file_information) notes the 64-bit identifier is not guaranteed unique on ReFS; the 128-bit handle form and volume serial are documented for comparing two open handles. This review does not establish a universal comparison between listing and handle ID formats, prove identity across replacement or select a folder contract.

## Verification

On Windows `10.0.26300.0` with a fixed NTFS system temporary drive, `uv run --offline pytest -q -rs tests/unit/test_local_file_mapped_writer.py tests/unit/test_local_handle.py tests/contracts/test_workflow_safety_guard.py` passed 28 tests with no skips. All bytes and paths were generated in `tmp_path`; no user data or elevation was used.

`uv run --offline ruff format --check .`, `uv run --offline ruff check .`, and mypy for the new test on Windows and with `--platform linux` passed. The full test suite and exact-head CI remain outstanding.

## Open issues / follow-ups

Determine listing identity and mutation semantics and supported filesystem/filter assumptions before folder integration. Further verify consumption across relevant writer and mapping lifecycles with synthetic fixtures; maintain all folder, export and backfill guards.
