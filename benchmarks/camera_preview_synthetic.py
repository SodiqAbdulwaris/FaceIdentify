"""Measure the synthetic camera session-to-preview route (no camera or models).

Run from the repository root with the development dependencies installed:
    uv run python -m benchmarks.camera_preview_synthetic --samples 12 --interval 1

The scratch library is created under the system temporary directory and its path is printed.
This exercises an in-process ASGI request, not a socket, WebView, FFmpeg, or a real device.
A producer generates frames independently at approximately 5 fps (sleep after each frame);
the production pipe reader counts unread frames replaced in its one-frame buffer. This models
neither real capture nor inference. Polling waits after each response,
unlike the frontend scheduler. Optional --detection-delay simulates a fixed processing delay;
it is not a measurement of real inference.
"""

import argparse
import io
import json
import math
import sys
import tempfile
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import anyio
import numpy as np
import pytest
from PIL import Image

from backend.app.cameras.session import CameraSettings
from backend.app.runtime.perception_client import Detected
from backend.infrastructure.media.camera import (
    CameraError,
    CameraStreamError,
    CaptureDevice,
    FfmpegFrameSource,
    LiveFrame,
)
from tests.fixtures import api as api_fixture
from tests.fixtures.api import processing_app
from tests.fixtures.camera_pipeline import PaintedCameraPerception
from tests.fixtures.deterministic import FrozenClock, SeededUUIDs


def sequence_pixels(sequence: int) -> np.ndarray[Any, np.dtype[np.uint8]]:
    pixels = np.zeros((120, 160, 3), dtype=np.uint8)
    for bit in range(16):
        if sequence & (1 << bit):
            pixels[10:20, bit * 10 : bit * 10 + 10] = 255
    return pixels


def decoded_sequence(data: bytes) -> int:
    image = Image.open(io.BytesIO(data)).convert("L")
    pixels = np.asarray(image, dtype=np.uint8)
    return sum(1 << bit for bit in range(16) if pixels[15, bit * 10 + 5] > 127)


# This subprocess emits only generated RGB PPM frames. It does not invoke a media tool.
PRODUCER = r"""
import sys
import time

out = sys.stdout.buffer
count = int(sys.argv[1]) if len(sys.argv) > 1 else 65535
delay = float(sys.argv[2]) if len(sys.argv) > 2 else 0.2
for sequence in range(1, count + 1):
    pixels = bytearray(160 * 120 * 3)
    for bit in range(16):
        if sequence & (1 << bit):
            for y in range(10, 20):
                start = (y * 160 + bit * 10) * 3
                pixels[start:start + 30] = b"\xff" * 30
    out.write(b"P6\n160 120\n255\n")
    out.write(pixels)
    out.flush()
    time.sleep(delay)
"""


class SyntheticSource(FfmpegFrameSource):
    """Use the production pipe reader on generated frames from an independent producer."""

    def __init__(self, command: Sequence[str] | None = None) -> None:
        super().__init__(command or [sys.executable, "-u", "-c", PRODUCER], clock=time.perf_counter)
        self._times_lock = threading.Lock()
        self._times: dict[int, float] = {}
        self._first_failure: CameraError | None = None

    def latest(self, timeout: float) -> LiveFrame:
        try:
            frame = super().latest(timeout)
        except CameraError as error:
            with self._times_lock:
                if self._first_failure is None:
                    self._first_failure = error
            raise
        with self._times_lock:
            self._times[frame.sequence] = frame.received_at
        return frame

    def check_running(self) -> None:
        code = self._process.poll() if self._process is not None else None
        ended = self.wait_ended(0)
        if code is None and not ended:
            return
        if code is None and ended and self._process is not None:
            code = self._process.poll()
        if code is not None and not ended:
            self.wait_ended(1)  # Allow the reader to retain its stderr diagnosis.
        with self._condition:
            stream_failure = self._failure
        with self._times_lock:
            failure = self._first_failure or stream_failure
        details = []
        if code is not None:
            details.append(f"exit code {code}")
        if failure is not None:
            details.append(f"{type(failure).__name__}: {failure}")
        outcome = "producer exited" if code is not None else "stream failed"
        raise RuntimeError(
            f"synthetic {outcome} during measurement ({'; '.join(details)})"
        ) from failure

    def time_for(self, sequence: int) -> float:
        with self._times_lock:
            return self._times[sequence]


def summary(values: list[float]) -> dict[str, float]:
    return {"min": min(values), "median": float(np.median(values)), "max": max(values)}


def no_media_tools() -> None:
    raise RuntimeError("the synthetic preview benchmark must not access media tools")


@dataclass(frozen=True)
class Measurement:
    sequence: int
    received: float
    request_start: float
    response_end: float


