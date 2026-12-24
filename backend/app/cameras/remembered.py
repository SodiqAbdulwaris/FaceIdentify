"""The cameras of this computer, kept outside any library.

A library holds its own cameras (each is a `CAMERA` Source with a history), so another library
folder would start with none. This file in the local state root names them once more, only by
display name and device, and `CameraService.carry_over` adds the missing ones to the library that is
opened. It is a convenience: a file that is missing or cannot be trusted is `None`, and the caller
starts it again from the open library.
"""

import json
import os
import threading
from pathlib import Path

from backend.infrastructure.media.camera import CaptureDevice

FILE_NAME = "cameras.json"


def device_key(device: CaptureDevice) -> str:
    """Names are not unique across drivers, paths are."""
    return device.path or device.name


class RememberedCameras:
    """Display names and devices, one for each device. Safe to share between threads."""

    def __init__(self, directory: Path) -> None:
        self._file = directory / FILE_NAME
        self._lock = threading.Lock()

    def read(self) -> list[tuple[str, CaptureDevice]] | None:
        try:
            items = json.loads(self._file.read_text(encoding="utf-8"))["cameras"]
            found = [(i["display_name"], CaptureDevice(i["name"], i["path"])) for i in items]
        except (OSError, ValueError, KeyError, TypeError):
            return None
        for name, device in found:
            texts = [name, device.name] + ([] if device.path is None else [device.path])
            if not all(isinstance(text, str) and text.strip() for text in texts):
                return None
        return found

    def write(self, cameras: list[tuple[str, CaptureDevice]]) -> None:
        with self._lock:
            self._write(cameras)

    def add(self, display_name: str, device: CaptureDevice) -> None:
        with self._lock:
            self._write([*self._without(device), (display_name, device)])

    def forget(self, device: CaptureDevice) -> None:
        with self._lock:
            self._write(self._without(device))

    def _without(self, device: CaptureDevice) -> list[tuple[str, CaptureDevice]]:
        return [c for c in self.read() or [] if device_key(c[1]) != device_key(device)]

    def _write(self, cameras: list[tuple[str, CaptureDevice]]) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        items = [{"display_name": n, "name": d.name, "path": d.path} for n, d in cameras]
        partial = self._file.with_suffix(".partial")
        partial.write_text(json.dumps({"cameras": items}, indent=1), encoding="utf-8")
        os.replace(partial, self._file)  # the old list or the new one, never half of either
