"""Create a consistent SQLite copy in a NEW location, invalidating sessions."""

import sqlite3
import sys
from contextlib import closing
from pathlib import Path


def copy_store(source, target):
    source = Path(source).resolve(strict=True)
    target = Path(target)
    with target.open("xb"):
        pass
    with (
        closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as original,
        closing(sqlite3.connect(target)) as copy,
    ):
        original.backup(copy)
        copy.execute("PRAGMA secure_delete=ON")
        copy.execute("DELETE FROM sessions")
        copy.commit()
        if (
            copy.execute("PRAGMA integrity_check").fetchall() != [("ok",)]
            or copy.execute("PRAGMA foreign_key_check").fetchone()
        ):
            raise RuntimeError("Copy failed integrity validation")
        return copy.execute("SELECT count(*) FROM chunks").fetchone()[0]


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("python recovery.py SOURCE NEW_COPY")
    print("Verified passages", copy_store(*sys.argv[1:]))
