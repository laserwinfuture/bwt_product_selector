from __future__ import annotations

from typing import Any, Iterable

import libsql

from web_secrets import web_settings


class CursorAdapter:
    def __init__(self, cursor: Any):
        self._cursor = cursor

    @property
    def description(self) -> Any:
        return self._cursor.description

    def _column_names(self) -> list[str]:
        description = self._cursor.description or ()
        return [str(item[0]) for item in description]

    def _adapt_row(self, row: Any) -> dict[str, Any] | None:
        if row is None:
            return None
        if isinstance(row, dict):
            return row
        columns = self._column_names()
        return {name: value for name, value in zip(columns, row)}

    def fetchone(self) -> dict[str, Any] | None:
        return self._adapt_row(self._cursor.fetchone())

    def fetchall(self) -> list[dict[str, Any]]:
        return [self._adapt_row(row) for row in self._cursor.fetchall() if row is not None]

    def __iter__(self):
        for row in self._cursor:
            adapted = self._adapt_row(row)
            if adapted is not None:
                yield adapted


class ConnectionAdapter:
    def __init__(self, connection: Any):
        self._connection = connection

    def execute(self, sql: str, parameters: Iterable[Any] | None = None) -> CursorAdapter:
        if parameters is None:
            cursor = self._connection.execute(sql)
        else:
            cursor = self._connection.execute(sql, tuple(parameters))
        return CursorAdapter(cursor)

    def executemany(self, sql: str, seq_of_parameters: Iterable[Iterable[Any]]) -> Any:
        return self._connection.executemany(sql, seq_of_parameters)

    def executescript(self, script: str) -> Any:
        return self._connection.executescript(script)

    def commit(self) -> None:
        self._connection.commit()

    def close(self) -> None:
        self._connection.close()

    def sync(self) -> None:
        self._connection.sync()

    def __getattr__(self, name: str) -> Any:
        return getattr(self._connection, name)


def get_connection() -> ConnectionAdapter:
    replica_path = web_settings.turso_replica_path
    replica_path.parent.mkdir(parents=True, exist_ok=True)
    raw_connection = libsql.connect(
        str(replica_path),
        sync_url=web_settings.turso_database_url,
        auth_token=web_settings.turso_auth_token,
    )
    return ConnectionAdapter(raw_connection)


def sync_connection(conn: ConnectionAdapter) -> None:
    conn.sync()


def get_data_updated_at(conn: ConnectionAdapter) -> str | None:
    row = conn.execute(
        """
        SELECT MAX(updated_at) AS updated_at
        FROM products
        """
    ).fetchone()
    if row is None:
        return None
    value = row.get("updated_at")
    return None if value in (None, "") else str(value)
