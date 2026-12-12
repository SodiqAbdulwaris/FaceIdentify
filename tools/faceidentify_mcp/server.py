"""Testing-only MCP for an owned, sandboxed packaged FaceIdentify backend."""

import asyncio
import ctypes
import json
import logging
import os
import re
import secrets
import struct
import subprocess
import sys
import tempfile
import zlib
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

import httpx
from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from pydantic import Field, StrictBool

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.infrastructure.storage.local_path import local_target  # noqa: E402

START_TIMEOUT = 125
DOWNLOAD_TIMEOUT = 1800
READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)
WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


def sandbox_name(pid: int) -> str:
    """Query the already injected Sandboxie DLL, failing closed when it is absent."""
    if os.name != "nt":
        raise RuntimeError("The test MCP requires Sandboxie on Windows")
    try:
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetModuleHandleW.argtypes = [ctypes.c_wchar_p]
        kernel.GetModuleHandleW.restype = ctypes.c_void_p
        handle = kernel.GetModuleHandleW("SbieDll.dll")
        if not handle:
            raise OSError("Sandboxie DLL not loaded")
        dll = ctypes.WinDLL(None, handle=handle)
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
            raise OSError("Sandboxie process query failed")
        return name.value
    except (AttributeError, OSError):
        raise RuntimeError("Could not verify Sandboxie process membership") from None


def local_existing(name: str, *, directory: bool) -> Path:
    value = os.environ.get(name, "")
    path = Path(value)
    target = local_target(path) if path.is_absolute() else None
    if target is None or not (target.is_dir() if directory else target.is_file()):
        raise RuntimeError(f"Set {name} to an existing absolute local path")
    return target


def handshake(line: bytes, pid: int) -> str:
    try:
        message = json.loads(line)
        port = message["port"]
        if (
            not isinstance(message, dict)
            or message.get("schema_version") != 1
            or message.get("protocol") != "faceidentify.v1"
            or message.get("host") != "127.0.0.1"
            or type(port) is not int
            or not 1 <= port <= 65535
            or message.get("pid") != pid
        ):
            raise ValueError
    except (ValueError, KeyError, TypeError, UnicodeDecodeError):
        raise ValueError("Invalid backend handshake") from None
    return f"http://127.0.0.1:{port}"


class BackendBridge:
    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._client: httpx.AsyncClient | None = None
        self._child: subprocess.Popen[bytes] | None = None
        self._session: Path | None = None

    async def _connect(self) -> None:
        async with self._lock:
            if self._client is not None:
                return
            expected = os.environ.get("FACEIDENTIFY_MCP_SANDBOX", "")
            if not expected or sandbox_name(os.getpid()).casefold() != expected.casefold():
                raise RuntimeError("The MCP is not running in the selected sandbox")
            parent = local_existing("FACEIDENTIFY_MCP_SCRATCH_PARENT", directory=True)
            executable = local_existing("FACEIDENTIFY_MCP_BACKEND", directory=False)
            if executable.name.casefold() != "faceidentify-backend.exe":
                raise RuntimeError("Select the packaged FaceIdentify backend executable")
            # Each session gets a new directory. Never delete it automatically.
            session = Path(tempfile.mkdtemp(prefix="faceidentify-mcp-", dir=parent))
            self._session = session
            library, state = session / "library", session / "state"
            library.mkdir()
            state.mkdir()
            token = secrets.token_urlsafe(32)
            env = {k: v for k, v in os.environ.items() if not k.upper().startswith("FACEIDENTIFY_")}
            env["FACEIDENTIFY_LAUNCH_TOKEN"] = token
            try:
                self._child = subprocess.Popen(
                    [
                        str(executable),
                        "--library-root",
                        str(library),
                        "--local-state-root",
                        str(state),
                        "--parent-pid",
                        str(os.getpid()),
                        "--stdin-lifeline",
                    ],
                    cwd=executable.parent,
                    env=env,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                child = self._child
                if sandbox_name(child.pid).casefold() != expected.casefold():
                    raise ValueError("Backend is outside the selected sandbox")
                assert child.stdout is not None
                line = await asyncio.wait_for(
                    asyncio.to_thread(child.stdout.readline, 4097), timeout=START_TIMEOUT
                )
                if not line.endswith(b"\n") or len(line) > 4096:
                    raise ValueError("Invalid backend handshake")
                endpoint = handshake(line, child.pid)
                self._client = httpx.AsyncClient(
                    base_url=endpoint,
                    headers={"Authorization": f"Bearer {token}"},
                    timeout=30,
                    follow_redirects=False,
                    trust_env=False,
                )
            except asyncio.CancelledError:
                await self.close()
                raise
            except (OSError, ValueError, TimeoutError, RuntimeError):
                await self.close()
                raise RuntimeError("Could not start the sandboxed test backend") from None

    async def request(
        self,
        method: Literal["GET", "POST", "PUT"],
        path: str,
        *,
        body: dict[str, Any] | None = None,
        params: dict[str, str] | None = None,
        timeout: float = 30,
    ) -> Any:
        await self._connect()
        assert self._client is not None
        try:
            response = await self._client.request(
                method, path, json=body, params=params, timeout=timeout
            )
        except httpx.HTTPError:
            raise RuntimeError("FaceIdentify test backend is unavailable") from None
        if response.is_error or response.is_redirect:
            raise RuntimeError(f"FaceIdentify request failed (HTTP {response.status_code})")
        return response.json()

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None
        if self._child is not None:
            child, self._child = self._child, None
            if child.stdin is not None:
                child.stdin.close()
            try:
                await asyncio.wait_for(asyncio.to_thread(child.wait), timeout=15)
            except TimeoutError:
                child.kill()
                await asyncio.to_thread(child.wait)
        self._session = None


def synthetic_png() -> bytes:
    """A small generated RGB image, never loaded from an external file."""

    def chunk(kind: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + kind
            + payload
            + struct.pack(">I", zlib.crc32(kind + payload))
        )

    width = height = 32
    pixels = b"".join(b"\0" + b"\x80\x90\xa0" * width for _ in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(pixels))
        + chunk(b"IEND", b"")
    )


