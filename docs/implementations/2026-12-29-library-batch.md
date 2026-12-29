# Library batch: pictures start by themselves

- **Date:** 2026-12-29
- **Milestone:** daily use, task A ([plan](../plans/DAILY_USE_PLAN.md))
- **Status:** built and tested with synthetic pictures; not yet checked in the installed app

- **Import starts pictures:** after each file is imported, the Library asks for that picture to be
  processed (`features/library/importBatch.ts`). Videos wait for a click. If processing is not
  available (no models yet), the import still succeeds and the notice says so once. The import runs
  outside the screen, so leaving the Library does not end it; its progress is in the UI store.
- **The batch, not the library:** `GET /processing/batch` counts every visible, available picture
  by its newest run, so it is right for more than one page. The Library line counts the batch: the
  Library keeps (in the UI store) the server's time when it last saw nothing queued or running and
  nothing being imported (`idleSince`) and asks `?since=` that time, so importing 80 pictures into
  a library of 1,000 finished ones reads "0 of 80 done" up to "80 of 80 done", failures apart, and
  "Process all" counts the pictures it queued. Pictures added meanwhile join it (the total grows);
  a stopped or recycled picture leaves it; older failures are not in it. With nothing running there
  is no batch line, only "N failed" and Process all. Nothing is stored: after a restart mid-batch
  the start is unknown and the line says "68 left", never a total.
- **Stop and Process all:** `POST /processing/batch/stop` cancels the picture runs still queued and
  leaves the one in hand to end by itself, so no half-made result is kept. `POST /processing/batch/start`
  queues pictures never processed, stopped or failed. `ProcessSourceUseCase` now refuses a second run
  while one is in flight (`SOURCE_BUSY`), so a repeated request, or two at once, queues nothing twice.
- **Cards:** the status and the buttons have rows of their own, and the buttons wrap. Measured at
  960 and 1280 px (cards 216 and 195 px wide) in every state, including the bin and a missing file:
  before, Recycle ran up to 30 px past the card at 960; after, no button crosses an edge.

- **Taking turns, and Stop at once:** Stop and Process all share one lock, so two Process all
  requests never queue a picture twice. A Stop that comes while Process all is queueing does not
  wait for it to finish: Stop counts, Process all looks before each picture and ends there, so the
  pictures not yet reached are never queued; then Stop cancels what is queued, all in one
  transaction (`CancelProcessingUseCase.cancel_queued`: 150 pictures took 0.82 s one commit at a
  time and 0.13 s in one). A run that has started is never asked to stop (the check is made in the
  same transaction), and videos are left alone.
- **Stopped re-checks:** a picture that has a result and whose newest run was stopped (a re-check) is
  counted as done and Process all does not run it again. A failed re-check still counts as failed.
- **Focus:** Stop and Process all come and go; when one that has keyboard focus goes, focus moves to
  the page heading instead of being lost.

- **Not mistaken for idle:** an import and Process all queue one picture at a time, so the queue can
  look empty between two of them. A reading taken while either is under way (or across the start of
  one) never moves `idleSince`. The reading that ends a batch still shows "80 of 80 done"; the next
  reading starts afresh and shows only the failures.

**Known limits:**
- A picture whose request was already on its way when Stop was pressed may still be processed.
- A picture retried from its own page while Process all is running may be processed twice.
- Two requests that arrive at the same instant (a Stop and a Process all) may take effect in either
  order; one that arrives after the other has started is ordered by its arrival. Pressing Stop or
  Process all twice before the screen has drawn can send two requests; the second changes nothing.
- Setting the computer's clock back during a batch can make the batch counts wrong (they compare
  times).
- The counts are read again after each event (about 0.3 s with 10,000 pictures).
- The last "80 of 80 done" line stays until the next reading.
- A batch that began while no Library screen saw the queue empty (a restart, or work started from
  another screen after a batch ended while the Library was closed) has no total, or a total that
  includes the earlier batch.
- An import begun before the Library's first reading arrives shows "N left".
- A run asked for by another client in the few milliseconds between its timestamp and its commit can
  be missing from the batch total.
- A picture requested just as Stop is pressed is queued after it; Stop runs again when the import
  ends to catch it, and the scheduler may already have started that one.
- A picture whose file was deleted outside the app counts until the app next checks it (it is
  checked when processed, as elsewhere).
- A reprocess that fails is queued again by every Process all.
