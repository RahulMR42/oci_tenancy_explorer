from __future__ import annotations

from io import BytesIO
from datetime import datetime, timezone
import html
import json
from typing import Any

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from oci_tenancy_explorer import (
    DEFAULT_COLLECTION_MODE,
    DEFAULT_OCI_CONFIG_PATH,
    DEFAULT_OCI_PROFILE,
    DEFAULT_PARALLELISM,
)
from oci_tenancy_explorer.auth import (
    AUTH_FILE,
    DEFAULT_APP_USERNAME,
    PASSWORD_ENV_VAR,
    USERNAME_ENV_VAR,
    create_auth_session,
    get_basic_auth_credentials,
    verify_auth_session,
    verify_basic_auth,
)
from oci_tenancy_explorer.job_manager import get_job_snapshot, start_collection_job
from oci_tenancy_explorer.storage import load_saved_collection, list_saved_collections

RESOURCE_COLUMNS = [
    "service",
    "resource_type",
    "region",
    "compartment_id",
    "compartment_name",
    "name",
    "ocid",
    "state",
    "time_created",
    "details",
]

OPERATION_COLUMNS = [
    "timestamp",
    "phase",
    "service",
    "operation",
    "region",
    "compartment",
    "status",
    "duration_ms",
    "request_size_bytes",
    "response_item_count",
    "response_size_hint_bytes",
    "message",
    "error_type",
]

st.set_page_config(page_title="OCI Tenancy Explorer", layout="wide")


def _inject_styles(appearance_mode: str) -> None:
    if appearance_mode == "dark":
        paper = "#0d1b2a"
        card = "rgba(17, 24, 39, 0.92)"
        ink = "#f3f4f6"
        line = "rgba(255, 255, 255, 0.12)"
        app_background = """
                radial-gradient(circle at top right, rgba(56, 189, 248, 0.14), transparent 28%),
                radial-gradient(circle at left 15%, rgba(245, 158, 11, 0.12), transparent 24%),
                linear-gradient(180deg, #0b1220 0%, #111827 100%)
        """
    else:
        paper = "#f7f4ed"
        card = "rgba(255, 250, 241, 0.94)"
        ink = "#14213d"
        line = "rgba(20, 33, 61, 0.1)"
        app_background = """
                radial-gradient(circle at top right, rgba(15, 118, 110, 0.18), transparent 28%),
                radial-gradient(circle at left 15%, rgba(199, 134, 61, 0.16), transparent 24%),
                linear-gradient(180deg, #f9f6ef 0%, #f2ecdf 100%)
        """

    style_block = """
        <style>
        :root {
            --paper: __PAPER__;
            --card: __CARD__;
            --ink: __INK__;
            --line: __LINE__;
        }
        .stApp {
            background: __APP_BACKGROUND__;
            color: var(--ink);
        }
        .hero {
            background: linear-gradient(135deg, rgba(20, 33, 61, 0.96), rgba(15, 118, 110, 0.9));
            border: 1px solid rgba(255, 255, 255, 0.08);
            border-radius: 24px;
            padding: 1.6rem 1.8rem;
            margin-bottom: 1rem;
            box-shadow: 0 24px 70px rgba(20, 33, 61, 0.12);
            color: #f4f1e8;
        }
        .hero h1 {
            font-family: "Iowan Old Style", "Palatino Linotype", Georgia, serif;
            font-size: 2.4rem;
            margin: 0;
        }
        .hero p {
            margin: 0.5rem 0 0;
            max-width: 60rem;
            color: rgba(244, 241, 232, 0.88);
        }
        .run-shell {
            background: var(--card);
            border: 1px solid var(--line);
            border-radius: 24px;
            padding: 1rem 1.15rem;
            box-shadow: 0 18px 40px rgba(20, 33, 61, 0.06);
            margin-bottom: 1rem;
        }
        div[data-testid="stMetric"] {
            background: var(--card);
            border: 1px solid var(--line);
            border-radius: 18px;
            padding: 0.5rem 0.75rem;
            box-shadow: 0 14px 32px rgba(20, 33, 61, 0.06);
        }
        div[data-testid="stDataFrame"] {
            border: 1px solid var(--line);
            border-radius: 18px;
            overflow: hidden;
            box-shadow: 0 18px 40px rgba(20, 33, 61, 0.06);
        }
        .stTabs [data-baseweb="tab-list"] {
            gap: 0.75rem;
        }
        .stTabs [data-baseweb="tab"] {
            background: rgba(255, 250, 241, 0.72);
            border-radius: 999px;
            padding: 0.5rem 1rem;
        }
        </style>
        """
    style_block = (
        style_block.replace("__PAPER__", paper)
        .replace("__CARD__", card)
        .replace("__INK__", ink)
        .replace("__LINE__", line)
        .replace("__APP_BACKGROUND__", app_background.strip())
    )
    st.markdown(style_block, unsafe_allow_html=True)


