from __future__ import annotations

from dataclasses import dataclass
import math
import re
import sqlite3
from typing import Any, Literal

MetricType = Literal["power", "energy"]
PulsePreference = Literal["any", "single", "burst"]
MatchRow = dict[str, Any]


@dataclass(slots=True)
class QuerySpec:
    wavelength_nm: float
    metric_type: MetricType
    metric_value: float
    rep_rate_target_khz: float | None = None
    pulse_preference: PulsePreference = "any"
    notes_preference: str | None = None
    top_k: int = 5
    wavelength_weight: float = 0.78
    metric_weight: float = 0.25
    pulse_weight: float = 0.78
    rep_rate_weight: float = 0.10
    notes_weight: float = 0.12
    under_target_penalty_factor: float = 1.5
    score_sharpness: float = 3.0
    wavelength_tolerance_nm: float = 12.0
    wavelength_window_nm: float = 400.0


def _sql_identifier(name: str) -> str:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
        raise ValueError(f"Invalid SQL identifier: {name}")
    return name


def _query_candidates(
    conn: sqlite3.Connection,
    spec: QuerySpec,
    relaxed: bool,
    *,
    table_name: str,
) -> list[sqlite3.Row]:
    lower_nm = max(0.0, spec.wavelength_nm - spec.wavelength_window_nm)
    upper_nm = spec.wavelength_nm + spec.wavelength_window_nm
    table_sql = _sql_identifier(table_name)

    sql = f"""
        SELECT
            variant_id,
            model,
            series,
            wavelength_nm,
            avg_power_w,
            pulse_energy_uj,
            pulse_mode,
            pulse_width_ps,
            rep_rate_khz,
            notes
        FROM {table_sql}
        WHERE (
                (? = 'power' AND avg_power_w IS NOT NULL)
             OR (? = 'energy' AND pulse_energy_uj IS NOT NULL)
        )
    """
    params: list[Any] = [spec.metric_type, spec.metric_type]

    if not relaxed:
        sql += " AND wavelength_nm BETWEEN ? AND ?"
        params.extend([lower_nm, upper_nm])

    return conn.execute(sql, tuple(params)).fetchall()


def _metric_distance_term(actual: float, target: float, under_target_penalty_factor: float) -> float:
    base_term = abs(actual - target) / max(target, 1.0)
    if actual < target:
        # For the same absolute distance, prefer slightly-over-target products
        # over slightly-under-target products.
        return base_term * under_target_penalty_factor
    return base_term


def _compute_score(row: sqlite3.Row, spec: QuerySpec) -> float:
    wavelength_delta = abs(float(row["wavelength_nm"]) - spec.wavelength_nm)
    wavelength_term = (wavelength_delta / max(spec.wavelength_tolerance_nm, 1.0)) ** 2

    metric_actual = row["avg_power_w"] if spec.metric_type == "power" else row["pulse_energy_uj"]
    metric_term = _metric_distance_term(
        float(metric_actual),
        spec.metric_value,
        spec.under_target_penalty_factor,
    )

    pulse_term = 0.0
    if spec.pulse_preference != "any" and row["pulse_mode"] != spec.pulse_preference:
        pulse_term = 1.0

    score_numerator = (
        spec.wavelength_weight * wavelength_term
        + spec.metric_weight * metric_term
        + spec.pulse_weight * pulse_term
    )
    total_weight = spec.wavelength_weight + spec.metric_weight + spec.pulse_weight

    if spec.rep_rate_target_khz is not None:
        actual_rep_rate = row["rep_rate_khz"]
        if actual_rep_rate is None:
            rep_rate_term = 1.0
        else:
            rep_rate_term = abs(float(actual_rep_rate) - spec.rep_rate_target_khz) / max(
                abs(spec.rep_rate_target_khz), 1.0
            )
        score_numerator += spec.rep_rate_weight * rep_rate_term
        total_weight += spec.rep_rate_weight

    if spec.notes_preference is not None:
        actual_notes = str(row["notes"] or "").strip()
        notes_term = 0.0 if actual_notes == spec.notes_preference else 1.0
        score_numerator += spec.notes_weight * notes_term
        total_weight += spec.notes_weight

    distance = score_numerator / max(total_weight, 1e-8)
    return math.exp(-spec.score_sharpness * distance)


def _score_rows(rows: list[sqlite3.Row], spec: QuerySpec) -> list[MatchRow]:
    scored: list[MatchRow] = []
    for row in rows:
        payload = dict(row)
        payload["score"] = _compute_score(row, spec)
        scored.append(payload)

    scored.sort(key=lambda item: item["score"], reverse=True)
    return scored[: spec.top_k]


def find_best_matches(
    conn: sqlite3.Connection,
    spec: QuerySpec,
    *,
    table_name: str = "products",
) -> list[MatchRow]:
    rows = _query_candidates(conn, spec, relaxed=False, table_name=table_name)
    if rows:
        return _score_rows(rows, spec)

    return _score_rows(_query_candidates(conn, spec, relaxed=True, table_name=table_name), spec)
