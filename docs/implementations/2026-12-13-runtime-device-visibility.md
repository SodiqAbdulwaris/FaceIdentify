# Runtime device visibility in Setup

- **Date:** 2026-12-13
- **Milestone / tracker IDs:** CPU/GPU visibility follow-up
- **Status:** partial; frontend checks passed, installed-app verification open
- **Commits:** PR pending

## What changed

Setup presents the existing readiness provider, reported device and fallback information as the
last successful detection and representation stages, with a refresh control. It identifies missing
and not-started information and explains that manual CPU/GPU selection is not available in the app.
A stable polite status region reports refresh changes; named adapters are qualified as potentially
inferred. The backend, runtime selection and recognition policy are unchanged.

## Why

The owner asked to see the device and fallback and understand switching. Setup ignored the existing
`execution_device` field and labelled a CPU-only provider as a graphics card in use. Readiness
aggregates the latest successful stages, which may have run at different times; it is not a live
per-operation hardware monitor. A device can be unknown, inferred by the worker, or represented by
the provider name. A reported provider does not establish that every operation ran on a GPU.

## Decisions

Automatic selection and fallback are unchanged (architecture sections 13 and 14). There is no
in-app selector to switch during a job; restarting does not add one. Developer provider preferences
are read at host startup. This change does not define a new switching contract or alter jobs.

## Verification

- `npm test -- --run src/features/setup/SetupPage.test.tsx`: 25 passed.
- `npm run typecheck`, `npm run lint -- --deny-warnings`, `npm test`, and `npm run build`: passed;
  277 frontend tests and 4 wrapper tests passed. npm printed an unknown CLI option warning for the
  forwarded lint argument; the workspace lint script itself ran `oxlint --deny-warnings`.
- Advisory read-only source review identified inferred-adapter wording and refresh announcement gaps;
  both were addressed. This advisory is not the required independent review. The approved Codex CLI
  review was blocked by Windows process/policy errors; independent review and exact-head CI remain
  pending.

## Open issues / follow-ups

Manual CPU/GPU selection and its active-job semantics remain unimplemented. Validate the display in
the installed application and against real CPU and GPU runs; no real-device test is claimed here.
Screen-reader announcement in the installed application is unverified. Recognition remains uncalibrated. The aggregate does not identify which stage reported which device,
when it ran, or the cause of a fallback; detailed live execution telemetry is not available here.
