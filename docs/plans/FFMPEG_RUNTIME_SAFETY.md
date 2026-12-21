# FFmpeg runtime safety and delivery plan

## Threat model and scope

FaceIdentify is a single-user Windows desktop app. This work protects against substituted or
damaged downloads, malformed archives and redirects, accidental execution of unapproved tools,
PATH/current-directory DLL bait, interrupted installation, concurrent installers and ordinary
filesystem failures such as antivirus quarantine. A malicious process already running as the same
user and deliberately modifying the app, its state or runtime during use is outside this PR's threat
model; it can already read the library or modify the application. The app still must not inadvertently
contact an unapproved network location: an absolute path alone does not establish locality. This
privacy requirement is distinct from defending against an attacker racing path replacement.
Filesystem filters and deliberate concurrent tampering are not universally covered.

The owner confirmed on 2026-12-11 that system-tool opt-in may be deferred. The core order is bundled,
verified app-local generation, then pinned download. Do not search PATH or the current directory for
tools. The download is the documented network exception and never uploads private data. A
user-selected system binary, if built later, is user-trusted rather than authenticated and could make
its own network requests.

## Delivery units

- **#299a — core, existing PR #299:** bundled → app-local generation → pinned download; independent
  pins, pointer protocol, controlled execution, recovery, and the minimum packaging/CI adaptation
  needed to keep the PR buildable. Its merge gates include generated-map tests and all applicable
  existing installer build/CI checks, including any scratch installation those checks already require.
  Unsafe overrides and implicit system discovery remain closed.
- **#299b — installed-app verification:** build from merged main and test real model setup, lifecycle
  and hardware in a scratch profile, explicitly including offline use of the bundled FFmpeg, and
  measure generation disk growth. Fixes go through a separate reviewed PR. A broken or failing
  existing installer check cannot be deferred to #299b. The distribution licence gate is described
  in step 5 and is not a #299a merge gate unless an applicable existing check requires it.
- **#299c — system-tool opt-in:** separate follow-up, not a gate for #299a or #299b. Design explicit
  selection, local-only access, capability checks, staging and tests before enabling it. The existing
  owner-approved system option remains a future option; shipping the core without it is authorized.

## Ordered work and acceptance criteria

### 1. Preserve and reconcile the branch

First address the published head's backend coverage failure: identify its uncovered behavior, retain
the 100% gate and add meaningful coverage or verify that the revised implementation replaces that
behavior. The old result did not establish coverage for the revised code; the final candidate passed the
full gate before merge.

The pre-rebase stash remains as a backup, and dirty worktrees must be preserved. The rebased branch
was pushed, reviewed and merged. Record any new applicable spec conflict and follow the repository's conflict rules.

### 2. Core generations, integrity and recovery

> **Decision 2026-12-13:** The owner chose the verified implementation behavior for the recovery
> bullet below: qualifying successful-use paths attempt to clear the marker only for the
> still-selected app-local generation. Bundled tools do not clear it, and lock, generation-check
> or reset failures can leave it in place. An explicit retry starts a new episode only if its
> locked reset succeeds. This supersedes the unconditional wording below. See the
> [investigation](../implementations/2026-12-13-ffmpeg-repair-marker-investigation.md).

- Under the cross-process installer lock, verify the pinned archive SHA-256, stage it, verify every
  required executable and DLL against independent built-in file hashes, publish a unique generation,
  and atomically replace a bounded pointer containing only a 32-character lowercase hexadecimal
  generation ID. Resolve that ID only under the app-state generations directory; refuse separators,
  paths, extra bytes and invalid IDs. An adjacent mutable manifest is not a trust anchor.
- Reject archive entries with absolute, drive/device or traversal paths, links or special files,
  duplicate or case-colliding names, and unexpected executable/DLL entries. Enforce explicit
  compressed-download, per-entry and total extracted-byte limits while streaming, before exceeding
  them. Derive extraction limits from the measured pinned archive with documented headroom; test
  synthetic bombs and misleading metadata.
- Preserve the previous selection on failures and interruption. Never mutate or remove a published
  generation while it might be selected or running. Refuse unsafe legacy directories and reinstall
  from verified bytes if safe migration cannot be shown.
