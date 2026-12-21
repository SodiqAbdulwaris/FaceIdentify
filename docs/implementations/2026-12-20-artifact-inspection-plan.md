# Release artifact inspection plan

- **Date:** 2026-12-20
- **Milestone / tracker IDs:** M8 release planning; issue #183
- **Status:** partial (plan only; no fixture or artifact inspection performed)
- **Commits:** PR #346: `docs: plan release artifact inspection`; review follow-up

## What changed

Added a synthetic-only validation and candidate-inspection sequence to the M8 plan. It separates
tool coverage and observed inventory from the unresolved dataset rights questions.
An inspection can contribute evidence toward #183's artifact condition only within its verified
coverage; it does not resolve dataset permissions or prove absence beyond that coverage.

## Why

The existing installer workflow inspects the shell executable for an update comparison; it does not establish
complete installer payload coverage. The build script and PyInstaller spec describe intended inputs,
not evidence of the final artifact's contents.

## Decisions

The plan is a proposal, not an owner decision or a completed inspection. Generic archive fixtures
cannot establish NSIS or PyInstaller coverage; those formats require representative controls.

## Verification

Read the installer workflow, build script, Tauri bundle configuration, PyInstaller spec and existing
licensing audit. No dataset, private material or release artifact was accessed; no tool was validated,
no fixture or inspection test was run, and no product, spec or security policy changed. CI checks
are tracked separately on the PR; they do not establish inspection coverage.

## Open issues / follow-up

Exact-candidate inspection and nested-format coverage remain open. LFW permission and CelebA
image-rights clearance remain separate open questions under #183.