bridge = BackendBridge()
shown_assisted: dict[str, Any] | None = None


@asynccontextmanager
async def lifespan(_server: MCPServer[Any]):
    global shown_assisted
    try:
        yield {}
    finally:
        shown_assisted = None
        await bridge.close()


server = MCPServer(
    "FaceIdentify sandbox test",
    instructions="Controls a separate scratch backend; cannot attach to or inspect the desktop.",
    lifespan=lifespan,
)


@server.tool(annotations=READ_ONLY)
async def readiness() -> dict[str, Any]:
    """Read the scratch backend's lifecycle state and capability states."""
    result = await bridge.request("GET", "/readiness")
    return {"state": result.get("state"), "capabilities": result.get("capabilities", {})}


@server.tool(annotations=READ_ONLY)
async def model_status() -> dict[str, Any]:
    """Check whether supported models are installed in the scratch backend."""
    result = await bridge.request("GET", "/api/v1/runtime/models")
    return {"installed": result.get("installed")}


@server.tool(annotations=WRITE)
async def download_models(accept_research_terms: StrictBool) -> dict[str, Any]:
    """Download the supported noncommercial research models into the scratch session.

    The caller must explicitly accept their noncommercial research terms. This request waits
    until the backend finishes; model_download_progress can be called while it is running.
    """
    if accept_research_terms is not True:
        raise ValueError("Explicit acceptance of the noncommercial research terms is required")
    result = await bridge.request(
        "POST",
        "/api/v1/runtime/models/download",
        body={"accept_research_terms": True},
        timeout=DOWNLOAD_TIMEOUT,
    )
    installed = result.get("installed")
    if type(installed) is not bool:
        raise RuntimeError("Invalid model download result")
    return {"installed": installed}


@server.tool(annotations=READ_ONLY)
async def model_download_progress() -> dict[str, Any]:
    """Read the scratch model download's phase and byte counts."""
    result = await bridge.request("GET", "/api/v1/runtime/models/download/progress")
    allowed = {"idle", "downloading", "verifying_installing", "completed", "failed"}
    phase = result.get("phase")
    received = result.get("received_bytes")
    total = result.get("total_bytes")
    if (
        not isinstance(phase, str)
        or phase not in allowed
        or type(received) is not int
        or type(total) is not int
        or received < 0
        or total < 0
    ):
        raise RuntimeError("Invalid model download progress")
    return {"phase": phase, "received_bytes": received, "total_bytes": total}


