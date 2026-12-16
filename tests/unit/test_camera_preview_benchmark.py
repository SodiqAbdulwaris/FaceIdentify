"""Synthetic preview markers survive the JPEG encoding used by the route."""

import io
import sys
from pathlib import Path
from unittest.mock import Mock

import anyio
import pytest
from PIL import Image

from backend.infrastructure.media.camera import CameraStreamError
from benchmarks.camera_preview_synthetic import (
    PRODUCER,
    Measurement,
    SyntheticSource,
    decoded_sequence,
    no_media_tools,
    profile,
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
        replacements_before=5,
        replacements_after=8,
    )
    assert result["reader_buffer_replacements"] == 3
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
        report(measurements, 1.0, replacements_before=0, replacements_after=0)


def test_independent_source_keeps_latest_frame_and_stops() -> None:
    # Run the benchmark's producer without pacing; read only after it exits.
    source = SyntheticSource([sys.executable, "-u", "-c", PRODUCER, "256", "0"])
    source.start()
    try:
        assert source.wait_ended(10)
        frame = source.latest(0)
        assert frame.sequence == 256
        assert source.dropped == 255
        assert source.time_for(256) == frame.received_at
        buffer = io.BytesIO()
        Image.fromarray(frame.pixels).save(buffer, format="JPEG", quality=75)
        assert decoded_sequence(buffer.getvalue()) == frame.sequence
    finally:
        source.stop()
        source.stop()


def test_profile_fails_when_producer_exits_before_preview(tmp_path: Path) -> None:
    source = SyntheticSource([sys.executable, "-c", "raise SystemExit(17)"])

    async def run() -> None:
        await profile(2, 0.01, tmp_path, source=source)

    with pytest.raises(RuntimeError, match=r"synthetic producer exited.*exit code 17"):
        anyio.run(run)


def test_profile_fails_if_producer_stops_during_polling(tmp_path: Path) -> None:
    class KillAfterFirstResponse(SyntheticSource):
        def time_for(self, sequence: int) -> float:
            received = super().time_for(sequence)
            assert self._process is not None
            self._process.terminate()
            self._process.wait(timeout=10)
            return received

    async def run() -> None:
        await profile(2, 0.01, tmp_path, source=KillAfterFirstResponse())

    with pytest.raises(RuntimeError, match="synthetic producer exited"):
        anyio.run(run)


def test_stream_failure_reports_reader_cause() -> None:
    producer = (
        "import sys, threading; sys.stdout.buffer.write(b'bad\\n'); "
        "sys.stdout.buffer.flush(); threading.Event().wait()"
    )
    source = SyntheticSource([sys.executable, "-u", "-c", producer])
    source.start()
    try:
        assert source.wait_ended(10)
        with pytest.raises(RuntimeError, match="synthetic stream failed.*not a PPM frame"):
            source.check_running()
    finally:
        source.stop()


def test_exit_between_process_poll_and_reader_check_is_reported(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = SyntheticSource()
    process = Mock()
    process.poll.side_effect = [None, 17]
    monkeypatch.setattr(source, "_process", process)
    monkeypatch.setattr(source, "wait_ended", lambda _timeout: True)
    first_failure = CameraStreamError("first failure")
    source._first_failure = first_failure
    source._failure = CameraStreamError("later failure")

    with pytest.raises(RuntimeError, match="producer exited.*exit code 17") as caught:
        source.check_running()

    assert caught.value.__cause__ is first_failure
    assert process.poll.call_count == 2
