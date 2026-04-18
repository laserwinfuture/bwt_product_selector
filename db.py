from __future__ import annotations

import csv
from io import StringIO
import re
import sqlite3


def _sql_identifier(name: str) -> str:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
        raise ValueError(f"Invalid SQL identifier: {name}")
    return name


def _table_columns(conn: sqlite3.Connection, table_name: str) -> set[str]:
    table_sql = _sql_identifier(table_name)
    rows = conn.execute(f"PRAGMA table_info({table_sql})").fetchall()
    return {str(row["name"]) for row in rows}


def build_products_csv_bytes(
    conn: sqlite3.Connection,
    encoding: str = "utf-8-sig",
    *,
    table_name: str = "products",
) -> bytes:
    table_sql = _sql_identifier(table_name)
    columns = _table_columns(conn, table_name)
    select_columns = [
        "variant_id",
        "model",
        "series",
        "wavelength_nm",
        "avg_power_w",
        "rep_rate_khz",
        "pulse_energy_uj",
        "pulse_mode",
        "pulse_width_ps",
        "notes",
    ]
    available_columns = [column for column in select_columns if column in columns]

    rows = conn.execute(
        f"""
        SELECT {", ".join(available_columns)}
        FROM {table_sql}
        ORDER BY variant_id
        """
    ).fetchall()

    buffer = StringIO()
    writer = csv.writer(buffer)
    writer.writerow(available_columns)
    for row in rows:
        writer.writerow([row.get(column, "") for column in available_columns])

    return buffer.getvalue().encode(encoding)


def get_product_count(conn: sqlite3.Connection, *, table_name: str = "products") -> int:
    table_sql = _sql_identifier(table_name)
    row = conn.execute(f"SELECT COUNT(*) AS c FROM {table_sql}").fetchone()
    return 0 if row is None else int(row["c"])
