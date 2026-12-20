# Experimental retained local directory opens

- **Date:** 2026-12-20
- **Milestone / tracker IDs:** folder remediation; no tracker ID
- **Status:** partial; isolated experimental primitive
- **Commits:** pending

## What changed and why

Added experimental contexts for retaining a local directory walk and opening a single child directory relative to a retained parent. Names are checked before opening, and each opened handle is inspected before it is returned. These contexts do not invoke the experimental directory iterator and have no workflow caller. The folder remediation plan calls for a retained no-follow boundary before the guarded workflows can be enabled.

## Decisions

The parent of a child open must be a live, previously verified retained directory handle; the integer handle itself does not prove locality. A caller must keep parent contexts open while using children. The local-volume check and existing native primitives are experimental and do not establish behavior under arbitrary filesystem filters or recall. Enumeration, safe file reads from listed names, snapshot completeness, output publication and workflow contracts remain separate work. No spec, network policy or workflow guard changed.

## Verification

On Windows, `uv run --offline coverage run --branch --source=backend.infrastructure.storage.local_handle -m pytest -q tests/unit/test_local_directory_handle.py tests/unit/test_local_handle.py tests/contracts/test_workflow_safety_guard.py` passed 48 tests. This includes a real temporary directory symlink, simulated remote and alias mappings refused before an open, replacement before opening a child, rename attempts while handles are held, inspection failures and cleanup. The module coverage report showed 100% statement and branch coverage for this selection; this is not proof of boundary safety. No real user media or library data was used.

`uv run --offline ruff format --check .` and `uv run --offline ruff check .` passed. `uv run --offline mypy` and `uv run --offline mypy --platform linux` both passed for 398 source files. The full test suite was not run locally; exact-head CI remains necessary.

## Open issues / follow-ups

Review and validate the complete boundary, including enumeration-time mutation, actual file consumption, supported filesystems and filters, and recall. Synthetic fixtures cannot establish safety for arbitrary filters. Keep folder scan/import, export and backfill guarded.
