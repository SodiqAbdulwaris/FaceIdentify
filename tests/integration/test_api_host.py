"""The sidecar host: loopback bind, one-line handshake, token from the environment, parent watch
(M4 W1; decisions 2026-10-06; TST-047 backend half).

Most of it runs in this process against a real loopback socket (so coverage sees it); one test
starts the real `python -m`-style entry in a child process and kills it.
"""

import asyncio
import base64
import io
import json
import os
import runpy
import secrets
import socket
import subprocess
import sys
import textwrap
import threading
import time
import types
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn

from backend.api import host
from backend.api.app import WEBSOCKET_PROTOCOL, LaunchTokenError
from backend.api.host import (
    HANDSHAKE_SCHEMA_VERSION,
    LAUNCH_TOKEN_ENV,
    LOOPBACK,
    HostOptions,
    handshake_line,
    main,
    parent_alive,
    parse_options,
    read_launch_token,
    serve,
    stdin_lifeline,
)
from backend.api.startup import LibrarySettings
from backend.app.memory.index_coordinator import RetryPolicy
from backend.app.runtime import model_download
from backend.infrastructure.db.unit_of_work import TransactionRetry
from backend.infrastructure.media import ffmpeg_install
from backend.infrastructure.storage.library_lock import LibraryLock, LibraryLockedError
from tests.fixtures.deterministic import FrozenClock, SeededUUIDs
from tests.fixtures.processes import REPOSITORY_ROOT, acquire_soon, close_streams, kill_tree

# (taken at import: the suite's own guard replaces it, so that no test downloads anything)
REAL_DOWNLOAD = ffmpeg_install._download_archive


def token() -> str:
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode("ascii")


def lock_is_free(root: Path) -> bool:
    try:
        with LibraryLock(root):
            return True
    except LibraryLockedError:
        return False


def dead_pid() -> int:
    """The id of a process that has just ended."""
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait(timeout=60)
    return child.pid


def options_for(tmp_path: Path, parent_pid: int | None = None) -> HostOptions:
    (tmp_path / "library").mkdir(exist_ok=True)
    return HostOptions(tmp_path / "library", tmp_path / "local", parent_pid)


def settings_for(options: HostOptions, clock: FrozenClock, new_id: SeededUUIDs) -> LibrarySettings:
    return LibrarySettings(
        library_root=options.library_root,
        local_state_root=options.local_state_root,
        clock=clock,
        new_id=new_id,
        retry=RetryPolicy(max_attempts=3, backoff=lambda n: timedelta(minutes=n)),
        transaction_retry=TransactionRetry(max_attempts=3, backoff=lambda n: 0.1 * n),
        index_batch=50,
        max_index_passes=5,
    )


# --- the pure pieces --------------------------------------------------------------------------


def test_options_come_from_the_command_line_and_there_is_no_token_option(tmp_path: Path) -> None:
    options = parse_options(
        ["--library-root", str(tmp_path / "l"), "--local-state-root", str(tmp_path / "s")]
    )
    assert options == HostOptions(tmp_path / "l", tmp_path / "s", None)
    assert (
        parse_options(
            ["--library-root", "a", "--local-state-root", "b", "--parent-pid", "42"]
        ).parent_pid
        == 42
    )
    for bad in (
        ["--library-root", "a"],
        ["--library-root", "a", "--local-state-root", "b", "--token", "secret"],
        ["--library-root", "a", "--local-state-root", "b", "--parent-pid", "0"],
        ["--library-root", "a", "--local-state-root", "b", "--parent-pid", "-5"],
    ):
        with pytest.raises(SystemExit) as error:
            parse_options(bad)
        assert error.value.code == 2  # a launch capability on the command line is refused


