import hashlib
import hmac
import io
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import relay


@pytest.mark.parametrize("result", [0, 0xFFFFFFFF])
def test_watchdog_exits_own_process_on_host_exit_or_wait_error(monkeypatch, result):
    class Kernel:
        def WaitForSingleObject(self, _handle, _timeout):
            return result

    watchdog = relay.StartupWatchdog.__new__(relay.StartupWatchdog)
    watchdog.kernel = Kernel()
    watchdog.handle = 12
    watchdog.stopped = threading.Event()

    def exit_self(code):
        raise SystemExit(code)

    monkeypatch.setattr(relay.os, "_exit", exit_self)
    with pytest.raises(SystemExit) as caught:
        watchdog._watch()
    assert caught.value.code == 1


def test_connection_timeout_closes_watchdog_and_removes_host_environment(monkeypatch):
    for name, value in (
        (relay._SECRET, "11" * 32),
        (relay._PORT, "4321"),
        (relay._HOST_PID, "12"),
        (relay._HOST_CREATED, "34"),
    ):
        monkeypatch.setenv(name, value)
    closed = []

    class Watchdog:
        def __init__(self, pid, created):
            assert (pid, created) == (12, 34)

        def close(self):
            closed.append(True)

    def timeout(*_args, **_kwargs):
        raise TimeoutError()

    monkeypatch.setattr(relay, "StartupWatchdog", Watchdog)
    monkeypatch.setattr(relay.socket, "create_connection", timeout)
    with pytest.raises(TimeoutError):
        relay.relay_boxed()
    assert closed == [True]
    assert all(
        name not in os.environ
        for name in (relay._SECRET, relay._PORT, relay._HOST_PID, relay._HOST_CREATED)
    )


def test_watchdog_rejects_reused_host_pid_and_closes_handle(monkeypatch):
    class Kernel:
        def OpenProcess(self, *_args):
            return 12

        def CloseHandle(self, handle):
            closed.append(handle)

    closed = []
    monkeypatch.setattr(relay, "process_api", Kernel)
    monkeypatch.setattr(relay, "creation_time", lambda *_args: 100)
    with pytest.raises(RuntimeError, match="verify relay host"):
        relay.StartupWatchdog(123, 101)
    assert closed == [12]


def test_watchdog_closes_handle_after_waiter_stops(monkeypatch):
    entered = threading.Event()
    release = threading.Event()
    closed = []

    class Kernel:
        def OpenProcess(self, *_args):
            return 12

        def WaitForSingleObject(self, handle, timeout):
            assert handle == 12
            assert timeout == 100
            entered.set()
            release.wait(2)
            return 258

        def CloseHandle(self, handle):
            closed.append(handle)

    monkeypatch.setattr(relay, "process_api", Kernel)
    monkeypatch.setattr(relay, "creation_time", lambda *_args: 100)
    watchdog = relay.StartupWatchdog(123, 100)
    assert entered.wait(2)
    closer = threading.Thread(target=watchdog.close)
    closer.start()
    assert not closed
    release.set()
    closer.join(2)
    assert not closer.is_alive()
    assert closed == [12]


@pytest.mark.skipif(os.name != "nt", reason="Windows process handles")
def test_watchdog_ends_owned_child_after_host_exits(tmp_path):
    # A controller owns both the identity and the spawned child. The child intentionally
    # stalls after starting the production watchdog and before any network connection.
    ready = tmp_path / "ready"
    survived = tmp_path / "survived"
    relay_dir = str(Path(relay.__file__).parent)
    child = """
import os, sys, time
sys.path.insert(0, sys.argv[1])
import relay
watchdog = relay.StartupWatchdog(int(sys.argv[2]), int(sys.argv[3]))
open(sys.argv[4], 'w').close()
time.sleep(3)
open(sys.argv[5], 'w').close()
watchdog.close()
"""
    controller = """
import os, subprocess, sys, time
sys.path.insert(0, sys.argv[1])
import relay
k = relay.process_api()
created = relay.creation_time(k, k.GetCurrentProcess())
args = [sys.executable, '-c', sys.argv[2], sys.argv[1], str(os.getpid()),
        str(created), sys.argv[3], sys.argv[4]]
subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                 stderr=subprocess.DEVNULL)
for _ in range(100):
    if os.path.exists(sys.argv[3]):
        sys.exit(0)
    time.sleep(.05)
sys.exit(1)
"""
    result = subprocess.run(
        [sys.executable, "-c", controller, relay_dir, child, str(ready), str(survived)], timeout=10
    )
    assert result.returncode == 0
    time.sleep(3.5)
    assert not survived.exists()


