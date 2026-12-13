import hashlib
import hmac
import io
import os
import socket
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import relay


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
