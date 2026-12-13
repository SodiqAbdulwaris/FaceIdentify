"""Local stdio relay to the scratch-only MCP inside a Sandboxie box.

The loopback connection carries synthetic test data only. It is not an attachment
to a desktop instance, and it is not a security boundary against the same user.
"""

import ctypes
import hashlib
import hmac
import os
import re
import secrets
import socket
import subprocess
import sys
import threading
from pathlib import Path

MAX_LINE = 1024 * 1024
TIMEOUT = 30
_SECRET = "FACEIDENTIFY_RELAY_SECRET"
_PORT = "FACEIDENTIFY_RELAY_PORT"
_HOST_PID = "FACEIDENTIFY_RELAY_HOST_PID"
_HOST_CREATED = "FACEIDENTIFY_RELAY_HOST_CREATED"


class RelayFailure(RuntimeError):
    """A fixed, non-sensitive relay failure category."""


def process_api():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    kernel.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.GetProcessTimes.argypes = [ctypes.c_void_p] + [ctypes.POINTER(ctypes.c_uint64)] * 4
    kernel.GetProcessTimes.restype = ctypes.c_int
    kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    kernel.WaitForSingleObject.restype = ctypes.c_uint32
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    return kernel


def creation_time(kernel, handle):
    created, exited, cpu_kernel, cpu_user = (ctypes.c_uint64() for _ in range(4))
    if not kernel.GetProcessTimes(
        ctypes.c_void_p(handle),
        ctypes.byref(created),
        ctypes.byref(exited),
        ctypes.byref(cpu_kernel),
        ctypes.byref(cpu_user),
    ):
        raise RuntimeError("Cannot verify relay host")
    return created.value


class StartupWatchdog:
    """Exit this boxed relay if its verified host disappears during startup."""

    def __init__(self, pid, created):
        self.kernel = process_api()
        self.handle = self.kernel.OpenProcess(0x101000, False, pid)
        if not self.handle:
            raise RuntimeError("Cannot verify relay host")
        try:
            if creation_time(self.kernel, self.handle) != created:
                raise RuntimeError("Cannot verify relay host")
            self.stopped = threading.Event()
            self.thread = threading.Thread(target=self._watch, daemon=True)
            self.thread.start()
        except BaseException:
            self.kernel.CloseHandle(self.handle)
            raise

    def _watch(self):
        while not self.stopped.is_set():
            result = self.kernel.WaitForSingleObject(self.handle, 100)
            if result != 258:  # WAIT_TIMEOUT; host exit and wait errors both fail closed.
                os._exit(1)

    def close(self):
        self.stopped.set()
        self.thread.join()
        self.kernel.CloseHandle(self.handle)


class TcpRow(ctypes.Structure):
    _fields_ = [
        (name, ctypes.c_uint32)
        for name in ("state", "local_address", "local_port", "remote_address", "remote_port", "pid")
    ]


