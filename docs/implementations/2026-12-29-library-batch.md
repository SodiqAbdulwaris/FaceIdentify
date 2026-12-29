# Library batch: pictures start by themselves

- **Date:** 2026-12-29
- **Milestone:** daily use, task A ([plan](../plans/DAILY_USE_PLAN.md))
- **Status:** built and tested with synthetic pictures; not yet checked in the installed app

- **Import starts pictures:** after each file is imported, the Library asks for that picture to be
  processed (`features/library/importBatch.ts`). Videos wait for a click. If processing is not
  available (no models yet), the import still succeeds and the notice says so once. The import runs
  outside the screen, so leaving the Library does not end it; its progress is in the UI store.
- **One count for the whole library:** `GET /processing/batch` counts every visible, available
  picture by its newest run, so it is right for more than one page and after a restart. It counts
  the whole library, not one import: with 1,000 finished pictures an import of 80 reads "1,012 of
  1,080 done". The plan's "12 of 80" is the same line for a library that began empty.
- **Stop and Process all:** `POST /processing/batch/stop` cancels the picture runs still queued and
  leaves the one in hand to end by itself, so no half-made result is kept. `POST /processing/batch/start`
  queues pictures never processed, stopped or failed. `ProcessSourceUseCase` now refuses a second run
  while one is in flight (`SOURCE_BUSY`), so a repeated request, or two at once, queues nothing twice.
- **Cards:** the status and the buttons have rows of their own, and the buttons wrap. Measured at
  960 and 1280 px (cards 216 and 195 px wide) in every state, including the bin and a missing file:
  before, Recycle ran up to 30 px past the card at 960; after, no button crosses an edge.

- **Taking turns:** Stop and Process all share one lock, so a Stop that comes while Process all is
  queueing waits and then cancels what it queued, and two Process all requests never queue a picture
  twice. Stop only cancels a run that is still queued (`queued_only`), so a run claimed a moment
  earlier is never asked to stop.

**Limits:** a picture requested just as Stop is pressed is queued after it; Stop runs again when the
import ends to catch it, and the scheduler may already have started that one. A picture whose file
was deleted outside the app counts until the app next checks it (it is checked when processed, as
elsewhere). A reprocess that fails is queued again by every Process all.