def test_the_launch_capability_is_read_from_the_environment_and_never_echoed() -> None:
    good = token()
    assert read_launch_token({LAUNCH_TOKEN_ENV: good}) == good
    with pytest.raises(LaunchTokenError, match=LAUNCH_TOKEN_ENV):
        read_launch_token({})
    bad = "not-a-valid-capability"
    with pytest.raises(LaunchTokenError) as error:
        read_launch_token({LAUNCH_TOKEN_ENV: bad})
    assert bad not in str(error.value)


def test_the_handshake_is_one_json_line_with_no_secret() -> None:
    line = handshake_line(LOOPBACK, 51234, 99)

    assert "\n" not in line
    assert json.loads(line) == {
        "schema_version": HANDSHAKE_SCHEMA_VERSION,
        "protocol": WEBSOCKET_PROTOCOL,
        "host": LOOPBACK,
        "port": 51234,
        "pid": 99,
    }


def test_parent_alive_tells_a_running_process_from_an_ended_one() -> None:
    assert parent_alive(os.getpid())
    assert not parent_alive(dead_pid())


# --- serving, in this process, on a real loopback socket ----------------------------------------


async def until(condition: Any, seconds: float = 30) -> None:
    """Poll an external condition (a server in the same loop) with a bound; not a fixed sleep."""
    async with asyncio.timeout(seconds):
        while not condition():
            await asyncio.sleep(0.02)


async def test_the_host_serves_loopback_prints_one_handshake_and_stops_when_the_parent_ends(
    tmp_path: Path, clock: FrozenClock, new_id: SeededUUIDs
) -> None:
    secret = token()
    options = options_for(tmp_path, parent_pid=os.getpid())
    out = io.StringIO()
    parent_is_alive = True

    task = asyncio.create_task(
        serve(
            options,
            secret,
            out=out,
            parent_alive_check=lambda _pid: parent_is_alive,
            poll_seconds=0.02,
            settings=settings_for(options, clock, new_id),
        )
    )
    await until(lambda: out.getvalue().endswith("\n") or task.done())
    assert not task.done(), "the host stopped before its handshake"

    lines = out.getvalue().splitlines()
    assert len(lines) == 1
    handshake = json.loads(lines[0])
    assert handshake["host"] == LOOPBACK
    assert handshake["port"] > 0
    assert handshake["pid"] == os.getpid()
    assert secret not in out.getvalue()
    # another local process cannot take the same port, even with SO_REUSEADDR (the Windows hijack)
    intruder = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    intruder.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    with pytest.raises(OSError, match="(?i)access|usage|address"), intruder:
        intruder.bind((LOOPBACK, handshake["port"]))
    base = f"http://{LOOPBACK}:{handshake['port']}"
    auth = {"Authorization": f"Bearer {secret}"}

    async with httpx.AsyncClient(base_url=base) as client:
        assert (await client.get("/health")).status_code == 401  # the capability is required
        assert (await client.get("/health", headers=auth)).json() == {"status": "ok"}
        ready = {"state": ""}

        async def readiness_settled() -> None:
            async with asyncio.timeout(30):
                while ready["state"] in ("", "INITIALIZING"):
                    ready["state"] = (await client.get("/readiness", headers=auth)).json()["state"]
                    await asyncio.sleep(0.05)

        await readiness_settled()
        # The real profile with nothing installed: usable but honestly degraded (no package).
        assert ready["state"] == "DEGRADED"
        assert not lock_is_free(options.library_root)  # the host holds the library while it runs

    parent_is_alive = False  # the shell went away
    async with asyncio.timeout(30):
        await task  # a graceful stop, not a hang

    assert lock_is_free(options.library_root)  # the lifespan released the library
    assert out.getvalue().count("\n") == 1  # still exactly one line


