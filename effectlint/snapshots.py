from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any

from .models import DatabaseTableState, FileState


IGNORED_NAMES = {"__pycache__", ".DS_Store"}
IGNORED_SUFFIXES = {".pyc", ".pyo", ".swp", ".tmp-journal", ".db-journal", ".db-wal", ".db-shm"}
DATABASE_SUFFIXES = {".db", ".sqlite", ".sqlite3"}


def snapshot_files(root: Path) -> dict[str, FileState]:
    result: dict[str, FileState] = {}
    if not root.exists():
        return result
    for path in sorted(root.rglob("*")):
        if not path.is_file() or _ignored(path):
            continue
        relative = path.relative_to(root).as_posix()
        data = path.read_bytes()
        result[relative] = FileState(digest=hashlib.sha256(data).hexdigest(), size=len(data))
    return result


def snapshot_databases(root: Path) -> dict[str, dict[str, DatabaseTableState]]:
    result: dict[str, dict[str, DatabaseTableState]] = {}
    if not root.exists():
        return result
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in DATABASE_SUFFIXES:
            continue
        relative = path.relative_to(root).as_posix()
        try:
            result[relative] = _snapshot_sqlite(path)
        except sqlite3.DatabaseError:
            continue
    return result


def diff_files(before: dict[str, FileState], after: dict[str, FileState]) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    before_keys = set(before)
    after_keys = set(after)
    created = tuple(sorted(after_keys - before_keys))
    deleted = tuple(sorted(before_keys - after_keys))
    modified = tuple(
        sorted(
            key
            for key in before_keys & after_keys
            if before[key].digest != after[key].digest
        )
    )
    return created, modified, deleted


def diff_databases(
    before: dict[str, dict[str, DatabaseTableState]],
    after: dict[str, dict[str, DatabaseTableState]],
) -> tuple[dict[str, Any], ...]:
    changes: list[dict[str, Any]] = []
    for database in sorted(set(before) | set(after)):
        old_tables = before.get(database, {})
        new_tables = after.get(database, {})
        for table in sorted(set(old_tables) | set(new_tables)):
            old = old_tables.get(table)
            new = new_tables.get(table)
            if old is None and new is not None:
                changes.append({
                    "database": database,
                    "table": table,
                    "kind": "table_created",
                    "before_rows": 0,
                    "after_rows": new.row_count,
                })
                continue
            if old is not None and new is None:
                changes.append({
                    "database": database,
                    "table": table,
                    "kind": "table_removed",
                    "before_rows": old.row_count,
                    "after_rows": 0,
                })
                continue
            assert old is not None and new is not None
            if old.digest == new.digest and old.row_count == new.row_count:
                continue
            kind = "rows_changed"
            if new.row_count > old.row_count:
                kind = "rows_added"
            elif new.row_count < old.row_count:
                kind = "rows_removed"
            changes.append({
                "database": database,
                "table": table,
                "kind": kind,
                "before_rows": old.row_count,
                "after_rows": new.row_count,
            })
    return tuple(changes)


def state_digest(files: dict[str, FileState], databases: dict[str, dict[str, DatabaseTableState]]) -> str:
    payload = {
        "files": {
            key: {"digest": value.digest, "size": value.size}
            for key, value in sorted(files.items())
        },
        "databases": {
            database: {
                table: {"rows": state.row_count, "digest": state.digest}
                for table, state in sorted(tables.items())
            }
            for database, tables in sorted(databases.items())
        },
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def _snapshot_sqlite(path: Path) -> dict[str, DatabaseTableState]:
    uri = f"file:{path.resolve()}?mode=ro"
    connection = sqlite3.connect(uri, uri=True, timeout=1)
    try:
        rows = connection.execute(
            "SELECT name, sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
        tables: dict[str, DatabaseTableState] = {}
        for table_name, schema in rows:
            quoted = table_name.replace('"', '""')
            data_rows = connection.execute(f'SELECT * FROM "{quoted}"').fetchall()
            payload = json.dumps(
                {"schema": schema, "rows": data_rows},
                default=repr,
                sort_keys=True,
            ).encode()
            tables[table_name] = DatabaseTableState(
                row_count=len(data_rows),
                digest=hashlib.sha256(payload).hexdigest(),
            )
        return tables
    finally:
        connection.close()


def _ignored(path: Path) -> bool:
    if any(part in IGNORED_NAMES for part in path.parts):
        return True
    return path.suffix.lower() in IGNORED_SUFFIXES
