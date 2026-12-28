"""What a configuration folder holds: each table's rows, and every picture, as hashes.

Piped into a container. With the output of an earlier run as its argument, only the tables
and columns of that run are read, so that the two can be compared.
"""

import hashlib
import json
import sqlite3
import sys
from pathlib import Path

CONFIG = Path("/config")


def main() -> None:
    before = json.loads(sys.argv[1]) if len(sys.argv) > 1 else None
    connection = sqlite3.connect(CONFIG / "bowershelf.db")
    if before is None:
        names = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        )
        columns = {
            name: [row[1] for row in connection.execute(f"PRAGMA table_info({name})")]
            for (name,) in names.fetchall()
        }
    else:
        columns = {name: table["columns"] for name, table in before["tables"].items()}
    tables = {}
    for name, wanted in sorted(columns.items()):
        rows = connection.execute(f"SELECT {', '.join(wanted)} FROM {name}").fetchall()  # noqa: S608
        said = "\n".join(sorted(map(repr, rows))).encode()
        tables[name] = {
            "columns": wanted,
            "rows": len(rows),
            "sha256": hashlib.sha256(said).hexdigest(),
        }
    pictures = {
        path.relative_to(CONFIG).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for root in ("photos", "covers")
        for path in sorted((CONFIG / root).glob("*/*.jpg"))
    }
    print(json.dumps({"tables": tables, "pictures": pictures}))


if __name__ == "__main__":
    main()
