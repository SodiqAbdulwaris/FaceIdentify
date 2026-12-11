# Packaged installer and library recovery

- **Date:** 2026-12-11
- **Milestone / tracker IDs:** M8, TST-078, TST-079
- **Status:** In progress; review and exact-head CI pending.

## What changed

The ordinary `npm run tauri build` now runs the existing complete installer builder, which freezes the backend and bundles FFmpeg. Unbundled developer builds still go directly to Tauri; unsupported bundled options fail rather than silently produce an incomplete package. Installer CI exercises the ordinary command. The library error screen offers a folder picker when the backend reports a development/real profile mismatch; it does not move the existing library and requires a restart. Startup can already have performed migrations or recovery before a mismatch is reported.

## Why and decisions

The base Tauri configuration lacks the backend and FFmpeg resources, while the separate installer configuration supplies them. This explains an incomplete installer produced by the ordinary command but does not establish the exact cause of every reported backend error. Library profile separation remains enforced; no data is converted or moved. The multi-step work is recorded in the M8 plan.

## Verification

A complete NSIS installer was produced by the ordinary command. Its staged backend and FFmpeg files were tested with a synthetic scratch library: readiness, synthetic image processing and video import passed; the default provider report listed DirectML then CPU and the forced CPU report selected CPU. This tested staged resources, not an installed copy or a real model. The recovery screen and command dispatch have targeted tests. Full CI, clean-machine installation and the user's original library remain unverified.

## Follow-ups

Review the change independently and rerun CI on the final commit. User-facing setup model download is a separate worktree. Keep the existing library and state untouched.

Independent review found that direct Tauri CLI builds could still bundle an incomplete installer, and that an environment override can supersede a chosen library. The base configuration now disables bundling; only the complete installer configuration enables it. The recovery message explains the override. These follow-up changes need re-review and fresh CI.