def _query_param_value(key: str) -> str | None:
    value = st.query_params.get(key)
    if isinstance(value, list):
        return value[0] if value else None
    return value


def _set_query_state(
    *,
    active_job_id: str | None,
    selected_source: str | None,
    snapshot_id: str | None,
    auth_session: str | None,
) -> None:
    desired: dict[str, str] = {}
    if active_job_id:
        desired["active_job_id"] = active_job_id
    if selected_source:
        desired["source"] = selected_source
    if snapshot_id:
        desired["snapshot_id"] = snapshot_id
    if auth_session:
        desired["auth_session"] = auth_session

    current = {
        key: _query_param_value(key)
        for key in ("active_job_id", "source", "snapshot_id", "auth_session")
        if _query_param_value(key) is not None
    }
    if current == desired:
        return

    st.query_params.clear()
    if desired:
        st.query_params.update(desired)


def _schedule_refresh(interval_ms: int = 2500) -> None:
    components.html(
        f"""
        <script>
        window.parent.clearTimeout(window.parent.__ociExplorerRefresh);
        window.parent.__ociExplorerRefresh = window.parent.setTimeout(
            function () {{ window.parent.location.reload(); }},
            {interval_ms}
        );
        </script>
        """,
        height=0,
    )


def _json_ready(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _json_ready(inner) for key, inner in value.items()}
    if isinstance(value, list):
        return [_json_ready(item) for item in value]
    if isinstance(value, tuple):
        return [_json_ready(item) for item in value]
    if isinstance(value, datetime):
        return value.isoformat()
    try:
        if pd.isna(value):
            return None
    except Exception:  # noqa: BLE001
        pass
    if hasattr(value, "item"):
        try:
            return value.item()
        except Exception:  # noqa: BLE001
            return str(value)
    return value


def _json_text(value: Any) -> str:
    return json.dumps(_json_ready(value), indent=2, default=str)


def _show_login(credentials: dict[str, Any]) -> None:
    st.markdown(
        """
        <section class="hero">
            <h1>OCI Tenancy Explorer</h1>
            <p>
                Sign in before browsing saved collections or launching a tenancy refresh.
            </p>
        </section>
        """,
        unsafe_allow_html=True,
    )

    with st.container():
        st.subheader("Sign in")
        st.caption(
            "Basic authentication is enabled for this local explorer. "
            f"Default username is `{DEFAULT_APP_USERNAME}`."
        )
        if credentials["source"] == "environment":
            st.caption(
                f"Credentials are being supplied from `${USERNAME_ENV_VAR}` and `${PASSWORD_ENV_VAR}`."
            )
        else:
            st.caption(f"Generated credentials are stored in `{AUTH_FILE}`.")

        with st.form("login_form", clear_on_submit=False):
            username = st.text_input(
                "Username",
                value=st.session_state.get("login_username", credentials["username"]),
            )
            password = st.text_input("Password", type="password")
            submitted = st.form_submit_button("Sign in", use_container_width=True, type="primary")

        if submitted:
            st.session_state["login_username"] = username
            if verify_basic_auth(username, password, credentials):
                st.query_params["auth_session"] = create_auth_session(username, credentials)
                st.session_state["authenticated"] = True
                st.session_state["authenticated_user"] = username
                st.session_state.pop("auth_error", None)
                st.rerun()
            st.session_state["auth_error"] = "Invalid username or password."

        if st.session_state.get("auth_error"):
            st.error(st.session_state["auth_error"])


def _resource_export_frame(frame: pd.DataFrame) -> pd.DataFrame:
    export_frame = frame.copy()
    if "_search_blob" in export_frame.columns:
        export_frame = export_frame.drop(columns="_search_blob")
    if "details" in export_frame.columns:
        export_frame["details"] = export_frame["details"].apply(lambda value: _json_text(value) if value else "")
    return export_frame


def _build_excel_bytes(frame: pd.DataFrame, sheet_name: str) -> tuple[bytes | None, str | None]:
    try:
        import openpyxl  # noqa: F401
    except ImportError:
        return None, "Install `openpyxl` to enable Excel export."

    export_frame = _resource_export_frame(frame)
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        export_frame.to_excel(writer, index=False, sheet_name=sheet_name[:31] or "Resources")
    return buffer.getvalue(), None


