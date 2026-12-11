"""Automatic repairs are durable and bounded across process restarts."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from backend.infrastructure.media.ffmpeg_install import installation_lock
from backend.infrastructure.media.ffmpeg_recovery import (
    RepairBudgetExhausted,
    claim_repair,
    reset_repair,
)


def test_repair_budget_survives_a_new_process_and_can_be_reset(tmp_path: Path) -> None:
    runtime = tmp_path / "runtime"
    with installation_lock(tmp_path):
        assert claim_repair(runtime) == 1
    program = "\n".join(
        [
            "import sys",
            "from pathlib import Path",
            "from backend.infrastructure.media.ffmpeg_install import installation_lock",
            "from backend.infrastructure.media.ffmpeg_recovery import claim_repair",
            "state = Path(sys.argv[1])",
            "with installation_lock(state):",
            "    assert claim_repair(state / 'runtime') == 2",
        ]
    )
    result = subprocess.run([sys.executable, "-c", program, str(tmp_path)], check=False, timeout=30)
    assert result.returncode == 0
    with installation_lock(tmp_path):
        with pytest.raises(RepairBudgetExhausted, match="security software"):
            claim_repair(runtime)
        reset_repair(runtime)
        assert claim_repair(runtime) == 1
        reset_repair(runtime)
        reset_repair(runtime)


@pytest.mark.parametrize("invalid", [b"0", b"3", b"12", b"", b"x"])
def test_invalid_repair_state_fails_closed(tmp_path: Path, invalid: bytes) -> None:
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    (runtime / "ffmpeg-repair-attempts").write_bytes(invalid)
    with installation_lock(tmp_path):
        with pytest.raises(OSError, match="invalid"):
            claim_repair(runtime)


@pytest.mark.parametrize("operation", ["fsync", "replace"])
def test_failed_budget_update_keeps_prior_count_and_cleans_temporary_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, operation: str
) -> None:
    runtime = tmp_path / "runtime"
    with installation_lock(tmp_path):
        assert claim_repair(runtime) == 1

        def fail(*args: object) -> None:
            raise OSError("simulated write failure")

        monkeypatch.setattr(os, operation, fail)
        with pytest.raises(OSError, match="simulated write failure"):
            claim_repair(runtime)
    assert (runtime / "ffmpeg-repair-attempts").read_bytes() == b"1"
    assert not list(runtime.glob(".ffmpeg-repair-*"))
