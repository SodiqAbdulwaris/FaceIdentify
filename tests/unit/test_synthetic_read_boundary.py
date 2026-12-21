"""Synthetic process checks; these do not establish real redirector safety."""

import multiprocessing as mp
import threading
from typing import Any

import pytest

from tests.fixtures.synthetic_read_boundary import SyntheticController


def ready_event() -> object:
    return mp.get_context("spawn").Event()


def exercise_cleanup_exception(report: Any) -> None:
    def fail_after_close(pipe: Any) -> None:
        pipe.close()
        raise RuntimeError("synthetic cleanup failure")

    controller = SyntheticController(close_receive=fail_after_close)
    first = controller.read("ok", ready_event(), 2)
    busy = controller.read("ok", ready_event(), 1)
    report.send((first, busy, controller.wait_idle(0.1)))
    report.close()


def test_unexpected_cleanup_failure_retains_slot_in_owned_process() -> None:
    ctx = mp.get_context("spawn")
    receive, send = ctx.Pipe(duplex=False)
    child = ctx.Process(target=exercise_cleanup_exception, args=(send,))
    child.start()
    send.close()
    try:
        assert receive.poll(15)
        assert receive.recv() == (("timeout", b""), ("busy", b""), False)
        child.join(10)
        assert child.exitcode == 0
    finally:
        if child.is_alive():
            child.terminate()
            child.join(10)
        receive.close()
        if not child.is_alive():
            child.close()


@pytest.mark.parametrize("mode", ["malformed", "partial", "oversized", "crash"])
def test_invalid_child_response_and_fresh_retry(mode: str) -> None:
    controller = SyntheticController()
    assert controller.read(mode, ready_event(), 10) == ("invalid", b"")
    assert controller.read("ok", ready_event(), 10) == ("ok", b"generated image bytes")


@pytest.mark.parametrize("mode", ["acquisition_stall", "read_stall"])
def test_stalled_attempt_times_out_and_retry_succeeds(mode: str) -> None:
    controller = SyntheticController()
    ready = ready_event()
    outcome: list[tuple[str, bytes]] = []
    thread = threading.Thread(target=lambda: outcome.append(controller.read(mode, ready, 2)))
    thread.start()
    assert ready.wait(10)  # type: ignore[attr-defined]
    thread.join(10)
    assert not thread.is_alive()
    assert outcome == [("timeout", b"")]
    assert controller.read("ok", ready_event(), 10) == ("ok", b"generated image bytes")


def test_cancel_after_child_ready() -> None:
    controller = SyntheticController()
    ready = ready_event()
    cancel = threading.Event()
    outcome: list[tuple[str, bytes]] = []
    thread = threading.Thread(
        target=lambda: outcome.append(controller.read("read_stall", ready, 10, cancel))
    )
    thread.start()
    assert ready.wait(10)  # type: ignore[attr-defined]
    cancel.set()
    thread.join(10)
    assert not thread.is_alive()
    assert outcome == [("cancelled", b"")]
    assert controller.read("ok", ready_event(), 10) == ("ok", b"generated image bytes")


def test_stalled_start_retains_capacity_until_resolved() -> None:
    entered = threading.Event()
    release = threading.Event()

    def launch(process: object) -> None:
        entered.set()
        release.wait()
        process.start()  # type: ignore[attr-defined]

    controller = SyntheticController(launch=launch)
    outcome: list[tuple[str, bytes]] = []
    thread = threading.Thread(
        target=lambda: outcome.append(controller.read("ok", ready_event(), 1))
    )
    thread.start()
    try:
        assert entered.wait(10)
        thread.join(10)
        assert outcome == [("timeout", b"")]
        assert controller.read("ok", ready_event(), 1) == ("busy", b"")
    finally:
        release.set()
    # Wait for the owned startup/cleanup thread rather than starting an unbounded replacement.
    assert controller.wait_idle(10)
    assert controller.read("ok", ready_event(), 10) == ("ok", b"generated image bytes")


def test_launch_exception_after_start_reaps_owned_child() -> None:
    first = True

    def launch(process: object) -> None:
        nonlocal first
        process.start()  # type: ignore[attr-defined]
        if first:
            first = False
            raise OSError("synthetic launch failure")

    controller = SyntheticController(launch=launch)
    assert controller.read("ok", ready_event(), 10) == ("invalid", b"")
    assert controller.read("ok", ready_event(), 10) == ("ok", b"generated image bytes")


def test_stuck_receiver_keeps_slot_after_pipe_is_closed() -> None:
    entered = threading.Event()
    release = threading.Event()
    pipes: list[Any] = []

    def stuck_receive(pipe: Any, result: Any) -> None:
        pipes.append(pipe)
        entered.set()
        release.wait()

    controller = SyntheticController(receive=stuck_receive)
    outcome: list[tuple[str, bytes]] = []
    thread = threading.Thread(
        target=lambda: outcome.append(controller.read("ok", ready_event(), 1))
    )
    thread.start()
    try:
        assert entered.wait(10)
        thread.join(10)
        assert outcome == [("timeout", b"")]
        assert pipes[0].closed
        assert not controller.wait_idle(0.1)
        assert controller.read("ok", ready_event(), 1) == ("busy", b"")
    finally:
        release.set()
        thread.join(10)
    assert controller.wait_idle(10)


def test_failed_termination_retains_slot_until_cleanup_succeeds() -> None:
    entered = threading.Event()
    release = threading.Event()

    def terminate(process: Any) -> None:
        entered.set()
        if not release.is_set():
            raise OSError("synthetic termination failure")
        process.terminate()

    controller = SyntheticController(terminate=terminate)
    ready = ready_event()
    outcome: list[tuple[str, bytes]] = []
    thread = threading.Thread(
        target=lambda: outcome.append(controller.read("read_stall", ready, 1))
    )
    thread.start()
    try:
        assert ready.wait(10)  # type: ignore[attr-defined]
        assert entered.wait(10)
        thread.join(10)
        assert outcome == [("timeout", b"")]
        assert controller.read("ok", ready_event(), 1) == ("busy", b"")
    finally:
        release.set()
        thread.join(10)
    assert controller.wait_idle(10)
    assert controller.read("ok", ready_event(), 10) == ("ok", b"generated image bytes")
