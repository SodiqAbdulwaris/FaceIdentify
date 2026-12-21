"""Test-only experiment: no filesystem paths, network access, or application integration."""

from __future__ import annotations

import multiprocessing as mp
import os
import queue
import struct
import threading
import time
from collections.abc import Callable
from multiprocessing.connection import Connection
from typing import Any

MAX_PAYLOAD = 1024
_CLEANUP_SECONDS = 0.5


def synthetic_child(mode: str, ready: Any, output: Connection) -> None:
    """Produce generated data, or block at a simulated acquisition/read point."""
    try:
        if mode == "acquisition_stall":
            ready.set()
            mp.Event().wait()
        data = b"generated image bytes"  # synthetic acquisition, with no external resources
        if mode == "read_stall":
            ready.set()
            mp.Event().wait()
        if mode == "crash":
            os._exit(5)
        if mode == "oversized":
            output.send_bytes(b"x" * (MAX_PAYLOAD + 5))
        elif mode == "partial":
            output.send_bytes(struct.pack("!I", 5) + b"ab")
        elif mode == "malformed":
            output.send_bytes(b"x")
        else:
            output.send_bytes(struct.pack("!I", len(data)) + data)
    finally:
        output.close()


def _receive(pipe: Connection, result: queue.Queue[tuple[str, bytes]]) -> None:
    try:
        frame = pipe.recv_bytes(MAX_PAYLOAD + 4)
        if len(frame) < 4:
            result.put(("invalid", b""))
            return
        size = struct.unpack("!I", frame[:4])[0]
        if size > MAX_PAYLOAD or len(frame) != size + 4:
            result.put(("invalid", b""))
            return
        result.put(("ok", frame[4:]))
    except (EOFError, OSError, ValueError):
        result.put(("invalid", b""))


class SyntheticController:
    """One owned attempt including any unconfirmed cleanup; never a production policy."""

    def __init__(
        self,
        launch: Callable[..., None] | None = None,
        receive: Callable[..., None] = _receive,
        terminate: Callable[..., None] | None = None,
        close_receive: Callable[..., None] | None = None,
    ) -> None:
        self._launch = launch or (lambda process: process.start())
        self._receive = receive
        self._terminate = terminate or (lambda process: process.terminate())
        self._close_receive = close_receive or (lambda pipe: pipe.close())
        self._lock = threading.Lock()
        self._active: threading.Thread | None = None

    def read(
        self, mode: str, ready: Any, timeout: float, cancel: threading.Event | None = None
    ) -> tuple[str, bytes]:
        deadline = time.monotonic() + timeout
        stop = threading.Event()
        finished: queue.Queue[tuple[str, bytes]] = queue.Queue(maxsize=1)
        with self._lock:
            if self._active is not None and self._active.is_alive():
                return ("busy", b"")
            thread = threading.Thread(
                target=self._guard_attempt,
                args=(mode, ready, deadline, stop, finished),
                daemon=True,
            )
            self._active = thread
            thread.start()
        while True:
            if cancel is not None and cancel.is_set():
                status = "cancelled"
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                status = "timeout"
                break
            try:
                response = finished.get(timeout=min(remaining, 0.02))
                thread.join(max(0.0, deadline - time.monotonic()))
                if cancel is not None and cancel.is_set():
                    return ("cancelled", b"")
                if thread.is_alive() or time.monotonic() >= deadline:
                    return ("timeout", b"")
                return response
            except queue.Empty:
                continue
        stop.set()
        thread.join(_CLEANUP_SECONDS)
        return (status, b"")

    def wait_idle(self, timeout: float) -> bool:
        with self._lock:
            thread = self._active
        if thread is not None:
            thread.join(timeout)
        return thread is None or not thread.is_alive()

    def _guard_attempt(
        self,
        mode: str,
        ready: Any,
        deadline: float,
        stop: threading.Event,
        finished: queue.Queue[tuple[str, bytes]],
    ) -> None:
        try:
            self._attempt(mode, ready, deadline, stop, finished)
        except BaseException:
            # An unexpected cleanup failure must not silently release the ownership slot.
            # This experimental fail-closed state requires process restart to clear.
            threading.Event().wait()

    def _attempt(
        self,
        mode: str,
        ready: Any,
        deadline: float,
        stop: threading.Event,
        finished: queue.Queue[tuple[str, bytes]],
    ) -> None:
        ctx = mp.get_context("spawn")
        receive, send = ctx.Pipe(duplex=False)
        process = ctx.Process(target=synthetic_child, args=(mode, ready, send))
        receiver: threading.Thread | None = None
        result: queue.Queue[tuple[str, bytes]] = queue.Queue(maxsize=1)
        outcome = ("invalid", b"")
        try:
            self._launch(process)
            send.close()
            if not stop.is_set() and time.monotonic() < deadline:
                receiver = threading.Thread(
                    target=self._receive, args=(receive, result), daemon=True
                )
                receiver.start()
                while not stop.is_set() and time.monotonic() < deadline:
                    try:
                        outcome = result.get(
                            timeout=min(0.02, max(0.001, deadline - time.monotonic()))
                        )
                        break
                    except queue.Empty:
                        pass
        except (OSError, RuntimeError):
            pass
        finally:
            send.close()
            # Cleanup failures retain the slot, including if launch started then raised.
            while True:
                try:
                    if process.pid is not None:
                        if process.is_alive():
                            self._terminate(process)
                        process.join(_CLEANUP_SECONDS)
                        if process.is_alive():
                            continue
                    break
                except (OSError, RuntimeError, ValueError, AssertionError):
                    threading.Event().wait(_CLEANUP_SECONDS)
            # Close before waiting for the receiver: a blocked receive may need cancellation.
            # If it still does not exit, keep the slot occupied until it does.
            self._close_receive(receive)
            if receiver is not None:
                receiver.join(_CLEANUP_SECONDS)
                while receiver.is_alive():
                    receiver.join(_CLEANUP_SECONDS)
            if process.pid is not None:
                process.close()
            finished.put(outcome)