def tcp_peer_pid(connection: socket.socket) -> int:
    """Look up the connecting endpoint in the Windows kernel TCP owner table."""
    iphlpapi = ctypes.WinDLL("iphlpapi", use_last_error=True)
    query = iphlpapi.GetExtendedTcpTable
    query.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_ulong),
        ctypes.c_int,
        ctypes.c_ulong,
        ctypes.c_int,
        ctypes.c_ulong,
    ]
    query.restype = ctypes.c_ulong
    size = ctypes.c_ulong()
    if query(None, ctypes.byref(size), 0, socket.AF_INET, 5, 0) != 122:
        raise RuntimeError("Could not query TCP owners")
    for _ in range(3):
        buffer = ctypes.create_string_buffer(size.value)
        status = query(buffer, ctypes.byref(size), 0, socket.AF_INET, 5, 0)
        if status == 0:
            break
        if status != 122:
            raise RuntimeError("Could not query TCP owners")
    else:
        raise RuntimeError("TCP owner table changed")
    count = ctypes.c_uint32.from_buffer(buffer).value
    peer_host, peer_port = connection.getpeername()
    local_host, local_port = connection.getsockname()
    if peer_host != "127.0.0.1" or local_host != "127.0.0.1":
        raise RuntimeError("Connection is not loopback")
    expected = int.from_bytes(socket.inet_aton("127.0.0.1"), sys.byteorder)
    offset = ctypes.sizeof(ctypes.c_uint32)
    if offset + count * ctypes.sizeof(TcpRow) > len(buffer):
        raise RuntimeError("Invalid TCP owner table")
    matches = []
    for index in range(count):
        row = TcpRow.from_buffer(buffer, offset + index * ctypes.sizeof(TcpRow))
        if (
            row.state == 5
            and row.local_address == expected
            and row.remote_address == expected
            and socket.ntohs(row.local_port & 0xFFFF) == peer_port
            and socket.ntohs(row.remote_port & 0xFFFF) == local_port
        ):
            matches.append(row.pid)
    if len(matches) != 1:
        raise RuntimeError("Could not identify the connecting process")
    return matches[0]


def query_box(start: Path, pid: int) -> str:
    dll = ctypes.WinDLL(str(start.parent / "SbieDll.dll"))
    query = dll.SbieApi_QueryProcess
    query.argtypes = [
        ctypes.c_void_p,
        ctypes.c_wchar_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
    ]
    query.restype = ctypes.c_long
    name = ctypes.create_unicode_buffer(40)
    if query(ctypes.c_void_p(pid), name, None, None, None) != 0 or not name.value:
        raise RuntimeError("Could not verify the connecting process sandbox")
    return name.value


def read_line(stream) -> bytes:
    line = stream.readline(MAX_LINE + 1)
    if len(line) > MAX_LINE or (line and not line.endswith(b"\n")):
        raise ValueError("Invalid or oversized protocol message")
    return line


def forward(source, target) -> None:
    while line := read_line(source):
        target.write(line)
        target.flush()


def authenticate_peer(connection: socket.socket, start: Path, box: str, secret: bytes) -> None:
    try:
        peer_box = query_box(start, tcp_peer_pid(connection))
    except (OSError, RuntimeError, ValueError, AttributeError):
        raise RelayFailure("peer verification") from None
    if peer_box.casefold() != box.casefold():
        raise RelayFailure("peer verification")
    try:
        challenge = secrets.token_bytes(32)
        connection.sendall(challenge)
        answer = recv_exact(connection, 32)
    except (OSError, EOFError):
        raise RelayFailure("peer authentication") from None
    if not hmac.compare_digest(answer, hmac.digest(secret, challenge, hashlib.sha256)):
        raise RelayFailure("peer authentication")
    try:
        connection.sendall(b"\x01")
    except OSError:
        raise RelayFailure("peer authentication") from None


def accept_boxed(listener: socket.socket) -> tuple[socket.socket, object]:
    try:
        return listener.accept()
    except OSError:
        raise RelayFailure("boxed connection") from None


def shutdown(connection: socket.socket) -> None:
    try:
        connection.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


def stop_owned(child: subprocess.Popen) -> None:
    try:
        child.wait(timeout=15)
    except subprocess.TimeoutExpired:
        child.terminate()
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()


