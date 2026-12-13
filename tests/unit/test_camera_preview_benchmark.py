"""Synthetic preview markers survive the JPEG encoding used by the route."""

import io

import pytest
from PIL import Image

from benchmarks.camera_preview_synthetic import (
    Measurement,
    decoded_sequence,
    no_media_tools,
    report,
    sequence_pixels,
)


def test_media_tools_are_refused() -> None:
    with pytest.raises(RuntimeError, match="must not access media tools"):
        no_media_tools()


@pytest.mark.parametrize("sequence", [1, 255, 256, 21845, 32768, 65535])
def test_sequence_survives_jpeg(sequence: int) -> None:
    buffer = io.BytesIO()
    Image.fromarray(sequence_pixels(sequence)).save(buffer, format="JPEG", quality=75)
    assert decoded_sequence(buffer.getvalue()) == sequence


def test_report_calculates_ages_durations_intervals_and_repeats() -> None:
    result = report(
        [
            Measurement(1, received=1.0, request_start=1.1, response_end=1.2),
            Measurement(1, received=1.0, request_start=2.1, response_end=2.3),
            Measurement(3, received=3.1, request_start=3.3, response_end=3.6),
        ],
        interval=1.0,
    )
    assert result["samples"] == 3
    assert result["requested_poll_interval_s"] == 1.0
    assert result["source_to_response_ms"] == pytest.approx(
        {"min": 200.0, "median": 500.0, "max": 1300.0}
    )
    assert result["in_process_request_ms"] == pytest.approx(
        {"min": 100.0, "median": 200.0, "max": 300.0}
    )
    assert result["observed_poll_interval_ms"] == pytest.approx(
        {"min": 1000.0, "median": 1100.0, "max": 1200.0}
    )
    assert result["sequences"] == [1, 1, 3]
    assert result["consecutive_repeats"] == 1


@pytest.mark.parametrize(
    "measurements",
    [
        [],
        [Measurement(1, 1.0, 1.0, 1.1)],
        [Measurement(0, 1.0, 1.0, 1.1), Measurement(1, 2.0, 2.0, 2.1)],
        [Measurement(1, 1.2, 1.0, 1.1), Measurement(2, 2.0, 2.0, 2.1)],
        [Measurement(1, 1.0, 1.2, 1.1), Measurement(2, 2.0, 2.0, 2.1)],
        [Measurement(2, 1.0, 1.0, 1.1), Measurement(1, 2.0, 2.0, 2.1)],
        [Measurement(1, 1.0, 1.0, 2.0), Measurement(2, 1.5, 1.5, 2.1)],
        [Measurement(1, float("nan"), 1.0, 1.1), Measurement(2, 2.0, 2.0, 2.1)],
    ],
)
def test_report_rejects_invalid_measurements(measurements: list[Measurement]) -> None:
    with pytest.raises(ValueError, match="at least|invalid|regressed"):
        report(measurements, 1.0)