- Treat a missing, unreadable or quarantined required file as an unavailable/invalid generation; a
  hash mismatch is an integrity failure. Never execute either. Attempt recovery only by publishing a
  newly verified generation, preserving the old pointer until success. Allow at most **two automatic
  repair attempts per persistent failure episode**, coordinated across processes and restarts; after
  the cap, stop reinstalling and show that FFmpeg is unavailable, suggesting the user check security
  software and explicitly retry. An explicit user retry starts a new bounded episode; a successful
  verified use clears the failure state. A missing file alone does not prove antivirus caused it.
- During staging, retry a transient Windows sharing violation at most **twice after the first
  attempt**, with bounded backoff; other failures are not retried indiscriminately. Avoid repeating
  a download for a local staging retry. Tests cover the retry caps, persistence, concurrent calls,
  successful reset, explicit retry and the visible error without relying on actual antivirus.
- Test competing installers, interrupted staging and pointer publication, missing and tampered files,
  forged manifests, invalid pointers and malformed ZIPs. Run an old-generation child while another
  process publishes a new generation; show that the running child and a later old-path start work
  while new resolution selects the new generation.

### 3. Execute verified tools safely

Use absolute verified bundled or app-owned paths, a controlled working directory and a Windows DLL
search environment that prevents current-directory or PATH bait from winning. Test actual loader
behavior, including inherited environment and required FFmpeg DLLs; controlled cwd alone is not proof.

Evaluate the cheaper option first: hold deny-write/deny-delete handles on verified executables and
DLLs through process creation and empirically test parent-directory rename behavior and the period
after launch. Verify the parent handles' share flags still allow Windows to open and load the
executable and DLLs: a protection that prevents launch is not a solution. Use main's local-handle
utility only as needed and tested. If a concrete test shows this
does not meet the stated threats, choose the smallest justified additional protection; full
handle-relative traversal is not required solely to resist hostile same-user tampering. Define handle
ownership for probe, video decoding, device listing and camera capture, including failure and
cancellation. With system tools and overrides closed, apply the local-only check to the **actual
app-state root**, including redirected profiles, mapped drives and UNC roots, before opening its
runtime; refuse it if locality cannot be determined without unapproved network access. The bundled
installation path is likewise subject to the existing local-only rule. Do not add an unused external
system-path checker to #299a.

### 4. Downloads and pin rotation

The cached pinned archive measured **76,576,818 bytes (73.03 MiB)** on 2026-12-11, and its SHA-256
matched the recorded archive pin. Allow a **3,600-second total network deadline** and a **30-second
network stall timeout**, tested with synthetic transports. The total allows approximately 170 kbit/s
of average transfer for that archive before protocol overhead; it is not a guarantee for every slow
connection. These bound cooperative network operations, not blocked disk writes or an
unconditional end-to-end wall-clock time. A killable worker is not required. Bound downloaded bytes
and redirects; permit approved HTTPS hosts only, without credentials, nonstandard ports or environment
proxies. Reject unsafe redirects before contact. Test connection and HTTP errors, slow/stalled
streams, overflow, cancellation, cleanup and event-loop callers. Exercise the actual pinned download
manually during release/installer verification or in an explicitly scheduled check, not per-commit CI.

For each version rotation, record the official release page, archive URL, licence and archive SHA-256.
Where the vendor publishes a checksum, record its location and compare it to the archive before
deriving file pins. The reviewer checks the official release page, the published checksum when
available, and the recorded derivation. A checksum from the same vendor is corroboration, not an
independent signature; if none is published, record the trust-on-first-download limitation and
obtain an explicit source/trust decision before updating pins. Update both pin sets, limits, notices
and tests together. Never derive trusted pins from the adjacent runtime manifest.

### 5. Packaging, licensing and disk growth

**#299a merge gate:** adapt the manual installer, CI and Tauri resource mapping to the selected
generation without replacing a shared live directory. Test generated configuration and failure
cleanup, then run applicable existing installer build and CI checks, including any scratch-install
checks they require. The generated map passed its tests and the installer CI scratch check.
**#299b:** independently
verify the merged installer's bundled runtime offline in a scratch installation, together with the
real-model and lifecycle tests; do not use that later work to omit existing #299a checks.

**Distribution gate, not a separate #299a merge gate:** before a release or supplying an installer
artifact to others, inspect the actual pinned FFmpeg build, configuration, included codecs, licence,
source and notices against applicable LGPL/GPL obligations. Record evidence and distribution actions;
do not distribute if they cannot be established. The archive label alone is insufficient. Existing
repository licence checks still apply to #299a CI.

