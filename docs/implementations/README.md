# Implementation log

- [2027-01-02: The "One question at a time" look](2027-01-02-one-question-look.md)
- [2027-01-02: Could the recognition settings be better?](2027-01-02-recognition-calibration-check.md)
- [2027-01-02: The first face search does not wait for the model](2027-01-02-search-ready-sooner.md)
- [2027-01-01: Copy photos out of the library](2027-01-01-photo-export.md)
- [2027-01-01: Import a whole folder](2027-01-01-folder-import.md)
- [2027-01-01: Faster processing, face search and closing](2027-01-01-faster-processing.md)
- [2027-01-01: A library that could not be opened at the start](2027-01-01-library-start-message.md)
- [2027-01-01: Small pictures for the screen, and a quicker import](2027-01-01-small-pictures.md)
- [2026-12-31: Faces to name, made quicker](2026-12-31-quicker-naming.md)
- [2026-12-31: Ask when a name is already used](2026-12-31-ask-when-name-exists.md)
- [2026-12-31: Faces found in videos can be seen and named](2026-12-31-video-face-pictures.md)
- [2026-12-29: OneDrive warning when a folder is picked](2026-12-29-onedrive-warning-on-pick.md)
- [2026-12-29: Library batch: pictures start by themselves](2026-12-29-library-batch.md)
- [2026-12-24: Cameras follow the user, and a library gets its own folder](2026-12-24-remembered-cameras.md)
- [2026-12-23: The library stays out of OneDrive](2026-12-23-library-outside-onedrive.md)

- [2026-12-23: FFmpeg download stops with the app](2026-12-23-ffmpeg-download-stop.md)

- [2026-12-20: Local file race characterization](2026-12-20-local-file-race-characterization.md)

- [2026-12-20: Retained directory reparse mutation](2026-12-20-retained-directory-reparse-mutation.md)

- [2026-12-20: Local directory filter and recall evidence](2026-12-20-local-directory-filter-evidence.md)

- [2026-12-21: Local file mapped writer](2026-12-21-local-file-mapped-writer.md)

- [2026-12-20: Synthetic network read experiment](2026-12-20-synthetic-network-read-experiment.md)

- [2026-12-20: Experimental local directory and child handles](2026-12-20-local-directory-child-boundary.md)

- [2026-12-20: Synthetic artifact controls](2026-12-20-synthetic-artifact-controls.md)

- [2026-12-20: Gate provenance report](2026-12-20-gate-provenance-report.md)

- [2026-12-20: Verified duplicate digest regression](2026-12-20-verified-duplicate-digest-test.md)

- [2026-12-20: Synthetic pairwise error regression](2026-12-20-pairwise-error-regression.md)

- [2026-12-20: PDF query decision reconciliation](2026-12-20-pdf-query-decision-reconciliation.md)

- [2026-12-21: Gate workflow subject selection](2026-12-21-gate-workflow-subject.md)

- [2026-12-21: Independent review workflow](2026-12-21-review-workflow.md)

- [2026-12-20: Release artifact inspection plan](2026-12-20-artifact-inspection-plan.md)

- [2026-12-20: Network read boundary design](2026-12-20-network-read-boundary-design.md)

- [2026-12-16: Owner review guidance](2026-12-16-owner-review-guidance.md)

- [2026-12-13: Runtime device visibility](2026-12-13-runtime-device-visibility.md)

- [2026-12-15: Accessible labels for split selection](2026-12-15-split-selection-accessible-labels.md)

- [2026-12-14: Export publication design investigation](2026-12-14-export-publication-design.md)

- [2026-12-15: Approved network roots investigation](2026-12-15-network-roots-investigation.md)

- [2026-12-14: Backfill policy characterization](2026-12-14-backfill-policy-characterization.md)

- [2026-12-14: Backfill correction evidence characterization](2026-12-14-backfill-correction-evidence.md)

- [2026-12-14: Experimental directory handle enumeration](2026-12-14-directory-handle-enumeration.md)

- [2026-12-13: Directory boundary design investigation](2026-12-13-directory-boundary-design.md)

- [2026-12-13: Synthetic setup keyboard retry](2026-12-13-setup-keyboard-retry-test.md)

- [2026-12-13: Dataset evidence clarification](2026-12-13-dataset-evidence-clarification.md)

- [2026-12-13: Verified gate photograph digests](2026-12-13-verified-gate-digests.md)

- [2026-12-13: Folder and backfill assessment](2026-12-13-folder-backfill-assessment.md)

- [2026-12-13: Synthetic model download retry](2026-12-13-model-download-retry-test.md)

- [2026-12-13: Synthetic camera preview freshness](2026-12-13-camera-preview-freshness.md)

- [2026-12-13: FFmpeg repair marker investigation](2026-12-13-ffmpeg-repair-marker-investigation.md)

- [2026-12-13: Sandbox MCP startup watchdog](2026-12-13-mcp-startup-watchdog.md)

- [2026-12-13: Synthetic camera preview profile](2026-12-13-camera-preview-profile.md)

- [2026-12-13: Extracted shell first-run setup check](2026-12-13-first-run-setup-check.md)

- [2026-12-12: Packaged backend model setup verification](2026-12-12-packaged-model-setup-verification.md)

- [2026-12-12: Sandbox test MCP](2026-12-12-sandbox-test-mcp.md)

- [2026-12-12: Model download progress](2026-12-12-model-download-progress.md)

- [2026-12-12: Reopen recognition setup](2026-12-12-reopen-setup.md)

- [2026-12-09: Recognition outcome reporting tool](2026-12-09-recognition-report-tool.md)

- [2026-12-10: Search preview investigation](2026-12-10-search-preview-investigation.md)
- [2026-12-10: Temporary workflow safety guards](2026-12-10-workflow-safety-guards.md)
- [2026-12-09: Calibration readiness diagnostic](2026-12-09-calibration-readiness-tool.md)