async def test_a_host_that_cannot_start_serving_raises_instead_of_hanging(
    tmp_path: Path, clock: FrozenClock, new_id: SeededUUIDs, monkeypatch: pytest.MonkeyPatch
) -> None:
    options = options_for(tmp_path)

    class Broken:
        def __init__(self, *_args: Any, **_kwargs: Any) -> None:
            self.started = False
            self.should_exit = False

        async def serve(self, sockets: Any = None) -> None:
            raise RuntimeError("could not start")

    monkeypatch.setattr(uvicorn, "Server", Broken)
    out = io.StringIO()

    with pytest.raises(RuntimeError, match="could not start"):
        await serve(options, token(), out=out, settings=settings_for(options, clock, new_id))
    assert out.getvalue() == ""  # no handshake for a server that never accepted connections


async def test_a_failure_while_binding_closes_the_listening_socket(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened: list[socket.socket] = []
    real_socket = socket.socket

    class Tracked(real_socket):  # type: ignore[misc, valid-type]
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, **kwargs)
            opened.append(self)

        def listen(self, *args: Any) -> None:
            raise OSError("cannot listen")

    monkeypatch.setattr("backend.api.host.socket.socket", Tracked)

    with pytest.raises(OSError, match="cannot listen"):
        host._loopback_listener()

    assert len(opened) == 1
    assert opened[0].fileno() == -1  # closed, not leaked


# --- main -------------------------------------------------------------------------------------


def test_main_runs_to_a_graceful_stop_when_the_parent_is_already_gone(tmp_path: Path) -> None:
    secret = token()
    (tmp_path / "library").mkdir()
    out = io.StringIO()

    code = main(
        [
            "--library-root", str(tmp_path / "library"),
            "--local-state-root", str(tmp_path / "local"),
            "--parent-pid", str(dead_pid()),
        ],
        {LAUNCH_TOKEN_ENV: secret},
        out,
    )  # fmt: skip

    assert code == 0
    assert json.loads(out.getvalue())["host"] == LOOPBACK
    assert secret not in out.getvalue()
    assert lock_is_free(tmp_path / "library")


def test_main_refuses_a_missing_or_malformed_capability_before_binding_anything(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    arguments = ["--library-root", str(tmp_path), "--local-state-root", str(tmp_path / "s")]
    out = io.StringIO()
    bad = "definitely-not-canonical"

    assert main(arguments, {}, out) == 2
    assert main(arguments, {LAUNCH_TOKEN_ENV: bad}, out) == 2

    assert out.getvalue() == ""  # nothing was served, so no handshake
    assert bad not in capsys.readouterr().err


def test_main_reads_the_real_command_line_and_environment_by_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "library").mkdir()
    monkeypatch.setattr(
        sys,
        "argv",
        ["host", "--library-root", str(tmp_path / "library"),
         "--local-state-root", str(tmp_path / "local"), "--parent-pid", str(dead_pid())],
    )  # fmt: skip
    monkeypatch.setenv(LAUNCH_TOKEN_ENV, token())

    assert main() == 0
    assert json.loads(capsys.readouterr().out)["protocol"] == WEBSOCKET_PROTOCOL


def test_running_the_module_as_a_script_exits_with_the_host_exit_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "library").mkdir()
    monkeypatch.setattr(
        sys,
        "argv",
        ["host", "--library-root", str(tmp_path / "library"),
         "--local-state-root", str(tmp_path / "local"), "--parent-pid", str(dead_pid())],
    )  # fmt: skip
    monkeypatch.setenv(LAUNCH_TOKEN_ENV, token())

    monkeypatch.delitem(sys.modules, "backend.api.host")  # run it fresh, as `python -m` would
    with pytest.raises(SystemExit) as stopped:
        runpy.run_module("backend.api.host", run_name="__main__")

    assert stopped.value.code == 0
    assert capsys.readouterr().out.strip().startswith("{")


# --- a real process ---------------------------------------------------------------------------


