"""The installer lifecycle fixture detects missing or damaged scratch data."""

import importlib.util
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "check_installer_retention",
    Path(__file__).resolve().parents[2] / "packaging/check_installer_retention.py",
)
assert SPEC is not None
assert SPEC.loader is not None
retention = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(retention)


def test_retention_fixture_checks_library_and_state(tmp_path: Path) -> None:
    library, state = tmp_path / "library", tmp_path / "state"
    retention.prepare(library, state)
    retention.verify(library, state)
    with pytest.raises(FileExistsError):
        retention.prepare(library, state)
    (state / "ci-installer-retention.txt").write_text("changed", encoding="utf-8")
    with pytest.raises(ValueError, match="state was changed"):
        retention.verify(library, state)


def test_retention_fixture_detects_changed_or_missing_database(tmp_path: Path) -> None:
    library, state = tmp_path / "library", tmp_path / "state"
    retention.prepare(library, state)
    database = library / "database" / "library.db"
    with closing(sqlite3.connect(database)) as db:
        db.execute("UPDATE retention SET value = 'changed'")
        db.commit()
    with pytest.raises(ValueError, match="library data was changed"):
        retention.verify(library, state)
    database.unlink()
    with pytest.raises(FileNotFoundError, match="database is missing"):
        retention.verify(library, state)
