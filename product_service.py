from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Mapping

from db import build_products_csv_bytes, get_product_count
from repository import QuerySpec, find_best_matches
from web_db import get_connection, sync_connection
from web_secrets import web_settings

WAVELENGTH_OPTIONS = (1064, 532, 355, 266, 1030, 515, 343)
PREFERRED_SOURCE_TABLES = ("products", "products_seed")


@dataclass(frozen=True, slots=True)
class DatabaseState:
    source_table: str
    read_only: bool
    has_updated_at: bool


@contextmanager
def db_session():
    conn = get_connection()
    try:
        sync_connection(conn)
        yield conn
    finally:
        conn.close()


def _list_tables(conn) -> set[str]:
    rows = conn.execute(
        """
        SELECT name
        FROM sqlite_master
        WHERE type = 'table'
        """
    ).fetchall()
    return {str(row["name"]) for row in rows}


def _get_table_columns(conn, table_name: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    return {str(row["name"]) for row in rows}


def get_database_state() -> DatabaseState:
    with db_session() as conn:
        tables = _list_tables(conn)
        for table_name in PREFERRED_SOURCE_TABLES:
            if table_name in tables:
                columns = _get_table_columns(conn, table_name)
                return DatabaseState(
                    source_table=table_name,
                    read_only=(table_name != "products"),
                    has_updated_at=("updated_at" in columns),
                )

    raise RuntimeError(
        "Remote database does not contain a supported product table. Expected `products` or `products_seed`."
    )


def ensure_database_ready() -> DatabaseState:
    return get_database_state()


def validate_admin_password(password: str | None) -> None:
    if password != web_settings.admin_password:
        raise PermissionError("管理员密码不正确。")


def _format_timestamp(value: str | None) -> str:
    if value is None:
        return "未知"

    text = str(value).strip()
    if not text:
        return "未知"

    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return text
    return parsed.strftime("%Y-%m-%d %H:%M")


def _get_data_updated_at(conn, state: DatabaseState) -> str | None:
    if not state.has_updated_at:
        return None

    row = conn.execute(
        f"""
        SELECT MAX(updated_at) AS updated_at
        FROM {state.source_table}
        """
    ).fetchone()
    if row is None:
        return None

    value = row.get("updated_at")
    return None if value in (None, "") else str(value)


def _get_notes_options(conn, state: DatabaseState) -> list[str]:
    rows = conn.execute(
        f"""
        SELECT DISTINCT notes
        FROM {state.source_table}
        WHERE notes IS NOT NULL
          AND trim(notes) <> ''
        ORDER BY notes
        """
    ).fetchall()
    return [str(row["notes"]).strip() for row in rows if str(row["notes"]).strip()]


def get_schema_payload() -> dict[str, object]:
    state = get_database_state()
    with db_session() as conn:
        updated_at = _format_timestamp(_get_data_updated_at(conn, state) or web_settings.turso_update_time)
        notes_options = _get_notes_options(conn, state)
        return {
            "app_title": web_settings.app_title,
            "wavelength_options": list(WAVELENGTH_OPTIONS),
            "metric_options": [
                {"label": "平均功率 (W)", "value": "power"},
                {"label": "单脉冲能量 (uJ)", "value": "energy"},
            ],
            "pulse_preferences": [
                {"label": "不限", "value": "any"},
                {"label": "优先单脉冲", "value": "single"},
                {"label": "优先脉冲串", "value": "burst"},
            ],
            "notes_options": notes_options,
            "data_summary": {
                "product_count": get_product_count(conn, table_name=state.source_table),
                "data_updated_at": updated_at,
                "source_table": state.source_table,
                "read_only": state.read_only,
            },
        }


def search_products(payload: Mapping[str, Any]) -> dict[str, object]:
    state = get_database_state()
    spec = QuerySpec(
        wavelength_nm=float(payload["wavelength_nm"]),
        metric_type=str(payload["metric_type"]),
        metric_value=float(payload["metric_value"]),
        rep_rate_target_khz=(
            None
            if payload.get("rep_rate_target_khz") is None
            else float(payload["rep_rate_target_khz"])
        ),
        pulse_preference=str(payload.get("pulse_preference", "any")),
        notes_preference=(
            None
            if payload.get("notes_preference") in (None, "")
            else str(payload["notes_preference"])
        ),
        top_k=int(payload.get("top_k", 10)),
    )

    with db_session() as conn:
        rows = find_best_matches(conn, spec, table_name=state.source_table)
        return {
            "items": rows,
            "returned": len(rows),
            "source_table": state.source_table,
            "read_only": state.read_only,
        }


def export_products_csv(password: str | None) -> bytes:
    validate_admin_password(password)
    state = get_database_state()
    with db_session() as conn:
        return build_products_csv_bytes(conn, table_name=state.source_table)
