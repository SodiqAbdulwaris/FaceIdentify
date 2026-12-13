"""Synthetic preview markers survive the JPEG encoding used by the route."""

import io

import pytest
from PIL import Image

from benchmarks.camera_preview_synthetic import decoded_sequence, sequence_pixels


@pytest.mark.parametrize("sequence", [1, 255, 256, 21845, 32768, 65535])
def test_sequence_survives_jpeg(sequence: int) -> None:
    buffer = io.BytesIO()
    Image.fromarray(sequence_pixels(sequence)).save(buffer, format="JPEG", quality=75)
    assert decoded_sequence(buffer.getvalue()) == sequence
