from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from dashboard_queries import load_dashboard_data

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = Path(os.getenv("CLINICAL_DATA_DIR", ROOT / "data")).resolve()
DB_PATH = DATA_DIR / "warehouse" / "clinical.duckdb"
QUALITY_REPORT = DATA_DIR / "quality" / "quality_report.json"
PIPELINE_LOG = DATA_DIR / "warehouse" / "pipeline_runs.jsonl"

st.set_page_config(
    page_title="Aurelia | Clinical Intelligence",
    page_icon="✳",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Load the standalone stylesheet. The fallback keeps the app usable if the file is moved.
CSS_PATH = Path(__file__).with_name("theme.css")
if CSS_PATH.exists():
    st.markdown(f"<style>{CSS_PATH.read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)

PALETTE = {
    "ink": "#193A35",
    "forest": "#173F38",
    "forest_2": "#24594F",
    "teal": "#4E9B8D",
    "mint": "#DDEFE9",
    "sage": "#9DB9A9",
    "gold": "#D6A75D",
    "coral": "#D88775",
    "blue": "#779BB5",
    "muted": "#71817C",
    "line": "#E6EDE8",
    "paper": "#F5F7F2",
}
CHART_TEMPLATE = "plotly_white"
CHART_CONFIG = {"displayModeBar": False, "responsive": True}


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def read_pipeline_history() -> pd.DataFrame:
    if not PIPELINE_LOG.exists():
        return pd.DataFrame()
    rows: list[dict[str, Any]] = []
    try:
        for line in PIPELINE_LOG.read_text(encoding="utf-8").splitlines():
            if line.strip():
                item = json.loads(line)
                if isinstance(item, dict):
                    rows.append(item)
    except (OSError, json.JSONDecodeError):
        return pd.DataFrame()
    frame = pd.DataFrame(rows)
    if "started_at" in frame.columns:
        frame = frame.sort_values("started_at", ascending=False)
    return frame


def options_for(frame: pd.DataFrame, column: str) -> list[str]:
    if column not in frame.columns:
        return []
    return sorted(frame[column].dropna().astype(str).unique().tolist())


def safe_num(value: Any, default: float = 0.0) -> float:
    try:
        result = float(value)
        return result if pd.notna(result) else default
    except (TypeError, ValueError):
        return default


def fmt_int(value: Any) -> str:
    return f"{int(safe_num(value)):,}"


def section_title(kicker: str, title: str, description: str | None = None) -> None:
    st.markdown(
        f'<div class="section-kicker">{kicker}</div><div class="section-title">{title}</div>',
        unsafe_allow_html=True,
    )
    if description:
        st.markdown(f'<div class="section-copy">{description}</div>', unsafe_allow_html=True)


def page_header(
    eyebrow: str, title: str, subtitle: str, right_label: str = "LIVE WORKSPACE"
) -> None:
    st.markdown(
        f"""
        <div class="page-heading">
          <div>
            <div class="eyebrow">{eyebrow}</div>
            <h1>{title}</h1>
            <p>{subtitle}</p>
          </div>
          <div class="workspace-pill"><span class="pulse-dot"></span>{right_label}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def metric_card(label: str, value: str, note: str, accent: str = "mint", icon: str = "✳") -> None:
    st.markdown(
        f"""
        <div class="metric-card accent-{accent}">
          <div class="metric-top"><span>{label}</span><span class="metric-icon">{icon}</span></div>
          <div class="metric-value">{value}</div>
          <div class="metric-note">{note}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def chart_layout(fig: go.Figure, height: int = 320) -> go.Figure:
    fig.update_layout(
        template=CHART_TEMPLATE,
        height=height,
        margin=dict(l=8, r=8, t=28, b=8),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, Arial, sans-serif", color=PALETTE["ink"], size=11),
        title_font=dict(size=14, color=PALETTE["ink"]),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
        hoverlabel=dict(bgcolor="#173F38", font_color="white"),
    )
    fig.update_xaxes(showgrid=False, linecolor=PALETTE["line"], tickfont_size=10)
    fig.update_yaxes(gridcolor="#EDF1ED", zeroline=False, tickfont_size=10)
    return fig


def empty_state(message: str) -> None:
    st.markdown(
        f'<div class="empty-state"><span>◌</span><p>{message}</p></div>', unsafe_allow_html=True
    )


def dataframe_card(frame: pd.DataFrame, export_name: str, height: int = 360) -> None:
    if frame.empty:
        empty_state("No records match the current selection.")
        return
    st.download_button(
        "↓  Export CSV",
        frame.to_csv(index=False).encode("utf-8"),
        file_name=f"{export_name}_{date.today().isoformat()}.csv",
        mime="text/csv",
        key=f"download_{export_name}",
    )
    st.dataframe(frame, use_container_width=True, hide_index=True, height=height)


def card_start(title: str, subtitle: str | None = None) -> None:
    st.markdown('<div class="surface-card">', unsafe_allow_html=True)
    st.markdown(f'<div class="card-title">{title}</div>', unsafe_allow_html=True)
    if subtitle:
        st.markdown(f'<div class="card-subtitle">{subtitle}</div>', unsafe_allow_html=True)


def card_end() -> None:
    st.markdown("</div>", unsafe_allow_html=True)


def status_pill(status: str) -> str:
    normalized = str(status).lower()
    css = "good" if normalized in {"success", "pass", "passed", "current", "healthy"} else "warn"
    if normalized in {"failed", "error", "fail"}:
        css = "bad"
    return f'<span class="status-pill {css}">{status}</span>'


# ---------------------------------------------------------------------
# Load data
# ---------------------------------------------------------------------
if not DB_PATH.exists():
    st.markdown(
        """
        <div class="empty-hero">
          <div class="eyebrow">WORKSPACE NOT CONNECTED</div>
          <h1>Your clinical intelligence workspace is ready.</h1>
          <p>Build the local warehouse, then return here to explore your trial operations.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.code(
        "python -m clinical_pipeline run\nstreamlit run app/streamlit_app.py", language="powershell"
    )
    st.stop()

try:
    data = load_dashboard_data(DB_PATH)
except Exception as exc:
    st.error(f"Unable to load the DuckDB warehouse: {exc}")
    st.stop()

trials_all = data["mart_trial_operations"].copy()
patients_all = data["dim_patient"].copy()
visits_all = data["fct_visit"].copy()
labs_all = data["fct_lab_result"].copy()
sites_all = data["mart_site_performance"].copy()
analyte_mart = data["mart_lab_analyte"].copy()
snapshot = data.get("patient_history_snapshot", pd.DataFrame())
quality = read_json(QUALITY_REPORT)
history = read_pipeline_history()

# ---------------------------------------------------------------------
# Sidebar / global filters
# ---------------------------------------------------------------------
with st.sidebar:
    st.markdown(
        """
        <div class="brand-lockup">
          <div class="brand-mark">✳</div>
          <div><div class="brand-name">aurelia</div><div class="brand-caption">CLINICAL INTELLIGENCE</div></div>
        </div>
        <div class="sidebar-rule"></div>
        """,
        unsafe_allow_html=True,
    )
    st.markdown('<div class="sidebar-label">WORKSPACE</div>', unsafe_allow_html=True)
    page = st.radio(
        "Navigation",
        [
            "Overview",
            "Trial operations",
            "Laboratory",
            "Data quality",
            "Data engineering",
            "Patient history",
        ],
        format_func=lambda x: {
            "Overview": "◫   Overview",
            "Trial operations": "⌁   Trial operations",
            "Laboratory": "⚗   Laboratory",
            "Data quality": "◇   Data quality",
            "Data engineering": "▤   Data engineering",
            "Patient history": "◷   Patient history",
        }[x],
        label_visibility="collapsed",
    )
    st.markdown('<div class="sidebar-rule"></div>', unsafe_allow_html=True)
    st.markdown('<div class="sidebar-label">GLOBAL FILTERS</div>', unsafe_allow_html=True)
    if st.button("↻  Refresh workspace", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

    area_options = ["All therapeutic areas"] + options_for(trials_all, "therapeutic_area")
    selected_area = st.selectbox("Therapeutic area", area_options)
    filtered_trials = trials_all.copy()
    if selected_area != "All therapeutic areas" and "therapeutic_area" in filtered_trials:
        filtered_trials = filtered_trials[
            filtered_trials["therapeutic_area"].astype(str) == selected_area
        ]

    trial_options = ["All trials"] + options_for(filtered_trials, "trial_id")
    selected_trial = st.selectbox("Clinical trial", trial_options)
    if selected_trial != "All trials" and "trial_id" in filtered_trials:
        filtered_trials = filtered_trials[filtered_trials["trial_id"].astype(str) == selected_trial]

    trial_ids = set(filtered_trials.get("trial_id", pd.Series(dtype=str)).dropna().astype(str))
    patients = patients_all.copy()
    if trial_ids and "trial_id" in patients:
        patients = patients[patients["trial_id"].astype(str).isin(trial_ids)]
    site_options = ["All research sites"] + options_for(patients, "site_id")
    selected_site = st.selectbox("Research site", site_options)
    if selected_site != "All research sites" and "site_id" in patients:
        patients = patients[patients["site_id"].astype(str) == selected_site]

    patient_ids = set(patients.get("patient_id", pd.Series(dtype=str)).dropna().astype(str))
    visits = visits_all.copy()
    labs = labs_all.copy()
    if patient_ids:
        if "patient_id" in visits:
            visits = visits[visits["patient_id"].astype(str).isin(patient_ids)]
        if "patient_id" in labs:
            labs = labs[labs["patient_id"].astype(str).isin(patient_ids)]

    status_options = ["All visit statuses"] + options_for(visits, "visit_status")
    selected_visit_status = st.selectbox("Visit status", status_options)
    if selected_visit_status != "All visit statuses" and "visit_status" in visits:
        visits = visits[visits["visit_status"].astype(str) == selected_visit_status]

    analyte_options = ["All analytes"] + options_for(labs, "analyte")
    selected_analyte = st.selectbox("Laboratory analyte", analyte_options)
    if selected_analyte != "All analytes" and "analyte" in labs:
        labs = labs[labs["analyte"].astype(str) == selected_analyte]

    if "collection_date" in labs.columns and not labs.empty:
        labs["collection_date"] = pd.to_datetime(labs["collection_date"], errors="coerce")
        valid_dates = labs["collection_date"].dropna()
        if not valid_dates.empty:
            low, high = valid_dates.min().date(), valid_dates.max().date()
            date_range = st.date_input(
                "Collection date",
                value=(low, high),
                min_value=low,
                max_value=high,
            )
            if isinstance(date_range, tuple) and len(date_range) == 2:
                labs = labs[labs["collection_date"].dt.date.between(date_range[0], date_range[1])]

    st.markdown('<div class="sidebar-rule"></div>', unsafe_allow_html=True)
    last_status = str(history.iloc[0].get("status", "unknown")) if not history.empty else "unknown"
    st.markdown(
        f'<div class="sidebar-health"><span class="health-dot"></span><div><b>Pipeline status</b><small>{last_status.title()} · synthetic environment</small></div></div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="sidebar-foot">LOCAL-FIRST ANALYTICS<br/>DUCKDB · DBT · STREAMLIT</div>',
        unsafe_allow_html=True,
    )

# Shared metrics
trial_count = len(filtered_trials)
patient_count = len(patients)
visit_count = len(visits)
lab_count = len(labs)
site_count = patients["site_id"].nunique() if "site_id" in patients.columns else 0
completion_pct = (
    safe_num(visits_all["completed_flag"].mean()) * 100
    if "completed_flag" in visits_all.columns and not visits_all.empty
    else 0.0
)
out_of_range_pct = (
    safe_num(labs["is_out_of_range"].mean()) * 100
    if "is_out_of_range" in labs.columns and not labs.empty
    else 0.0
)
total_rows = len(patients_all) + len(visits_all) + len(labs_all)

# ---------------------------------------------------------------------
# Overview
# ---------------------------------------------------------------------
if page == "Overview":
    page_header(
        "CLINICAL OPERATIONS / OVERVIEW",
        "Clarity across every clinical milestone.",
        "A connected view of trial performance, participant activity, laboratory signals, and data reliability.",
    )
    st.markdown(
        """
        <div class="welcome-banner">
          <div><div class="welcome-kicker">YOUR PORTFOLIO AT A GLANCE</div>
          <div class="welcome-title">Clinical programs, in focus.</div>
          <div class="welcome-copy">Explore operational performance across the selected portfolio. All records in this workspace are synthetic.</div></div>
          <div class="banner-orbit"><div class="orbit-core">✳</div><div class="orbit-ring"></div><div class="orbit-ring ring-two"></div></div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    k = st.columns(4, gap="medium")
    with k[0]:
        metric_card(
            "PARTICIPANTS", fmt_int(patient_count), "In the selected portfolio", "mint", "♧"
        )
    with k[1]:
        metric_card("CLINICAL TRIALS", fmt_int(trial_count), "Programs in view", "blue", "⌁")
    with k[2]:
        metric_card(
            "VISIT COMPLETION", f"{completion_pct:.1f}%", "Across all scheduled visits", "gold", "◷"
        )
    with k[3]:
        metric_card(
            "LAB MEASUREMENTS",
            fmt_int(lab_count),
            f"{out_of_range_pct:.1f}% outside reference range",
            "coral",
            "⚗",
        )

    st.markdown('<div class="section-spacer"></div>', unsafe_allow_html=True)
    left, right = st.columns([1.18, 0.82], gap="large")
    with left:
        card_start(
            "Enrollment by clinical program", "Participant distribution across the selected trials"
        )
        if not filtered_trials.empty and {"trial_name", "participant_count"}.issubset(
            filtered_trials.columns
        ):
            chart_df = filtered_trials.sort_values("participant_count", ascending=True)
            fig = px.bar(
                chart_df,
                x="participant_count",
                y="trial_name",
                orientation="h",
                text="participant_count",
                color_discrete_sequence=[PALETTE["teal"]],
            )
            fig.update_traces(textposition="outside", marker_line_width=0, width=0.52)
            fig.update_layout(xaxis_title=None, yaxis_title=None, showlegend=False)
            st.plotly_chart(chart_layout(fig, 310), use_container_width=True, config=CHART_CONFIG)
        else:
            empty_state("Enrollment data is not available for this selection.")
        card_end()
    with right:
        card_start("Visit completion", "Completed visits compared with the portfolio target")
        completed = max(0, min(100, completion_pct))
        fig = go.Figure(
            go.Pie(
                values=[completed, max(0, 100 - completed)],
                hole=0.78,
                marker=dict(colors=[PALETTE["forest_2"], "#E9EFEB"], line=dict(width=0)),
                textinfo="none",
                hovertemplate="%{label}: %{value:.1f}%<extra></extra>",
            )
        )
        fig.add_annotation(
            text=f"<b>{completed:.1f}%</b><br><span style='font-size:11px;color:#71817C'>COMPLETE</span>",
            showarrow=False,
            font=dict(size=26, color=PALETTE["ink"]),
        )
        fig.update_layout(showlegend=False)
        st.plotly_chart(chart_layout(fig, 310), use_container_width=True, config=CHART_CONFIG)
        card_end()

    st.markdown('<div class="section-spacer"></div>', unsafe_allow_html=True)
    left, right = st.columns([0.9, 1.1], gap="large")
    with left:
        card_start("Therapeutic mix", "Distribution of programs by therapeutic area")
        if "therapeutic_area" in filtered_trials.columns and not filtered_trials.empty:
            area_df = (
                filtered_trials["therapeutic_area"]
                .fillna("Unspecified")
                .value_counts()
                .rename_axis("area")
                .reset_index(name="trials")
            )
            fig = px.pie(
                area_df,
                names="area",
                values="trials",
                hole=0.62,
                color_discrete_sequence=[
                    PALETTE["forest"],
                    PALETTE["teal"],
                    PALETTE["sage"],
                    PALETTE["gold"],
                    PALETTE["blue"],
                ],
            )
            fig.update_traces(textposition="inside", textinfo="percent")
            st.plotly_chart(chart_layout(fig, 270), use_container_width=True, config=CHART_CONFIG)
        else:
            empty_state("Therapeutic area data is unavailable.")
        card_end()
    with right:
        card_start("Program performance", "A concise operational snapshot of each clinical program")
        display_cols = [
            "trial_name",
            "therapeutic_area",
            "phase",
            "participant_count",
            "visit_completion_pct",
        ]
        display = filtered_trials[[c for c in display_cols if c in filtered_trials.columns]].copy()
        if "visit_completion_pct" in display:
            display["visit_completion_pct"] = display["visit_completion_pct"].map(
                lambda x: f"{safe_num(x):.1f}%"
            )
        dataframe_card(display, "program_performance", 270)
        card_end()

# ---------------------------------------------------------------------
# Trial operations
# ---------------------------------------------------------------------
elif page == "Trial operations":
    page_header(
        "CLINICAL OPERATIONS / TRIALS",
        "Keep every study moving forward.",
        "Monitor enrollment, research-site performance, and visit execution.",
    )
    k = st.columns(4, gap="medium")
    with k[0]:
        metric_card("PARTICIPANTS", fmt_int(patient_count), "Filtered participants", "mint", "♧")
    with k[1]:
        metric_card("RESEARCH SITES", fmt_int(site_count), "Sites represented", "blue", "⌖")
    with k[2]:
        metric_card("VISIT RECORDS", fmt_int(visit_count), "After current filters", "gold", "◷")
    with k[3]:
        missed = (
            int((visits["visit_status"].astype(str).str.lower() == "missed").sum())
            if "visit_status" in visits
            else 0
        )
        metric_card(
            "MISSED VISITS", fmt_int(missed), "Requires operational follow-up", "coral", "!"
        )
    st.markdown('<div class="section-spacer"></div>', unsafe_allow_html=True)
    left, right = st.columns(2, gap="large")
    with left:
        card_start("Visit status mix", "Current distribution of visit outcomes")
        if "visit_status" in visits.columns and not visits.empty:
            status_df = (
                visits["visit_status"]
                .fillna("Unknown")
                .value_counts()
                .rename_axis("status")
                .reset_index(name="records")
            )
            fig = px.bar(
                status_df.sort_values("records"),
                x="records",
                y="status",
                orientation="h",
                color_discrete_sequence=[PALETTE["blue"]],
                text="records",
            )
            fig.update_traces(textposition="outside")
            fig.update_layout(xaxis_title=None, yaxis_title=None, showlegend=False)
            st.plotly_chart(chart_layout(fig), use_container_width=True, config=CHART_CONFIG)
        else:
            empty_state("Visit status data is unavailable.")
        card_end()
    with right:
        card_start("Site-level completion", "Compare visit completion across research sites")
        if {"site_id", "visit_completion_pct"}.issubset(sites_all.columns) and not sites_all.empty:
            site_df = sites_all.copy()
            if trial_ids and "trial_id" in site_df:
                site_df = site_df[site_df["trial_id"].astype(str).isin(trial_ids)]
            if selected_site != "All research sites" and "site_id" in site_df:
                site_df = site_df[site_df["site_id"].astype(str) == selected_site]
            fig = px.bar(
                site_df.sort_values("visit_completion_pct"),
                x="visit_completion_pct",
                y="site_id",
                orientation="h",
                color_discrete_sequence=[PALETTE["teal"]],
                text="visit_completion_pct",
            )
            fig.update_traces(texttemplate="%{text:.1f}%", textposition="outside")
            fig.update_layout(xaxis_title="Completion (%)", yaxis_title=None, showlegend=False)
            st.plotly_chart(chart_layout(fig), use_container_width=True, config=CHART_CONFIG)
        else:
            empty_state("Site performance data is unavailable.")
        card_end()
    card_start("Visit activity register", "Filter-aware visit-level records")
    visit_cols = [
        "visit_id",
        "patient_id",
        "trial_id",
        "visit_number",
        "visit_type",
        "visit_date",
        "visit_status",
        "completed_flag",
    ]
    dataframe_card(visits[[c for c in visit_cols if c in visits.columns]], "visit_activity")
    card_end()
    card_start(
        "Clinical program details", "Enrollment and operational metrics from the dbt trial mart"
    )
    dataframe_card(filtered_trials, "trial_operations")
    card_end()

# ---------------------------------------------------------------------
# Laboratory
# ---------------------------------------------------------------------
elif page == "Laboratory":
    page_header(
        "CLINICAL INTELLIGENCE / LABORATORY",
        "Find the signal in every result.",
        "Explore analyte distributions, reference-range flags, and laboratory activity.",
    )
    analyte_count = labs["analyte"].nunique() if "analyte" in labs.columns else 0
    k = st.columns(4, gap="medium")
    with k[0]:
        metric_card("MEASUREMENTS", fmt_int(lab_count), "Selected laboratory records", "mint", "⚗")
    with k[1]:
        metric_card("ANALYTES", fmt_int(analyte_count), "Distinct analytes", "blue", "⌁")
    with k[2]:
        metric_card(
            "OUT OF RANGE", f"{out_of_range_pct:.1f}%", "Illustrative reference flags", "coral", "!"
        )
    with k[3]:
        mean_value = (
            safe_num(labs["result_value"].mean())
            if "result_value" in labs.columns and not labs.empty
            else 0
        )
        metric_card(
            "MEAN RESULT", f"{mean_value:,.2f}", "Across selected measurements", "gold", "∿"
        )
    st.markdown('<div class="section-spacer"></div>', unsafe_allow_html=True)
    left, right = st.columns([1.1, 0.9], gap="large")
    with left:
        card_start(
            "Out-of-range results by analyte",
            "Percentage of measurements flagged outside illustrative reference ranges",
        )
        if {"analyte", "is_out_of_range"}.issubset(labs.columns) and not labs.empty:
            summary = (
                labs.groupby("analyte", as_index=False)
                .agg(
                    measurements=("is_out_of_range", "size"),
                    out_of_range_pct=(
                        "is_out_of_range",
                        lambda s: pd.to_numeric(s, errors="coerce").mean() * 100,
                    ),
                )
                .sort_values("out_of_range_pct")
            )
            fig = px.bar(
                summary,
                x="out_of_range_pct",
                y="analyte",
                orientation="h",
                color="out_of_range_pct",
                color_continuous_scale=["#B8D8CC", "#D6A75D", "#C97968"],
                text="out_of_range_pct",
            )
            fig.update_traces(texttemplate="%{text:.1f}%", textposition="outside")
            fig.update_layout(
                coloraxis_showscale=False,
                xaxis_title="Outside reference range (%)",
                yaxis_title=None,
            )
            st.plotly_chart(chart_layout(fig, 340), use_container_width=True, config=CHART_CONFIG)
        else:
            empty_state("Analyte reference-range data is unavailable.")
        card_end()
    with right:
        card_start("Result distribution", "Distribution of numeric measurements")
        if "result_value" in labs.columns and not labs.empty:
            numeric = pd.to_numeric(labs["result_value"], errors="coerce").dropna()
            if not numeric.empty:
                fig = px.histogram(x=numeric, nbins=28, color_discrete_sequence=[PALETTE["teal"]])
                fig.update_layout(
                    xaxis_title="Result value",
                    yaxis_title="Measurements",
                    bargap=0.08,
                    showlegend=False,
                )
                st.plotly_chart(
                    chart_layout(fig, 340), use_container_width=True, config=CHART_CONFIG
                )
            else:
                empty_state("No numeric laboratory values are available.")
        else:
            empty_state("Laboratory values are unavailable.")
        card_end()
    card_start("Analyte summary", "Aggregated results and reference-range indicators")
    if {"analyte", "unit", "result_value"}.issubset(labs.columns) and not labs.empty:
        agg = (
            labs.groupby(["analyte", "unit"], dropna=False)
            .agg(
                measurement_count=("result_value", "count"),
                mean_result=("result_value", "mean"),
                median_result=("result_value", "median"),
            )
            .reset_index()
        )
        if "is_out_of_range" in labs:
            flags = (
                labs.groupby(["analyte", "unit"], dropna=False)["is_out_of_range"]
                .mean()
                .mul(100)
                .reset_index(name="out_of_range_pct")
            )
            agg = agg.merge(flags, on=["analyte", "unit"], how="left")
        dataframe_card(agg.round(2), "analyte_summary")
    else:
        empty_state("No analyte summary can be created from the current selection.")
    card_end()
    card_start("Laboratory result register", "Individual synthetic laboratory measurements")
    lab_cols = [
        "lab_result_id",
        "patient_id",
        "trial_id",
        "visit_id",
        "collection_date",
        "analyte",
        "result_value",
        "unit",
        "reference_low",
        "reference_high",
        "is_out_of_range",
    ]
    dataframe_card(labs[[c for c in lab_cols if c in labs.columns]], "laboratory_records")
    card_end()

# ---------------------------------------------------------------------
# Data quality
# ---------------------------------------------------------------------
elif page == "Data quality":
    page_header(
        "PLATFORM HEALTH / DATA QUALITY",
        "Trust the data behind the decisions.",
        "Review validation outcomes, standardization, deduplication, and data completeness.",
    )
    totals = quality.get("totals", {}) if isinstance(quality, dict) else {}
    quality_status = (
        str(quality.get("status", "Not available")).replace("_", " ").title()
        if quality
        else "Not available"
    )
    checks = quality.get("checks", []) if quality else []
    checks_df = pd.DataFrame(checks) if isinstance(checks, list) else pd.DataFrame()
    failed_checks = 0
    if not checks_df.empty:
        for col in ("status", "result"):
            if col in checks_df.columns:
                failed_checks = int(
                    checks_df[col].astype(str).str.lower().isin(["fail", "failed", "error"]).sum()
                )
                break
    k = st.columns(4, gap="medium")
    with k[0]:
        metric_card(
            "QUALITY STATUS",
            quality_status.upper(),
            "Latest pipeline report",
            "mint" if quality_status.lower() in {"passed", "success", "healthy"} else "gold",
            "◇",
        )
    with k[1]:
        metric_card(
            "SILVER ROWS",
            fmt_int(totals.get("silver_rows", 0)),
            "Validated standardized records",
            "blue",
            "▤",
        )
    with k[2]:
        metric_card(
            "DEDUPLICATED",
            fmt_int(totals.get("deduplicated_rows", 0)),
            "Duplicate rows removed",
            "gold",
            "⌁",
        )
    with k[3]:
        metric_card(
            "FAILED CHECKS", fmt_int(failed_checks), "From available quality checks", "coral", "!"
        )
    st.markdown('<div class="section-spacer"></div>', unsafe_allow_html=True)
    left, right = st.columns([1.05, 0.95], gap="large")
    with left:
        card_start(
            "Quality control results",
            "Detailed validation checks from the latest pipeline execution",
        )
        if not checks_df.empty:
            dataframe_card(checks_df, "quality_checks", 330)
        else:
            empty_state(
                "No detailed quality checks were found. Run the pipeline to generate a report."
            )
        card_end()
    with right:
        card_start("Data quality principles", "Controls built into the clinical data pipeline")
        principles = [
            ("01", "Schema validation", "Required fields and expected data types"),
            ("02", "Deduplication", "Business keys resolved using source timestamps"),
            ("03", "Referential integrity", "Relationships between clinical entities"),
            ("04", "Domain validation", "Allowed values and reference-range integrity"),
            ("05", "Auditability", "Machine-readable run and quality reports"),
        ]
        for number, title, desc in principles:
            st.markdown(
                f'<div class="principle-row"><span>{number}</span><div><b>{title}</b><small>{desc}</small></div><em>✓</em></div>',
                unsafe_allow_html=True,
            )
        card_end()
    card_start("Complete quality report", "Raw report payload for technical inspection")
    if quality:
        st.json(quality, expanded=False)
    else:
        empty_state("Quality report not found.")
    card_end()

# ---------------------------------------------------------------------
# Data engineering
# ---------------------------------------------------------------------
elif page == "Data engineering":
    page_header(
        "PLATFORM HEALTH / DATA ENGINEERING",
        "A transparent view of the pipeline.",
        "Follow data from ingestion through transformation, warehouse modeling, and analytics.",
    )
    successful_runs = (
        int(history["status"].astype(str).str.lower().eq("success").sum())
        if "status" in history.columns
        else 0
    )
    failed_runs = (
        int(history["status"].astype(str).str.lower().isin(["failed", "error"]).sum())
        if "status" in history.columns
        else 0
    )
    last_run = history.iloc[0] if not history.empty else {}
    last_duration = (
        safe_num(last_run.get("duration_seconds", 0)) if isinstance(last_run, pd.Series) else 0
    )
    k = st.columns(4, gap="medium")
    with k[0]:
        metric_card("PIPELINE RUNS", fmt_int(len(history)), "Recorded executions", "mint", "↻")
    with k[1]:
        metric_card("SUCCESSFUL", fmt_int(successful_runs), "Successful executions", "blue", "✓")
    with k[2]:
        metric_card("FAILED", fmt_int(failed_runs), "Failed executions", "coral", "!")
    with k[3]:
        metric_card(
            "LAST DURATION", f"{last_duration:.1f}s", "Most recent recorded run", "gold", "◷"
        )
    st.markdown('<div class="section-spacer"></div>', unsafe_allow_html=True)
    card_start("Medallion architecture", "The path from source files to trusted analytical models")
    stages = [
        ("01", "SOURCE", "Synthetic CSV", "Deterministic source records", "source"),
        ("02", "BRONZE", "Parquet batches", "Atomic ingestion + manifest", "bronze"),
        ("03", "SILVER", "Validated data", "Standardize · deduplicate · QC", "silver"),
        ("04", "WAREHOUSE", "DuckDB", "Timestamp-aware upserts", "warehouse"),
        ("05", "GOLD", "dbt models", "Dimensions · facts · marts", "gold"),
        ("06", "SERVE", "Streamlit", "Clinical analytics workspace", "serve"),
    ]
    cols = st.columns(6, gap="small")
    for col, (num, name, tech, desc, _) in zip(cols, stages):
        with col:
            st.markdown(
                f'<div class="pipeline-stage"><span>{num}</span><b>{name}</b><strong>{tech}</strong><small>{desc}</small></div>',
                unsafe_allow_html=True,
            )
    card_end()
    st.markdown('<div class="section-spacer"></div>', unsafe_allow_html=True)
    left, right = st.columns([1.1, 0.9], gap="large")
    with left:
        card_start("Execution history", "Most recent pipeline runs")
        if not history.empty:
            cols = ["run_id", "status", "started_at", "duration_seconds", "dbt", "failed_stage"]
            dataframe_card(
                history[[c for c in cols if c in history.columns]].head(30), "pipeline_history", 330
            )
        else:
            empty_state("No pipeline execution history is available.")
        card_end()
    with right:
        card_start("Warehouse inventory", "Analytical models available to the dashboard")
        inventory = []
        for name, frame in data.items():
            if isinstance(frame, pd.DataFrame):
                inventory.append({"MODEL": name, "ROWS": len(frame), "STATUS": "AVAILABLE"})
        inv = pd.DataFrame(inventory)
        if not inv.empty:
            st.dataframe(inv, use_container_width=True, hide_index=True, height=330)
        else:
            empty_state("Warehouse inventory is unavailable.")
        card_end()
    st.markdown(
        '<div class="command-panel"><div class="command-label">RUN THE PIPELINE</div><code>python -m clinical_pipeline run</code><span>Build Bronze and Silver data, update DuckDB, and execute dbt models and tests.</span></div>',
        unsafe_allow_html=True,
    )

# ---------------------------------------------------------------------
# Patient history
# ---------------------------------------------------------------------
elif page == "Patient history":
    page_header(
        "CLINICAL DATA / PATIENT HISTORY",
        "Every change has a history.",
        "Explore dbt snapshot versions and inspect how patient attributes evolve over time.",
    )
    if snapshot.empty:
        st.markdown(
            '<div class="empty-hero"><div class="eyebrow">SNAPSHOT NOT DETECTED</div><h1>Patient history is ready for exploration.</h1><p>The dashboard could not find a patient history snapshot in the current DuckDB warehouse. Confirm that your dbt snapshot has been materialized and that the snapshot table is included in the dashboard loader.</p></div>',
            unsafe_allow_html=True,
        )
        st.code("dbt snapshot", language="bash")
    else:
        snap = snapshot.copy()
        if "dbt_valid_from" in snap:
            snap["dbt_valid_from"] = pd.to_datetime(snap["dbt_valid_from"], errors="coerce")
        if "dbt_valid_to" in snap:
            snap["dbt_valid_to"] = pd.to_datetime(snap["dbt_valid_to"], errors="coerce")
        if "version_status" not in snap.columns:
            snap["version_status"] = (
                snap["dbt_valid_to"].isna().map({True: "CURRENT", False: "HISTORICAL"})
                if "dbt_valid_to" in snap
                else "UNKNOWN"
            )
        current_count = (
            int(snap["version_status"].astype(str).str.upper().eq("CURRENT").sum())
            if "version_status" in snap
            else 0
        )
        historical_count = (
            int(snap["version_status"].astype(str).str.upper().eq("HISTORICAL").sum())
            if "version_status" in snap
            else 0
        )
        unique_patients = snap["patient_id"].nunique() if "patient_id" in snap else 0
        k = st.columns(4, gap="medium")
        with k[0]:
            metric_card(
                "TOTAL VERSIONS", fmt_int(len(snap)), "All captured patient states", "mint", "◷"
            )
        with k[1]:
            metric_card(
                "UNIQUE PATIENTS",
                fmt_int(unique_patients),
                "Distinct patient identifiers",
                "blue",
                "♧",
            )
        with k[2]:
            metric_card(
                "CURRENT VERSIONS", fmt_int(current_count), "Latest active state", "gold", "●"
            )
        with k[3]:
            metric_card(
                "HISTORICAL VERSIONS",
                fmt_int(historical_count),
                "Closed prior states",
                "coral",
                "↶",
            )
        st.markdown('<div class="section-spacer"></div>', unsafe_allow_html=True)
        left, right = st.columns([0.82, 1.18], gap="large")
        with left:
            card_start("Version status", "Current versus historical snapshot records")
            status_counts = (
                snap["version_status"]
                .astype(str)
                .str.upper()
                .value_counts()
                .rename_axis("status")
                .reset_index(name="versions")
            )
            fig = px.pie(
                status_counts,
                names="status",
                values="versions",
                hole=0.68,
                color="status",
                color_discrete_map={
                    "CURRENT": PALETTE["teal"],
                    "HISTORICAL": PALETTE["gold"],
                    "UNKNOWN": PALETTE["blue"],
                },
            )
            fig.update_traces(textinfo="label+percent")
            st.plotly_chart(chart_layout(fig, 290), use_container_width=True, config=CHART_CONFIG)
            card_end()
        with right:
            card_start(
                "Patient version explorer",
                "Select a synthetic patient to inspect their complete change history",
            )
            patient_choices = options_for(snap, "patient_id")
            if patient_choices:
                selected_patient = st.selectbox(
                    "Patient identifier", patient_choices, key="snapshot_patient"
                )
                patient_versions = snap[snap["patient_id"].astype(str) == selected_patient].copy()
                sort_col = (
                    "dbt_valid_from"
                    if "dbt_valid_from" in patient_versions
                    else patient_versions.columns[0]
                )
                patient_versions = patient_versions.sort_values(sort_col)
                show_cols = [
                    c
                    for c in [
                        "patient_id",
                        "enrollment_status",
                        "source_updated_at",
                        "dbt_valid_from",
                        "dbt_valid_to",
                        "version_status",
                    ]
                    if c in patient_versions
                ]
                st.dataframe(patient_versions[show_cols], use_container_width=True, hide_index=True)
                st.caption(f"{len(patient_versions)} version(s) recorded for {selected_patient}.")
            else:
                empty_state("No patient identifiers were found in the snapshot.")
            card_end()
        card_start(
            "Complete snapshot register",
            "All patient history versions; use the export action to download the current view",
        )
        snapshot_cols = [
            c
            for c in [
                "patient_id",
                "enrollment_status",
                "source_updated_at",
                "dbt_valid_from",
                "dbt_valid_to",
                "version_status",
            ]
            if c in snap
        ]
        dataframe_card(
            snap[snapshot_cols].sort_values(
                ["patient_id", "dbt_valid_from"]
                if {"patient_id", "dbt_valid_from"}.issubset(snap.columns)
                else snapshot_cols[:1]
            ),
            "patient_history_snapshot",
            420,
        )
        card_end()

# ---------------------------------------------------------------------
# Footer
# ---------------------------------------------------------------------
st.markdown(
    """
    <div class="app-footer">
      <span class="footer-brand">✳ AURELIA</span>
      <span>Clinical Intelligence Workspace</span>
      <span>Built with Python · DuckDB · dbt · Streamlit</span>
      <span class="footer-note">Synthetic data only · Not for clinical decision-making</span>
    </div>
    """,
    unsafe_allow_html=True,
)
