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
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import anyio
import numpy as np
import pytest
from PIL import Image

from backend.app.cameras.session import CameraSettings
from backend.infrastructure.media.camera import CameraStreamError, CaptureDevice, LiveFrame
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


async def profile(samples: int, interval: float, scratch: Path) -> dict[str, Any]:
    source = SyntheticSource()
    patch = pytest.MonkeyPatch()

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

                measurements: list[dict[str, Any]] = []
                starts: list[float] = []
                for index in range(samples):
                    began = time.perf_counter()
                    starts.append(began)
                    response = await api.client.get(f"/api/v1/cameras/{camera}/preview")
                    ended = time.perf_counter()
                    response.raise_for_status()
                    sequence = decoded_sequence(response.content)
                    measurements.append(
                        {
                            "sequence": sequence,
                            "source_to_response_ms": (ended - source.times[sequence]) * 1000,
                            "request_ms": (ended - began) * 1000,
                        }
                    )
                    if index + 1 < samples:
                        await anyio.sleep(interval)
                sequences = [m["sequence"] for m in measurements]
                return {
                    "samples": samples,
                    "requested_poll_interval_s": interval,
                    "observed_poll_interval_ms": summary(
                        [(b - a) * 1000 for a, b in zip(starts, starts[1:], strict=False)]
                    ),
                    "source_to_response_ms": summary(
                        [m["source_to_response_ms"] for m in measurements]
                    ),
                    "in_process_request_ms": summary([m["request_ms"] for m in measurements]),
                    "sequences": sequences,
                    "consecutive_repeats": sum(
                        a == b for a, b in zip(sequences, sequences[1:], strict=False)
                    ),
                }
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
