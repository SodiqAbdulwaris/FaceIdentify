# Camera: smooth preview, black picture, joined visits, and a stop that does not hang

- **Date:** 2026-12-23
- **Milestone:** M7 (TST-071, still open)
- **Status:** built and tested; the owner confirmed the preview is smooth on the real camera

## What was wrong, and what changed

**The live picture lagged.** The screen asked for one picture a second, and a picture was available
only once detection had finished with it. ffmpeg now reads 15 pictures a second
(`sample_fps * PREVIEW_EVERY`); `FfmpegFrameSource` gives recognition every third, so it still
samples 5, and `view` is the newest picture read, for the preview. The screen asks for the next one
50 ms after the last arrives. Making a preview from a full HD picture went from about 34 to 10 ms,
plus about 4 ms for the JPEG. The face outlines are the last detected ones, so they can trail a fast
movement by a fraction of a second.

**A closed privacy shutter showed "On" over a black box.** The owner's laptop goes on sending black
pictures, so nothing disconnects and the session has nothing to reconnect to. The session status has
a new field, `dark`: true once ten sampled pictures in a row (about two seconds) are very dark and
flat. (The first version asked for a mean below 4; the owner's shutter gives exactly 4, so nothing
was said. Found on the real camera the same day.) The screen then says to check the shutter.

**One visit was recorded as several.** Recorded on the owner's camera: twice, three one-face visits
of the same person in under 1.5 seconds. The tracker matches by position, so a face that moves too
far between two samples started a new track and a new visit. When a visit is new (its first three
frames) and somebody who was in view within the encounter gap is not in the frame, their best
sightings are now embedded and compared; the most alike, at a cosine of 0.25 or more, is the visit
that goes on. Two faces ever seen in one frame are never joined. A comparison that fails joins
nothing and does not end the session.

**A backend could stay for ever after its window was killed**, with the library locked against the
next start. Seen on the owner's machine and inspected: no connection or request was left and the stop
had been asked for, but uvicorn was in asyncio's `Server.wait_closed()`, which did not return. That one
wait is now limited to five seconds (`CLOSE_SECONDS`). Requests still running are waited for as
before, without a limit: one may still be writing to the library.

## Decisions (owner asked for the fixes; the values are the agent's and reversible)

- **Position never joins two visits.** Two people passing one after the other stay two visits, so the
  comparison is by face. The first version used the policy's 0.45; on the real camera three blurred
  faces of one person scored 0.28, 0.34 and 0.42 against each other and stayed three visits. In this
  project's measurement 99% of different-person pairs score under 0.164 and 99.9% under 0.326. Between
  0.25 and 0.45 the join may be wrong, so the best face of each part is always recorded (at most
  three parts); the frozen policy names a visit only if all its faces agree, so a second person joined
  by mistake leaves it unnamed. The comparison itself is stored nowhere.
- **Recognition keeps its rate, limits and settings.** Which instants are sampled shifts slightly,
  because one picture in three is taken from the faster stream.
- "Frames skipped" still counts sampled frames only.

## The real-camera check (owner, 2026-11-14 and 2026-12-23)

Scratch libraries, real `buffalo_l` models on DirectML (RTX 4070), deleted afterwards. The November
results were not recorded at the time.

| Check | Result |
|---|---|
| A named person's visit | filed under their name automatically, twice (0.68 and 0.72), 2026-11-14 |
| Search with the camera, session stopped | the named person first (0.69), 2026-11-14 |
| App ended from Task Manager during a session | camera process gone, earlier visits kept, camera off after the restart, a new session ran, 2026-11-14 |
| Visits after the fixes | one visit of 11.6 seconds with three faces, 2026-12-23 |
| Live picture | smooth (owner), 2026-12-23 |
| Privacy shutter | the camera gives black pictures, so it cannot show reconnection; the screen now says the picture is black, 2026-12-23 |
| Deleting one visit, then the day | both gone: no visit, face or vector left, and all 21 face files deleted from disk, 2026-12-23 |

**Still open for TST-071:** reconnection on a real camera (it needs the device disabled or
unplugged) and a visitor nobody knows shown as "Not recognised" (every face recorded in these sessions
was matched to someone).

## Verification

- New tests: a jumping face is one visit, another person right after is not joined, comparisons are
  bounded, a face that cannot be embedded joins no one, the live picture is ahead of the sampled one,
  the black notice comes and goes, and a stop finishes when `wait_closed()` never returns. The joining
  tests fail without `_join`, and the stop test hangs without the limit.
- `backend/app/cameras` (changed files) and `camera.py`: 100% line and branch coverage.
- Ruff, format, mypy, web typecheck, lint and tests: clean. Full gate: CI on the pull request.

## Not covered

- **A request still running when the window is killed keeps the old backend, and the library, until
  it ends.** Seen on 2026-12-23 with an FFmpeg download (about four minutes). Not changed here:
  cutting requests off could stop an import half way.
- The black level is fixed: a completely dark, featureless view can also be called black.
