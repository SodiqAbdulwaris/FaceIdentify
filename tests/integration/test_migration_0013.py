"""Revision 0013 adds `representations.ignored_at`: a face put aside (owner, 2026-12-31)."""

from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from backend.infrastructure.db.downgrade_guard import DestructiveDowngradeRefused
from tests.factories.models import ModelFactory
from tests.fixtures.deterministic import FrozenClock, SeededUUIDs
from tests.fixtures.migrations import (
    downgrade,
    dump,
    foreign_key_violations,
    migrate,
    populate_legacy,
)


def test_every_face_is_kept_and_none_is_ignored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, clock: FrozenClock, new_id: SeededUUIDs
) -> None:
    path = tmp_path / "library.db"
    migrate(monkeypatch, path, "0012")

    def fill(session: Session) -> None:
        ModelFactory(session, clock, new_id).representation()

    populate_legacy(tmp_path / "scratch.db", monkeypatch, path, fill)
    before = dump(path)
    assert len(before["representations"]) == 1

    migrate(monkeypatch, path, "0013")

    after = dump(path)
    assert after["representations"] == [(*row, None) for row in before["representations"]]
    assert {k: v for k, v in after.items() if k != "representations"} == {
        k: v for k, v in before.items() if k != "representations"
    }
    assert foreign_key_violations(path) == []

    with pytest.raises(DestructiveDowngradeRefused):
        downgrade(monkeypatch, path, "0012")
    downgrade(monkeypatch, path, "0012", allow_destructive=True)
    assert dump(path) == before
