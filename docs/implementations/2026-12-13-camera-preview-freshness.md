# Synthetic camera preview freshness

- **Date:** 2026-12-13
- **Milestone / tracker IDs:** M7 camera follow-up; TST-071 remains open
- **Status:** partial; synthetic backend measurement only
- **Commits:** `perf: profile camera preview freshness`

## What changed and why

The existing opt-in preview benchmark generated a frame only when the session asked for one.
It now feeds generated PPM images from a separate Python process, approximately five per second,
through the production pipe parser and its one-frame buffer. It records the receipt time of each
frame taken by the session and reports reader-buffer replacements. An optional fixed artificial
detection delay permits an overload experiment. A focused test verifies newest-frame replacement,
timestamp association and stopping with a finite synthetic producer. No product behavior or
camera, privacy, recognition or retention settings changed.

## Measurement and limits

Two runs on 2026-12-13 used 12 samples each, a one-second sleep after each response, generated
blank frames and fake perception. They ran after the timed-window counter fix was applied and
before it was committed in `fix: validate synthetic preview measurements`. Without added delay,
receipt-to-response minimum/median/maximum
was 57.1/130.7/189.5 ms, in-process request duration 6.2/6.9/8.5 ms, and reader-buffer
replacements zero. With an artificial 0.4-second delay per detection, these values were
438.3/696.6/977.5 ms, 6.2/7.1/9.4 ms and 27 replacements. Neither run repeated a preview
sequence. These are descriptive samples, not thresholds or real-model performance.

The replacement count covers frames the pipe reader replaced before the session took them, during
the timed polling window; it is
not a count of frames lost in a device or upstream pipe. The timer begins when the reader has
parsed a frame, not when the producer generated it. The in-process request excludes physical
capture, FFmpeg, real inference and contention, network/socket, WebView decoding and display.
Fake blank frames do not exercise encounter recording. Sleep-after-response is not the frontend
scheduler. These results cannot identify the cause of the reported camera lag or prove
camera-to-display latency.

## Verification

`python -m benchmarks.camera_preview_synthetic --samples 12 --interval 1`, then the same command
with `--detection-delay 0.4`, completed in isolated temporary user-state directories. The script
also created separate temporary synthetic libraries and reported their paths. The focused
`python -m pytest -q tests/unit/test_camera_preview_benchmark.py` passed 21 tests after review fixes;
targeted Ruff and mypy also passed. Whole-repository `python -m ruff format --check .`,
`python -m ruff check .` and `python -m mypy` passed on the initial implementation. The full
backend suite was not run locally: a prior run of that suite touched the default FFmpeg repair
state, and other sessions may be active. CI is the remaining full-suite check. No physical
camera, private media, FFmpeg or real models were used.

## Open issues / follow-ups

Installed-app preview and camera-to-display profiling require explicit authorization for live
camera access. TST-071 and the cause of the reported lag remain open.
