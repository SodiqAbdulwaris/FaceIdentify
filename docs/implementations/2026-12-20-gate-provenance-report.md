# Assisted gate provenance reporting

- **Date:** 2026-12-20
- **Milestone / tracker IDs:** #181; evaluation follow-up for #294 and #295
- **Status:** partial; assisted-gate report correction

## What changed

Partial and final assisted-gate reports distinguish a manifest's declaration from evidence
the gate checked. For a verified-kind manifest it checks the declared version against 1 and 2,
the `people` mapping and per-entry photo digests at preflight; it does not validate the complete
manifest schema. The report no longer claims that the gate established human review or a
particular exporter. It warns that later reads may see different bytes. Ordinary manifests no
longer default to an assumed Commons source; any provenance record is described as a supplied
claim. The annotation-mismatch description no longer asserts who selected the face. Existing
report keys remain; their text changes, and partial reports now include the same label caveat.
The relevant learning guides describe the limits.

## Why and decisions

PR #330 recorded that the gate treats a caller-provided manifest header as proof of review and
exporter identity. A matching photo digest cannot substantiate either claim, nor bind later reads
to those bytes. The evaluation specification requires provenance and uncertainty to be recorded.
This correction does not authenticate review records or change input eligibility, recognition
policy, labels, face selection or workflow guards.

## Verification

- `uv run pytest -q tests/unit/test_assisted_gate.py`: 61 passed. Synthetic fake gate operations
  exercise partial and final report writing for a self-declared verified manifest and ordinary
  manifests with and without a provenance record; no inference or real photographs were used.
- The first PR head failed CI Ruff lint on a long docstring line introduced after the local lint
  run. After wrapping it, `uv run ruff format --check .` (427 files) and `uv run ruff check .`
  passed on the corrected source; the focused 61-test suite also passed again.
- A subsequent advisory inspection identified an overstatement that the complete schema was
  checked. The report, guide and synthetic assertions were narrowed to the checks performed.
  Afterward, Ruff format and lint, both mypy platform checks and all 61 focused tests passed.
  That advisory was not a qualifying independent review and ran no tests.
- Another non-qualifying advisory noted that the report title alone could imply verified labels.
  The title now identifies only the input's declared manifest kind; synthetic checks assert it
  in both partial and final reports.
- `uv run mypy` and `uv run mypy --platform linux`: passed (397 source files each).
- Full suite and real-model evaluation were not run locally; CI and owner review remain required.

## Open issues / follow-ups

The separate operating-point report also interprets a verified-kind header as verified labels;
this change does not correct that report. Assisted-gate geometry supplied by unverified inputs,
photo replacement after preflight, and workflow selection for multi-face images remain unresolved
(PR #330). The label-review exporter and genuine human review are not authenticated by the gate.
No conclusion about real recognition accuracy or calibration follows from synthetic tests. Issues
#181, #294 and #295 remain open; real independent session-separated evaluation needs the owner.
