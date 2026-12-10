# System FFmpeg and fallback — 2026-12-10

The owner approved using a compatible system FFmpeg/ffprobe pair, falling back to the verified local package or an on-demand download of the pinned archive. The installer verifies the archive hash and installs locally; photos and biometric data are not transmitted. An explicit development override retains priority. Camera device discovery runs the potentially slow resolution outside the event loop.

The owner reported that the camera works and is laggy; profiling remains deferred. A complete real fallback download has not been verified. The 37 FFmpeg and video-probe unit tests passed, as did scoped Ruff checks. Independent review is required before integration; release licensing of system binaries remains open.
