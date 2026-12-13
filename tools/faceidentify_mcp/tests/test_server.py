import asyncio
import io
import json
import os
import sys
from pathlib import Path

import httpx
import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server  # noqa: E402


class ResponseStream(httpx.AsyncByteStream):
    def __init__(self, body: bytes) -> None:
        self.body = body

    async def __aiter__(self):
        yield self.body


def json_response(status: int, body: dict) -> httpx.Response:
    return httpx.Response(status, stream=ResponseStream(json.dumps(body).encode()))


def test_handshake_requires_the_expected_child_and_loopback() -> None:
    good = {
        "schema_version": 1,
        "protocol": "faceidentify.v1",
        "host": "127.0.0.1",
        "port": 1234,
        "pid": 42,
    }
    assert server.handshake(json.dumps(good).encode(), 42) == "http://127.0.0.1:1234"
    for change in (
        {"host": "localhost"},
        {"host": "127.0.0.2"},
        {"port": True},
        {"port": 0},
        {"port": 65536},
        {"pid": 43},
        {"schema_version": 2},
        {"protocol": "other"},
    ):
        with pytest.raises(ValueError, match="Invalid backend handshake"):
            server.handshake(json.dumps(good | change).encode(), 42)
    for value in (b"{}", b"[]", b"not json", b"\xff"):
        with pytest.raises(ValueError, match="Invalid backend handshake"):
            server.handshake(value, 42)