def relay_host() -> None:
    if os.name != "nt":
        raise RuntimeError("This relay requires Windows and Sandboxie")
    start = Path(os.environ.get("FACEIDENTIFY_SANDBOXIE_START", ""))
    box = os.environ.get("FACEIDENTIFY_MCP_SANDBOX", "")
    if not start.is_absolute() or not start.is_file() or start.name.casefold() != "start.exe":
        raise RuntimeError("Select the Sandboxie Start.exe using an absolute path")
    if not re.fullmatch(r"[A-Za-z0-9_]{1,32}", box):
        raise RuntimeError("Set the Sandboxie box name")
    secret = secrets.token_bytes(32)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        listener.settimeout(TIMEOUT)
        env = os.environ.copy()
        env[_PORT] = str(listener.getsockname()[1])
        env[_SECRET] = secret.hex()
        kernel = process_api()
        env[_HOST_PID] = str(os.getpid())
        env[_HOST_CREATED] = str(creation_time(kernel, kernel.GetCurrentProcess()))
        try:
            launcher = subprocess.Popen(
                [
                    str(start),
                    f"/box:{box}",
                    "/silent",
                    "/hide_window",
                    "/wait",
                    sys.executable,
                    str(Path(__file__).resolve()),
                    "--boxed",
                ],
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError:
            raise RelayFailure("sandbox launcher") from None
        try:
            connection, _ = accept_boxed(listener)
            with connection:
                connection.settimeout(TIMEOUT)
                authenticate_peer(connection, start, box, secret)
                connection.settimeout(None)
                with connection.makefile("rb") as source, connection.makefile("wb") as target:

                    def input_thread() -> None:
                        try:
                            forward(sys.stdin.buffer, target)
                            target.flush()
                            connection.shutdown(socket.SHUT_WR)
                        except (OSError, ValueError):
                            shutdown(connection)

                    threading.Thread(target=input_thread, daemon=True).start()
                    try:
                        forward(source, sys.stdout.buffer)
                    finally:
                        shutdown(connection)
        finally:
            # The launcher is ours; no unrelated desktop or sandbox process is stopped.
            stop_owned(launcher)


def recv_exact(connection: socket.socket, count: int) -> bytes:
    data = bytearray()
    while len(data) < count:
        part = connection.recv(count - len(data))
        if not part:
            raise EOFError("Relay connection closed")
        data.extend(part)
    return bytes(data)


def relay_boxed() -> None:
    # Do not leave the transport credential in the MCP or backend environment.
    secret = bytes.fromhex(os.environ.pop(_SECRET))
    port = int(os.environ.pop(_PORT))
    pid = int(os.environ.pop(_HOST_PID))
    created = int(os.environ.pop(_HOST_CREATED))
    if len(secret) != 32 or not 1 <= port <= 65535:
        raise ValueError("Invalid relay configuration")
    watchdog = StartupWatchdog(pid, created)
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=TIMEOUT) as connection:
            challenge = recv_exact(connection, 32)
            connection.sendall(hmac.digest(secret, challenge, hashlib.sha256))
            if recv_exact(connection, 1) != b"\x01":
                raise RuntimeError("Relay authentication failed")
            connection.settimeout(None)
            child = subprocess.Popen(
                [sys.executable, str(Path(__file__).with_name("server.py"))],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            try:
                assert child.stdin is not None
                assert child.stdout is not None
                with connection.makefile("rb") as source, connection.makefile("wb") as target:

                    def input_thread() -> None:
                        try:
                            forward(source, child.stdin)
                        finally:
                            child.stdin.close()
                            stop_owned(child)

                    threading.Thread(target=input_thread, daemon=True).start()
                    watchdog.close()
                    watchdog = None
                    try:
                        forward(child.stdout, target)
                    finally:
                        shutdown(connection)
            finally:
                stop_owned(child)
    finally:
        if watchdog is not None:
            watchdog.close()


if __name__ == "__main__":
    try:
        relay_boxed() if sys.argv[1:] == ["--boxed"] else relay_host()
    except RelayFailure as error:
        stage = str(error)
        if stage not in {
            "sandbox launcher",
            "boxed connection",
            "peer verification",
            "peer authentication",
        }:
            stage = "unknown"
        print(f"FaceIdentify sandbox relay failed: {stage}", file=sys.stderr)
        raise SystemExit(1) from None
    except (OSError, ValueError, RuntimeError, EOFError):
        print("FaceIdentify sandbox relay failed", file=sys.stderr)
        raise SystemExit(1) from None
