# FFmpeg runtime safety

## Goal and constraints

Resolve tools in the owner's requested order: bundled, verified app-local, then a pinned download. System tools are available only through explicit opt-in and absolute verified-local paths. Do not search PATH or the current directory. Downloading the pinned archive on demand is the owner's documented exception to offline operation; it must not transmit media or biometric data.

## Ordered work

1. Publish each archive-verified app-local installation as a unique generation under the local state root. Under the cross-process installation lock, stage files, verify the pinned archive and extracted contents, then atomically publish a strictly validated pointer. Never mutate or remove a published generation while another process may have selected it. If publication fails, the previous pointer remains usable. Do not migrate a legacy fixed-path runtime by following pathnames or links; install from a pinned archive if its bytes cannot be copied safely.
2. Verify generation contents against trusted digests derived independently from the pinned archive, not only a mutable manifest stored beside the tools. The selected executable and DLLs must remain the verified generation through process creation and use. Avoid a path-only verification cache that accepts subsequently replaced bytes.
3. Adapt packaging and the manual installer to the same installation protocol. Provide a separate build-only verified staging path or generated Tauri resource map. Verify an actual installer build and scratch installation, including offline behavior with a bundled pair.
4. Implement explicitly enabled system tools only after native, retained, handle-relative traversal can prove every source is local and is not a link or offline placeholder. Copy the selected executable pair and required DLLs through safe handles to an app-owned generation before capability checks and execution. Use a safe working directory and DLL search environment. A verified-local system executable is user-trusted, not authenticated, and may itself make network requests. Until this boundary exists, fail closed and do not enable the dormant `shutil.which` discovery.
5. Restrict download redirects and network sources, enforce a cancellable total download deadline, verify archive size and SHA-256, and leave previous generations untouched after timeout, failure or interruption. Redirect allowlisting is partially implemented; the current synchronous reader does not yet prove a hard deadline.

## Required evidence

- Separate processes: one resolves and starts an old generation while another publishes a replacement; both the running child and a subsequent start of the old selected path continue to work, while new resolution finds the new generation.
- Competing installers and interrupted staging or pointer publication retain a usable prior generation. Test both successful and failed publication without removing active generations.
- Refuse mapped drives, UNC paths, current-directory bait, device paths, junction and DLL-link swaps before unsafe opens or execution; test a real local link as well as controlled race interleavings. Exercise system opt-in and capability failures.
- Verify malformed redirects, unsupported hosts, oversized and slow downloads, extraction duplication, archive mismatch and contents tampering. Exercise the actual pinned download where permitted without exposing user files.
- Run the packaged installer check, focused and full checks, exact-head CI and a fresh independent read-only review. Review findings or missing evidence block merge.

## Current status

The branch has partial redirect and cross-process installer-lock fixes. Runtime readers can still race replacement, system paths are not safely verified, the deadline is not hard, and an adjacent manifest is not independent authentication. The PR is not ready to merge.
