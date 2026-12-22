# Local file substitution and retained-handle characterization

- **Date:** 2026-12-20
- **Milestone / tracker IDs:** folder remediation; no tracker ID
- **Status:** partial; synthetic characterization
- **Commits:** PR #350 commits (draft; see PR history)

## What changed and why

Added synthetic Windows tests of the existing experimental `open_local_file` primitive. They characterize leaf substitutions just before the native open, ordinary write and rename attempts while a stream is retained, and a parent attribute change after inspection. The folder remediation plan requires race and consumed-byte evidence before future folder integration. No production code, iterator, guard, policy or spec changed.

## Observations and limits

- Replacing a leaf with a real temporary file symlink immediately before its open was refused; no stream was yielded and the synthetic target remained unchanged. The test skips that case if creating a symlink is unavailable; it ran and passed locally.
- Replacing the leaf with another plain file at that same point resulted in the replacement's bytes being read. This characterizes a name-based observation followed by an open; the test does not invoke directory enumeration. It shows no binding to an earlier observation, and does not decide what a future folder workflow should require.
- Reading a retained stream before and after ordinary write-open and rename attempts produced the original fixture bytes; both attempts were refused. This does not test already-open writers, memory mappings, all access modes or other filesystems.
- A benign `HIDDEN` attribute was set on a temporary parent directory after its inspection and observed on the same retained handle before opening its child. The child was read and the original attributes restored. This does not show that an unsafe attribute or reparse point can be set, or that the retained handle can be redirected.

These results are limited to the tested environment. They do not establish a safe complete traversal boundary, no recall, or behavior under arbitrary filters or concurrent mutation. Folder scan/import, export and backfill remain guarded. The future listing identity and retry contract and supported filter model remain open; no decision is required to run these tests.

The substitution and attribute tests monkeypatch the private `_open` and `_plain` helpers to place changes at specific points in the current walk. They depend on the helpers' signatures, their call order, and the use of `exclusive_write` for the leaf. The tests assert that the injected actions occur, but a refactor can require the hooks to be redesigned; they do not simulate arbitrary concurrent scheduling. The observed rename, sharing and attribute behavior is specific to the tested Windows/NTFS setup and may differ with filesystem, permissions, filters or Windows version. Creating a symlink can require privileges or developer-mode support; the symlink case skips only specific Windows permission or unsupported-operation errors. Other setup errors fail; a skip is not evidence of refusal.

## Verification

On Windows version `10.0.26300.0`, `uv run --offline pytest -q -rs tests/unit/test_local_file_substitution.py tests/unit/test_local_handle_attribute_race.py tests/unit/test_local_handle.py tests/contracts/test_workflow_safety_guard.py` passed 31 tests with no skips. The system temporary drive reported fixed NTFS; the installed filter stack was not inspected. The tests use temporary generated data only.

`uv run --offline ruff format --check .` and `uv run --offline ruff check .` passed. `uv run --offline mypy tests/unit/test_local_file_substitution.py tests/unit/test_local_handle_attribute_race.py` and the same command with `--platform linux` passed. The full test suite was not run locally; exact-head CI remains necessary.

After the documentation clarification, `uv run --offline pytest -q -rs tests/unit/test_local_file_substitution.py tests/unit/test_local_handle_attribute_race.py` passed 4 tests with no skips, and `git diff --check` passed.

## Open issues / follow-ups

Determine whether a future folder contract requires binding the opened object to a listed identity and how it handles mutation. Investigate unsafe attribute and reparse changes using isolated synthetic fixtures and establish supported filesystem and filter assumptions. Full directory enumeration, consumed-byte verification and reviewed workflow integration remain separate work.
