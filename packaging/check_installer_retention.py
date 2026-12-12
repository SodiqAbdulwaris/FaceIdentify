"""Create and verify synthetic library and state data for the installer CI runner."""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

MARKER = "synthetic installer retention check"


def prepare(library: Path, state: Path) -> None:
    library.mkdir(parents=True, exist_ok=False)
    state.mkdir(parents=True, exist_ok=True)
    with (state / "ci-installer-retention.txt").open("x", encoding="utf-8") as marker:
        marker.write(MARKER)
    database = library / "database" / "library.db"
    database.parent.mkdir()
    with closing(sqlite3.connect(database)) as db:
        db.execute("CREATE TABLE retention (value TEXT NOT NULL)")
        db.execute("INSERT INTO retention VALUES (?)", (MARKER,))
        db.commit()


def verify(library: Path, state: Path) -> None:
    if (state / "ci-installer-retention.txt").read_text(encoding="utf-8") != MARKER:
        raise ValueError("synthetic local state was changed")
    database = library / "database" / "library.db"
    if not database.is_file():
        raise FileNotFoundError("synthetic library database is missing")
    with closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True)) as db:
        rows = db.execute("SELECT value FROM retention").fetchall()
    if rows != [(MARKER,)]:
        raise ValueError("synthetic library data was changed")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "verify"))
    parser.add_argument("library", type=Path)
    parser.add_argument("state", type=Path)
    args = parser.parse_args()
    (prepare if args.action == "prepare" else verify)(args.library, args.state)


if __name__ == "__main__":
    main()
