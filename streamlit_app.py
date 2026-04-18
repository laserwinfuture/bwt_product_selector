from __future__ import annotations

from typing import Any

import streamlit as st

from product_service import (
    ensure_database_ready,
    export_products_csv,
    get_schema_payload,
    search_products,
)
from web_secrets import web_settings


def _format_result_row(item: dict[str, Any]) -> dict[str, Any]:
    pulse_mode = "单脉冲" if item.get("pulse_mode") == "single" else "脉冲串"
    notes = str(item.get("notes") or "").strip() or "-"

    return {
        "Variant ID": item.get("variant_id", "-"),
        "型号": item.get("model", "-"),
        "系列": item.get("series") or "-",
        "波长(nm)": f"{float(item['wavelength_nm']):.1f}" if item.get("wavelength_nm") is not None else "-",
        "功率(W)": "-" if item.get("avg_power_w") is None else f"{float(item['avg_power_w']):.2f}",
        "重复频率(kHz)": "-" if item.get("rep_rate_khz") is None else f"{float(item['rep_rate_khz']):.1f}",
        "能量(uJ)": "-" if item.get("pulse_energy_uj") is None else f"{float(item['pulse_energy_uj']):.2f}",
        "脉冲形式": pulse_mode,
        "脉宽(ps)": "-" if item.get("pulse_width_ps") is None else f"{float(item['pulse_width_ps']):.0f}",
        "产品备注": notes,
        "评分": "-" if item.get("score") is None else f"{float(item['score']):.4f}",
    }


st.set_page_config(
    page_title=web_settings.app_title,
    page_icon=":mag:",
    layout="wide",
)

try:
    state = ensure_database_ready()
    schema_payload = get_schema_payload()
except Exception as exc:
    st.error(f"应用初始化失败：{exc}")
    st.stop()

st.title(schema_payload["app_title"])
st.caption(f"单应用部署：Streamlit + Turso | 当前数据表：`{state.source_table}`")

data_summary = schema_payload["data_summary"]
read_only = bool(data_summary["read_only"])
notes_options = schema_payload["notes_options"]

top_left, top_mid, top_right = st.columns(3)
top_left.metric("当前产品数", data_summary["product_count"])
top_mid.metric("数据更新时间", data_summary["data_updated_at"])
top_right.metric("当前数据表", data_summary["source_table"])

if read_only:
    st.info(
        f"当前云端正在读取 `{data_summary['source_table']}`，该连接为只读模式，查询可用（仅管理员可导出）。"
    )

query_tab, admin_tab = st.tabs(["产品选型", "管理后台"])

with query_tab:
    with st.form("search_form", clear_on_submit=False):
        base_cols = st.columns(7)

        with base_cols[0]:
            wavelength_nm = st.selectbox(
                "波长目标",
                options=schema_payload["wavelength_options"],
                index=0,
                format_func=lambda value: f"{value} nm",
            )

        with base_cols[1]:
            metric_type = st.selectbox(
                "主指标类型",
                options=schema_payload["metric_options"],
                format_func=lambda option: option["label"],
            )

        with base_cols[2]:
            default_metric_value = 30.0 if metric_type["value"] == "power" else 100.0
            metric_value = st.number_input(
                "主指标目标",
                min_value=0.01,
                value=default_metric_value,
                step=1.0,
                format="%.2f",
            )

        with base_cols[3]:
            rep_rate_text = st.text_input("重复频率目标(kHz)", placeholder="留空表示不限")

        with base_cols[4]:
            pulse_preference = st.selectbox(
                "脉冲形式偏好",
                options=schema_payload["pulse_preferences"],
                format_func=lambda option: option["label"],
            )

        with base_cols[5]:
            notes_preference = st.selectbox(
                "产品备注",
                options=[None] + notes_options,
                format_func=lambda value: "不限" if value is None else str(value),
            )

        with base_cols[6]:
            top_k = st.number_input("展示数量", min_value=1, max_value=50, value=10, step=1)

        submitted = st.form_submit_button("开始匹配", use_container_width=True)

    if submitted:
        rep_rate_target = None
        if rep_rate_text.strip():
            try:
                rep_rate_target = float(rep_rate_text.strip())
            except ValueError:
                st.error("重复频率目标(kHz) 请输入数字。")
                st.stop()

        try:
            result_payload = search_products(
                {
                    "wavelength_nm": wavelength_nm,
                    "metric_type": metric_type["value"],
                    "metric_value": metric_value,
                    "rep_rate_target_khz": rep_rate_target,
                    "pulse_preference": pulse_preference["value"],
                    "notes_preference": notes_preference,
                    "top_k": int(top_k),
                }
            )
            rows = [_format_result_row(item) for item in result_payload["items"]]
            st.success(f"匹配完成，返回 {result_payload['returned']} 条结果。")
            if rows:
                st.dataframe(rows, use_container_width=True, hide_index=True)
            else:
                st.info("当前条件下没有找到可展示的结果。")
        except Exception as exc:
            st.error(f"查询失败：{exc}")

with admin_tab:
    st.write(f"当前读取云端表：`{data_summary['source_table']}`。")
    admin_password = st.text_input("管理员密码", type="password")
    st.caption("当前管理后台仅保留导出功能。")

    if admin_password:
        try:
            csv_bytes = export_products_csv(admin_password)
            st.download_button(
                "导出 CSV",
                data=csv_bytes,
                file_name=f"{data_summary['source_table']}_export.csv",
                mime="text/csv",
                use_container_width=True,
            )
        except PermissionError:
            st.button("导出 CSV", disabled=True, use_container_width=True)
            st.caption("输入正确管理员密码后可导出。")
    else:
        st.button("导出 CSV", disabled=True, use_container_width=True)
        st.caption("请输入管理员密码后启用导出。")
