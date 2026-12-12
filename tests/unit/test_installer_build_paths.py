import importlib.util
import json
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
    runtime = tmp_path / "build" / "ffmpeg-state" / "runtime"
    runtime.mkdir(parents=True)
    (runtime / "ffmpeg-current").write_text("a" * 32, encoding="ascii")
    command = Mock()
    monkeypatch.setattr(module, "ROOT", tmp_path)
    monkeypatch.setattr(module.runpy, "run_path", lambda _: {})
    monkeypatch.setattr(module, "run", command)

    selected = module.pinned_ffmpeg()

    args = command.call_args.args
    assert Path(args[args.index("--local-state-root") + 1]).is_absolute()
    assert selected == runtime / "ffmpeg-generations" / ("a" * 32)


def test_build_config_selects_generation_and_is_cleaned_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = Path(__file__).resolve().parents[2] / "packaging" / "build_installer.py"
    spec = importlib.util.spec_from_file_location("installer_build_config", script)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    tauri = tmp_path / "desktop" / "src-tauri"
    tauri.mkdir(parents=True)
    (tauri / "tauri.installer.conf.json").write_text(
        json.dumps({"bundle": {"resources": {"backend": "backend"}}}), encoding="utf-8"
    )
    generation = tmp_path / "build" / "ffmpeg-state" / "runtime" / "ffmpeg-generations" / ("a" * 32)
    observed: dict[str, object] = {}

    def run(*args: str) -> None:
        config_path = Path(args[-1])
        observed["path"] = config_path
        observed["config"] = json.loads(config_path.read_text(encoding="utf-8"))

    monkeypatch.setattr(module, "ROOT", tmp_path)
    monkeypatch.setattr(module, "run", run)
    module.build_with_ffmpeg(generation)
    config = observed["config"]
    assert isinstance(config, dict)
    assert (
        config["bundle"]["resources"][
            "../../build/ffmpeg-state/runtime/ffmpeg-generations/" + "a" * 32
        ]
        == "ffmpeg"
    )
    assert not Path(str(observed["path"])).exists()
