from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping
import os
import tomllib

try:
    import streamlit as st
except Exception:  # pragma: no cover - streamlit import failure is handled by local TOML/env fallback.
    st = None

BASE_DIR = Path(__file__).resolve().parent
LOCAL_SECRETS_PATH = BASE_DIR / ".streamlit" / "secrets.toml"


@dataclass(frozen=True, slots=True)
class WebSettings:
    app_title: str
    admin_password: str
    turso_database_url: str
    turso_auth_token: str
    turso_update_time: str
    turso_replica_path: Path
    seed_csv_path: Path


def _load_local_secrets() -> dict[str, Any]:
    if not LOCAL_SECRETS_PATH.exists():
        return {}
    return tomllib.loads(LOCAL_SECRETS_PATH.read_text(encoding="utf-8"))


def _load_streamlit_secrets() -> dict[str, Any]:
    if st is None:
        return {}
    try:
        data = st.secrets.to_dict()
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _get_section(data: Mapping[str, Any], key: str) -> Mapping[str, Any]:
    value = data.get(key, {})
    return value if isinstance(value, Mapping) else {}


def _read_string(
    section: Mapping[str, Any],
    *,
    key: str,
    env_key: str | None = None,
    default: str | None = None,
    required: bool = False,
) -> str:
    raw = section.get(key)
    if raw is None and env_key is not None:
        raw = os.getenv(env_key)
    if raw is None:
        raw = default
    text = str(raw).strip() if raw is not None else ""
    if required and not text:
        raise RuntimeError(
            "缺少 Web 数据库配置。请在 `.streamlit/secrets.toml` 或 Streamlit Cloud Secrets 中填写 Turso 信息。"
        )
    return text


def load_web_settings() -> WebSettings:
    merged: dict[str, Any] = {}
    merged.update(_load_local_secrets())
    merged.update(_load_streamlit_secrets())

    app_section = _get_section(merged, "product_selector")
    turso_section = _get_section(merged, "turso")

    app_title = _read_string(
        app_section,
        key="app_title",
        env_key="PRODUCT_SELECTOR_APP_TITLE",
        default="BWT 超快激光产品选型助手",
    )
    admin_password = _read_string(
        app_section,
        key="admin_password",
        env_key="PRODUCT_SELECTOR_ADMIN_PASSWORD",
        default="bwt666",
    )
    turso_database_url = _read_string(
        turso_section,
        key="database_url",
        env_key="TURSO_DATABASE_URL",
        required=True,
    )
    turso_auth_token = _read_string(
        turso_section,
        key="auth_token",
        env_key="TURSO_AUTH_TOKEN",
        required=True,
    )
    replica_path_text = _read_string(
        turso_section,
        key="replica_path",
        env_key="TURSO_REPLICA_PATH",
        default="data/products_web_replica.db",
    )
    turso_update_time = _read_string(
        turso_section,
        key="update_time",
        env_key="TURSO_UPDATE_TIME",
        default="",
    )
    seed_csv_path_text = _read_string(
        app_section,
        key="seed_csv_path",
        env_key="PRODUCT_SELECTOR_SEED_CSV_PATH",
        default="data/products_seed.csv",
    )

    return WebSettings(
        app_title=app_title,
        admin_password=admin_password,
        turso_database_url=turso_database_url,
        turso_auth_token=turso_auth_token,
        turso_update_time=turso_update_time,
        turso_replica_path=(BASE_DIR / replica_path_text).resolve(),
        seed_csv_path=(BASE_DIR / seed_csv_path_text).resolve(),
    )


web_settings = load_web_settings()
