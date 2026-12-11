"""Generation publication keeps selected runtime paths available."""

import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest

from backend.infrastructure.media import ffmpeg_generations


def staged(runtime: Path, name: str, content: bytes) -> Path:
    directory = runtime / name
    directory.mkdir(parents=True)
    (directory / "ffmpeg.exe").write_bytes(content)
    return directory


def test_replacement_keeps_old_generation_and_selects_new(tmp_path: Path) -> None:
    runtime = tmp_path / "runtime"
    first = ffmpeg_generations.publish_generation(runtime, staged(runtime, "first", b"old"))
    second = ffmpeg_generations.publish_generation(runtime, staged(runtime, "second", b"new"))
    assert first != second
    assert (first / "ffmpeg.exe").read_bytes() == b"old"
    assert (second / "ffmpeg.exe").read_bytes() == b"new"
    assert ffmpeg_generations.selected_generation(runtime) == second


def test_other_process_can_use_selected_generation_after_replacement(tmp_path: Path) -> None:
    runtime = tmp_path / "runtime"
    first = ffmpeg_generations.publish_generation(runtime, staged(runtime, "first", b"old"))
    program = "\n".join(
        [
            "import sys",
            "from pathlib import Path",
            "from backend.infrastructure.media.ffmpeg_generations import selected_generation",
            "selected = selected_generation(Path(sys.argv[1]))",
            "print('selected', flush=True)",
            "sys.stdin.readline()",
            "print((selected / 'ffmpeg.exe').read_text(), flush=True)",
        ]
    )
    with subprocess.Popen(
        [sys.executable, "-c", program, str(runtime)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as child:
        assert child.stdout is not None
        assert child.stdin is not None
        assert child.stdout.readline().strip() == "selected"
        second = ffmpeg_generations.publish_generation(runtime, staged(runtime, "second", b"new"))
        child.stdin.write("continue\n")
        child.stdin.flush()
        assert child.stdout.readline().strip() == "old"
        assert child.wait(timeout=10) == 0
    assert ffmpeg_generations.selected_generation(runtime) == second
    assert (first / "ffmpeg.exe").read_bytes() == b"old"


def test_failed_pointer_publication_keeps_previous_generation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = tmp_path / "runtime"
    first = ffmpeg_generations.publish_generation(runtime, staged(runtime, "first", b"old"))

    def fail_replace(source: object, destination: object) -> None:
        raise OSError("simulated pointer failure")

    monkeypatch.setattr(os, "replace", fail_replace)
    with pytest.raises(OSError, match="pointer failure"):
        ffmpeg_generations.publish_generation(runtime, staged(runtime, "second", b"new"))
    assert ffmpeg_generations.selected_generation(runtime) == first
    assert (first / "ffmpeg.exe").read_bytes() == b"old"
    assert not list(runtime.glob(".ffmpeg-current-*"))


def test_pointer_collision_keeps_existing_temporary_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime = tmp_path / "runtime"
    initial = ffmpeg_generations.publish_generation(runtime, staged(runtime, "first", b"old"))
    generation_id = uuid.UUID("00000000-0000-0000-0000-000000000123")
    temporary = runtime / f".ffmpeg-current-{generation_id.hex}"
    temporary.write_text("existing", encoding="ascii")
    monkeypatch.setattr(uuid, "uuid4", lambda: generation_id)
    with pytest.raises(FileExistsError):
        ffmpeg_generations.publish_generation(runtime, staged(runtime, "second", b"new"))
    assert temporary.read_text(encoding="ascii") == "existing"
    assert ffmpeg_generations.selected_generation(runtime) == initial


def test_process_exit_before_pointer_replace_preserves_old_selection(tmp_path: Path) -> None:
    runtime = tmp_path / "runtime"
    first = ffmpeg_generations.publish_generation(runtime, staged(runtime, "first", b"old"))
    pending = staged(runtime, "second", b"new")
    program = "\n".join(
        [
            "import os, sys",
            "from pathlib import Path",
            "from backend.infrastructure.media.ffmpeg_generations import publish_generation",
            "os.replace = lambda *_args: os._exit(23)",
            "publish_generation(Path(sys.argv[1]), Path(sys.argv[2]))",
        ]
    )
    result = subprocess.run(
        [sys.executable, "-c", program, str(runtime), str(pending)],
        check=False,
        timeout=10,
    )
    assert result.returncode == 23
    assert ffmpeg_generations.selected_generation(runtime) == first
    assert (first / "ffmpeg.exe").read_bytes() == b"old"
    assert sorted((path / "ffmpeg.exe").read_bytes() for path in first.parent.iterdir()) == [
        b"new",
        b"old",
    ]


@pytest.mark.parametrize("value", ["../other", "A" * 32, "a" * 32 + "\n", "", "a" * 10000])
def test_invalid_generation_pointers_are_refused(tmp_path: Path, value: str) -> None:
    (tmp_path / "ffmpeg-current").write_text(value, encoding="ascii")
    with pytest.raises(ValueError, match="Invalid FFmpeg generation pointer"):
        ffmpeg_generations.selected_generation(tmp_path)


def test_missing_pointer_means_no_generation(tmp_path: Path) -> None:
    assert ffmpeg_generations.selected_generation(tmp_path) is None


@pytest.mark.skipif(sys.platform != "win32", reason="Windows local path policy")
@pytest.mark.parametrize("rejected", ["ffmpeg-current", "generation"])
def test_nonlocal_pointer_or_generation_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rejected: str
) -> None:
    (tmp_path / "ffmpeg-current").write_text("a" * 32, encoding="ascii")

    def check(path: Path) -> Path | None:
        is_pointer = path.name == "ffmpeg-current"
        return None if is_pointer == (rejected == "ffmpeg-current") else path

    monkeypatch.setattr(ffmpeg_generations, "local_target", check)
    with pytest.raises(ValueError, match="not local"):
        ffmpeg_generations.selected_generation(tmp_path)
