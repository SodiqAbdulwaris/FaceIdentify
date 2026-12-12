# Continuation sections

The owner asked on 2026-12-11 to work through the remaining tasks in sections and hand off to a
new session at section boundaries. The order below is a working sequence, not a claim that any
unfinished work has been verified.

## 1. FFmpeg and installer reliability — in progress

- Finish PR #299 for bundled/app-local/download runtime safety, with independent review and
  exact-head CI. Packaging changes required to keep the build working remain part of that PR.
- Defer explicitly enabled system tools to a separate follow-up; implicit discovery stays disabled.
  Follow [the safety plan](FFMPEG_RUNTIME_SAFETY.md).
- Build and test the merged installer in a scratch profile: real offline model import and optional
  download, startup, upgrade, uninstall and data retention, and real CPU and GPU inference.
- Inspect merged branches and worktrees for safe cleanup; retain dirty worktrees and private data.

## 2. Recognition validation and safe import/export

- Issue #295: independent identity review, disjoint holdouts and real imports; measure automatic
  attachments and unknown-person matches separately on CPU and GPU. Keep uncalibrated warnings.
- Complete guarded folder scanning/import, face selection and export, readable collision-safe names,
  and automatic backfill after their path-safety and recognition-policy dependencies are resolved.
- Defer issue #294 false-face and animal-face filtering unless it becomes problematic.

## 3. Camera and performance

- Recheck installed-app camera preview and camera search, profile lag, then optimize the bottleneck.
- Show the actual execution device and fallback state, with clear switching behavior.

## 4. Review experience and accessibility

- Begin UI changes with Penpot wireframes; simplify Review, bulk selection and conflict inbox.
- Model download progress is in progress: byte counts and a separate verification/install stage
  are described in [the implementation entry](../implementations/2026-12-12-model-download-progress.md).
  Independent review, CI and installed-app verification remain open.
- Check keyboard access and accessibility, preserving correction and review workflows.
- Recheck search and camera-search thumbnails against the current application.

## 5. Network access and release readiness

- Resolve PR #293 and issue #174 with bounded reads, UI and real-share testing.
- Address multi-face review #181, dataset licensing #183 and the PDF-search decision #176.
- Review public-release licensing, signing and dependencies. InsightFace buffalo_l weights are
  non-commercial research only; LFW permissions remain unresolved.

At the end of section 1, report verified outcomes and remaining risks and let the owner decide
whether to hand off. Keep photos, biometric data, databases, indexes, weights and private results
local, and never remove a worktree with uncommitted changes.