@pytest.mark.asyncio
async def test_refuses_to_launch_or_make_scratch_outside_expected_box(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FACEIDENTIFY_MCP_SANDBOX", "expected")
    monkeypatch.setattr(server, "sandbox_name", lambda _pid: "another")
    monkeypatch.setattr(server.subprocess, "Popen", lambda *_a, **_kw: pytest.fail("launched"))
    bridge = server.BackendBridge()
    with pytest.raises(RuntimeError, match="not running"):
        await bridge._connect()
    assert not list(tmp_path.iterdir())


@pytest.mark.asyncio
async def test_launch_creates_fresh_roots_and_strips_inherited_overrides(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backend = tmp_path / "faceidentify-backend.exe"
    backend.touch()
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setenv("FACEIDENTIFY_MCP_SANDBOX", "box")
    monkeypatch.setenv("FACEIDENTIFY_MCP_SCRATCH_PARENT", str(scratch))
    monkeypatch.setenv("FACEIDENTIFY_MCP_BACKEND", str(backend))
    monkeypatch.setenv("FACEIDENTIFY_PYTHON", "old Python")
    monkeypatch.setenv("FACEIDENTIFY_DATABASE_PATH", "old database")
    monkeypatch.setattr(server, "sandbox_name", lambda _pid: "BOX")
    monkeypatch.setattr(server, "local_target", lambda path: path)
    captured: dict = {}

    class Child:
        pid = 42
        stdin = io.BytesIO()
        stdout = io.BytesIO(
            b'{"schema_version":1,"protocol":"faceidentify.v1",'
            b'"host":"127.0.0.1","port":1234,"pid":42}\n'
        )

        def wait(self) -> int:
            return 0

    child = Child()

    def popen(args: list[str], **kwargs: object) -> Child:
        captured.update(args=args, **kwargs)
        return child

    monkeypatch.setattr(server.subprocess, "Popen", popen)
    bridge = server.BackendBridge()
    await bridge._connect()
    args, env = captured["args"], captured["env"]
    assert args[0] == str(backend)
    assert Path(args[2]).parent == Path(args[4]).parent
    assert Path(args[2]).parent.parent == scratch
    assert Path(args[2]).is_dir()
    assert Path(args[4]).is_dir()
    assert "FACEIDENTIFY_PYTHON" not in env
    assert "FACEIDENTIFY_DATABASE_PATH" not in env
    assert len(env["FACEIDENTIFY_LAUNCH_TOKEN"]) >= 32
    assert env["FACEIDENTIFY_LAUNCH_TOKEN"] not in args
    await bridge.close()
    assert child.stdin.closed
    assert Path(args[2]).is_dir()  # Scratch evidence is retained.


@pytest.mark.asyncio
async def test_child_in_wrong_box_is_stopped_and_not_connected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backend = tmp_path / "faceidentify-backend.exe"
    backend.touch()
    monkeypatch.setenv("FACEIDENTIFY_MCP_SANDBOX", "box")
    monkeypatch.setenv("FACEIDENTIFY_MCP_SCRATCH_PARENT", str(tmp_path))
    monkeypatch.setenv("FACEIDENTIFY_MCP_BACKEND", str(backend))
    monkeypatch.setattr(server, "local_target", lambda path: path)
    monkeypatch.setattr(server, "sandbox_name", lambda pid: "box" if pid == os.getpid() else "bad")

    class Child:
        pid = 42
        stdin = io.BytesIO()

        def wait(self) -> int:
            return 0

    child = Child()
    monkeypatch.setattr(server.subprocess, "Popen", lambda *_a, **_kw: child)
    bridge = server.BackendBridge()
    with pytest.raises(RuntimeError, match="Could not start"):
        await bridge._connect()
    assert bridge._client is None
    assert child.stdin.closed


@pytest.mark.asyncio
async def test_errors_do_not_disclose_backend_messages() -> None:
    bridge = server.BackendBridge()
    bridge._client = httpx.AsyncClient(
        base_url="http://127.0.0.1:1234",
        transport=httpx.MockTransport(lambda _request: httpx.Response(403, text="PRIVATE")),
    )
    with pytest.raises(RuntimeError, match="HTTP 403") as error:
        await bridge.request("GET", "/readiness")
    assert "PRIVATE" not in str(error.value)
    await bridge.close()


@pytest.mark.asyncio
async def test_failed_mutation_is_not_replayed_or_switched_to_a_new_session() -> None:
    calls = []

    def unavailable(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        raise httpx.ConnectError("private backend detail", request=request)

    bridge = server.BackendBridge()
    client = httpx.AsyncClient(
        base_url="http://127.0.0.1:1234", transport=httpx.MockTransport(unavailable)
    )
    bridge._client = client
    with pytest.raises(server.ToolError, match="Restart the MCP client") as error:
        await bridge.request("POST", "/api/v1/sources/example/process")
    assert "private backend detail" not in str(error.value)
    assert len(calls) == 1
    assert bridge._client is client
    await bridge.close()


@pytest.mark.asyncio
async def test_mcp_tool_reports_safe_restart_guidance(monkeypatch: pytest.MonkeyPatch) -> None:
    def unavailable(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("private backend detail", request=request)

    bridge = server.BackendBridge()
    bridge._client = httpx.AsyncClient(
        base_url="http://127.0.0.1:1234", transport=httpx.MockTransport(unavailable)
    )
    monkeypatch.setattr(server, "bridge", bridge)
    with pytest.raises(server.ToolError, match="Restart the MCP client") as error:
        await server.server.call_tool("readiness", {})
    assert "private backend detail" not in str(error.value)
    await bridge.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("tool", ["readiness", "import_synthetic_image"])
@pytest.mark.parametrize(
    ("error", "stage"),
    [
        ("Could not verify Sandboxie process membership", "sandbox membership"),
        ("The MCP is not running in the selected sandbox", "sandbox membership"),
        (
            "Set FACEIDENTIFY_MCP_SCRATCH_PARENT to an existing absolute local path",
            "scratch configuration",
        ),
        (
            "Set FACEIDENTIFY_MCP_BACKEND to an existing absolute local path",
            "scratch configuration",
        ),
        ("Select the packaged FaceIdentify backend executable", "scratch configuration"),
        ("Could not start the sandboxed test backend", "backend startup"),
        ("private path and token", "setup"),
    ],
)
async def test_startup_failure_exposes_only_safe_category(
    monkeypatch: pytest.MonkeyPatch, error: str, stage: str, tool: str
) -> None:
    bridge = server.BackendBridge()

    async def failed_connect() -> None:
        raise RuntimeError(error)

    monkeypatch.setattr(bridge, "_connect", failed_connect)
    monkeypatch.setattr(server, "bridge", bridge)
    with pytest.raises(server.ToolError, match=f"setup failed: {stage}") as caught:
        await server.server.call_tool(tool, {})
    assert "private path and token" not in str(caught.value)


@pytest.mark.asyncio
async def test_stdio_client_receives_safe_restart_guidance() -> None:
    module_dir = str(Path(server.__file__).parent)
    script = f"""
import sys
sys.path.insert(0, {module_dir!r})
import httpx
import server
def unavailable(request):
    raise httpx.ConnectError('private backend detail', request=request)
server.bridge._client = httpx.AsyncClient(
    base_url='http://127.0.0.1:1234', transport=httpx.MockTransport(unavailable)
)
server.server.run(transport='stdio')
"""
    params = StdioServerParameters(command=sys.executable, args=["-c", script])
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            await client.initialize()
            result = await client.call_tool("readiness", {})
            assert result.is_error
            message = " ".join(item.text for item in result.content if item.type == "text")
            assert "Restart the MCP client" in message
            assert "private backend detail" not in message


@pytest.mark.asyncio
async def test_stdio_client_receives_sanitized_startup_category() -> None:
    module_dir = str(Path(server.__file__).parent)
    script = f"""
import sys
sys.path.insert(0, {module_dir!r})
import server
async def unavailable():
    raise RuntimeError('private path and token')
server.bridge._connect = unavailable
server.server.run(transport='stdio')
"""
    params = StdioServerParameters(command=sys.executable, args=["-c", script])
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            await client.initialize()
            result = await client.call_tool("readiness", {})
            assert result.is_error
            message = " ".join(item.text for item in result.content if item.type == "text")
            assert "Scratch backend setup failed: setup." in message
            assert "private path and token" not in message


def test_generated_image_has_a_png_signature() -> None:
    assert server.synthetic_png().startswith(b"\x89PNG\r\n\x1a\n")


@pytest.mark.asyncio
async def test_stdio_lists_only_supported_scratch_tools() -> None:
    params = StdioServerParameters(command=sys.executable, args=[str(Path(server.__file__))])
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            await client.initialize()
            names = {tool.name for tool in (await client.list_tools()).tools}
            assert names == {
                "readiness",
                "model_status",
                "download_models",
                "model_download_progress",
                "assisted_policy",
                "choose_assisted",
                "import_synthetic_image",
                "process_source",
                "list_sources",
                "processing_status",
            }
            advertised = {tool.name: tool for tool in (await client.list_tools()).tools}
            assert advertised["download_models"].annotations.open_world_hint is True
            assert advertised["model_download_progress"].annotations.open_world_hint is False
            for value in (False, 1, "true"):
                result = await client.call_tool("download_models", {"accept_research_terms": value})
                assert result.is_error


@pytest.mark.asyncio
async def test_download_requires_explicit_true_and_sanitizes_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple] = []

    class FakeBridge:
        async def request(self, method: str, path: str, **kwargs: object) -> dict:
            calls.append((method, path, kwargs))
            return {"installed": True, "path": "PRIVATE", "files": ["PRIVATE"]}

    monkeypatch.setattr(server, "bridge", FakeBridge())
    for value in (False, 1, "true", None):
        with pytest.raises(ValueError, match="Explicit acceptance"):
            await server.download_models(value)
    assert calls == []
    assert await server.download_models(True) == {"installed": True}
    assert calls == [
        (
            "POST",
            "/api/v1/runtime/models/download",
            {"body": {"accept_research_terms": True}, "timeout": server.DOWNLOAD_TIMEOUT},
        )
    ]


@pytest.mark.asyncio
async def test_progress_only_returns_known_fields(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeBridge:
        async def request(self, method: str, path: str) -> dict:
            assert method == "GET"
            assert path == "/api/v1/runtime/models/download/progress"
            return {
                "phase": "downloading",
                "received_bytes": 12,
                "total_bytes": 30,
                "path": "PRIVATE",
            }

    monkeypatch.setattr(server, "bridge", FakeBridge())
    assert await server.model_download_progress() == {
        "phase": "downloading",
        "received_bytes": 12,
        "total_bytes": 30,
    }


@pytest.mark.asyncio
async def test_progress_rejects_bad_values_without_returning_them(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeBridge:
        async def request(self, method: str, path: str) -> dict:
            return {"phase": "PRIVATE", "received_bytes": 1, "total_bytes": 3}

    monkeypatch.setattr(server, "bridge", FakeBridge())
    with pytest.raises(RuntimeError, match="Invalid model download progress") as error:
        await server.model_download_progress()
    assert "PRIVATE" not in str(error.value)


@pytest.mark.asyncio
async def test_progress_can_be_read_during_download(monkeypatch: pytest.MonkeyPatch) -> None:
    started, finish = asyncio.Event(), asyncio.Event()

    async def reply(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/runtime/models/download":
            assert request.method == "POST"
            assert json.loads(request.content) == {"accept_research_terms": True}
            assert request.extensions["timeout"]["read"] == server.DOWNLOAD_TIMEOUT
            started.set()
            await finish.wait()
            return json_response(201, {"installed": True, "extra": "PRIVATE"})
        assert request.url.path == "/api/v1/runtime/models/download/progress"
        return json_response(
            200, {"phase": "downloading", "received_bytes": 10, "total_bytes": 100}
        )

    bridge = server.BackendBridge()
    bridge._client = httpx.AsyncClient(
        base_url="http://127.0.0.1:1234", transport=httpx.MockTransport(reply)
    )
    monkeypatch.setattr(server, "bridge", bridge)
    task = asyncio.create_task(server.download_models(True))
    try:
        await asyncio.wait_for(started.wait(), timeout=2)
        assert await server.model_download_progress() == {
            "phase": "downloading",
            "received_bytes": 10,
            "total_bytes": 100,
        }
    finally:
        finish.set()
    assert await task == {"installed": True}
    await bridge.close()


@pytest.mark.asyncio
async def test_tcp_owner_verified_on_each_connection_and_foreign_peer_gets_no_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    received = []
    done = asyncio.Event()

    async def serve(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        payload = await reader.read(65536)
        received.append(payload)
        if payload:
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}")
            await writer.drain()
        writer.close()
        await writer.wait_closed()
        if len(received) == 2:
            done.set()

    listener = await asyncio.start_server(serve, "127.0.0.1", 0)
    port = listener.sockets[0].getsockname()[1]

    class Child:
        pid = os.getpid()

        def poll(self) -> None:
            return None

    child = Child()
    bridge = server.BackendBridge()
    bridge._client = httpx.AsyncClient(
        base_url=f"http://127.0.0.1:{port}",
        headers={"Authorization": "Bearer SYNTHETIC"},
        transport=server.owned_transport(child, port),
    )
    try:
        # The first query uses the real Windows TCP owner table with a synthetic server.
        assert await bridge.request("GET", "/readiness") == {}
        assert b"Bearer SYNTHETIC" in received[0]
        # Simulate the same port being rebound by a different process.
        monkeypatch.setattr(server, "tcp_peer_pid", lambda _socket: child.pid + 1)
        with pytest.raises(server.ToolError, match="unavailable"):
            await bridge.request("GET", "/readiness")
        await asyncio.wait_for(done.wait(), timeout=2)
        assert received[1] == b""
    finally:
        await bridge.close()
        listener.close()
        await listener.wait_closed()


@pytest.mark.asyncio
async def test_exited_owned_process_never_opens_a_connection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Child:
        pid = 42

        def poll(self) -> int:
            return 0

    network = server.OwnedBackendNetwork(Child(), 1234)

    async def unexpected(*_args: object, **_kwargs: object) -> None:
        pytest.fail("an exited backend must not be connected")

    monkeypatch.setattr(network.backend, "connect_tcp", unexpected)
    with pytest.raises(server.httpcore.ConnectError, match="unavailable"):
        await network.connect_tcp("127.0.0.1", 1234)


@pytest.mark.asyncio
async def test_process_exit_during_peer_lookup_closes_stream(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Child:
        pid = 42
        exited = False

        def poll(self) -> int | None:
            return 0 if self.exited else None

    class Stream:
        closed = False

        def get_extra_info(self, name: str) -> object:
            assert name == "socket"
            return object()

        async def aclose(self) -> None:
            self.closed = True

    child, stream = Child(), Stream()
    network = server.OwnedBackendNetwork(child, 1234)

    async def connect(*_args: object, **_kwargs: object) -> Stream:
        return stream

    def peer(_socket: object) -> int:
        child.exited = True
        return child.pid

    monkeypatch.setattr(network.backend, "connect_tcp", connect)
    monkeypatch.setattr(server, "tcp_peer_pid", peer)
    with pytest.raises(server.httpcore.ConnectError, match="could not be verified"):
        await network.connect_tcp("127.0.0.1", 1234)
    assert stream.closed


@pytest.mark.asyncio
async def test_backend_response_is_bounded_and_rejects_compression() -> None:
    responses = iter(
        (
            httpx.Response(200, stream=ResponseStream(b"x" * (1024 * 1024 + 1))),
            httpx.Response(200, headers={"Content-Encoding": "gzip"}, stream=ResponseStream(b"x")),
        )
    )
    bridge = server.BackendBridge()
    bridge._client = httpx.AsyncClient(
        base_url="http://127.0.0.1:1234", transport=httpx.MockTransport(lambda _: next(responses))
    )
    with pytest.raises(RuntimeError, match="too large"):
        await bridge.request("GET", "/readiness")
    with pytest.raises(RuntimeError, match="encoding"):
        await bridge.request("GET", "/readiness")
    await bridge.close()


def assisted_state(mode: str = "NONE", version: str = "test-version") -> dict:
    return {
        "mode": mode,
        "options": [
            {
                "mode": "ASSISTED",
                "description": "PRIVATE",
                "policy": {
                    "schema_version": 1,
                    "version": version,
                    "min_detection_score": 0.5,
                    "new_identity_ceiling": -1.0,
                    "match_threshold": 2.0,
                    "margin": 2.0,
                },
            }
        ],
    }


@pytest.mark.asyncio
async def test_assisted_setup_shows_policy_and_uses_its_version(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = []

    async def reply(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path))
        if request.method == "PUT":
            assert json.loads(request.content) == {"mode": "ASSISTED", "shown_version": "v1"}
            return json_response(200, assisted_state("ASSISTED", "v1"))
        return json_response(200, assisted_state(version="v1"))

    bridge = server.BackendBridge()
    bridge._client = httpx.AsyncClient(
        base_url="http://127.0.0.1:1234", transport=httpx.MockTransport(reply)
    )
    monkeypatch.setattr(server, "bridge", bridge)
    monkeypatch.setattr(server, "shown_assisted", None)
    with pytest.raises(ValueError, match="Show the Assisted policy"):
        await server.choose_assisted("v1")
    shown = await server.assisted_policy()
    assert shown["mode"] == "NONE"
    assert shown["assisted_policy"]["version"] == "v1"
    assert "PRIVATE" not in json.dumps(shown)
    with pytest.raises(ValueError, match="Show the Assisted policy"):
        await server.choose_assisted("wrong")
    assert await server.choose_assisted("v1") == {"mode": "ASSISTED"}
    assert calls == [
        ("GET", "/api/v1/runtime/recognition-mode"),
        ("GET", "/api/v1/runtime/recognition-mode"),
        ("PUT", "/api/v1/runtime/recognition-mode"),
    ]
    await bridge.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["version", "mode", "policy"])
async def test_assisted_setup_refuses_changed_or_custom_policy(
    change: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeBridge:
        async def request(self, method: str, path: str, **kwargs: object) -> dict:
            assert method == "GET"
            state = assisted_state(
                "CUSTOM" if change == "mode" else "NONE", "changed" if change == "version" else "v1"
            )
            if change == "policy":
                state["options"][0]["policy"]["match_threshold"] = 0.45
            return state

    monkeypatch.setattr(server, "bridge", FakeBridge())
    monkeypatch.setattr(
        server, "shown_assisted", server.assisted_option(assisted_state(version="v1"))
    )
    with pytest.raises(RuntimeError):
        await server.choose_assisted("v1")


@pytest.mark.asyncio
async def test_list_sources_preserves_bounded_page_cursor(monkeypatch: pytest.MonkeyPatch) -> None:
    requests = []

    async def reply(request: httpx.Request) -> httpx.Response:
        requests.append(request.url.params.get("cursor"))
        if len(requests) == 1:
            return json_response(
                200,
                {
                    "items": [{"id": "id1", "display_name": "PRIVATE"}],
                    "page": {"has_more": True, "next_cursor": "abc_123-xy"},
                },
            )
        return json_response(
            200,
            {
                "items": [{"id": "id2", "display_name": "PRIVATE"}],
                "page": {"has_more": False, "next_cursor": None},
            },
        )

    bridge = server.BackendBridge()
    bridge._client = httpx.AsyncClient(
        base_url="http://127.0.0.1:1234", transport=httpx.MockTransport(reply)
    )
    monkeypatch.setattr(server, "bridge", bridge)
    first = await server.list_sources(None)
    assert first["page"] == {"has_more": True, "next_cursor": "abc_123-xy"}
    second = await server.list_sources(first["page"]["next_cursor"])
    assert second["page"] == {"has_more": False, "next_cursor": None}
    assert [item["id"] for item in first["items"] + second["items"]] == ["id1", "id2"]
    assert "PRIVATE" not in json.dumps([first, second])
    assert requests == [None, "abc_123-xy"]
    with pytest.raises(ValueError, match="Invalid source cursor"):
        await server.list_sources("bad/?cursor")
    await bridge.close()


@pytest.mark.asyncio
async def test_import_uses_only_generated_session_file_and_filters_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class FakeBridge:
        _session = tmp_path

        async def _connect_for_tool(self) -> None:
            return None

        async def request(self, method: str, path: str, *, body: dict) -> dict:
            assert method == "POST"
            assert path == "/api/v1/sources/import"
            assert body == {"path": str(tmp_path / "synthetic.png")}
            assert Path(body["path"]).read_bytes() == server.synthetic_png()
            return {"id": "opaque-id", "processing_status": "NOT_PROCESSED", "path": "PRIVATE"}

    monkeypatch.setattr(server, "bridge", FakeBridge())
    assert await server.import_synthetic_image() == {
        "source_id": "opaque-id",
        "state": "NOT_PROCESSED",
    }
