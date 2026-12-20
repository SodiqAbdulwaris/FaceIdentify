# Release artifact inspection plan

- **Date:** 2026-12-20
- **Issue:** #183; open release blocker
- **Status:** proposal only; no inspection performed

Added a synthetic-only validation and candidate-inspection sequence to the M8 plan. It separates
tool coverage and observed inventory from the unresolved dataset rights questions. The existing
installer workflow inspects the shell executable for an update comparison; it does not establish
complete installer payload coverage. The build script and PyInstaller spec describe intended inputs,
not evidence of the final artifact's contents.

Read the installer workflow, build script, Tauri bundle configuration, PyInstaller spec and existing
licensing audit. No dataset, private material or release artifact was accessed; no tool was validated,
no test was run, and no product, spec or security policy changed. Exact-candidate inspection, nested
format coverage, LFW permission and CelebA image-rights clearance remain open.