def assisted_option(state: Any) -> dict[str, Any]:
    """Accept only the known abstain-only policy and a bounded version string."""
    if not isinstance(state, dict) or not isinstance(state.get("options"), list):
        raise RuntimeError("Invalid recognition mode response")
    options = [
        item
        for item in state["options"]
        if isinstance(item, dict) and item.get("mode") == "ASSISTED"
    ]
    if len(options) != 1 or not isinstance(options[0].get("policy"), dict):
        raise RuntimeError("Invalid Assisted recognition policy")
    policy = options[0]["policy"]
    fixed = {
        "schema_version": 1,
        "min_detection_score": 0.5,
        "new_identity_ceiling": -1.0,
        "match_threshold": 2.0,
        "margin": 2.0,
    }
    version = policy.get("version")
    if (
        set(policy) != set(fixed) | {"version"}
        or any(
            type(policy[key]) not in (int, float) or policy[key] != value
            for key, value in fixed.items()
        )
        or type(policy["schema_version"]) is not int
        or not isinstance(version, str)
        or re.fullmatch(r"[A-Za-z0-9._-]{1,128}", version) is None
    ):
        raise RuntimeError("Invalid Assisted recognition policy")
    return {**fixed, "version": version}


@server.tool(annotations=READ_ONLY)
async def assisted_policy() -> dict[str, Any]:
    """Show the scratch backend's Assisted abstain-only policy before choosing it."""
    global shown_assisted
    shown_assisted = None
    state = await bridge.request("GET", "/api/v1/runtime/recognition-mode")
    policy = assisted_option(state)
    mode = state.get("mode")
    if mode not in ("NONE", "ASSISTED", "AUTOMATIC", "CUSTOM"):
        raise RuntimeError("Invalid recognition mode response")
    shown_assisted = policy
    return {"mode": mode, "assisted_policy": dict(policy)}


@server.tool(annotations=WRITE)
async def choose_assisted(
    shown_version: str = Field(min_length=1, max_length=128),
) -> dict[str, str]:
    """Choose the Assisted policy previously shown in this scratch session."""
    if shown_assisted is None or shown_assisted["version"] != shown_version:
        raise ValueError("Show the Assisted policy before choosing its version")
    state = await bridge.request("GET", "/api/v1/runtime/recognition-mode")
    if assisted_option(state) != shown_assisted or state.get("mode") not in ("NONE", "ASSISTED"):
        raise RuntimeError("Recognition policy changed or is not available for scratch setup")
    result = await bridge.request(
        "PUT",
        "/api/v1/runtime/recognition-mode",
        body={"mode": "ASSISTED", "shown_version": shown_version},
    )
    if result.get("mode") != "ASSISTED" or assisted_option(result) != shown_assisted:
        raise RuntimeError("Assisted recognition setup did not complete")
    return {"mode": "ASSISTED"}


@server.tool(annotations=WRITE)
async def import_synthetic_image() -> dict[str, Any]:
    """Import an image generated in the scratch session, without accessing user media."""
    await bridge._connect()
    assert bridge._session is not None
    image = bridge._session / "synthetic.png"
    image.write_bytes(synthetic_png())
    result = await bridge.request("POST", "/api/v1/sources/import", body={"path": str(image)})
    return {"source_id": result.get("id"), "state": result.get("processing_status")}


@server.tool(annotations=WRITE)
async def process_source(source_id: UUID) -> dict[str, Any]:
    """Queue an existing scratch source for processing."""
    result = await bridge.request("POST", f"/api/v1/sources/{source_id}/process")
    return {"run_id": result.get("id"), "state": result.get("state")}


@server.tool(annotations=READ_ONLY)
async def list_sources(cursor: str | None = Field(default=None, max_length=512)) -> dict[str, Any]:
    """List scratch source IDs and states without names or paths."""
    if cursor is not None and re.fullmatch(r"[A-Za-z0-9_-]{1,512}", cursor) is None:
        raise ValueError("Invalid source cursor")
    result = await bridge.request(
        "GET", "/api/v1/sources", params={"cursor": cursor} if cursor is not None else None
    )
    page = result.get("page")
    if not isinstance(page, dict) or type(page.get("has_more")) is not bool:
        raise RuntimeError("Invalid source page")
    next_cursor = page.get("next_cursor")
    if (
        page["has_more"]
        and (
            not isinstance(next_cursor, str)
            or re.fullmatch(r"[A-Za-z0-9_-]{1,512}", next_cursor) is None
        )
        or not page["has_more"]
        and next_cursor is not None
    ):
        raise RuntimeError("Invalid source page")
    return {
        "items": [
            {key: item.get(key) for key in ("id", "type", "availability", "processing_status")}
            for item in result.get("items", [])
        ],
        "page": {"next_cursor": next_cursor, "has_more": page["has_more"]},
    }


@server.tool(annotations=READ_ONLY)
async def processing_status(run_id: UUID) -> dict[str, Any]:
    """Read the state of a scratch processing run."""
    result = await bridge.request("GET", f"/api/v1/processing-runs/{run_id}")
    return {"run_id": result.get("id"), "state": result.get("state")}


if __name__ == "__main__":
    server.run(transport="stdio")