def report(
    measurements: list[Measurement],
    interval: float,
    *,
    replacements_before: int,
    replacements_after: int,
) -> dict[str, Any]:
    if len(measurements) < 2 or not math.isfinite(interval) or interval <= 0:
        raise ValueError("at least two measurements and a positive finite interval are required")
    if replacements_before < 0 or replacements_after < replacements_before:
        raise ValueError("invalid replacement counts")
    for measurement in measurements:
        times = (measurement.received, measurement.request_start, measurement.response_end)
        if (
            measurement.sequence <= 0
            or not all(math.isfinite(value) for value in times)
            or measurement.received > measurement.response_end
            or measurement.request_start > measurement.response_end
        ):
            raise ValueError("invalid sequence or measurement timestamps")
    pairs = list(zip(measurements, measurements[1:], strict=False))
    if any(
        later.sequence < earlier.sequence or later.request_start < earlier.response_end
        for earlier, later in pairs
    ):
        raise ValueError("sequence regressed or requests overlap")
    return {
        "samples": len(measurements),
        "reader_buffer_replacements": replacements_after - replacements_before,
        "requested_poll_interval_s": interval,
        "observed_poll_interval_ms": summary(
            [(later.request_start - earlier.request_start) * 1000 for earlier, later in pairs]
        ),
        "source_to_response_ms": summary(
            [(m.response_end - m.received) * 1000 for m in measurements]
        ),
        "in_process_request_ms": summary(
            [(m.response_end - m.request_start) * 1000 for m in measurements]
        ),
        "sequences": [m.sequence for m in measurements],
        "consecutive_repeats": sum(a.sequence == b.sequence for a, b in pairs),
    }


async def profile(
    samples: int,
    interval: float,
    scratch: Path,
    detection_delay: float = 0.0,
    *,
    source: SyntheticSource | None = None,
) -> dict[str, Any]:
    source = source or SyntheticSource()
    opened = False

    class SyntheticPerception(PaintedCameraPerception):
        def detect(self, pixels: np.ndarray[Any, np.dtype[np.uint8]]) -> Detected:
            if detection_delay:
                time.sleep(detection_delay)
            return super().detect(pixels)

    patch = pytest.MonkeyPatch()
    patch.setattr(api_fixture, "installed_tools", no_media_tools)

    def open_source(_device: CaptureDevice, _settings: CameraSettings) -> SyntheticSource:
        nonlocal opened
        if opened:
            raise CameraStreamError("synthetic source cannot be reopened")
        opened = True
        assert source is not None
        return source

    try:
        async with processing_app(
            scratch, FrozenClock(), SeededUUIDs(), patch,
            perceive=SyntheticPerception, open_camera=open_source,
        ) as api:  # fmt: skip
            configured = await api.client.post(
                "/api/v1/cameras", json={"display_name": "Synthetic", "device_name": "Synthetic"}
            )
            configured.raise_for_status()
            camera = configured.json()["id"]
            started = await api.client.post(f"/api/v1/cameras/{camera}/start")
            started.raise_for_status()
            try:
                deadline = time.monotonic() + 20
                while True:
                    source.check_running()
                    response = await api.client.get(f"/api/v1/cameras/{camera}/preview")
                    source.check_running()
                    if response.status_code == 200:
                        break
                    if time.monotonic() >= deadline:
                        raise RuntimeError(f"no preview: HTTP {response.status_code}")
                    await anyio.sleep(0.05)

                measurements: list[Measurement] = []
                replacements_before = source.dropped
                replacements_after = replacements_before
                for index in range(samples):
                    source.check_running()
                    began = time.perf_counter()
                    response = await api.client.get(f"/api/v1/cameras/{camera}/preview")
                    ended = time.perf_counter()
                    if index + 1 == samples:
                        replacements_after = source.dropped
                    source.check_running()
                    response.raise_for_status()
                    sequence = decoded_sequence(response.content)
                    measurements.append(
                        Measurement(sequence, source.time_for(sequence), began, ended)
                    )
                    if index + 1 < samples:
                        await anyio.sleep(interval)
                return {
                    **report(
                        measurements,
                        interval,
                        replacements_before=replacements_before,
                        replacements_after=replacements_after,
                    ),
                    "artificial_detection_delay_s": detection_delay,
                }
            finally:
                stopped = await api.client.post(f"/api/v1/cameras/{camera}/stop")
                stopped.raise_for_status()
    finally:
        try:
            source.stop()
        finally:
            patch.undo()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=12)
    parser.add_argument("--interval", type=float, default=1.0)
    parser.add_argument("--detection-delay", type=float, default=0.0)
    args = parser.parse_args()
    if not 2 <= args.samples <= 500 or not 0 < args.interval <= 10:
        parser.error("samples must be 2..500 and interval must be >0 and <=10 seconds")
    if not math.isfinite(args.detection_delay) or not 0 <= args.detection_delay <= 2:
        parser.error("detection delay must be between 0 and 2 seconds")
    scratch = Path(tempfile.mkdtemp(prefix="faceidentify-camera-preview-"))
    result = anyio.run(profile, args.samples, args.interval, scratch, args.detection_delay)
    print(json.dumps({"scratch": str(scratch), **result}, indent=2))


if __name__ == "__main__":
    main()
