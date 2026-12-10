import importlib.util
from pathlib import Path
from unittest.mock import Mock

import pytest


def test_pinned_ffmpeg_passes_absolute_state_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = Path(__file__).resolve().parents[2] / "packaging" / "build_installer.py"
    spec = importlib.util.spec_from_file_location("installer_build", script)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    archive = tmp_path / "build" / "ffmpeg-download" / "ffmpeg.zip"
    archive.parent.mkdir(parents=True)
    archive.write_bytes(b"synthetic")
    command = Mock()
    monkeypatch.setattr(module, "ROOT", tmp_path)
    monkeypatch.setattr(module.runpy, "run_path", lambda _: {})
    monkeypatch.setattr(module, "run", command)

    module.pinned_ffmpeg()

    args = command.call_args.args
    assert Path(args[args.index("--local-state-root") + 1]).is_absolute()
