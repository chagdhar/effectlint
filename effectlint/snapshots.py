from __future__ import annotations

import fnmatch
import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any

from .models import DatabaseTableState, FileState, ScanSettings

IGNORED_SUFFIXES = {".pyc", ".pyo", ".swp", ".tmp-journal", ".db-journal", ".db-wal", ".db-shm"}
DATABASE_SUFFIXES = {".db", ".sqlite", ".sqlite3"}


def snapshot_files(root: Path, settings: ScanSettings) -> dict[str, FileState]:
    result: dict[str, FileState] = {}
    if not root.exists():
        return result
    for path in sorted(root.rglob("*")):
        if path.is_symlink() or not path.is_file() or _ignored(path, root, settings):
            continue
        relative = path.relative_to(root).as_posix()
        size = path.stat().st_size
        if size > settings.max_file_bytes:
            digest = f"oversize:{size}"
        else:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
        result[relative] = FileState(digest=digest, size=size)
    return result


def snapshot_databases(
    root: Path, settings: ScanSettings
) -> dict[str, dict[str, DatabaseTableState]]:
    result: dict[str, dict[str, DatabaseTableState]] = {}
    if not root.exists():
        return result
    for path in sorted(root.rglob("*")):
        if (
            path.is_symlink()
            or not path.is_file()
            or path.suffix.lower() not in DATABASE_SUFFIXES
            or _ignored(path, root, settings)
        ):
            continue
        relative = path.relative_to(root).as_posix()
        try:
            result[relative] = _snapshot_sqlite(path, settings.max_database_rows)
        except (sqlite3.DatabaseError, OSError):
            continue
    return result


def diff_files(
    before: dict[str, FileState], after: dict[str, FileState]
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    before_keys = set(before)
    after_keys = set(after)
    created = tuple(sorted(after_keys - before_keys))
    deleted = tuple(sorted(before_keys - after_keys))
    modified = tuple(
        sorted(key for key in before_keys & after_keys if before[key].digest != after[key].digest)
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
                changes.append(
                    {
                        "database": database,
                        "table": table,
                        "kind": "table_created",
                        "before_rows": 0,
                        "after_rows": new.row_count,
                        "truncated": new.truncated,
                    }
                )
                continue
            if old is not None and new is None:
                changes.append(
                    {
                        "database": database,
                        "table": table,
                        "kind": "table_removed",
                        "before_rows": old.row_count,
                        "after_rows": 0,
                        "truncated": old.truncated,
                    }
                )
                continue
            assert old is not None and new is not None
            if old.digest == new.digest and old.row_count == new.row_count:
                continue
            kind = "rows_changed"
            if new.row_count > old.row_count:
                kind = "rows_added"
            elif new.row_count < old.row_count:
                kind = "rows_removed"
            changes.append(
                {
                    "database": database,
                    "table": table,
                    "kind": kind,
                    "before_rows": old.row_count,
                    "after_rows": new.row_count,
                    "truncated": old.truncated or new.truncated,
                }
            )
    return tuple(changes)


def state_digest(
    files: dict[str, FileState], databases: dict[str, dict[str, DatabaseTableState]]
) -> str:
    payload = {
        "files": {
            key: {"digest": value.digest, "size": value.size}
            for key, value in sorted(files.items())
        },
        "databases": {
            database: {
                table: {
                    "rows": state.row_count,
                    "digest": state.digest,
                    "truncated": state.truncated,
                }
                for table, state in sorted(tables.items())
            }
            for database, tables in sorted(databases.items())
        },
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def _snapshot_sqlite(path: Path, max_rows: int) -> dict[str, DatabaseTableState]:
    uri = f"file:{path.resolve()}?mode=ro"
    connection = sqlite3.connect(uri, uri=True, timeout=1)
    try:
        rows = connection.execute(
            "SELECT name, sql FROM sqlite_master "
            "WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
        tables: dict[str, DatabaseTableState] = {}
        for table_name, schema in rows:
            quoted = table_name.replace('"', '""')
            count = int(connection.execute(f'SELECT COUNT(*) FROM "{quoted}"').fetchone()[0])
            data_rows = connection.execute(
                f'SELECT * FROM "{quoted}" LIMIT ?', (max_rows,)
            ).fetchall()
            truncated = count > max_rows
            payload = json.dumps(
                {"schema": schema, "rows": data_rows, "count": count, "truncated": truncated},
                default=repr,
                sort_keys=True,
            ).encode()
            tables[table_name] = DatabaseTableState(
                row_count=count,
                digest=hashlib.sha256(payload).hexdigest(),
                truncated=truncated,
            )
        return tables
    finally:
        connection.close()


def _ignored(path: Path, root: Path, settings: ScanSettings) -> bool:
    relative = path.relative_to(root).as_posix()
    if path.suffix.lower() in IGNORED_SUFFIXES:
        return True
    for pattern in settings.exclude_patterns:
        if fnmatch.fnmatch(relative, pattern) or any(
            fnmatch.fnmatch(part, pattern) for part in path.relative_to(root).parts
        ):
            return True
    return False