def _build_report_pdf_bytes(report: dict[str, Any], frame: pd.DataFrame, title: str) -> tuple[bytes | None, str | None]:
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import letter
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    except ImportError:
        return None, "Install `reportlab` to enable PDF export."

    export_frame = _resource_export_frame(frame)
    buffer = BytesIO()
    document = SimpleDocTemplate(buffer, pagesize=letter, leftMargin=32, rightMargin=32, topMargin=32, bottomMargin=32)
    styles = getSampleStyleSheet()
    elements: list[Any] = []

    tenancy_name = (report.get("tenancy") or {}).get("name", "Unknown")
    summary = report.get("summary", {})
    collection_options = report.get("collection_options", {})
    elements.append(Paragraph(title, styles["Title"]))
    elements.append(Spacer(1, 12))
    elements.append(Paragraph(f"Tenancy: {tenancy_name}", styles["Normal"]))
    elements.append(Paragraph(f"Generated: {report.get('generated_at') or 'In progress'}", styles["Normal"]))
    elements.append(Paragraph(f"Profile: {(report.get('config') or {}).get('profile_name', 'Unknown')}", styles["Normal"]))
    elements.append(Paragraph(f"Parallelism: {collection_options.get('parallelism', '-')}", styles["Normal"]))
    elements.append(Paragraph(f"Mode: {collection_options.get('collection_mode', '-')}", styles["Normal"]))
    elements.append(Paragraph(f"Resources in export: {len(export_frame.index)}", styles["Normal"]))
    elements.append(Paragraph(f"Total resources in report: {summary.get('resource_count', 0)}", styles["Normal"]))
    elements.append(Spacer(1, 12))

    preview_columns = ["service", "resource_type", "name", "region", "compartment_name", "state"]
    available_columns = [column for column in preview_columns if column in export_frame.columns]
    preview = export_frame[available_columns].head(40)
    table_rows = [available_columns] + preview.astype(str).values.tolist() if available_columns else [["No resource rows available"]]
    table = Table(table_rows, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f2937")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#d1d5db")),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    elements.append(Paragraph("Resource preview", styles["Heading2"]))
    elements.append(table)

    document.build(elements)
    return buffer.getvalue(), None


def _build_resource_detail_pdf_bytes(resource: dict[str, Any], title: str) -> tuple[bytes | None, str | None]:
    try:
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
    except ImportError:
        return None, "Install `reportlab` to enable PDF export."

    buffer = BytesIO()
    document = SimpleDocTemplate(buffer, leftMargin=32, rightMargin=32, topMargin=32, bottomMargin=32)
    styles = getSampleStyleSheet()
    elements: list[Any] = [Paragraph(title, styles["Title"]), Spacer(1, 12)]

    normalized = _json_ready(resource)
    for key in (
        "service",
        "resource_type",
        "name",
        "region",
        "compartment_name",
        "state",
        "time_created",
        "ocid",
    ):
        value = normalized.get(key)
        if value not in (None, "", {}):
            elements.append(Paragraph(f"<b>{key}</b>: {value}", styles["Normal"]))

    details = normalized.get("details") or {}
    if details:
        elements.append(Spacer(1, 10))
        elements.append(Paragraph("Details", styles["Heading2"]))
        for key, value in details.items():
            elements.append(Paragraph(f"<b>{key}</b>: {value}", styles["Normal"]))

    document.build(elements)
    return buffer.getvalue(), None


def _resource_frame(report: dict[str, Any]) -> pd.DataFrame:
    resources = report.get("resources", [])
    frame = pd.DataFrame(resources, columns=RESOURCE_COLUMNS)
    if frame.empty:
        frame["_search_blob"] = pd.Series(dtype="string")
        return frame

    frame["state"] = frame["state"].fillna("Unknown")
    frame["time_created"] = frame["time_created"].fillna("")
    frame["_search_blob"] = (
        frame[["service", "resource_type", "region", "compartment_name", "name", "ocid", "state"]]
        .astype(str)
        .agg(" ".join, axis=1)
        .str.lower()
    )
    return frame


def _operation_frame(logs: list[dict[str, Any]]) -> pd.DataFrame:
    frame = pd.DataFrame(logs, columns=OPERATION_COLUMNS + ["request", "response_headers"])
    if frame.empty:
        return frame

    for column in ("duration_ms", "request_size_bytes", "response_item_count", "response_size_hint_bytes"):
        frame[column] = frame[column].fillna(0).astype(int)
    frame["_search_blob"] = (
        frame[["service", "operation", "region", "compartment", "status", "message"]]
        .astype(str)
        .agg(" ".join, axis=1)
        .str.lower()
    )
    return frame


