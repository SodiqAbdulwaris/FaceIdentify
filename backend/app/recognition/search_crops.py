"""Bounded, in-memory face tiles from the exact pixels used for a search."""

import base64
import io
import math
from typing import Any

import numpy as np
from numpy.typing import NDArray
from PIL import Image

MAX_CROPS = 32
MAX_BASE64 = 32 * 1024
MAX_SIDE = 256


def search_crops(pixels: NDArray[np.uint8], faces: list[Any]) -> list[dict[str, Any]]:
    height, width = pixels.shape[:2]
    result: list[dict[str, Any]] = []
    for position, face in enumerate(faces):
        entry: dict[str, Any] = {
            "index": face.index,
            "status": "limit" if position >= MAX_CROPS else "unavailable",
        }
        result.append(entry)
        if position >= MAX_CROPS:
            continue
        box = face.bounding_box
        x, y, w, h = box.x * width, box.y * height, box.width * width, box.height * height
        if not all(math.isfinite(v) for v in (x, y, w, h)) or w <= 0 or h <= 0:
            continue
        side = math.ceil(max(w, h))
        left, top = math.floor(x + w / 2 - side / 2), math.floor(y + h / 2 - side / 2)
        x0, y0 = max(0, left), max(0, top)
        x1, y1 = min(width, left + side), min(height, top + side)
        if x0 >= x1 or y0 >= y1:
            continue
        placement = {
            "x": (x0 - left) / side,
            "y": (y0 - top) / side,
            "width": (x1 - x0) / side,
            "height": (y1 - y0) / side,
        }
        try:
            image = Image.fromarray(pixels[y0:y1, x0:x1])
            image.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
            for fraction in (1.0, 0.75, 0.5, 0.25):
                size = (max(1, int(image.width * fraction)), max(1, int(image.height * fraction)))
                candidate = image if fraction == 1 else image.resize(size, Image.Resampling.LANCZOS)
                for quality in (85, 70, 55):
                    out = io.BytesIO()
                    candidate.save(out, format="JPEG", quality=quality)
                    encoded = base64.b64encode(out.getvalue()).decode("ascii")
                    if len(encoded) <= MAX_BASE64:
                        entry.update(
                            status="available",
                            mime_type="image/jpeg",
                            data_base64=encoded,
                            placement=placement,
                        )
                        break
                if entry["status"] == "available":
                    break
        except (OSError, ValueError, OverflowError, RuntimeError):
            pass
    return result