def test_protocol_frame_size_is_bounded():
    assert relay.read_line(io.BytesIO(b"{}\n")) == b"{}\n"
    with pytest.raises(ValueError, match="oversized"):
        relay.read_line(io.BytesIO(b"a" * (relay.MAX_LINE + 1)))
    with pytest.raises(ValueError, match="oversized"):
        relay.read_line(io.BytesIO(b"partial"))


def test_tcp_owner_is_the_connecting_process():
    if os.name != "nt":
        return
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        with socket.create_connection(listener.getsockname()):
            connection, _ = listener.accept()
            with connection:
                assert relay.tcp_peer_pid(connection) == os.getpid()


def test_boxed_connection_failure_does_not_expose_exception_details():
    class Listener:
        def accept(self):
            raise OSError("private path and token")

    with pytest.raises(relay.RelayFailure, match="^boxed connection$") as caught:
        relay.accept_boxed(Listener())
    assert "private path and token" not in str(caught.value)


def test_peer_verification_failure_does_not_expose_exception_details(monkeypatch):
    def failed(_connection):
        raise OSError("private path and token")

    monkeypatch.setattr(relay, "tcp_peer_pid", failed)
    with pytest.raises(relay.RelayFailure, match="^peer verification$") as caught:
        relay.authenticate_peer(object(), Path("start.exe"), "FaceIdentifyTest", b"x" * 32)
    assert "private path and token" not in str(caught.value)


@pytest.mark.parametrize("problem", ["pid", "box"])
def test_wrong_process_or_box_receives_no_challenge(monkeypatch, problem):
    def owner(_connection):
        if problem == "pid":
            raise RuntimeError("unknown peer")
        return 123

    monkeypatch.setattr(relay, "tcp_peer_pid", owner)
    monkeypatch.setattr(relay, "query_box", lambda _start, _pid: "OtherBox")
    server, client = socket.socketpair()
    with server, client:
        client.settimeout(0.1)
        with pytest.raises(RuntimeError):
            relay.authenticate_peer(server, Path("start.exe"), "FaceIdentifyTest", b"x" * 32)
        with pytest.raises(TimeoutError):
            client.recv(1)


@pytest.mark.parametrize("valid", [True, False])
def test_relay_authentication_refuses_invalid_response(monkeypatch, valid):
    monkeypatch.setattr(relay, "tcp_peer_pid", lambda _connection: 123)
    monkeypatch.setattr(relay, "query_box", lambda _start, _pid: "FaceIdentifyTest")
    secret = b"s" * 32
    server, client = socket.socketpair()
    errors = []

    def authenticate():
        try:
            relay.authenticate_peer(server, Path("start.exe"), "FaceIdentifyTest", secret)
        except RuntimeError as exc:
            errors.append(str(exc))
        finally:
            server.close()

    with client:
        worker = threading.Thread(target=authenticate)
        worker.start()
        challenge = relay.recv_exact(client, 32)
        key = secret if valid else b"z" * 32
        client.sendall(hmac.digest(key, challenge, hashlib.sha256))
        assert client.recv(1) == (b"\x01" if valid else b"")
        worker.join(timeout=5)
        assert not worker.is_alive()
        assert bool(errors) is not valid
