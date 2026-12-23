# FFmpeg download: stops with the app, and errors that say the cause

- **Date:** 2026-12-23
- **Status:** built and tested with synthetic downloads; not yet watched in the installed app

**Closing the app during the first FFmpeg download kept the backend alive**, and the library locked,
until the download ended or its time limit passed. The host now sets `ffmpeg_install.stopping` when
it shuts down, beside the signal that already stops a model download. The download checks it ten
times a second, gives up, and removes its temporary folder. A stopped download is not a failed one,
so it hands back the automatic attempt it had claimed (two are allowed).

**Every failure said "check your connection or security software".** `MediaToolsMissingError` now
carries the advice that fits:

| Cause | Advice |
|---|---|
| `FACEIDENTIFY_FFMPEG_DIR` is set | Remove the setting, which is not supported, and restart |
| Another installation holds the lock | It is being installed now; try again in a few minutes |
| Anything else | Check your connection or security software, then retry |

The code stays `MEDIA_TOOLS_UNAVAILABLE`, and no private path is shown. Retry no longer ignores the
unsupported setting: it used to answer "available" while the camera went on failing.

**Limits:** a DNS lookup in progress cannot be stopped. The library is let go without waiting for it,
but the process may stay until Windows gives up on the lookup. Only the download is stopped: unpacking and checking the archive, once it has arrived,
runs to its end.