- [2026-12-09: Pairwise recognition diagnostic](2026-12-09-pairwise-diagnostic.md)
- [2026-12-10: System FFmpeg and fallback](2026-12-10-system-ffmpeg.md)

Use an entry here for significant implementation decisions and evidence that should outlast the
pull request. Routine progress and verification can live in the PR. See the
[engineering workflow](../guides/AGENT_HANDOFF.md) for handoff and review guidance.

## Naming

`YYYY-MM-DD-short-slug.md`, dated the day the work started. For example:
`2026-09-23-m0-testing-foundation.md`.

## Template

```markdown
# <Title>

- **Date:** YYYY-MM-DD
- **Milestone / tracker IDs:** e.g. M1 · TST-011, TST-012
- **Status:** done | partial | blocked
- **Commits:** PR #<n>: `<commit subject>`, … (not SHAs: rebase merge rewrites them)

## What changed
Files and behaviour, briefly.

## Why
The requirement or spec section this implements.

## Decisions
Choices made, alternatives rejected, and anything decided by the user.

## Verification
Commands run and their actual results. Mark anything not verified.

## Open issues / follow-ups
Blocked items, spec conflicts, out-of-scope issues noticed.
```

## Entries

| Date | Entry | Status |
|---|---|---|
| 2026-12-14 | [Learning guide: blocked independent review](2026-12-14-review-policy-learning-guide.md) | documentation; policy cause unresolved |
| 2026-12-07 | [Camera faces branch audit](2026-12-07-camera-faces-branch-audit.md) | branch only; focused checks passed |
| 2026-10-17 | [M5 close-out plan](2026-10-17-m5-closeout-plan.md) | in progress; ordered PR, evidence, E2E and tracker work |
| 2026-10-07 | [Test: the scheduler-degrade test no longer races its own retry](2026-10-07-scheduler-degrade-test-race.md) | done; flake diagnosed and hardened |
| 2026-10-07 | [A licensing and commercialisation record](2026-10-07-licensing-record.md) | done; documentation |
| 2026-10-09 | [M5 step 4c, part 2: forget an identity and a person](2026-10-09-m5-forget-identity.md) | done; TST-059, SEC-006 |
| 2026-10-09 | [M5 step 5a: historical and name search](2026-10-09-m5-search-people-and-history.md) | done; TST-055 |
| 2026-10-10 | [M5 step 5b: face search](2026-10-10-m5-face-search.md) | done; TST-056 |
| 2026-10-10 | [M5 step 5b follow-up: native picture picker](2026-10-10-m5-native-picture-picker.md) | done; TST-056 |
| 2026-10-10 | [M5 step 8: assisted recognition and the real-world gate](2026-10-10-m5-assisted-recognition-gate.md) | evidence recorded; TST-057A functional gate passed (owner, 2026-10-12); recognition quality unverified |
| 2026-10-12 | [M5 R5: label-review utility, TST-057A decision, index cleanup](2026-10-12-m5-r5-label-review.md) | tool built; the review is the owner's |
| 2026-10-12 | [Licensing record: datasets and training data](2026-10-12-licensing-datasets-and-training-data.md) | done |
| 2026-10-12 | [M5: first run on human-verified labels](2026-10-12-m5-first-verified-label-run.md) | evidence recorded; TST-057B not claimed |
| 2026-10-12 | [M5: open-set evaluation](2026-10-12-m5-open-set-evaluation.md) | built and run once; TST-057B not claimed |
| 2026-10-12 | [Evaluation on LFW and CelebA; the Commons set parked](2026-10-12-labelled-dataset-import.md) | importer built; LFW and CelebA imported (2026-10-13) and evaluated (2026-10-13, 2026-10-14); labels unverified |
| 2026-10-12 | [Fix: the web view could not read the backend (CORS)](2026-10-12-webview-cors.md) | fixed; confirmed in the real window by the owner 2026-10-13 |
| 2026-10-13 | [M5: the first run on LFW](2026-10-13-m5-lfw-evaluation.md) | evidence recorded; TST-057B not claimed |
| 2026-10-12 | [The learning guide restructured into `docs/learning/`](2026-10-12-learning-guide-restructure.md) | done; documentation only |
| 2026-10-13 | [M5: where LFW and CelebA photographs drop out before recognition](2026-10-13-m5-lfw-exclusion-analysis.md) | diagnostic built and run on LFW and CelebA; nothing changed |
| 2026-10-13 | [Dataset sources recorded, `MyFaces/` ignored](2026-10-13-dataset-sources-and-myfaces.md) | done; documentation and `.gitignore` |
| 2026-10-13 | [The learning guide moved to `docs/guides/learning/`](2026-10-13-learning-guide-move.md) | done; documentation only |
| 2026-10-14 | [M5: the CelebA run, and the decision on automatic acceptance](2026-10-14-m5-celeba-gate-and-acceptance-decision.md) | evidence recorded; acceptance stays off; TST-057B not claimed |
| 2026-10-15 | [AVIF pictures are accepted (issue 188)](2026-10-15-avif-images.md) | done; spec notes added on the owner's decision |
| 2026-10-15 | [The GPU on this machine, a visible CPU fallback, and which ONNX Runtime build to ship](2026-10-15-gpu-provider-visibility.md) | partial; fallback visible, GPU verified; the shipped build is the owner's decision |
| 2026-10-15 | [Ship ONNX Runtime with DirectML on Windows (Windows ML), CPU fallback](2026-10-15-ship-onnxruntime-windowsml.md) | done on this machine; AMD and no-DirectX 12 machines unverified |
| 2026-10-15 | [M5: gate reports list exclusions by rule, including the enrolment cascade (issue 182)](2026-10-15-m5-gate-exclusions-by-rule.md) | done; unit-tested, not yet run on a real dataset |
| 2026-10-15 | [LFW and CelebA terms read at source](2026-10-15-lfw-celeba-terms-read.md) | partial; CelebA and the Kaggle mirror read, LFW's own page unreachable (#183) |
| 2026-10-14 | [Label review: serve only named people (`--people`)](2026-10-14-label-review-people-filter.md) | done |
| 2026-10-14 | [The celebrity set from Commons: reviewed, exported and gated](2026-10-14-celebs-commons-verified-set.md) | two verified gate runs: 36 identities (historical, below 40) and 48 identities (40 enrolled, 118 queries: Recall@1 0.983, 10 of 10 workflow checks, 0 of 115 strangers accepted, every measured threshold met); TST-057B stays blocked (automatic acceptance off) |
| 2026-10-14 | [The Commons portrait collector (from the owner's `facescrape.py`)](2026-10-14-commons-portrait-collector.md) | built and dry-run; pictures unverified |
| 2026-10-15 | [Flaky face-search test: the index was still being saved](2026-10-15-face-search-snapshot-index-race.md) | done; test-only |
| 2026-10-15 | [M5: the operating point on a verified manifest (issue 178)](2026-10-15-m5-verified-operating-point.md) | done; conservative rule on 36 verified identities: 0 false accepts on the final half, recall 0.988; acceptance stays off |
| 2026-10-15 | [M5: enabling automatic acceptance at an owner-approved operating point](2026-10-15-enable-automatic-acceptance.md) | partial; option A (0.45 / 0.10) confirmed by the owner, verified with real weights; the owner installs the live policy |
| 2026-10-15 | [M5: hard-negative strangers chosen inside the gate (issue 177)](2026-10-15-m5-gate-hard-negatives.md) | done; 15 look-alikes from all of LFW: 0 accepted by the real policy, best 0.320; acceptance stays off |
| 2026-10-16 | [Face search goes before background processing on the one worker (issue #175)](2026-10-16-worker-priority-lease.md) | partial; priority with starvation protection built; yields for long runs and the measured parameter not |
| 2026-10-16 | [Test fix: `break_run` no longer races the index pass for the database lock](2026-10-16-break-run-index-race.md) | done; test-only |
| 2026-10-16 | [M5: automatic placement is visible and correctable](2026-10-16-automatic-placement-visible.md) | done; TST-057B placement provenance |
| 2026-10-16 | [The overnight run report of 2026-10-16](2026-10-16-overnight-run-report.md) ([report](../plans/OVERNIGHT_RUN_2026-10-16.md)) | done; documentation only |
| 2026-10-16 | [M5 close-out: coverage measured and the definition of done audited](2026-10-16-m5-coverage-and-dod-audit.md) | done; documentation only; M5 not done yet |
| 2026-10-16 | [The operating point and the hard-negative gate re-measured on DirectML](2026-10-16-directml-remeasure.md) | done; identical decisions and metrics; measurement only |
| 2026-10-16 | [A missing original comes back: on-access recheck, Recheck file and Locate original (issue #179)](2026-10-16-missing-originals-recheck-and-relink.md) | done; backend and source screen |
| 2026-10-16 | [M5 tracker catch-up: TST-054, TST-058, TST-059 and SEC-006 rows from re-run evidence](2026-10-16-m5-tracker-catch-up.md) | done; tracker only |
| 2026-10-16 | [Face search by path: paths that lead to a share, a device or a remote volume are refused (issue #174)](2026-10-16-face-search-network-paths.md) | partial; default deny built, approved network roots not |
| 2026-10-15 | [M5: the owner's close-up photographs (issue 173) and the finished CelebA gate run](2026-10-15-m5-myfaces-closeups-and-celeba-rerun.md) | measured; MyFaces 0 of 29 lost; CelebA 10 of 10 workflow checks, same rankings after a restart; #173 stays open |
| 2026-10-16 | [M5 close-out: the weights' provenance re-checked (issue #69) and a Windows install guide](2026-10-16-m5-weights-provenance-and-install-guide.md) | done; documentation only |
| 2026-10-16 | [M6 plan draft: movies and scheduling](2026-10-16-m6-plan-draft.md) | draft; not approved; documentation only |
| 2026-10-16 | [Switching agents: continuing with Codex](2026-10-16-agent-handoff-guide.md) | done; guide, AGENTS.md pointer, review rule for Codex-authored PRs |
| 2026-10-12 | [The learning guide restructured into `docs/guides/learning/`](2026-10-12-learning-guide-restructure.md) | done; documentation only |
| 2026-10-09 | [M5 step 4c, part 1: revision 0010](2026-10-09-m5-revision-0010.md) | done; TST-059, TST-032 |
| 2026-10-09 | [M5 step 4b: permanent deletion of a source](2026-10-09-m5-permanent-source-delete.md) | done; TST-059 second part |
| 2026-10-08 | [M5 step 4a: recycle and restore a source](2026-10-08-m5-recycle-restore.md) | done; TST-059 first part |
| 2026-10-08 | [M5 issue 80: installation records follow the disk](2026-10-08-m5-installation-sweep.md) | done; issue #80 |
| 2026-10-08 | [M5 R2/R3: the real host profile and the real models through the host](2026-10-08-m5-real-host-profile.md) | done; TST-038/039 real path via the host (local) |
| 2026-10-08 | [M5: the abstain-only policy made visible, the owner's decisions built](2026-10-08-m5-abstain-only-policy.md) | done; regression tests |
| 2026-10-08 | [A learning guide for the whole codebase](2026-10-08-codebase-learning-guide.md) | done; documentation |
| 2026-10-07 | [M5 R4: the conservative operating point and its result](2026-10-07-m5-r4-conservative-operating-point.md) | measured; auto-accept disabled; TST-044 first baseline |
| 2026-10-07 | [M5 R2: the CUDA runtime on the RTX 4070](2026-10-07-m5-r2-cuda-runtime.md) | done; CUDA agrees with the CPU (worst cosine 0.99995) |
| 2026-10-07 | [M5 schema cleanup: revision 0009 removes the `SPLIT` identity state](2026-10-07-m5-revision-0009-drop-split-state.md) | done; CONTEXT question 15 |
| 2026-10-07 | [M5 step 3: merging identities and splitting faces off one](2026-10-07-m5-merge-split.md) | done; TST-058 |
| 2026-10-07 | [M5 step 2b: placing a face recognition declined to place](2026-10-07-m5-unresolved-faces.md) | done; issue #79 |
| 2026-10-07 | [M5 step 2a: correcting a recognised face](2026-10-07-m5-corrections.md) | partial; TST-054 second part |
| 2026-10-07 | [M5 R3: the real models through the production client, and the evaluation tools](2026-10-07-m5-r3-real-inference.md) | partial; CPU proven |
| 2026-10-07 | [M5 step 1: naming a person](2026-10-07-m5-naming.md) | done; TST-054 first part |
| 2026-10-07 | [M5 R1: select, verify and install the reference models](2026-10-07-m5-r1-reference-models.md) | partial; issue #69 part 1 |
| 2026-10-07 | [M5 R0: a library belongs to one profile](2026-10-07-m5-r0-library-profile-guard.md) | done; issue #137 |
| 2026-10-07 | [Owner decisions on M4 and the M5 plan](2026-10-07-m4-owner-decisions-and-m5-plan.md) | done; documentation only |
| 2026-10-07 | [M4 W8: the end-to-end workflow, with a restart](2026-10-07-m4-end-to-end.md) | done; M4 definition of done met on the development profile |
| 2026-10-07 | [M4 W7.4: the people and processing screens](2026-10-07-m4-frontend-people.md) | done; W7 complete |
| 2026-10-07 | [M4 W7.3: the source screen](2026-10-07-m4-frontend-source.md) | partial; more screens follow |
| 2026-10-07 | [M4 W7.2: the library screen, import and the policy notice](2026-10-07-m4-frontend-library.md) | partial; more screens follow |
| 2026-10-07 | [M4 W7.1: the frontend foundation](2026-10-07-m4-frontend-foundation.md) | partial; screens follow |
| 2026-10-07 | [M4 W6: the Tauri shell starts, serves to and stops the backend](2026-10-07-m4-desktop-sidecar.md) | done; web view side is W7 |
| 2026-10-07 | [M4 W6 (host): stop the host by closing its standard input](2026-10-07-host-stdin-lifeline.md) | done; the shell side is next |
| 2026-10-07 | [M4: the development profile and the host's processing wiring](2026-10-07-m4-development-profile.md) | done; plan decision 1; real models still blocked |
| 2026-10-07 | [M4 W5: the generated API contract](2026-10-07-m4-api-contract.md) | done; TST-046 |
| 2026-10-07 | [M4 W4: the event connection](2026-10-07-m4-api-events.md) | done; server side; TST-049 |
| 2026-10-07 | [M4 W3.6: every run reports its policy provenance](2026-10-07-m4-api-policy-provenance.md) | done; M4 W3 complete |
| 2026-10-07 | [M4 W3.5: identities and occurrences, read-only](2026-10-07-m4-api-memory-reads.md) | partial; M4 W3 fifth part; TST-045 |
| 2026-10-07 | [M4 W3.4: cancelling a run, and reading jobs](2026-10-07-m4-api-cancel-jobs.md) | partial; M4 W3 fourth part; TST-045, TST-047 |
| 2026-10-07 | [M4 W3.3: the process command, run reads and retry](2026-10-07-m4-api-processing.md) | partial; M4 W3 third part; TST-045 |
| 2026-10-07 | [M4 W3.2: source import, list, detail and media routes](2026-10-07-m4-api-sources.md) | partial; M4 W3 second part; TST-045 |
| 2026-10-07 | [M4 W3.1: the API conventions every route inherits](2026-10-07-m4-api-conventions.md) | partial; M4 W3 first part; TST-045 |
| 2026-10-07 | [M4 W2.3: the scheduler loop and fail-closed recognition index](2026-10-07-m4-scheduler-loop.md) | done; M4 W2 complete with a fake perception provider |
| 2026-10-07 | [M4 W2.2: the processing runner](2026-10-07-m4-processing-runner.md) | done; the loop is W2.3 |
| 2026-10-07 | [M4 W2.1: revision 0007, the integer job priority rank](2026-10-07-m4-job-priority-rank.md) | done; CONTEXT Q14 built |
| 2026-10-07 | [M4 W1.2: the sidecar host](2026-10-07-m4-sidecar-host.md) | done; M4 W1 complete; TST-047/048 backend half |
| 2026-10-06 | [M4 W1.1: the API lifespan and lifecycle-backed readiness](2026-10-06-m4-api-lifespan-readiness.md) | partial; M4 W1 first part; TST-048 |
| 2026-10-06 | [M3 exit gate sweep](2026-10-06-m3-exit-gate.md) | done; docs only |
| 2026-10-06 | [M3.2: the pipeline in a real process, killed at each stage](2026-10-06-m3-pipeline-process-kill.md) | done (planted perception); TST-043 in progress |
| 2026-10-06 | [Rules: plans in docs/plans and a project status page](2026-10-06-planning-and-status-rules.md) | done; docs only |
| 2026-10-06 | [M3.1: the eraser and recovery writes on the UnitOfWork](2026-10-06-m3-erasure-recovery-unit-of-work.md) | done; issue 66 (remainder noted) |
| 2026-10-06 | [M3 and M4 completion plan](2026-10-06-m3-m4-completion-plan.md) | done; docs only |
| 2026-10-06 | [M3 step 13: end-to-end recognition, restart and a rebuilt index](2026-10-06-m3-end-to-end-recognition.md) | done (planted perception); TST-043 in progress |
| 2026-10-06 | [M3 step 12: startup recovery of FINALIZING and pre-FINAL runs](2026-10-06-m3-startup-recovery-finalizing.md) | done; TST-030; issue 34 |
| 2026-10-06 | [M3 cross-check: stale documentation resolved](2026-10-06-m3-cross-check-docs.md) | done |
| 2026-10-05 | [M3: atomic processing-run acceptance and abstention evidence](2026-10-05-m3-accept-processing-run.md) | merged in PR #106 after full gate, independent review, and exact-head CI; closed issue #104; step 11 acceptance slice |
| 2026-10-05 | [M3: IndexCoordinator write transactions use the UnitOfWork](2026-10-05-m3-index-coordinator-unit-of-work.md) | done; merged in PR #105; step 11 / issue 66 narrow slice |
| 2026-10-04 | [M4 authenticated local API bootstrap](2026-10-04-m4-api-launch-capability.md) | partial; merged in PR #103 |
| 2026-10-04 | [M3 private single-image processing execution](2026-10-04-m3-processing-execution.md) | partial; merged in PR #101 after the approved issue #102 fallback boundaries and final review/CI |
| 2026-10-04 | [M3 exact frozen-export planning](2026-10-04-m3-frozen-export-planning.md) | done; merged in PR #100 |
| 2026-10-04 | [M3 processing scheduler claim/start boundary](2026-10-04-m3-processing-scheduler.md) | partial; merged in PR #99 |
| 2026-09-23 | [M0 testing foundation](2026-09-23-m0-testing-foundation.md) | done; merged in PR #1 |
| 2026-09-23 | [Repository structure, agent files and scaffolding](2026-09-23-repo-structure-and-scaffolding.md) | done; merged in PR #1 |
| 2026-09-23 | [Branch workflow and main protection](2026-09-23-branch-workflow.md) | done; ruleset active |
| 2026-09-23 | [Resolve open repository decisions](2026-09-23-resolve-open-decisions.md) | done |
| 2026-09-23 | [Align specs with M1 decisions; doc-conflict rule](2026-09-23-align-specs-with-decisions.md) | done |
| 2026-09-23 | [M1 PR 1: core persistence models](2026-09-23-m1-core-persistence-models.md) | done |
| 2026-09-23 | [M1 PR 2: memory, identity and people models; shared factories](2026-09-23-m1-memory-persistence-models.md) | done |
| 2026-09-23 | [M1 PR 3: Identity Manager core](2026-09-23-m1-identity-manager-core.md) | done |
| 2026-09-24 | [M1 PR 4: corrections and rename via Person association](2026-09-24-m1-person-corrections-rename.md) | done |
| 2026-09-24 | [M1 PR 5: merge and split](2026-09-24-m1-identity-merge-split.md) | done |
| 2026-09-24 | [M1 PR 6: query-only recognition guard](2026-09-24-m1-query-only-recognition-guard.md) | done |
| 2026-09-24 | [M1 PR 7: property-based operation-sequence invariants](2026-09-24-m1-property-based-invariants.md) | done; M1 complete |
| 2026-09-24 | [M2: Alembic and the initial migration](2026-09-24-m2-alembic-initial-migration.md) | done; TST-032 in progress |
| 2026-09-24 | [M2: SQLite WAL behaviour and optimistic concurrency](2026-09-24-m2-sqlite-wal-and-concurrency.md) | done |
| 2026-09-25 | [M2: use-case transaction rollback](2026-09-25-m2-use-case-transaction-rollback.md) | done |
| 2026-09-25 | [M2: Storage Manager, managed core](2026-09-25-m2-storage-manager-managed-core.md) | done; TST-025 in progress |
| 2026-09-30 | [M2: Storage Manager, referenced artifacts](2026-09-30-m2-storage-referenced-artifacts.md) | partial; TST-025 in progress |
| 2026-09-30 | [M2: Storage Manager, relinking](2026-09-30-m2-storage-relinking.md) | partial; TST-025 in progress |
| 2026-09-30 | [M2: Storage Manager, temporary workspaces](2026-09-30-m2-storage-temporary-workspaces.md) | partial; TST-025 in progress |
| 2026-09-30 | [M2: Source recycle and restore](2026-09-30-m2-source-recycle-restore.md) | partial; TST-025 in progress |
| 2026-09-30 | [Reviewer CLI probe results](2026-09-30-reviewer-probe-results.md) | done; none newly approved |
| 2026-09-30 | [M2: Storage Manager, conservative cleanup](2026-09-30-m2-storage-conservative-cleanup.md) | partial; TST-025 in progress |
| 2026-09-30 | [M2: Storage Manager, storage usage](2026-09-30-m2-storage-usage.md) | done; TST-025 complete |
| 2026-09-30 | [M2: the per-space USearch index](2026-09-30-m2-usearch-representation-index.md) | done; TST-027 |
| 2026-09-30 | [M2: the IndexCoordinator](2026-09-30-m2-index-coordinator.md) | done; TST-028 |
| 2026-09-30 | [M2: startup recovery](2026-09-30-m2-startup-recovery.md) | partial; TST-030 in progress |
| 2026-10-01 | [M2: cross-storage failures](2026-10-01-m2-cross-storage-failures.md) | done; TST-029 |
| 2026-10-01 | [M2: Job repository](2026-10-01-m2-job-repository.md) | partial; TST-022 in progress |
| 2026-10-01 | [M2: segment and checkpoint repositories](2026-10-01-m2-segment-checkpoint-repositories.md) | partial; TST-022 in progress |
| 2026-10-01 | [M2: IndexOperation repository](2026-10-01-m2-index-operation-repository.md) | partial; TST-022 in progress; open question 27 |
| 2026-10-01 | [Decide Q25 and Q26: erasure and recovery](2026-10-01-decide-q25-q26-erasure-and-recovery.md) | done (documents); issues #29-#41, #44 |
| 2026-10-01 | [Fix: settling a superseded operation](2026-10-01-fix-settle-superseded-operation.md) | done; bug fix |
| 2026-10-01 | [M2: Source repository](2026-10-01-m2-source-repository.md) | partial; TST-022 in progress |
| 2026-10-01 | [M2: recover PAUSING and CANCELLING](2026-10-01-m2-recover-pausing-cancelling.md) | done; TST-030 in progress; issue #30 |
| 2026-10-01 | [M2: the ERASING state and revision 0002](2026-10-01-m2-erasing-state-migration.md) | done; TST-032 in progress; issues #29, #35 |
| 2026-10-01 | [M2: ANN candidate revalidation](2026-10-01-m2-ann-candidate-revalidation.md) | done; issue #44; found #48 |
| 2026-10-01 | [M2: ProcessingRun and snapshot repositories](2026-10-01-m2-processing-run-repository.md) | partial; TST-022 in progress |
| 2026-10-01 | [Decide revision 0003 and the SQLite erasure policy](2026-10-01-decide-0003-and-sqlite-erasure.md) | done (documents); issues #48, #51, #52 |
| 2026-10-01 | [M2: revision 0003](2026-10-01-m2-revision-0003.md) | done; TST-032; issues #48, #51 |
| 2026-10-01 | [M2: SQLite erasure policy (pragma and checkpoint)](2026-10-01-m2-sqlite-erasure-policy.md) | partial; issue #52 |
| 2026-10-01 | [M2: representation erasure, the owed-truncation marker and erasure recovery](2026-10-01-m2-representation-erasure.md) | done; TST-031 in progress |
| 2026-10-01 | [M2: Observation and Representation repositories](2026-10-01-m2-observation-representation-repositories.md) | done; TST-022 in progress |
| 2026-10-01 | [M2: Identity, Occurrence and Evidence repositories](2026-10-01-m2-identity-occurrence-evidence-repositories.md) | done; TST-022 in progress |
| 2026-10-02 | [M2: RuntimeCatalog and Settings repositories](2026-10-02-m2-catalog-settings-repositories.md) | done; TST-022 passing |
| 2026-10-02 | [M2: refuse a destructive downgrade of a populated library](2026-10-02-m2-downgrade-guard.md) | done; issue #35 |
| 2026-10-02 | [M2: the library root and the library lock](2026-10-02-m2-library-root-and-lock.md) | done; issues #36, #39 |
| 2026-10-02 | [M2: the library lifecycle and real process-kill tests](2026-10-02-m2-library-lifecycle.md) | done; issue #33 |
| 2026-10-02 | [M2: the write unit of work](2026-10-02-m2-unit-of-work.md) | done; issue #37 |
| 2026-10-02 | [M3: planning and decisions](2026-10-02-m3-decisions.md) | done; docs only |
| 2026-10-02 | [M3: the ML worker IPC contract](2026-10-02-m3-ml-ipc-contract.md) | done; TST-033 passing |
| 2026-10-02 | [M3: the runtime package manifest](2026-10-02-m3-runtime-manifest.md) | done; step 4a |
| 2026-10-02 | [M3: the runtime package store](2026-10-02-m3-runtime-package-store.md) | done; step 4b, issue 34 in part |
| 2026-10-02 | [M3: shared-memory ownership](2026-10-02-m3-shared-memory.md) | done; TST-034 passing |
| 2026-10-02 | [M3: the ML worker loop](2026-10-02-m3-ml-worker-loop.md) | done; step 5b, first half |
| 2026-10-02 | [M3: the ML supervisor](2026-10-02-m3-ml-supervisor.md) | done; TST-035 passing |
| 2026-10-02 | [M3: decoding still images](2026-10-02-m3-image-decode.md) | done; TST-037 passing |
| 2026-10-02 | [M3: importing an image as a Source](2026-10-02-m3-import-source.md) | done; TST-036 passing |
| 2026-10-02 | [M3: the reference detector and embedder contracts](2026-10-02-m3-perception-contracts.md) | partial; step 7, first part |
| 2026-10-02 | [M3: ONNX Runtime detection and representation in the worker](2026-10-02-m3-onnx-handlers.md) | partial; step 7, second part |
| 2026-10-02 | [M3: registering an installed runtime package in the catalog](2026-10-02-m3-catalog-registration.md) | partial; step 7, third part; issue 80 first half |
| 2026-10-02 | [M3: the worker's configuration from the catalog and this machine's packages](2026-10-02-m3-worker-config.md) | partial; step 7, fourth part |
| 2026-10-02 | [Decisions: a representation space's persisted state and its component version](2026-10-02-space-state-and-provenance-decisions.md) | done |
| 2026-10-02 | [The model family leaves the representation-space identity](2026-10-02-space-identity-without-family.md) | done; provenance gap is issue 88 |
| 2026-10-03 | [Decision: output-level execution provenance (issue 88)](2026-10-03-output-provenance-decision.md) | implemented by revision `0005` and PR #96 |
| 2026-10-03 | [M3: the backend client for perception](2026-10-03-m3-perception-client.md) | partial; step 7, fifth part |
| 2026-10-03 | [M3: candidate retrieval over the global and run-local pools](2026-10-03-m3-candidate-retrieval.md) | partial; step 8; TST-040 |
| 2026-10-03 | [M3: the recognition assessment and the identity reasoner](2026-10-03-m3-recognition-assessment.md) | partial; step 9; TST-041, TST-042 |
| 2026-10-03 | [M3: revision 0005 (abstentions, output provenance, snapshot replace)](2026-10-03-m3-revision-0005.md) | partial; step 11, first part; issue 55 built |
| 2026-10-03 | [M3: readers accept an identity-less ACTIVE candidate](2026-10-03-m3-identityless-candidates.md) | done; step 11, second part |
| 2026-10-03 | [M3: the writer of a run's PENDING output](2026-10-03-m3-pending-output-writer.md) | done; step 7 complete; issue 88 |
| 2026-10-03 | [M3: durable source-processing request](2026-10-03-m3-process-source-request.md) | partial; step 10 first slice; merged in PR #97 |
| 2026-10-16 | [M5: how to turn automatic acceptance on and off](2026-10-16-automatic-acceptance-howto.md) | done; documentation only |
| 2026-10-20 | [M5: the two gaps the verification run found](2026-10-20-m5-gate-gaps.md) | done; tests and dead-code removal only |
| 2026-10-20 | [TST-054: the correction end-to-end test](2026-10-20-correction-e2e.md) | done; merged in PR #224 |
| 2026-10-20 | [M5: tracker rows TST-044, TST-038 and TST-039](2026-10-20-m5-evidence-rows.md) | done; documentation only; merged in PR #223 |
| 2026-10-20 | [M5 close-out step 5: reconcile status documents and issues](2026-10-20-m5-reconcile-status.md) | done; documentation only |
| 2026-10-21 | [M5 declared complete](2026-10-21-m5-complete.md) | done; documentation only; owner declaration as of main `a778d81` |
| 2026-10-21 | [M6 plan approved](2026-10-21-m6-plan-approved.md) | done; documentation only; owner approval and decisions D1 to D12 |
| 2026-10-22 | [M6 step 1: reprocessing images, spec proposal](2026-10-22-m6-step1-reprocess-spec-proposal.md) | done; documentation only; spec text approved by the owner on 2026-11-09 (D1), PR #229 |
| 2026-10-28 | [Implementation paused; progress snapshot](2026-10-28-pause-and-progress.md) | done; documentation and housekeeping only |
| 2026-11-09 | [Work resumed; delegation recorded](2026-11-09-resume-and-delegation.md) | done; documentation only; owner decisions |
| 2026-11-10 | [D2: the FFmpeg and PyAV licence record](2026-11-10-d2-ffmpeg-pyav-licence-record.md) | done; documentation only; PyAV wheel bundles GPL x264/x265, LGPL ffmpeg over pipes recommended |
| 2026-11-10 | [M7 plan: live cameras](2026-11-10-m7-plan.md) | done; documentation only; delegated decisions C1 to C12 |
| 2026-11-10 | [M8 plan: packaging and release for personal use](2026-11-10-m8-plan.md) | done; documentation only; delegated decisions R1 to R12 |
| 2026-11-10 | [M6 step 1: reprocessing schema (revision 0011)](2026-11-10-m6-step1-reprocessing-schema.md) | done; schema only, use cases follow |
| 2026-11-09 | [One ML worker process across plans (#221)](2026-11-09-one-worker-process-across-plans.md) | done; M6 step 2, first part |
| 2026-11-10 | [M6 step 1: reprocessing request, activation and API](2026-11-10-m6-step1-reprocess-activation.md) | done for the backend; UI next |
| 2026-11-10 | [M6 step 1: the Reprocess control and review items](2026-11-10-m6-step1-reprocess-source-control.md) | done; step 1 complete for images |
| 2026-11-10 | [Worker arbitration: queued cancellation and acceptance tests (#175)](2026-11-10-worker-arbitration-acceptance.md) | done; M6 step 2, second part |
| 2026-11-10 | [Worker lease measurement and the fairness benchmark (D5)](2026-11-10-worker-lease-measurement.md) | done; M6 step 2, third part; burst stays 3 |
| 2026-11-10 | [M6 step 3: video import and probe](2026-11-10-m6-step3-video-import.md) | done; M6 step 3 |
| 2026-11-10 | [M8 step 1: licence inventory and notices generator](2026-11-10-m8-step1-notices-inventory.md) | done |
| 2026-11-10 | [M6 step 4: sampled frames over an ffmpeg pipe](2026-11-10-m6-step4-frame-sampling.md) | done; first part of step 4 |
| 2026-11-10 | [M6 steps 4 and 5: chunked video runs, tracks and batched turns (#242)](2026-11-10-m6-step5-video-chunks-and-tracks.md) | done; occurrences next (step 6) |
| 2026-11-10 | [M8 step 2: the backend frozen with PyInstaller](2026-11-10-m8-step2-freeze-backend.md) | done |
| 2026-11-10 | [M6 step 6: track-level recognition and occurrences over time](2026-11-10-m6-step6-video-occurrences.md) | done |
| 2026-11-10 | [M6 step 7: pause, resume, retry, one movie at a time, video reprocessing and the video screen](2026-11-10-m6-step7-movie-workflow.md) | done; step 8 (D8) is the orchestrator's |
| 2026-11-11 | [M8 step 3: the shell runs the packaged backend; the installer builds](2026-11-11-m8-step3-shell-packaged-installer.md) | done |
| 2026-11-11 | [M7 step 1: camera source schema and spec text (revision 0012)](2026-11-11-m7-step1-camera-source-schema.md) | done; capture next (step 2) |
| 2026-11-12 | [Fix: recognising a video's faces without quadratic work](2026-11-12-video-recognition-retrieval.md) | done; found by the M6 real-world check (D8) |
| 2026-11-12 | [Fix: the index catches up fully after an acceptance](2026-11-12-drain-index-after-acceptance.md) | done; found by the M6 real-world check (D8) |
| 2026-11-12 | [M8 step 6 (part): a copy of the database before an upgrade](2026-11-12-m8-step6-pre-migration-backup.md) | done |
| 2026-11-12 | [M6 step 8: the real-world check on the owner's videos (D8)](2026-11-12-m6-real-world-check.md) | done; two defects fixed (PRs #252, #254); numbers only |
| 2026-11-12 | [M7 step 2: live camera frames over the pinned ffmpeg](2026-11-12-m7-step2-camera-capture.md) | done; this machine's camera gives no frames (owner to check) |
| 2026-11-12 | [M8 step 4: FFmpeg in the installer, ONNX Runtime telemetry off](2026-11-12-m8-step4-ffmpeg-bundle-and-telemetry.md) | done |
| 2026-11-12 | [M7 step 3: a live class in the worker lease](2026-11-12-m7-step3-live-worker-class.md) | done |
| 2026-11-12 | [M8: what remains and what depends on M6 and M7](2026-11-12-m8-remaining-work-list.md) | done |
| 2026-11-12 | [M8 step 7 (part): the installed-build check and the installer CI job](2026-11-12-m8-step7-installed-build-check.md) | done; the job runs first on this PR |
| 2026-11-13 | [M8 step 5(a): installing the face models the user obtained](2026-11-13-m8-step5a-model-installation.md) | done; the first-run screens next |
| 2026-11-12 | [M7 step 4: camera sessions and encounters](2026-11-12-m7-step4-camera-sessions.md) | done; routes and screen next (step 5) |
| 2026-11-13 | [M6 complete: the desktop video run (TST-070), TST-063 and TST-069 confirmed](2026-11-13-m6-complete.md) | done; delegated declaration, the owner may reverse it |
| 2026-11-13 | [DirectML on the high-performance GPU, then any adapter, then the CPU](2026-11-13-directml-high-performance-adapter.md) | done; owner decision 2026-11-12 |
| 2026-11-12 | [Fix: a run whose acceptance failed is accepted on the next turn](2026-11-12-retry-unaccepted-run.md) | done; the D8 FINALIZING stall |
| 2026-11-13 | [Video throughput: where the time goes; the worker prepares each frame once](2026-11-13-video-throughput.md) | done; DirectML 8.5 to 10.1 video s per s, CPU 3.4 to 3.6, outputs bit-identical |
| 2026-11-12 | [M7 step 5: the Cameras screen, camera history and its deletion](2026-11-12-m7-step5-cameras-screen-history.md) | done; search with a camera next (step 6) |
| 2026-11-12 | [M7 step 6: search with the camera](2026-11-12-m7-step6-camera-search.md) | done |
| 2026-11-13 | [Readiness names the device in use; why the live library was not moved to DirectML](2026-11-13-readiness-execution-device.md) | done; the live move needs a package-upgrade path first |
| 2026-11-13 | [A registered package that only adds variants is upgraded in place](2026-11-13-package-variant-upgrade.md) | done; delegated decision, spec in persistence 18 |
| 2026-11-12 | [M7 step 7: runtime validation and benchmarks](2026-11-12-m7-step7-runtime-validation.md) | done; the real-world check at the camera waits for the owner |
| 2026-11-13 | [M8 step 5(b): the recognition-mode choice](2026-11-13-m8-step5b-recognition-mode.md) | done |
| 2026-11-13 | [M8 step 5(c)(d): the first-run setup screens and their end-to-end test](2026-11-13-m8-step5cd-first-run-screens.md) | done |
| 2026-11-13 | [The frontend lint gate fails on warnings again](2026-11-13-frontend-lint-denies-warnings.md) | done |
| 2026-11-13 | [M8 step 8: the real-model check of the installed build, and the worker-stdin defect it found](2026-11-13-m8-step8-real-model-check.md) | done; fix in this PR |
| 2026-11-13 | [Backend coverage is 100% again, and CI now fails below it](2026-11-13-backend-coverage-enforced.md) | done |
| 2026-11-14 | [Readiness reports the state that is true now](2026-11-14-readiness-state-follows-capabilities.md) | done |
| 2026-11-14 | [Four small screen defects: a video card, counts, the error screen, the notice wording (issue 284)](2026-11-14-web-screen-defects-issue-284.md) | done |
| 2026-11-14 | [A video track holds one person (issue 283)](2026-11-14-video-track-one-person.md) | done; delegated decision |
| 2026-11-14 | [A track that ends inside a chunk keeps its budget for that chunk](2026-11-14-track-budget-ended-in-chunk.md) | done |
| 2026-11-14 | [Dataset licensing evidence record and artifact audit (issue 183)](2026-11-14-dataset-licensing-evidence-issue-183.md) | partial; LFW permission-unverified |
| 2026-11-14 | [A failed activation of the models keeps the application working (TST-082)](2026-11-14-activation-rollback-tests.md) | tests added; no product change |
| 2026-11-14 | [Label review: the model suggests the face, a reviewer confirms it (issue 181)](2026-11-14-label-review-confirmed-face.md) | built; issue still open; nothing confirmed by a reviewer yet |
| 2026-11-14 | [Approved network roots: the store and its API (issue 174, step A)](2026-11-14-approved-network-roots-store.md) | partial |

- [2026-12-11: Packaged installer and library recovery](2026-12-11-packaged-installer-recovery.md)
- [2026-12-11: Optional model download](2026-12-11-optional-model-download.md)
- [2026-12-23: Camera preview, black picture, joined visits and a stop that does not hang](2026-12-23-camera-preview-and-visits.md)
- [2026-12-29: Faces to name: lookalike groups and naming many faces at once](2026-12-29-faces-to-name.md)
