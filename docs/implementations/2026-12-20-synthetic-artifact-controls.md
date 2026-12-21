# Synthetic artifact controls

- **Date:** 2026-12-20
- **Issue:** #183; release blocker remains open
- **Status:** limited ZIP experiment, not a release inspection

`python scripts/synthetic_artifact_controls.py` creates all fixtures in memory. A ZIP containing
generated root and nested path canaries produced both paths; a clean ZIP produced neither. The
depth, declared uncompressed byte and entry limits, an altered encrypted flag, malformed root and
malformed nested ZIP each returned inconclusive. The altered flag is a synthetic metadata control,
not a test using a real encrypted archive. Python 3.14 ran the script and `py_compile` successfully.
Ruff was unavailable in this worktree; it was not run.

The initial CI static job failed at Ruff formatting on a wrapped assertion. After formatting it,
Ruff 0.16.8 also found import order and compound-assertion lint issues; those were fixed. The full
repository Ruff format and lint checks then passed locally using the pinned version. See the PR's
current-head checks for the CI rerun and mypy result.

An additional local control used 7-Zip 26.04 to create a password-protected ZIP containing only
generated text in a new temporary directory. Python's ZIP reader reported the encryption flag and
the prototype returned inconclusive. This was a manual, single-format control, not an automated test
of all encryption methods. The generated temporary files were retained.

In a separate generated ZIP control, 7-Zip 26.04 `l -slt` listed `inner.zip` in the outer archive
but did not list the inner canary. Listing the separately written inner ZIP did show the canary.
This demonstrates that this outer listing alone does not inventory nested ZIP contents; it says
nothing about NSIS or PyInstaller coverage. The synthetic files were retained. An attempt to resolve
PyInstaller 6.22.3 with `uvx --offline` failed because its registry package was unavailable to the
offline resolver; no PyInstaller fixture was built or inspected.

The prototype only follows names ending in `.zip`, checks a generated name rather than content,
and trusts ZIP metadata for its byte budget. It has no isolation, timeout, robust decompression-bomb
protection, automated real encrypted archive test, NSIS or PyInstaller reader, or renamed-container detection.
Do not use it on a release artifact or untrusted input. It demonstrates a small control pattern,
not complete payload coverage or absence of dataset material. Tool selection and controls for the
actual formats remain open, as do LFW permission and CelebA image rights. No dataset, private data,
installer, model, database or index was accessed. No product or security policy changed.

## Review follow-up

The ZIP flag is only metadata and the byte budget trusts declared sizes. Explicit limit cases now
use a dedicated exception; unexpected `ValueError`, `OSError` and `RuntimeError` are no longer
converted to inconclusive. Malformed ZIP, EOF and unsupported compression remain explicit incomplete
cases. The script remains synthetic-only and does not establish safe handling of untrusted archives.