def test_a_real_host_process_serves_then_a_kill_leaves_the_library_free(tmp_path: Path) -> None:
    secret = token()
    (tmp_path / "library").mkdir()
    environment = {**os.environ, LAUNCH_TOKEN_ENV: secret}
    child = subprocess.Popen(
        [sys.executable, "-m", "backend.api.host",
         "--library-root", str(tmp_path / "library"),
         "--local-state-root", str(tmp_path / "local"),
         "--parent-pid", str(os.getpid())],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        cwd=REPOSITORY_ROOT, env=environment,
    )  # fmt: skip
    assert child.stdout is not None
    pool = ThreadPoolExecutor(max_workers=1)
    try:
        first_line = pool.submit(child.stdout.readline).result(timeout=60)
        handshake = json.loads(first_line)
        assert handshake["host"] == LOOPBACK
        response = httpx.get(
            f"http://{LOOPBACK}:{handshake['port']}/health",
            headers={"Authorization": f"Bearer {secret}"},
            timeout=30,
        )
        assert response.json() == {"status": "ok"}
        assert secret not in first_line
        assert secret not in str(child.args)  # never on the command line
    finally:
        try:
            kill_tree(child)  # a crash: nothing is released by the process itself
        finally:
            pool.shutdown(wait=False)
            close_streams(child)

    acquire_soon(tmp_path / "library")  # the operating system freed the library lock


# --- the stdin lifeline ---------------------------------------------------------------------


def test_the_flag_asks_for_a_stdin_lifeline_and_is_off_by_default(tmp_path: Path) -> None:
    base = ["--library-root", str(tmp_path / "l"), "--local-state-root", str(tmp_path / "s")]

    assert parse_options(base).stdin_lifeline is False
    assert parse_options([*base, "--stdin-lifeline"]).stdin_lifeline is True


def test_the_lifeline_is_alive_until_standard_input_ends() -> None:
    read_end, write_end = os.pipe()
    stream = os.fdopen(read_end, "rb")
    try:
        alive = stdin_lifeline(stream)
        assert alive()
        os.write(write_end, b"x" * 10_000)  # more than one read's worth: ignored, never kept
        time.sleep(0.3)  # long enough for the reader to have taken (and discarded) the data
        assert alive()  # data is not the end

        os.close(write_end)  # the shell let go (or died)

        deadline = time.monotonic() + 10
        while alive() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert not alive()
    finally:
        stream.close()