def _filter_resource_frame(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        return frame

    with st.sidebar:
        st.subheader("Search")
        search_text = st.text_input("Global search", placeholder="Name, OCID, compartment, state")
        resource_types = st.multiselect("Resource types", sorted(frame["resource_type"].unique()))
        regions = st.multiselect("Regions", sorted(frame["region"].unique()))
        compartments = st.multiselect("Compartments", sorted(frame["compartment_name"].unique()))
        states = st.multiselect("States", sorted(frame["state"].unique()))

    filtered = frame
    if search_text:
        filtered = filtered[filtered["_search_blob"].str.contains(search_text.strip().lower(), na=False, regex=False)]
    if resource_types:
        filtered = filtered[filtered["resource_type"].isin(resource_types)]
    if regions:
        filtered = filtered[filtered["region"].isin(regions)]
    if compartments:
        filtered = filtered[filtered["compartment_name"].isin(compartments)]
    if states:
        filtered = filtered[filtered["state"].isin(states)]
    return filtered


def _parse_time(timestamp: str | None) -> datetime | None:
    if not timestamp:
        return None
    return datetime.fromisoformat(timestamp)


def _format_elapsed(started_at: str | None, finished_at: str | None) -> str:
    start = _parse_time(started_at)
    if start is None:
        return "Not started"
    end = _parse_time(finished_at) or datetime.now(timezone.utc)
    seconds = int((end - start).total_seconds())
    minutes, secs = divmod(max(seconds, 0), 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}h {minutes}m {secs}s"
    if minutes:
        return f"{minutes}m {secs}s"
    return f"{secs}s"


def _format_snapshot_label(metadata: dict[str, Any]) -> str:
    saved_at = metadata.get("saved_at", "")
    saved_display = saved_at.replace("T", " ")[:19] if saved_at else "Unknown"
    return (
        f"{saved_display} | {metadata['tenancy_name']} | "
        f"{metadata['resource_count']} resources | {metadata['collection_mode']} | p={metadata['parallelism']}"
    )


def _load_snapshot_report(snapshot_id: str | None) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    wrapper = load_saved_collection(snapshot_id)
    if wrapper is None:
        return None, None
    return wrapper.get("report"), wrapper


def _show_run_status(job: dict[str, Any] | None, report_mode: str, report: dict[str, Any] | None) -> None:
    if job is None:
        snapshot_parallelism = (report or {}).get("collection_options", {}).get("parallelism", "-")
        snapshot_mode = (report or {}).get("collection_options", {}).get("collection_mode", "-")
        st.markdown(
            f"""
            <section class="run-shell">
                <strong>No active refresh.</strong><br/>
                <strong>Displayed data:</strong> {report_mode}<br/>
                <strong>Snapshot parallelism:</strong> {snapshot_parallelism}<br/>
                <strong>Collection mode:</strong> {snapshot_mode}
            </section>
            """,
            unsafe_allow_html=True,
        )
        return

    estimated_total = job.get("estimated_operation_count") or 0
    completed = job.get("operation_count", 0)
    progress = min(completed / estimated_total, 1.0) if estimated_total else 0.0
    current_descriptor = " / ".join(
        part
        for part in [job.get("current_region"), job.get("current_operation"), job.get("current_compartment")]
        if part and part != "local"
    )
    if not current_descriptor:
        current_descriptor = job.get("last_message") or "Waiting"

    st.markdown(
        f"""
        <section class="run-shell">
            <strong>Run status:</strong> {job['status'].upper()}<br/>
            <strong>Displayed data:</strong> {report_mode}<br/>
            <strong>Current activity:</strong> {current_descriptor}
        </section>
        """,
        unsafe_allow_html=True,
    )

    metrics = st.columns(7)
    metrics[0].metric("Elapsed", _format_elapsed(job.get("started_at"), job.get("finished_at")))
    metrics[1].metric("Parallelism", str(job.get("parallelism", 1)))
    metrics[2].metric("Mode", str(job.get("collection_mode", "search")))
    metrics[3].metric(
        "SDK operations",
        f"{completed:,}",
        delta=(f"of {estimated_total:,}" if estimated_total else None),
    )
    metrics[4].metric("Regions", f"{job.get('regions_completed', 0)}/{job.get('regions_total', 0)}")
    metrics[5].metric("Resources", f"{job.get('resource_count', 0):,}")
    metrics[6].metric("Live errors", f"{len(job.get('live_errors', [])):,}")

    if estimated_total:
        st.progress(progress, text=f"Estimated operation progress: {completed}/{estimated_total}")
    elif job["status"] in {"queued", "running"}:
        st.info("Discovery is still estimating the full sweep size.")

    st.caption(
        "The explorer uses the OCI Python SDK. Parallelism controls how many regions are collected at the same time. "
        "Saved collections are retained on disk, up to the latest 5 snapshots."
    )


def _show_overview(report: dict[str, Any], filtered: pd.DataFrame, all_resources: pd.DataFrame) -> None:
    summary = report.get("summary", {})
    total_resources = summary.get("resource_count", 0)
    filtered_resources = len(filtered.index)
    total_regions = len(report.get("regions", []))
    total_compartments = len(report.get("compartments", []))
    parallelism = report.get("collection_options", {}).get("parallelism", "-")
    collection_mode = report.get("collection_options", {}).get("collection_mode", "-")

    metrics = st.columns(6)
    metrics[0].metric("Visible resources", f"{filtered_resources:,}", delta=f"of {total_resources:,}")
    metrics[1].metric("Regions", total_regions)
    metrics[2].metric("Compartments", total_compartments)
    metrics[3].metric("Collection errors", len(report.get("errors", [])))
    metrics[4].metric("Parallelism", str(parallelism))
    metrics[5].metric("Mode", str(collection_mode))

    chart_left, chart_right = st.columns(2)
    with chart_left:
        st.caption("Resources by type")
        type_counts = filtered["resource_type"].value_counts().sort_values(ascending=False)
        if not type_counts.empty:
            st.bar_chart(type_counts)
        else:
            st.info("No resources match the active filters.")
    with chart_right:
        st.caption("Resources by region")
        region_counts = filtered["region"].value_counts().sort_values(ascending=False)
        if not region_counts.empty:
            st.bar_chart(region_counts)
        else:
            st.info("No regional data to display.")

    st.caption("Service coverage")
    service_counts = all_resources["service"].value_counts().sort_values(ascending=False)
    if not service_counts.empty:
        st.dataframe(
            service_counts.rename_axis("service").reset_index(name="count"),
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("No service data is available in this report.")


def _show_resources(filtered: pd.DataFrame) -> None:
    if filtered.empty:
        st.info("No resources found for the current search and filters.")
        return

    display_frame = filtered[
        ["service", "resource_type", "name", "compartment_name", "region", "state", "time_created", "ocid"]
    ].sort_values(by=["resource_type", "name", "region", "compartment_name"])
    st.dataframe(display_frame, use_container_width=True, hide_index=True)

    options = filtered.sort_values(by=["resource_type", "name", "region"])["ocid"].tolist()
    selected_ocid = st.selectbox(
        "Inspect resource details",
        options=options,
        format_func=lambda ocid: _format_resource_label(filtered, ocid),
    )
    selected_resource = filtered.loc[filtered["ocid"] == selected_ocid].iloc[0].to_dict()
    selected_resource.pop("_search_blob", None)
    st.json(_json_ready(selected_resource))

    detail_frame = pd.DataFrame([selected_resource])
    detail_left, detail_middle, detail_right = st.columns(3)
    with detail_left:
        st.download_button(
            "Download selected JSON",
            data=_json_text(selected_resource),
            file_name="oci-selected-resource.json",
            mime="application/json",
        )
    with detail_middle:
        detail_excel_bytes, detail_excel_error = _build_excel_bytes(detail_frame, "Selected Resource")
        if detail_excel_bytes is not None:
            st.download_button(
                "Download selected Excel",
                data=detail_excel_bytes,
                file_name="oci-selected-resource.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        else:
            st.caption(detail_excel_error)
    with detail_right:
        detail_pdf_bytes, detail_pdf_error = _build_resource_detail_pdf_bytes(
            selected_resource,
            "OCI Selected Resource Detail",
        )
        if detail_pdf_bytes is not None:
            st.download_button(
                "Download selected PDF",
                data=detail_pdf_bytes,
                file_name="oci-selected-resource.pdf",
                mime="application/pdf",
            )
        else:
            st.caption(detail_pdf_error)

    filtered_payload = filtered.drop(columns="_search_blob").to_dict(orient="records")
    export_left, export_middle, export_right = st.columns(3)
    with export_left:
        st.download_button(
            "Download filtered JSON",
            data=_json_text(filtered_payload),
            file_name="oci-tenancy-filtered-report.json",
            mime="application/json",
        )
    with export_middle:
        excel_bytes, excel_error = _build_excel_bytes(filtered, "Filtered Resources")
        if excel_bytes is not None:
            st.download_button(
                "Download filtered Excel",
                data=excel_bytes,
                file_name="oci-tenancy-filtered-report.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        else:
            st.caption(excel_error)
    with export_right:
        pdf_report = {
            "tenancy": {"name": "Filtered export"},
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "config": {"profile_name": "Filtered view"},
            "summary": {"resource_count": len(filtered.index)},
            "collection_options": {},
        }
        pdf_bytes, pdf_error = _build_report_pdf_bytes(pdf_report, filtered, "OCI Filtered Resource Export")
        if pdf_bytes is not None:
            st.download_button(
                "Download filtered PDF",
                data=pdf_bytes,
                file_name="oci-tenancy-filtered-report.pdf",
                mime="application/pdf",
            )
        else:
            st.caption(pdf_error)


def _format_resource_label(filtered: pd.DataFrame, ocid: str) -> str:
    row = filtered.loc[filtered["ocid"] == ocid].iloc[0]
    return f"{row['resource_type']} | {row['name']} | {row['region']} | {row['compartment_name']}"


def _show_activity(logs: list[dict[str, Any]]) -> None:
    log_frame = _operation_frame(logs)
    if log_frame.empty:
        st.info("No SDK activity has been recorded yet.")
        return

    metrics = st.columns(4)
    error_count = int((log_frame["status"] == "error").sum())
    metrics[0].metric("Logged operations", f"{len(log_frame.index):,}")
    metrics[1].metric("Errors", f"{error_count:,}")
    metrics[2].metric("Last duration", f"{int(log_frame.iloc[-1]['duration_ms']):,} ms")
    metrics[3].metric("Last region", log_frame.iloc[-1]["region"])

    filter_cols = st.columns(4)
    service_filter = filter_cols[0].multiselect("Service", sorted(log_frame["service"].unique()))
    status_filter = filter_cols[1].multiselect("Status", sorted(log_frame["status"].unique()))
    region_filter = filter_cols[2].multiselect("Region", sorted(log_frame["region"].unique()))
    search_filter = filter_cols[3].text_input("Find activity", placeholder="Operation, region, compartment")

    filtered = log_frame
    if service_filter:
        filtered = filtered[filtered["service"].isin(service_filter)]
    if status_filter:
        filtered = filtered[filtered["status"].isin(status_filter)]
    if region_filter:
        filtered = filtered[filtered["region"].isin(region_filter)]
    if search_filter:
        filtered = filtered[filtered["_search_blob"].str.contains(search_filter.lower(), na=False, regex=False)]

    if filtered.empty:
        st.info("No SDK activity matches the current filters.")
        return

    st.dataframe(
        filtered[
            [
                "timestamp",
                "service",
                "operation",
                "region",
                "compartment",
                "status",
                "duration_ms",
                "request_size_bytes",
                "response_item_count",
                "response_size_hint_bytes",
            ]
        ],
        use_container_width=True,
        hide_index=True,
    )

    detail_frame = filtered.reset_index(drop=True)
    detail_index = st.selectbox(
        "Inspect SDK activity",
        options=detail_frame.index.tolist(),
        format_func=lambda idx: (
            f"{detail_frame.loc[idx, 'timestamp']} | {detail_frame.loc[idx, 'service']} | "
            f"{detail_frame.loc[idx, 'operation']} | {detail_frame.loc[idx, 'region']}"
        ),
    )
    record = detail_frame.loc[detail_index].to_dict()
    request_payload = record.pop("request", {})
    response_headers = record.pop("response_headers", {})
    record.pop("_search_blob", None)

    info_left, info_right = st.columns(2)
    with info_left:
        st.caption("Request parameters")
        st.json(_json_ready(request_payload))
    with info_right:
        st.caption("Response headers and size hints")
        st.json(_json_ready(response_headers))

    st.caption("Operation detail")
    st.json(_json_ready(record))

    st.download_button(
        "Download activity log JSON",
        data=_json_text(logs),
        file_name="oci-tenancy-activity-log.json",
        mime="application/json",
    )


def _show_errors(report: dict[str, Any] | None, job: dict[str, Any] | None) -> None:
    errors = []
    if report:
        errors = report.get("errors", [])
    if not errors and job:
        errors = job.get("live_errors", [])

    if not errors:
        st.success("No collection errors were reported.")
        return

    error_frame = pd.DataFrame(errors)
    st.warning(
        "Some OCI APIs returned errors while collecting the inventory. The report remains usable, but it may be incomplete."
    )
    st.dataframe(error_frame, use_container_width=True, hide_index=True)


def _show_raw(report: dict[str, Any] | None, job: dict[str, Any] | None, snapshot_wrapper: dict[str, Any] | None) -> None:
    if snapshot_wrapper:
        st.caption("Saved collection metadata")
        st.json(_json_ready({key: value for key, value in snapshot_wrapper.items() if key != "report"}))

    if report:
        report_frame = _resource_frame(report)
        export_left, export_middle, export_right = st.columns(3)
        with export_left:
            st.download_button(
                "Download displayed report JSON",
                data=_json_text(report),
                file_name="oci-tenancy-report.json",
                mime="application/json",
            )
        with export_middle:
            excel_bytes, excel_error = _build_excel_bytes(report_frame, "Displayed Report")
            if excel_bytes is not None:
                st.download_button(
                    "Download displayed Excel",
                    data=excel_bytes,
                    file_name="oci-tenancy-report.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            else:
                st.caption(excel_error)
        with export_right:
            pdf_bytes, pdf_error = _build_report_pdf_bytes(report, report_frame, "OCI Tenancy Report")
            if pdf_bytes is not None:
                st.download_button(
                    "Download displayed PDF",
                    data=pdf_bytes,
                    file_name="oci-tenancy-report.pdf",
                    mime="application/pdf",
                )
            else:
                st.caption(pdf_error)
        st.json(_json_ready(report))

    if job:
        st.caption("Current refresh job snapshot")
        st.json(_json_ready(job))


def main() -> None:
    st.session_state.setdefault("appearance_mode", "light")
    st.session_state.setdefault("config_path", DEFAULT_OCI_CONFIG_PATH)
    st.session_state.setdefault("profile_name", DEFAULT_OCI_PROFILE)
    st.session_state.setdefault("parallelism", DEFAULT_PARALLELISM)
    st.session_state.setdefault("collection_mode", DEFAULT_COLLECTION_MODE)
    st.session_state.setdefault("authenticated", False)

    _inject_styles(st.session_state["appearance_mode"])
    credentials = get_basic_auth_credentials()
    auth_session = _query_param_value("auth_session")
    authenticated_user = verify_auth_session(auth_session, credentials)
    if authenticated_user:
        st.session_state["authenticated"] = True
        st.session_state["authenticated_user"] = authenticated_user
    elif st.session_state.get("authenticated_user") != credentials["username"]:
        st.session_state["authenticated"] = False
        st.session_state["authenticated_user"] = None

    if not st.session_state["authenticated"]:
        if auth_session:
            _set_query_state(
                active_job_id=_query_param_value("active_job_id"),
                selected_source=_query_param_value("source"),
                snapshot_id=_query_param_value("snapshot_id"),
                auth_session=None,
            )
        _show_login(credentials)
        return

    st.markdown(
        """
        <section class="hero">
            <h1>OCI Tenancy Explorer</h1>
            <p>
                Browse the last five saved OCI collections from local disk, or start a new background refresh with
                configurable region parallelism. Fast mode uses OCI Resource Search structured queries per region;
                deep mode adds slower per-service SDK sweeps for richer detail.
            </p>
        </section>
        """,
        unsafe_allow_html=True,
    )

    active_job_id = _query_param_value("active_job_id")
    selected_source = _query_param_value("source") or "snapshot"
    selected_snapshot_id = _query_param_value("snapshot_id")

    active_job = get_job_snapshot(active_job_id)
    if active_job is None:
        active_job_id = None
    active_running = bool(active_job and active_job["status"] in {"queued", "running"})

    saved_collections = list_saved_collections()
    saved_lookup = {item["snapshot_id"]: item for item in saved_collections}

    if selected_snapshot_id not in saved_lookup:
        selected_snapshot_id = saved_collections[0]["snapshot_id"] if saved_collections else None
    if selected_source == "snapshot" and not selected_snapshot_id and active_job:
        selected_source = "live"
    if selected_source == "live" and active_job is None and selected_snapshot_id:
        selected_source = "snapshot"

    with st.sidebar:
        st.subheader("Session")
        st.caption(f"Signed in as `{html.escape(st.session_state['authenticated_user'])}`")
        if st.button("Sign out", use_container_width=True):
            st.session_state["authenticated"] = False
            st.session_state["authenticated_user"] = None
            st.session_state.pop("auth_error", None)
            _set_query_state(
                active_job_id=active_job_id,
                selected_source=selected_source,
                snapshot_id=selected_snapshot_id,
                auth_session=None,
            )
            st.rerun()

        appearance_mode = st.radio(
            "Appearance",
            ["light", "dark"],
            index=0 if st.session_state["appearance_mode"] == "light" else 1,
            horizontal=True,
        )
        st.subheader("OCI connection")
        config_path = st.text_input("Config file", value=st.session_state["config_path"])
        profile_name = st.text_input("Profile", value=st.session_state["profile_name"])
        parallelism = st.number_input(
            "Parallel regions",
            min_value=1,
            max_value=16,
            step=1,
            value=int(st.session_state["parallelism"]),
            help="Maximum number of OCI regions to collect in parallel.",
        )
        collection_mode_label = st.radio(
            "Collection mode",
            ["Fast search", "Deep inventory"],
            index=0 if st.session_state["collection_mode"] == "search" else 1,
            help="Fast search uses OCI Resource Search structured queries. Deep inventory also calls service-specific APIs.",
        )
        collection_mode = "search" if collection_mode_label == "Fast search" else "deep"

        st.subheader("Collections")
        st.caption("Local retention keeps the newest 5 completed collections.")

        if saved_collections and active_running:
            source_label = st.radio(
                "Displayed data",
                ["Saved collection", "Live current refresh"],
                index=0 if selected_source == "snapshot" else 1,
            )
            selected_source = "snapshot" if source_label == "Saved collection" else "live"
        elif saved_collections:
            selected_source = "snapshot"
        elif active_running:
            selected_source = "live"
            st.info("No saved collections yet. Using the live refresh view.")
        else:
            st.info("No saved collections yet. Start a new background collection.")

        if saved_collections:
            snapshot_options = [item["snapshot_id"] for item in saved_collections]
            default_index = snapshot_options.index(selected_snapshot_id) if selected_snapshot_id in snapshot_options else 0
            selected_snapshot_id = st.selectbox(
                "Saved collections",
                options=snapshot_options,
                index=default_index,
                format_func=lambda snapshot_id: _format_snapshot_label(saved_lookup[snapshot_id]),
            )
            selected_snapshot_meta = saved_lookup[selected_snapshot_id]
        else:
            selected_snapshot_meta = None

        start_refresh = st.button(
            "Create new collection",
            use_container_width=True,
            type="primary",
            disabled=active_running,
        )
        if active_running:
            st.info("A background collection is already running. The page will poll automatically.")

    if appearance_mode != st.session_state["appearance_mode"]:
        st.session_state["appearance_mode"] = appearance_mode
        st.rerun()

    st.session_state["config_path"] = config_path
    st.session_state["profile_name"] = profile_name
    st.session_state["parallelism"] = int(parallelism)
    st.session_state["collection_mode"] = collection_mode

    if start_refresh:
        active_job_id = start_collection_job(
            config_path=config_path,
            profile_name=profile_name,
            parallelism=int(parallelism),
            collection_mode=collection_mode,
        )
        active_job = get_job_snapshot(active_job_id)
        active_running = bool(active_job and active_job["status"] in {"queued", "running"})
        if selected_snapshot_id:
            selected_source = "snapshot"
        else:
            selected_source = "live"

    _set_query_state(
        active_job_id=active_job_id,
        selected_source=selected_source,
        snapshot_id=selected_snapshot_id,
        auth_session=auth_session,
    )

    report: dict[str, Any] | None = None
    snapshot_wrapper: dict[str, Any] | None = None
    report_mode = "No data loaded"
    activity_logs: list[dict[str, Any]] = []

    if selected_source == "live" and active_job:
        report = active_job.get("partial_report")
        report_mode = "Live current refresh"
        activity_logs = active_job.get("operation_logs", [])
    elif selected_snapshot_id:
        report, snapshot_wrapper = _load_snapshot_report(selected_snapshot_id)
        report_mode = "Saved collection"
        activity_logs = report.get("operation_logs", []) if report else []

    _show_run_status(active_job, report_mode, report)

    if active_running:
        _schedule_refresh()

    if report is None:
        st.info("No report is currently available. Create a new collection to begin.")
        if active_job:
            activity_tab, raw_tab = st.tabs(["Activity", "Raw JSON"])
            with activity_tab:
                _show_activity(activity_logs)
            with raw_tab:
                _show_raw(None, active_job, snapshot_wrapper)
        return

    snapshot_note = ""
    if selected_snapshot_meta:
        snapshot_note = (
            f" | Saved `{selected_snapshot_meta['saved_at']}` | "
            f"Snapshot `{selected_snapshot_meta['snapshot_id'][:8]}`"
        )

    st.caption(
        f"Profile `{report['config']['profile_name']}` from `{report['config']['config_path']}` | "
        f"Tenancy `{(report.get('tenancy') or {}).get('name', 'Unknown')}` | "
        f"Generated `{report.get('generated_at') or 'In progress'}` | "
        f"Parallelism `{report.get('collection_options', {}).get('parallelism', '-')}` | "
        f"Mode `{report.get('collection_options', {}).get('collection_mode', '-')}`"
        f"{snapshot_note}"
    )

    all_resources = _resource_frame(report)
    filtered = _filter_resource_frame(all_resources)

    overview_tab, resources_tab, activity_tab, errors_tab, raw_tab = st.tabs(
        ["Overview", "Resources", "Activity", "Errors", "Raw JSON"]
    )
    with overview_tab:
        _show_overview(report, filtered, all_resources)
    with resources_tab:
        _show_resources(filtered)
    with activity_tab:
        _show_activity(activity_logs)
    with errors_tab:
        _show_errors(report, active_job)
    with raw_tab:
        _show_raw(report, active_job, snapshot_wrapper)


if __name__ == "__main__":
    main()
