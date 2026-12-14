"""The experimental enumerator sees only caller-provided temporary directories."""

import os
import runpy
import sys
from pathlib import Path
from typing import Any

import pytest

from backend.infrastructure.storage import directory_enumeration, local_handle

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows handle boundary")


def test_enumerates_multiple_buffers_and_keeps_parent_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    names = {f"image-{number:04}.jpg" for number in range(700)}
    for name in names:
        (tmp_path / name).touch()
    native: Any = directory_enumeration
    original = native._kernel32.GetFileInformationByHandleEx
    batches = 0

    def observe(*args: Any) -> int:
        nonlocal batches
        result = int(original(*args))
        batches += result
        return result

    monkeypatch.setattr(native._kernel32, "GetFileInformationByHandleEx", observe)
    with local_handle.open_local_file(tmp_path / "image-0000.jpg") as (_, parent):
        assert set(directory_enumeration.enumerate_names(parent)) == names
        assert batches > 1
        assert set(directory_enumeration.enumerate_names(parent)) == names
        with pytest.raises(PermissionError):
            os.rename(tmp_path, tmp_path.with_name(tmp_path.name + "-moved"))


def test_invalid_handle_is_an_error_not_an_empty_directory() -> None:
    with pytest.raises(OSError, match=r"\[WinError 6\]"):
        list(directory_enumeration.enumerate_names(0))


def test_unsupported_platform_refuses_access(monkeypatch: pytest.MonkeyPatch) -> None:
    with monkeypatch.context() as scoped:
        scoped.setattr(sys, "platform", "unsupported-test-platform")
        module: Any = runpy.run_path(str(Path(directory_enumeration.__file__)))
    with pytest.raises(OSError, match="not supported"):
        module["enumerate_names"](0)
