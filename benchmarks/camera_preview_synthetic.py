"""Measure the synthetic camera session-to-preview route (no camera or models).

Run from the repository root with the development dependencies installed:
    uv run python -m benchmarks.camera_preview_synthetic --samples 12 --interval 1

The scratch library is created under the system temporary directory and its path is printed.
This exercises an in-process ASGI request, not a socket, WebView, FFmpeg, or a real device.
The source generates a frame only when requested; it does not model an independently paced
camera or dropped frames. Polling waits after each response, unlike the frontend scheduler.
"""

import argparse
import io
import json
import math
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import anyio
import numpy as np
import pytest
from PIL import Image

from backend.app.cameras.session import CameraSettings
from backend.infrastructure.media.camera import CameraStreamError, CaptureDevice, LiveFrame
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


class SyntheticSource:
    """Paced synthetic frames; timing begins at this source, after any real camera/FFmpeg."""

    def __init__(self) -> None:
        self.stopped = threading.Event()
        self.sequence = 0
        self.times: dict[int, float] = {}
        self.dropped = 0

    def start(self) -> None:
        pass

    def latest(self, timeout: float) -> LiveFrame:
        if self.stopped.wait(min(0.2, timeout)):
            raise CameraStreamError("stopped")
        self.sequence += 1
        if self.sequence >= 65536:
            raise CameraStreamError("synthetic sequence exhausted")
        pixels = sequence_pixels(self.sequence)
        received = time.perf_counter()
        self.times[self.sequence] = received
        return LiveFrame(self.sequence, received, pixels)

    def stop(self) -> None:
        self.stopped.set()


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


def report(measurements: list[Measurement], interval: float) -> dict[str, Any]:
    if len(measurements) < 2 or not math.isfinite(interval) or interval <= 0:
        raise ValueError("at least two measurements and a positive finite interval are required")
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


async def profile(samples: int, interval: float, scratch: Path) -> dict[str, Any]:
    source = SyntheticSource()
    patch = pytest.MonkeyPatch()
    patch.setattr(api_fixture, "installed_tools", no_media_tools)

    def open_source(_device: CaptureDevice, _settings: CameraSettings) -> SyntheticSource:
        return source

    try:
        async with processing_app(
            scratch, FrozenClock(), SeededUUIDs(), patch,
            perceive=PaintedCameraPerception, open_camera=open_source,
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
                    response = await api.client.get(f"/api/v1/cameras/{camera}/preview")
                    if response.status_code == 200:
                        break
                    if time.monotonic() >= deadline:
                        raise RuntimeError(f"no preview: HTTP {response.status_code}")
                    await anyio.sleep(0.05)

                measurements: list[Measurement] = []
                for index in range(samples):
                    began = time.perf_counter()
                    response = await api.client.get(f"/api/v1/cameras/{camera}/preview")
                    ended = time.perf_counter()
                    response.raise_for_status()
                    sequence = decoded_sequence(response.content)
                    measurements.append(Measurement(sequence, source.times[sequence], began, ended))
                    if index + 1 < samples:
                        await anyio.sleep(interval)
                return report(measurements, interval)
            finally:
                stopped = await api.client.post(f"/api/v1/cameras/{camera}/stop")
                stopped.raise_for_status()
    finally:
        patch.undo()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=12)
    parser.add_argument("--interval", type=float, default=1.0)
    args = parser.parse_args()
    if not 2 <= args.samples <= 500 or not 0 < args.interval <= 10:
        parser.error("samples must be 2..500 and interval must be >0 and <=10 seconds")
    scratch = Path(tempfile.mkdtemp(prefix="faceidentify-camera-preview-"))
    result = anyio.run(profile, args.samples, args.interval, scratch)
    print(json.dumps({"scratch": str(scratch), **result}, indent=2))


if __name__ == "__main__":
    main()
