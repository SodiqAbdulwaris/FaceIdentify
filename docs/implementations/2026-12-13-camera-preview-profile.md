# Synthetic camera preview profile

- **Date:** 2026-12-13
- **Milestone / tracker IDs:** M7 camera follow-up; TST-071 remains open
- **Status:** partial; synthetic backend measurement only
- **Commits:** `perf: profile synthetic camera preview`

## What changed and why

The owner reported lag and asked for profiling before optimization. The opt-in
`benchmarks/camera_preview_synthetic.py` exercises a camera session and the authenticated preview
route on a fresh temporary library with generated blank images, sequence markers and fake
perception. It refuses media-tool access, so the fixture cannot select or repair the app's FFmpeg.
It records source-delivery-to-response age, in-process request duration, request-start
intervals and consecutive repeated sequences. It fails on HTTP errors. The temporary path is
printed and left for inspection; it contains only synthetic scratch state. No production behavior
or recognition policy changes. Marker round-trip tests check JPEG decoding.

## Measurement and limits

One run on 2026-12-13, 12 samples with a one-second sleep after each response: source delivery to
response minimum/median/maximum 3.9/182.1/195.9 ms; request duration 3.9/4.2/8.5 ms; observed
request-start intervals 1007.9/1011.7/1018.2 ms; no consecutive repeated sequence. These are
descriptive results from this synthetic run, not performance thresholds. The frontend currently
requests the preview every second, as recorded by the delegated M7 step 5 decision.

The source produces a frame only when requested; it does not simulate an independently paced
camera or dropped frames. Blank frames and fake perception exercise neither real inference nor
encounter recording. The in-process ASGI request excludes physical capture, FFmpeg, socket,
WebView decoding and display; the benchmark's sleep-after-response is not the frontend scheduler.
These results cannot identify the cause of the owner's observed lag or prove installed-app behavior.

## Verification

From this worktree, using the existing development Python environment:
`python -m benchmarks.camera_preview_synthetic --samples 12 --interval 1` produced the results
above; `python -m pytest -q tests/unit/test_camera_preview_benchmark.py` passed 16 tests;
`python -m ruff check benchmarks/camera_preview_synthetic.py tests/unit/test_camera_preview_benchmark.py`
passed and Ruff format reported both files already formatted. Whole-repository Ruff and mypy passed.
An initial full backend run was stopped after failures; a repeat stopped at the first failure
(`test_the_real_capture_reports_a_missing_device`: expected `CAMERA_DISCONNECTED`, received
`AssertionError`; 374 passed). It used the fixture's default FFmpeg state because no scratch state
was configured. The attempted checks created a repair-attempt marker and temporary FFmpeg directory
in the app's default local state; they were left untouched. This may consume one automatic repair
attempt until the normal recovery flow resets it. Full checks and review are recorded in the PR.

## Open issues / follow-ups

Verify preview, search and capture in the installed app with a scratch library, then profile the
actual camera-to-display path, inference and contention before choosing an optimization. No
installed visual check was performed in this session. Recognition remains uncalibrated and the
guarded folder, export and backfill workflows remain blocked.
