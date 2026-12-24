"""The cameras of this computer, kept outside any library.

A library holds its own cameras (each is a `CAMERA` Source with a history), so another library
folder would start with none. This file in the local state root names them once more, only by
display name and device, and `CameraService.carry_over` adds the missing ones to the library that is
opened. It is a convenience: a file that is missing or cannot be trusted is an empty list, which the
open library fills again.
"""

import json
import logging
import os
import threading
from pathlib import Path

from backend.infrastructure.media.camera import CaptureDevice

logger = logging.getLogger(__name__)

FILE_NAME = "cameras.json"


def device_key(device: CaptureDevice) -> str:
    """Names are not unique across drivers, paths are."""
    return device.path or device.name


class RememberedCameras:
    """Display names and devices, one for each device, and the devices the user removed (another
    library can still have one, which must not bring it back). Safe to share between threads."""

    def __init__(self, directory: Path) -> None:
        self._file = directory / FILE_NAME
        self._lock = threading.Lock()

    def merge(self, here: list[tuple[str, CaptureDevice]]) -> list[tuple[str, CaptureDevice]]:
        """Remember the open library's cameras, and return those it lacks."""
        with self._lock:
            cameras, removed = self._read()
            held = {device_key(device) for _, device in here}
            known = {device_key(device) for _, device in cameras} | removed
            missing = [camera for camera in cameras if device_key(camera[1]) not in held]
            new = {device_key(c[1]): c for c in here if device_key(c[1]) not in known}
            if new:
                try:
                    self._write([*cameras, *new.values()], removed)
                except OSError:  # (what was read still counts; the next start tries again)
                    logger.exception("this library's cameras could not be remembered")
            return missing

    def add(self, display_name: str, device: CaptureDevice) -> None:
        with self._lock:
            cameras, removed = self._read()
            kept = [c for c in cameras if device_key(c[1]) != device_key(device)]
            self._write([*kept, (display_name, device)], removed - {device_key(device)})

    def forget(self, device: CaptureDevice) -> None:
        with self._lock:
            cameras, removed = self._read()
            kept = [c for c in cameras if device_key(c[1]) != device_key(device)]
            self._write(kept, removed | {device_key(device)})

    def _read(self) -> tuple[list[tuple[str, CaptureDevice]], set[str]]:
        try:
            saved = json.loads(self._file.read_text(encoding="utf-8"))
            found = [
                (i["display_name"], CaptureDevice(i["name"], i["path"])) for i in saved["cameras"]
            ]
            removed = set(saved["removed"])
        except (
            FileNotFoundError,
            ValueError,
            KeyError,
            TypeError,
        ):  # (none yet, or not to be trusted)
            return [], set()
        for name, device in found:
            texts = [name, device.name] + ([] if device.path is None else [device.path])
            if not all(isinstance(text, str) and text.strip() for text in texts):
                return [], set()
        return found, removed

    def _write(self, cameras: list[tuple[str, CaptureDevice]], removed: set[str]) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        items = [{"display_name": n, "name": d.name, "path": d.path} for n, d in cameras]
        text = json.dumps({"cameras": items, "removed": sorted(removed)}, indent=1)
        partial = self._file.with_suffix(".partial")
        partial.write_text(text, encoding="utf-8")
        os.replace(partial, self._file)  # the old list or the new one, never half of either