Retain generations for this PR. In #299b, measure bytes per generation and available disk, and record
observed update frequency; forecast annual growth as bytes per generation multiplied by updates per year.
Neither update rate nor a quota is established. If material, open a separately reviewed reclamation
task with a cross-process lifetime protocol; do not remove active generations or user data.

### 6. Definition of done, review and merge

- All scoped behavior and acceptance tests pass: pin checks, bounded safe extraction, local-only
  resolution, controlled loading, generation survival/recovery, download limits and packaging.
  Unsupported or unverified paths fail closed with useful errors. Record actual results and limits.
- Run applicable repository checks including the existing **100% backend coverage gate** and
  exact-head CI. Windows is the product and backend CI platform. Exercise Windows behavior on
  Windows; use platform-specific tests and coverage configuration only under existing policy.
  Never skip, exclude or weaken tests or coverage merely to pass. If required coverage or a
  platform cannot be exercised, block the PR and report it.
- Obtain an independent read-only review in a disposable worktree at the candidate head, covering
  the full diff and this threat model. **P0/P1 and exploitable in-scope security findings block
  merge.** Fix and retest P2 findings, or document impact and rationale and obtain the owner's
  acceptance of residual risk. Address P3/nits or document deferral. Post sanitized findings and
  responses on the PR.
- Budget **two independent review rounds**: initial review and re-review of material fixes. Never
  skip required re-review. If new material findings require a third round, pause and ask the owner
  whether to continue or change scope; do not merge with unresolved blockers. Record accepted risk,
  impact and owner decision in the PR and implementation entry; acceptance never bypasses rules or CI.
- Push with an explicit lease for the verified remote head, inspect all PR feedback and require
  passing checks on that exact head. Merge under the owner's existing authorization only after the
  gates hold. If code or base changes, repeat affected checks and required independent review.

> **Decision 2026-12-21:** The earlier read-only worktree method above is superseded by the current
> [branch review rules](../../.agents/rules/branches.md). This changes the review environment, not
> this plan's threat-model coverage, two independent rounds, P0/P1 blockers or other safety gates;
> remaining non-blocking findings require the owner's explicit acceptance under those rules.

## Installed-profile setup fix

The installed-profile check found that the webview recognition-mode request is blocked by a missing
CORS `PUT` method. Add the method for named origins, preserve authentication, independently review
and test it, then rebuild and retest the installed app before continuing section 1.

## After #299a: finish section 1

1. Complete #299b on merged main: scratch-profile real supported-model offline import and optional
   download, backend startup, upgrade, uninstall and data retention, plus real CPU and available GPU
   inference. Record actual provider/fallback and distinguish real from synthetic checks. Never
   overwrite the live library or distribute model weights. InsightFace buffalo_l weights remain
   non-commercial research only.
2. Before optional cleanup, inspect merged PR state, branch reachability, worktree status and
   private/untracked files. Remove only clean, safely verified merged worktrees/branches with no
   unique work; distinguish local tracking-ref pruning from remote deletion. Never traverse
   junctions into user data or retry the previously policy-blocked temporary-directory deletion.
3. Update the implementation record and status, report progress and risks, and let the owner decide
   whether to hand off at the section boundary. #299c remains a separately scheduled follow-up.

## Current status — 2026-12-12

PR #299 merged to main at `1416f32f` after independent review and a fresh follow-up on the
review fixes. All exact-head checks passed, including the full Windows backend 100% coverage gate
and the synthetic scratch installer job. The narrowed threat model excludes a hostile same-user
process; system-tool opt-in remains deferred. The publisher checksum corroborates the archive pin,
not an independent signature. See [the implementation record](../implementations/2026-12-10-system-ffmpeg.md).

The merged-main installer rebuilt locally. Its staged backend accepted the existing supported models
through offline import and produced face representations on DirectML and CPU without reported
fallback in scratch roots. This is not a scratch-profile NSIS lifecycle check or recognition
calibration. With the owner's scratch-only acceptance of the research terms, the staged backend
also downloaded and verified the supported models. The isolated install, upgrade, uninstall and
retention checks remain open. An isolated Windows-runner synthetic same-version update and uninstall-retention check exercises
those paths between two source revisions that share the same version. This is not a semantic-version
or real-GPU check.
[Section 1 verification](../implementations/2026-12-12-ffmpeg-section1-verification.md).
