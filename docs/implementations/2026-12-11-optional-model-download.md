# Optional model download during setup

- **Date:** 2026-12-11
- **Milestone / tracker IDs:** M8, SEC-005
- **Status:** In progress; independent review and exact-head CI pending.

## What changed

Setup offers an explicit download of the supported InsightFace archive in addition to offline import of the same verified files. It shows the research-only restriction and requires affirmative confirmation. The backend downloads only the pinned HTTPS release, rejects insecure redirects, bounds transfer time and bytes, checks the recorded archive digest and checks each model using the existing installer before publication. It does not transmit library data. Normal use and local import remain offline. The recognition-mode choice and model compatibility policy are unchanged.

## Decisions

The owner approved an exception to the earlier no-model-download decision and chose supported files first for local import. InsightFace states its pretrained models are available for non-commercial research, including automatic downloads; see https://github.com/deepinsight/insightface/blob/master/README.md and https://github.com/deepinsight/insightface/tree/master/model_zoo. This does not establish rights for personal non-research use or a public/commercial release. The API and M8 plan record the exception.

## Verification

Synthetic API tests cover explicit confirmation, valid fixture archive and checksums, rejected corrupt and short data, transfer failures, size/time limits, HTTPS redirect handling and concurrent requests; no real model weights are in tests. Setup-screen tests cover consent and offline import. A real archive download, interrupted live download, installed-app setup and independent review remain unverified.

## Follow-ups

Review network boundary, model license and failure handling independently; rerun exact-head CI. An arbitrary model import requires its own representation-space and compatibility design. Security issues on PRs #299 and #300 are separate.

Independent review found that a blocking read did not enforce a total timeout and that shutdown during a download needed lifecycle coordination. A work-in-progress revision promotes HTTPX to a runtime dependency for cancellable HTTPS and tracks model operations through backend shutdown. This revision requires new lifecycle tests, independent review and fresh CI; it is not yet complete.

The async replacement uses HTTPX with a total transfer deadline and explicitly validated redirects. A HEAD-only check reached the official release redirect and asset, whose reported size matched the pinned archive; it did not download the weights. Synthetic loopback-host tests exercise shutdown during a stalled transfer; a gated installation test checks that shutdown drains it. Exact-head review and CI are still required.

The shutdown tests cover graceful lifeline shutdown and draining an in-flight installation, not an operating-system force kill or removal of abandoned temporary archives. Abrupt termination may leave temporary data; package-store recovery remains responsible for incomplete publications.

The shell still force-stops a backend after its grace period. A forced stop may interrupt model setup; normal startup recovers package-store staging, but model-download and model-install temporary folders can remain and are not removed automatically. The setup screen and guide explain how to find those specifically named folders once the app is closed. This is a crash-recovery contract, not a guarantee that setup completes during the grace period.

Windows subprocess-kill tests now cover a synthetic download, extraction, package staging, mid-copy, marker, publication and pre-prepare interruption, then reopen a real backend and verify the package is absent or complete. Five more kill tests interrupt a synthetic upgrade at its staging and swap checkpoints, then restart, verify package integrity, identity preservation and the unchanged policy. All 13 cases passed. The shell's existing timeout test proves forced termination separately; it is not an end-to-end test connecting the actual ten-second timer to a model install. Tests do not prove behavior after power loss or a permanently blocked disk.