def test_the_real_standard_input_is_read_through_a_copy_and_replaced_by_the_null_device(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    read_end, write_end = os.pipe()  # stands in for the pipe the shell holds open
    stand_in = types.SimpleNamespace(fileno=lambda: read_end)
    monkeypatch.setattr(sys, "stdin", stand_in)
    try:
        alive = stdin_lifeline()  # no stream given: the process's own standard input

        assert alive()
        assert (
            os.read(read_end, 1) == b""
        )  # that descriptor is now the null device (an end of file)
        watcher = next(t for t in threading.enumerate() if t.name == "stdin-lifeline")
        os.close(write_end)  # the shell let go: the copy sees the end
        watcher.join(timeout=30)  # it ends when the copy reaches the end of file
        assert not alive()
    finally:
        os.close(read_end)


def test_a_process_spawned_by_the_host_does_not_inherit_the_pipe_the_lifeline_reads(
    tmp_path: Path,
) -> None:
    """The ML worker is spawned by the host while the lifeline thread blocks on standard input; a
    child that inherited that pipe never started (found on the installed build, M8 step 8)."""
    script = tmp_path / "spawn_with_lifeline.py"
    script.write_text(
        textwrap.dedent(
            """
            import multiprocessing
            from backend.api.host import stdin_lifeline

            def child(connection):
                connection.send(42)

            if __name__ == "__main__":
                alive = stdin_lifeline()
                context = multiprocessing.get_context("spawn")
                mine, theirs = context.Pipe()
                process = context.Process(target=child, args=(theirs,))
                process.start()
                print(mine.recv() if mine.poll(60) else "no-child", alive(), flush=True)
                process.join(30)
            """
        ),
        encoding="utf-8",
    )
    repository = Path(__file__).resolve().parents[2]
    with subprocess.Popen(
        [sys.executable, str(script)],
        stdin=subprocess.PIPE,  # open, as the shell keeps it, until the end
        stdout=subprocess.PIPE,
        text=True,
        cwd=repository,
        env={**os.environ, "PYTHONPATH": str(repository)},
    ) as host_process:
        assert host_process.stdout is not None
        try:
            answer = host_process.stdout.readline()  # (the script gives up after a minute)
        finally:
            host_process.kill()

    assert answer.split() == ["42", "True"]


async def test_the_host_stops_gracefully_when_its_lifeline_is_cut(tmp_path: Path) -> None:
    options = options_for(tmp_path)  # no parent to watch: only the lifeline can end it
    out = io.StringIO()
    held = True

    task = asyncio.create_task(
        serve(options, token(), out=out, poll_seconds=0.02, lifeline=lambda: held)
    )
    await until(lambda: out.getvalue().endswith("\n") or task.done())
    assert not task.done()
    await until(lambda: not lock_is_free(options.library_root))  # the library has opened

    held = False  # the shell closed standard input
    async with asyncio.timeout(30):
        await task

    assert lock_is_free(options.library_root)  # graceful: the lifespan released the library


async def test_a_listener_that_never_reports_closed_does_not_keep_the_library_locked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Seen on 2026-12-23: the app window was killed, no connection or request was left, and the
    backend stayed for ever in `Server.wait_closed()` with the library locked."""

    async def never(_server: object) -> None:
        await asyncio.Event().wait()

    monkeypatch.setattr(asyncio.base_events.Server, "wait_closed", never)
    monkeypatch.setattr(host, "CLOSE_SECONDS", 0.2)
    options, out, held = options_for(tmp_path), io.StringIO(), True
    task = asyncio.create_task(
        serve(options, token(), out=out, poll_seconds=0.02, lifeline=lambda: held)
    )
    await until(lambda: out.getvalue().endswith("\n") or task.done())
    await until(lambda: not lock_is_free(options.library_root))

    held = False
    async with asyncio.timeout(30):
        await task

    assert lock_is_free(options.library_root)  # free for the next start


@pytest.mark.skipif(sys.platform != "win32", reason="automatic install is Windows-only")
async def test_closing_the_app_stops_a_stalled_ffmpeg_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    options = options_for(tmp_path)
    out = io.StringIO()
    secret = token()
    entered = threading.Event()
    held = True

    async def stalled(_archive: Path) -> None:
        entered.set()
        await asyncio.Event().wait()

    monkeypatch.delenv("FACEIDENTIFY_FFMPEG_DIR", raising=False)
    monkeypatch.setattr(ffmpeg_install, "_fetch_archive", stalled)  # (the network part)
    monkeypatch.setattr(ffmpeg_install, "_download_archive", REAL_DOWNLOAD)
    task = asyncio.create_task(
        serve(options, secret, out=out, poll_seconds=0.02, lifeline=lambda: held)
    )
    try:
        await until(lambda: out.getvalue().endswith("\n") or task.done())
        assert not task.done()
        port = json.loads(out.getvalue())["port"]
        auth = {"Authorization": f"Bearer {secret}"}
        async with httpx.AsyncClient(base_url=f"http://{LOOPBACK}:{port}", headers=auth) as client:
            async with asyncio.timeout(30):
                while (await client.get("/readiness")).json()["state"] == "INITIALIZING":
                    await asyncio.sleep(0.05)
            request = asyncio.create_task(client.post("/api/v1/runtime/ffmpeg/retry", timeout=60))
            await until(entered.is_set)
            held = False
            assert (await asyncio.wait_for(request, 10)).status_code == 503
        await asyncio.wait_for(task, 30)
        assert lock_is_free(options.library_root)
        attempts = options.local_state_root / "runtime" / "ffmpeg-repair-attempts"
        assert not attempts.exists()  # closing the app is not a failed attempt
    finally:
        held = False
        ffmpeg_install.stopping.set()
        await asyncio.wait_for(task, 30)


async def test_lifeline_shutdown_cancels_stalled_model_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    options = options_for(tmp_path)
    out = io.StringIO()
    secret = token()
    entered = asyncio.Event()
    never = asyncio.Event()
    held = True

    async def stalled(_: httpx.Request) -> httpx.Response:
        entered.set()
        await never.wait()
        raise AssertionError("unreachable")

    transport = httpx.MockTransport(stalled)
    monkeypatch.setattr(model_download, "_client", lambda: httpx.AsyncClient(transport=transport))
    task = asyncio.create_task(
        serve(options, secret, out=out, poll_seconds=0.02, lifeline=lambda: held)
    )
    try:
        await until(lambda: out.getvalue().endswith("\n") or task.done())
        assert not task.done()
        port = json.loads(out.getvalue())["port"]
        async with httpx.AsyncClient(base_url=f"http://{LOOPBACK}:{port}") as client:
            auth = {"Authorization": f"Bearer {secret}"}

            async def ready() -> None:
                async with asyncio.timeout(30):
                    while (await client.get("/readiness", headers=auth)).json()[
                        "state"
                    ] == "INITIALIZING":
                        await asyncio.sleep(0.05)

            await ready()
            request = asyncio.create_task(
                client.post(
                    "/api/v1/runtime/models/download",
                    headers=auth,
                    json={"accept_research_terms": True},
                )
            )
            await asyncio.wait_for(entered.wait(), 10)
            held = False
            response = await asyncio.wait_for(request, 10)
            assert response.status_code == 400
        await asyncio.wait_for(task, 30)
        assert lock_is_free(options.library_root)
    finally:
        held = False
        await asyncio.wait_for(task, 30)


def test_main_builds_the_lifeline_only_when_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "library").mkdir()
    built: list[bool] = []

    def cut_line() -> Any:
        built.append(True)
        return lambda: False  # already cut: the host stops as soon as it has started

    monkeypatch.setattr(host, "stdin_lifeline", cut_line)
    arguments = ["--library-root", str(tmp_path / "library"),
                 "--local-state-root", str(tmp_path / "local")]  # fmt: skip

    assert main([*arguments, "--stdin-lifeline"], {LAUNCH_TOKEN_ENV: token()}, io.StringIO()) == 0
    assert built == [True]
    assert lock_is_free(tmp_path / "library")


def test_a_real_host_process_exits_cleanly_when_its_standard_input_is_closed(
    tmp_path: Path,
) -> None:
    secret = token()
    (tmp_path / "library").mkdir()
    child = subprocess.Popen(
        [sys.executable, "-m", "backend.api.host",
         "--library-root", str(tmp_path / "library"),
         "--local-state-root", str(tmp_path / "local"), "--stdin-lifeline"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        cwd=REPOSITORY_ROOT, env={**os.environ, LAUNCH_TOKEN_ENV: secret},
    )  # fmt: skip
    assert child.stdout is not None
    assert child.stdin is not None
    pool = ThreadPoolExecutor(max_workers=1)
    try:
        handshake = json.loads(pool.submit(child.stdout.readline).result(timeout=60))
        health = httpx.get(
            f"http://{LOOPBACK}:{handshake['port']}/health",
            headers={"Authorization": f"Bearer {secret}"},
            timeout=30,
        )
        assert health.json() == {"status": "ok"}
        assert child.poll() is None  # it keeps running while the input is open

        child.stdin.close()  # the shell lets go

        assert child.wait(timeout=60) == 0  # a clean exit, not a kill
    finally:
        if child.poll() is None:
            kill_tree(child)
        pool.shutdown(wait=False)
        close_streams(child)
    acquire_soon(tmp_path / "library")
