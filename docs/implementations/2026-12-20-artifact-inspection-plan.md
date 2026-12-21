# Release artifact inspection plan

- **Date:** 2026-12-20
- **Milestone / tracker IDs:** M8 release planning; artifact inspection is separate from #183
- **Status:** partial (plan only; no fixture or artifact inspection performed)
- **Commits:** PR #346: `docs: plan release artifact inspection`; review follow-up

Added a synthetic-only validation and candidate-inspection sequence to the M8 plan. It separates
tool coverage and observed inventory from the unresolved dataset rights questions. The existing
installer workflow inspects the shell executable for an update comparison; it does not establish
complete installer payload coverage. The build script and PyInstaller spec describe intended inputs,
not evidence of the final artifact's contents.

## Verification

Read the installer workflow, build script, Tauri bundle configuration, PyInstaller spec and existing
licensing audit. No dataset, private material or release artifact was accessed; no tool was validated,
no fixture or inspection test was run, and no product, spec or security policy changed. CI checks
are tracked separately on the PR; they do not establish inspection coverage.

## Open issues / follow-up

Exact-candidate inspection and nested-format coverage remain open. LFW permission and CelebA
image-rights clearance remain separate open questions under #183.
