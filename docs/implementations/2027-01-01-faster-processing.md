# Faster processing, face search and closing

- **Date:** 2027-01-01
- **Milestone:** the owner's daily-use list ([plan](../plans/DAILY_USE_PLAN.md))
- **Status:** built; tested with synthetic data and on copies of 80 of the owner's photographs

Found with flame graphs of the running backend (py-spy). Recognition itself was a tenth of the time.

## What changed

- **Model files are checked once.** Every photograph and every face search read and hashed the whole
  280 MB package. A file is now read again only when its size, times or identity change
  (`manifest.py`). The worker still checks the very bytes it loads (SEC-007).
- **The faces of the next two photographs are found ahead** (`ExecuteProcessingJob._look_ahead`),
  while the one before is settled. Only decoding, detection and the face vectors run ahead. Who a
  face is, and every write, still happens one photograph at a time in the queue's order, because it
  depends on the ones before. What was found is held in memory only, and used only if the
  run would use the same models. Left for their own turn: photographs over 50 MP, and files outside
  the library, which can be replaced meanwhile. One that is cancelled or deleted never reaches the
  worker. A failure ahead is ignored and the run makes its own attempt, unless the photograph ended
  the worker: a second time would stop it for everything else.
- **A photograph is sent to the worker once**, not for each of its two requests (`shared_image`). Its pixels leave Pillow in one piece: 20 ms, not 74, for 12 MP.
  The array is now read-only.
- **DirectML is told the input sizes** the two reference models leave open (`SIZES`). The
  results are the same bits, a third sooner, with no slow first run.
- **The live face index stays in memory** (`IndexCoordinator._live`). It was read and hashed twice
  for each photograph and written slowly. A pass changes a copy, and the files are read again when
  they change. Erasing still rebuilds the index and replaces the copy in memory.
- **Closing.** The worker is ended directly; `taskkill` took about five seconds. The host notices a
  closed window in 0.1 s, not 1 s.

## Measured

An RTX 4070 laptop, 80 phone photographs with 404 faces:

| | Before | After |
| --- | --- | --- |
| One photograph, once warm | 832 ms | about 240 ms (216 to 246) |
| A face search after the first | 640 ms (installed app) | 190 ms |
| Closing after recognition ran | 5.5 s (installed app) | 0.8 s |
| Index work per photograph, 50,000 faces (calculated from its steps) | about 720 ms | about 165 ms |

Every box and every face vector of the 404 faces is identical before and after, and so are the people
made from them.

## Limits

- The first search or photograph after opening still waits for the worker to start and load the
  models (about 3.6 s in the installed app).
- A video still finds and settles faces in turn: 120 s of 1080p takes about 26 s.
- Up to two more decoded photographs are in memory while a batch runs.
