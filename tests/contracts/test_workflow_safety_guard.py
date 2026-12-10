"""Unsafe future workflows remain blocked even when their routes are registered."""

import base64

import httpx
import pytest

from backend.api.app import create_app

TOKEN = base64.urlsafe_b64encode(bytes(32)).rstrip(b"=").decode("ascii")


@pytest.mark.parametrize(
    ("path", "status", "code"),
    [
        ("/api/v1/folders/scan", 503, "FOLDER_ACCESS_UNAVAILABLE"),
        ("/api/v1/folders/import", 503, "FOLDER_ACCESS_UNAVAILABLE"),
        ("/api/v1/photo-export", 503, "FOLDER_ACCESS_UNAVAILABLE"),
        ("/api/v1/review/backfill", 409, "BACKFILL_UNVALIDATED"),
    ],
)
async def test_registered_workflows_cannot_run(
    path: str,
    status: int,
    code: str,
) -> None:
    app = create_app(TOKEN)
    calls: list[str] = []

    @app.post(path)
    def dangerous() -> None:
        calls.append("executed")

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url="http://test"
    ) as client:
        assert (await client.post(path, json={"path": r"\\server\share"})).status_code == 401
        headers = {"Authorization": f"Bearer {TOKEN}"}
        for suffix in ("", "/"):
            for target in (r"\\server\share", r"C:\local\photo.jpg"):
                result = await client.post(path + suffix, json={"path": target}, headers=headers)
                assert result.status_code == status
                assert result.json()["error"]["code"] == code
        assert (await client.get("/health", headers=headers)).status_code == 200
    assert calls == []
