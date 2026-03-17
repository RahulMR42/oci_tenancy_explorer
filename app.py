from __future__ import annotations


import math
from io import BytesIO
from datetime import datetime, timezone
import html
import json
import os
from typing import Any

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
from streamlit.runtime.scriptrunner_utils.script_run_context import get_script_run_ctx

from oci_tenancy_explorer import (
    DEFAULT_COLLECTION_MODE,
    DEFAULT_DEEP_SERVICE_PARALLELISM,
    DEFAULT_OCI_CONFIG_PATH,
    DEFAULT_OCI_PROFILE,
    DEFAULT_PARALLELISM,
    __version__,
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
from oci_tenancy_explorer.presence import active_user_count, remove_session, touch_session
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
    "age",
    "details",
]

LIMIT_COLUMNS = [
    "region",
    "service_name",
    "service_label",
    "limit_name",
    "scope_type",
    "availability_domain",
    "allotted",
    "used",
    "available",
    "effective_quota_value",
    "availability_status",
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

SYSTEM_DARK_THEME = {
    "paper": "#0b1220",
    "card": "rgba(15, 23, 42, 0.94)",
    "ink": "#e5eef7",
    "muted": "#9fb0c4",
    "line": "rgba(226, 232, 240, 0.12)",
    "sidebar": "rgba(10, 18, 32, 0.95)",
    "tab": "rgba(18, 29, 51, 0.92)",
    "hero_start": "rgba(15, 23, 42, 0.98)",
    "hero_end": "rgba(3, 105, 161, 0.92)",
    "hero_text": "#f8fbff",
    "hero_muted": "rgba(226, 238, 247, 0.86)",
    "background": """
        radial-gradient(circle at top right, rgba(56, 189, 248, 0.18), transparent 30%),
        radial-gradient(circle at left 18%, rgba(16, 185, 129, 0.12), transparent 25%),
        linear-gradient(180deg, #08111f 0%, #101a2f 100%)
    """,
}

THEMES: dict[str, dict[str, str]] = {
    "dune-light": {
        "label": "Dune Light",
        "paper": "#f7f4ed",
        "card": "rgba(255, 250, 241, 0.94)",
        "ink": "#14213d",
        "muted": "#52607a",
        "line": "rgba(20, 33, 61, 0.1)",
        "sidebar": "rgba(247, 242, 232, 0.92)",
        "tab": "rgba(255, 250, 241, 0.72)",
        "hero_start": "rgba(20, 33, 61, 0.96)",
        "hero_end": "rgba(15, 118, 110, 0.9)",
        "hero_text": "#f4f1e8",
        "hero_muted": "rgba(244, 241, 232, 0.88)",
        "background": """
            radial-gradient(circle at top right, rgba(15, 118, 110, 0.18), transparent 28%),
            radial-gradient(circle at left 15%, rgba(199, 134, 61, 0.16), transparent 24%),
            linear-gradient(180deg, #f9f6ef 0%, #f2ecdf 100%)
        """,
    },
    "harbor-light": {
        "label": "Harbor Light",
        "paper": "#eef6f6",
        "card": "rgba(250, 255, 255, 0.92)",
        "ink": "#11343c",
        "muted": "#4d6870",
        "line": "rgba(17, 52, 60, 0.12)",
        "sidebar": "rgba(237, 247, 247, 0.92)",
        "tab": "rgba(240, 250, 250, 0.82)",
        "hero_start": "rgba(17, 52, 60, 0.96)",
        "hero_end": "rgba(14, 116, 144, 0.9)",
        "hero_text": "#effbfb",
        "hero_muted": "rgba(239, 251, 251, 0.88)",
        "background": """
            radial-gradient(circle at top right, rgba(14, 165, 233, 0.16), transparent 30%),
            radial-gradient(circle at left 20%, rgba(45, 212, 191, 0.15), transparent 26%),
            linear-gradient(180deg, #f6fbfb 0%, #e7f2f2 100%)
        """,
    },
    "copper-light": {
        "label": "Copper Light",
        "paper": "#fbf1eb",
        "card": "rgba(255, 247, 242, 0.94)",
        "ink": "#3b1f1b",
        "muted": "#7b5a4f",
        "line": "rgba(59, 31, 27, 0.11)",
        "sidebar": "rgba(251, 240, 233, 0.94)",
        "tab": "rgba(255, 245, 239, 0.82)",
        "hero_start": "rgba(59, 31, 27, 0.96)",
        "hero_end": "rgba(180, 83, 9, 0.9)",
        "hero_text": "#fff2e8",
        "hero_muted": "rgba(255, 242, 232, 0.86)",
        "background": """
            radial-gradient(circle at top right, rgba(251, 146, 60, 0.18), transparent 28%),
            radial-gradient(circle at left 18%, rgba(190, 24, 93, 0.10), transparent 24%),
            linear-gradient(180deg, #fff8f3 0%, #f6e7dc 100%)
        """,
    },
    "system-auto": {
        "label": "System",
        "paper": "#f7f4ed",
        "card": "rgba(255, 250, 241, 0.94)",
        "ink": "#14213d",
        "muted": "#52607a",
        "line": "rgba(20, 33, 61, 0.1)",
        "sidebar": "rgba(247, 242, 232, 0.92)",
        "tab": "rgba(255, 250, 241, 0.72)",
        "hero_start": "rgba(20, 33, 61, 0.96)",
        "hero_end": "rgba(15, 118, 110, 0.9)",
        "hero_text": "#f4f1e8",
        "hero_muted": "rgba(244, 241, 232, 0.88)",
        "background": """
            radial-gradient(circle at top right, rgba(15, 118, 110, 0.18), transparent 28%),
            radial-gradient(circle at left 15%, rgba(199, 134, 61, 0.16), transparent 24%),
            linear-gradient(180deg, #f9f6ef 0%, #f2ecdf 100%)
        """,
    },
}

ACTIVE_RESOURCE_STATES = {
    "ACTIVE",
    "ATTACHED",
    "AVAILABLE",
    "BOUND",
    "ENABLED",
    "IN_SERVICE",
    "ONLINE",
    "READY",
    "RUNNING",
    "UP",
}
st.set_page_config(page_title="OCI Tenancy Explorer", layout="wide")


def _inject_styles(theme_name: str) -> None:
    """Inject theme-aware CSS for the selected visual style."""
    theme = THEMES.get(theme_name, THEMES["dune-light"])
    system_theme_block = ""
    if theme_name == "system-auto":
        dark = SYSTEM_DARK_THEME
        system_theme_block = """
        @media (prefers-color-scheme: dark) {
            :root {
                --paper: __SYS_PAPER__;
                --card: __SYS_CARD__;
                --ink: __SYS_INK__;
                --muted: __SYS_MUTED__;
                --line: __SYS_LINE__;
                --sidebar: __SYS_SIDEBAR__;
                --tab: __SYS_TAB__;
                --hero-start: __SYS_HERO_START__;
                --hero-end: __SYS_HERO_END__;
                --hero-text: __SYS_HERO_TEXT__;
                --hero-muted: __SYS_HERO_MUTED__;
            }
            .stApp {
                background: __SYS_BACKGROUND__;
            }
        }
        """
        system_theme_block = (
            system_theme_block.replace("__SYS_PAPER__", dark["paper"])
            .replace("__SYS_CARD__", dark["card"])
            .replace("__SYS_INK__", dark["ink"])
            .replace("__SYS_MUTED__", dark["muted"])
            .replace("__SYS_LINE__", dark["line"])
            .replace("__SYS_SIDEBAR__", dark["sidebar"])
            .replace("__SYS_TAB__", dark["tab"])
            .replace("__SYS_HERO_START__", dark["hero_start"])
            .replace("__SYS_HERO_END__", dark["hero_end"])
            .replace("__SYS_HERO_TEXT__", dark["hero_text"])
            .replace("__SYS_HERO_MUTED__", dark["hero_muted"])
            .replace("__SYS_BACKGROUND__", dark["background"].strip())
        )

    style_block = """
        <style>
        :root {
            --paper: __PAPER__;
            --card: __CARD__;
            --ink: __INK__;
            --muted: __MUTED__;
            --line: __LINE__;
            --sidebar: __SIDEBAR__;
            --tab: __TAB__;
            --hero-start: __HERO_START__;
            --hero-end: __HERO_END__;
            --hero-text: __HERO_TEXT__;
            --hero-muted: __HERO_MUTED__;
        }
        .stApp {
            background: __APP_BACKGROUND__;
            color: var(--ink) !important;
            font-family: "Avenir Next", "Segoe UI", "Helvetica Neue", sans-serif;
        }
        header[data-testid="stHeader"] {
            background: transparent !important;
            border-bottom: none !important;
            box-shadow: none !important;
        }
        [data-testid="stAppViewContainer"] > .main {
            padding-top: 1.25rem;
        }
        .stApp,
        .stApp p,
        .stApp label,
        .stApp span,
        .stApp div,
        .stApp li,
        .stApp strong,
        .stApp small,
        .stApp code {
            color: var(--ink) !important;
        }
        .stApp h1,
        .stApp h2,
        .stApp h3,
        .stApp h4,
        .stApp h5,
        .stApp h6,
        .stMarkdown h1,
        .stMarkdown h2,
        .stMarkdown h3,
        .stMarkdown h4,
        .stMarkdown h5,
        .stMarkdown h6,
        [data-testid="stHeading"] h1,
        [data-testid="stHeading"] h2,
        [data-testid="stHeading"] h3,
        [data-testid="stHeading"] h4,
        [data-testid="stHeading"] h5,
        [data-testid="stHeading"] h6 {
            color: var(--ink) !important;
        }
        [data-testid="stSidebar"] {
            background: var(--sidebar);
            border-right: 1px solid var(--line);
        }
        [data-testid="stSidebar"] *,
        [data-testid="stSidebar"] label,
        [data-testid="stSidebar"] p,
        [data-testid="stSidebar"] h1,
        [data-testid="stSidebar"] h2,
        [data-testid="stSidebar"] h3 {
            color: var(--ink) !important;
        }
        .hero {
            background: linear-gradient(135deg, var(--hero-start), var(--hero-end));
            border: 1px solid rgba(255, 255, 255, 0.08);
            border-radius: 24px;
            padding: 1.7rem 1.9rem;
            margin-bottom: 1rem;
            box-shadow: 0 24px 70px rgba(20, 33, 61, 0.12);
            color: var(--hero-text) !important;
            position: relative;
            overflow: hidden;
        }
        .hero::after {
            content: "";
            position: absolute;
            inset: auto -6% -22% auto;
            width: 16rem;
            height: 16rem;
            background: radial-gradient(circle, rgba(255, 255, 255, 0.18), transparent 62%);
            pointer-events: none;
        }
        .hero h1 {
            font-family: "Baskerville", "Iowan Old Style", "Palatino Linotype", Georgia, serif;
            font-size: 2.55rem;
            margin: 0;
            color: var(--hero-text) !important;
            letter-spacing: -0.03em;
        }
        .hero p {
            margin: 0.5rem 0 0;
            max-width: 60rem;
            color: var(--hero-muted) !important;
            line-height: 1.55;
        }
        .hero *,
        .hero span,
        .hero strong {
            color: var(--hero-text) !important;
        }
        .hero p,
        .hero p span {
            color: var(--hero-muted) !important;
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
            padding: 0.65rem 0.85rem;
            box-shadow: 0 14px 32px rgba(20, 33, 61, 0.06);
        }
        div[data-testid="stDataFrame"] {
            border: 1px solid var(--line);
            border-radius: 18px;
            overflow: hidden;
            box-shadow: 0 18px 40px rgba(20, 33, 61, 0.06);
        }
        div[data-testid="stDataFrame"] [role="columnheader"],
        div[data-testid="stDataFrame"] [role="gridcell"],
        div[data-testid="stDataEditor"] [role="columnheader"],
        div[data-testid="stDataEditor"] [role="gridcell"] {
            border-right: 1px solid var(--line) !important;
            border-bottom: 1px solid var(--line) !important;
        }
        div[data-testid="stDataFrame"] [role="columnheader"]:last-child,
        div[data-testid="stDataFrame"] [role="gridcell"]:last-child,
        div[data-testid="stDataEditor"] [role="columnheader"]:last-child,
        div[data-testid="stDataEditor"] [role="gridcell"]:last-child {
            border-right: none !important;
        }
        .stButton > button,
        .stDownloadButton > button {
            border-radius: 999px;
            border: 1px solid var(--line);
            background: var(--card);
            color: var(--ink);
            font-weight: 600;
            box-shadow: 0 12px 28px rgba(20, 33, 61, 0.08);
        }
        .stButton > button[kind="primary"],
        .stButton > button[data-testid="stBaseButton-primary"],
        .stDownloadButton > button[kind="primary"],
        .stDownloadButton > button[data-testid="stBaseButton-primary"] {
            background: linear-gradient(135deg, var(--hero-start), var(--hero-end));
            border-color: transparent;
            color: var(--hero-text);
            box-shadow: 0 16px 32px rgba(20, 33, 61, 0.18);
        }
        .stButton > button[kind="primary"]:hover,
        .stButton > button[data-testid="stBaseButton-primary"]:hover {
            filter: brightness(1.04);
        }
        .stTextInput input,
        .stNumberInput input,
        .stSelectbox [data-baseweb="select"] > div,
        .stMultiSelect [data-baseweb="select"] > div,
        .stTextArea textarea {
            background: var(--card) !important;
            border-color: var(--line) !important;
            color: var(--ink) !important;
            border-radius: 14px !important;
        }
        .stTabs [data-baseweb="tab-list"] {
            gap: 0.75rem;
            margin-bottom: 0.35rem;
        }
        .stTabs [data-baseweb="tab"] {
            background: var(--tab);
            border-radius: 999px;
            padding: 0.55rem 1rem;
            border: 1px solid var(--line);
            font-weight: 600;
        }
        .resource-header-label {
            font-size: 0.74rem;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.08em;
            color: var(--muted);
            margin-bottom: 0.25rem;
        }
        .resource-cell {
            min-height: 2rem;
            display: flex;
            align-items: center;
            color: var(--ink);
            font-size: 0.94rem;
            line-height: 1.35;
            word-break: break-word;
        }
        .resource-cell.muted {
            color: var(--muted);
        }
        .resource-table-divider {
            border-top: 1px solid var(--line);
            margin: 0.18rem 0 0.45rem;
        }
        .section-heading {
            margin: 0.25rem 0 0.2rem;
            font-size: 1.05rem;
            font-weight: 700;
            color: var(--ink);
        }
        .section-caption {
            margin: 0 0 0.85rem;
            color: var(--muted);
            line-height: 1.45;
        }
        .detail-note {
            color: var(--muted);
            font-size: 0.88rem;
        }
        .app-footer {
            margin-top: 1.5rem;
            padding: 0.9rem 0 0.2rem;
            text-align: center;
            color: var(--muted);
        }
        __SYSTEM_THEME_BLOCK__
        </style>
        """
    style_block = (
        style_block.replace("__PAPER__", theme["paper"])
        .replace("__CARD__", theme["card"])
        .replace("__INK__", theme["ink"])
        .replace("__MUTED__", theme["muted"])
        .replace("__LINE__", theme["line"])
        .replace("__SIDEBAR__", theme["sidebar"])
        .replace("__TAB__", theme["tab"])
        .replace("__HERO_START__", theme["hero_start"])
        .replace("__HERO_END__", theme["hero_end"])
        .replace("__HERO_TEXT__", theme["hero_text"])
        .replace("__HERO_MUTED__", theme["hero_muted"])
        .replace("__APP_BACKGROUND__", theme["background"].strip())
        .replace("__SYSTEM_THEME_BLOCK__", system_theme_block)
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
    @st.fragment(run_every=interval_ms / 1000)
    def _refresh_fragment() -> None:
        ctx = get_script_run_ctx(suppress_warning=True)
        is_fragment_rerun = bool(ctx and ctx.fragment_ids_this_run)
        st.caption(f"Auto-refreshing live collection every {interval_ms / 1000:.1f} seconds.")
        if is_fragment_rerun:
            st.rerun()

    _refresh_fragment()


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
    """Serialize arbitrary values into pretty-printed JSON text."""
    return json.dumps(_json_ready(value), indent=2, default=str)


def _truncate_text(value: Any, limit: int = 64) -> str:
    """Return a shortened display string for dense table-style layouts."""
    text = str(value or "-")
    if len(text) <= limit:
        return text
    return f"{text[: max(limit - 1, 1)]}..."


def _resource_cell_markup(value: Any, *, limit: int = 64, muted: bool = False) -> str:
    """Render a consistent HTML cell for the custom resource browser rows."""
    classes = "resource-cell muted" if muted else "resource-cell"
    return f"<div class='{classes}'>{html.escape(_truncate_text(value, limit))}</div>"


def _copyable_text_widget(
    value: Any,
    *,
    key: str,
    limit: int = 64,
    show_full_text: bool = False,
    button_only: bool = False,
    height: int = 34,
) -> None:
    """Render a compact clipboard button with optional inline text."""
    text = str(value or "").strip()
    if not text:
        st.caption("-")
        return

    display_text = text if show_full_text else _truncate_text(text, limit)
    text_markup = ""
    if not button_only:
        text_markup = f"<span class='copy-text' title='{html.escape(text)}'>{html.escape(display_text)}</span>"

    payload = json.dumps(text)
    element_id = f"copy-{key}"
    component_html = f"""
    <div class="copy-wrap {'button-only' if button_only else ''}">
        {text_markup}
        <button id="{element_id}" class="copy-btn" title="Copy" aria-label="Copy" onclick='copyValue()'>⧉</button>
    </div>
    <script>
    async function copyValue() {{
        const value = {payload};
        const button = document.getElementById("{element_id}");
        try {{
            await navigator.clipboard.writeText(value);
        }} catch (error) {{
            const area = document.createElement("textarea");
            area.value = value;
            document.body.appendChild(area);
            area.select();
            document.execCommand("copy");
            document.body.removeChild(area);
        }}
        const original = button.textContent;
        button.textContent = "✓";
        button.classList.add("copied");
        setTimeout(() => {{
            button.textContent = original;
            button.classList.remove("copied");
        }}, 1200);
    }}
    </script>
    <style>
    body {{
        margin: 0;
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
        background: transparent;
    }}
    .copy-wrap {{
        display: flex;
        align-items: center;
        gap: 0.35rem;
        min-height: 2rem;
    }}
    .copy-wrap.button-only {{
        justify-content: flex-start;
    }}
    .copy-text {{
        flex: 1;
        min-width: 0;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: {"normal" if show_full_text else "nowrap"};
        word-break: break-all;
        color: #14213d;
        font-size: 0.84rem;
        line-height: 1.25;
    }}
    .copy-btn {{
        flex: 0 0 auto;
        border: 1px solid rgba(20, 33, 61, 0.14);
        background: rgba(255, 255, 255, 0.92);
        color: #14213d;
        border-radius: 0.55rem;
        cursor: pointer;
        width: 1.85rem;
        height: 1.85rem;
        font-size: 0.95rem;
        line-height: 1;
    }}
    .copy-btn.copied {{
        color: #0f766e;
        border-color: rgba(15, 118, 110, 0.35);
    }}
    </style>
    """
    components.html(component_html, height=height, scrolling=False)


def _show_login(credentials: dict[str, Any]) -> None:
    """Render the login gate shown before the main explorer becomes available."""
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
        st.caption(f"Version {__version__}")

        with st.form("login_form", clear_on_submit=False):
            username = st.text_input(
                "Username",
                value=st.session_state.get("login_username", credentials["username"]),
            )
            password = st.text_input("Password", type="password")
            submitted = st.form_submit_button("Sign in", width="stretch", type="primary")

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


def _contains_filter(series: pd.Series, query: str) -> pd.Series:
    """Return a case-insensitive contains filter for a dataframe column."""
    return series.astype(str).str.contains(query.strip().lower(), na=False, regex=False)


def _env_int(name: str, default: int) -> int:
    """Read an integer environment variable with a safe fallback."""
    try:
        return max(1, int(os.getenv(name, str(default))))
    except (TypeError, ValueError):
        return default


def _toggle_resource_sort(column_name: str) -> None:
    """Toggle the active resource sort column and direction."""
    current_column = st.session_state.get("resource_sort_column", "resource_type")
    current_ascending = bool(st.session_state.get("resource_sort_ascending", True))
    if current_column == column_name:
        st.session_state["resource_sort_ascending"] = not current_ascending
    else:
        st.session_state["resource_sort_column"] = column_name
        st.session_state["resource_sort_ascending"] = column_name not in {"time_created", "age"}
    st.session_state["resource_page"] = 1


def _sort_resource_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """Sort the resource browser using the current header-selected column."""
    if frame.empty:
        return frame

    sort_column = st.session_state.get("resource_sort_column", "resource_type")
    ascending = bool(st.session_state.get("resource_sort_ascending", True))
    if sort_column not in frame.columns:
        sort_column = "resource_type"

    sortable = frame.copy()
    if sort_column == "time_created":
        sortable["_sort_key"] = pd.to_datetime(sortable["time_created"], errors="coerce", utc=True)
    elif sort_column == "age":
        sortable["_sort_key"] = pd.to_timedelta(sortable["age"].replace("", pd.NA), errors="coerce")
    else:
        sortable["_sort_key"] = sortable[sort_column].astype(str).str.lower()

    sortable = sortable.sort_values(
        by=["_sort_key", "resource_type", "name", "region", "compartment_name", "ocid"],
        ascending=[ascending, True, True, True, True, True],
        na_position="last",
    )
    return sortable.drop(columns=["_sort_key"]).reset_index(drop=True)


def _resource_sort_label(label: str, column_name: str) -> str:
    """Return a header label with a visual sort direction indicator."""
    current_column = st.session_state.get("resource_sort_column", "resource_type")
    current_ascending = bool(st.session_state.get("resource_sort_ascending", True))
    if current_column != column_name:
        return label
    return f"{label} {'↑' if current_ascending else '↓'}"


def _toggle_limit_sort(column_name: str) -> None:
    """Toggle the active service-limits sort column and direction."""
    current_column = st.session_state.get("limit_sort_column", "service_label")
    current_ascending = bool(st.session_state.get("limit_sort_ascending", True))
    if current_column == column_name:
        st.session_state["limit_sort_ascending"] = not current_ascending
    else:
        st.session_state["limit_sort_column"] = column_name
        st.session_state["limit_sort_ascending"] = column_name not in {
            "allotted",
            "used",
            "available",
            "effective_quota_value",
        }
    st.session_state["limit_page"] = 1


def _sort_limit_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """Sort the service-limits browser using the current header-selected column."""
    if frame.empty:
        return frame

    sort_column = st.session_state.get("limit_sort_column", "service_label")
    ascending = bool(st.session_state.get("limit_sort_ascending", True))
    if sort_column not in frame.columns:
        sort_column = "service_label"

    sortable = frame.copy()
    if sort_column in {"allotted", "used", "available", "effective_quota_value"}:
        sortable["_sort_key"] = pd.to_numeric(sortable[sort_column], errors="coerce")
    else:
        sortable["_sort_key"] = sortable[sort_column].astype(str).str.lower()

    sortable = sortable.sort_values(
        by=["_sort_key", "region", "service_label", "limit_name", "scope_type", "availability_domain"],
        ascending=[ascending, True, True, True, True, True],
        na_position="last",
    )
    return sortable.drop(columns=["_sort_key"]).reset_index(drop=True)


def _limit_sort_label(label: str, column_name: str) -> str:
    """Return a service-limits header label with a visual sort direction indicator."""
    current_column = st.session_state.get("limit_sort_column", "service_label")
    current_ascending = bool(st.session_state.get("limit_sort_ascending", True))
    if current_column != column_name:
        return label
    return f"{label} {'↑' if current_ascending else '↓'}"


def _queue_resource_dialog(resource_payload: dict[str, Any], *, size: str | None = None) -> None:
    """Queue a resource detail dialog to open on the current or next rerun."""
    st.session_state["resource_dialog_payload"] = _json_ready(resource_payload)
    st.session_state["resource_dialog_open"] = True
    if size:
        st.session_state["resource_dialog_size"] = size


def _clear_resource_dialog() -> None:
    """Close the queued resource dialog and clear the selected payload."""
    st.session_state.pop("resource_dialog_payload", None)
    st.session_state["resource_dialog_open"] = False
    st.session_state["resource_dialog_size"] = "expanded"


def _show_queued_resource_dialog() -> None:
    """Open the queued resource dialog if one was requested during this run."""
    if not st.session_state.get("resource_dialog_open"):
        return

    payload = st.session_state.get("resource_dialog_payload")
    st.session_state["resource_dialog_open"] = False
    if not payload:
        return

    if st.session_state.get("resource_dialog_size", "expanded") == "expanded":
        _show_resource_dialog_expanded(payload)
        return
    _show_resource_dialog(payload)


def _queue_limit_dialog(limit_payload: dict[str, Any], *, size: str | None = None) -> None:
    """Queue a service-limit detail dialog to open on the current or next rerun."""
    st.session_state["limit_dialog_payload"] = _json_ready(limit_payload)
    st.session_state["limit_dialog_open"] = True
    if size:
        st.session_state["limit_dialog_size"] = size


def _clear_limit_dialog() -> None:
    """Close the queued service-limit dialog and clear the selected payload."""
    st.session_state.pop("limit_dialog_payload", None)
    st.session_state["limit_dialog_open"] = False
    st.session_state["limit_dialog_size"] = "expanded"


def _show_queued_limit_dialog() -> None:
    """Open the queued service-limit dialog if one was requested during this run."""
    if not st.session_state.get("limit_dialog_open"):
        return

    payload = st.session_state.get("limit_dialog_payload")
    st.session_state["limit_dialog_open"] = False
    if not payload:
        return

    if st.session_state.get("limit_dialog_size", "expanded") == "expanded":
        _show_limit_dialog_expanded(payload)
        return
    _show_limit_dialog(payload)


def _resource_export_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """Prepare a resource dataframe for file exports."""
    export_frame = frame.copy()
    if "_search_blob" in export_frame.columns:
        export_frame = export_frame.drop(columns="_search_blob")
    if "details" in export_frame.columns:
        export_frame["details"] = export_frame["details"].apply(lambda value: _json_text(value) if value else "")
    return export_frame


def _limits_export_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """Prepare a limits dataframe for file exports."""
    export_frame = frame.copy()
    if "_search_blob" in export_frame.columns:
        export_frame = export_frame.drop(columns="_search_blob")
    if "details" in export_frame.columns:
        export_frame["details"] = export_frame["details"].apply(lambda value: _json_text(value) if value else "")
    return export_frame


def _excel_sheet_name(name: str) -> str:
    """Return a workbook-safe sheet name."""
    return (name or "Sheet")[:31]


def _build_excel_bytes(frame: pd.DataFrame, sheet_name: str) -> tuple[bytes | None, str | None]:
    """Build an Excel workbook for the provided dataframe."""
    try:
        import openpyxl  # noqa: F401
    except ImportError:
        return None, "Install `openpyxl` to enable Excel export."

    export_frame = frame.copy()
    if "_search_blob" in export_frame.columns:
        export_frame = export_frame.drop(columns="_search_blob")
    if "details" in export_frame.columns:
        export_frame["details"] = export_frame["details"].apply(lambda value: _json_text(value) if value else "")
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        export_frame.to_excel(writer, index=False, sheet_name=_excel_sheet_name(sheet_name))
    return buffer.getvalue(), None


def _operation_export_frame(log_frame: pd.DataFrame) -> pd.DataFrame:
    """Prepare the activity log dataframe for export."""
    export_frame = log_frame.copy()
    if "_search_blob" in export_frame.columns:
        export_frame = export_frame.drop(columns="_search_blob")
    for column in ("request", "response_headers"):
        if column in export_frame.columns:
            export_frame[column] = export_frame[column].apply(lambda value: _json_text(value) if value else "")
    return export_frame


@st.cache_data(show_spinner=False)
def _build_report_excel_bytes(report: dict[str, Any]) -> tuple[bytes | None, str | None]:
    """Build a multi-sheet Excel export for the current report."""
    try:
        import openpyxl  # noqa: F401
    except ImportError:
        return None, "Install `openpyxl` to enable Excel export."

    resource_frame = _resource_export_frame(_resource_frame(report))
    limits_frame = _limits_export_frame(_limit_frame(report))
    operation_frame = _operation_export_frame(_operation_frame(report.get("operation_logs", [])))
    compartments_frame = pd.DataFrame(_json_ready(report.get("compartments", [])))
    regions_frame = pd.DataFrame(_json_ready(report.get("regions", [])))
    errors_frame = pd.DataFrame(_json_ready(report.get("errors", [])))

    summary_rows = [
        {"field": "tenancy_name", "value": (report.get("tenancy") or {}).get("name", "Unknown")},
        {"field": "generated_at", "value": report.get("generated_at")},
        {"field": "profile_name", "value": (report.get("config") or {}).get("profile_name")},
        {"field": "config_path", "value": (report.get("config") or {}).get("config_path")},
        {"field": "resource_count", "value": (report.get("summary") or {}).get("resource_count", 0)},
        {"field": "region_count", "value": len(report.get("regions", []))},
        {"field": "compartment_count", "value": len(report.get("compartments", []))},
        {"field": "error_count", "value": len(report.get("errors", []))},
        {"field": "operation_log_count", "value": len(report.get("operation_logs", []))},
        {"field": "limit_count", "value": (report.get("limits_summary") or {}).get("limit_count", 0)},
        {"field": "limit_region_count", "value": len((report.get("limits_summary") or {}).get("regions", {}))},
        {"field": "collection_mode", "value": (report.get("collection_options") or {}).get("collection_mode")},
        {"field": "parallelism", "value": (report.get("collection_options") or {}).get("parallelism")},
        {
            "field": "deep_service_parallelism",
            "value": (report.get("collection_options") or {}).get("deep_service_parallelism"),
        },
    ]
    summary_frame = pd.DataFrame(summary_rows)

    workbook_sheets = [
        ("Summary", summary_frame),
        ("Resources", resource_frame),
        ("Limits", limits_frame),
        ("Compartments", compartments_frame),
        ("Regions", regions_frame),
        ("Errors", errors_frame),
        ("Activity", operation_frame),
    ]

    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        for sheet_name, frame in workbook_sheets:
            export_frame = frame if not frame.empty else pd.DataFrame([{"message": f"No {sheet_name.lower()} available"}])
            export_frame.to_excel(writer, index=False, sheet_name=_excel_sheet_name(sheet_name))
    return buffer.getvalue(), None


def _build_report_pdf_bytes(report: dict[str, Any], frame: pd.DataFrame, title: str) -> tuple[bytes | None, str | None]:
    """Build a compact PDF summary of the current resource report."""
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
    elements.append(Paragraph(f"Deep service workers: {collection_options.get('deep_service_parallelism', '-')}", styles["Normal"]))
    elements.append(Paragraph(f"Mode: {collection_options.get('collection_mode', '-')}", styles["Normal"]))
    elements.append(Paragraph(f"Resources in export: {len(export_frame.index)}", styles["Normal"]))
    elements.append(Paragraph(f"Total resources in report: {summary.get('resource_count', 0)}", styles["Normal"]))
    elements.append(Spacer(1, 12))

    preview_columns = ["service", "resource_type", "name", "region", "compartment_name", "state", "age"]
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


@st.cache_data(show_spinner=False)
def _build_resource_detail_pdf_bytes(resource: dict[str, Any], title: str) -> tuple[bytes | None, str | None]:
    """Build a PDF document for a single resource detail view."""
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
        "age",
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


def _build_limits_pdf_bytes(report: dict[str, Any], frame: pd.DataFrame, title: str) -> tuple[bytes | None, str | None]:
    """Build a compact PDF summary for displayed service limits."""
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import letter
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    except ImportError:
        return None, "Install `reportlab` to enable PDF export."

    export_frame = _limits_export_frame(frame)
    buffer = BytesIO()
    document = SimpleDocTemplate(buffer, pagesize=letter, leftMargin=32, rightMargin=32, topMargin=32, bottomMargin=32)
    styles = getSampleStyleSheet()
    elements: list[Any] = []

    elements.append(Paragraph(title, styles["Title"]))
    elements.append(Spacer(1, 12))
    elements.append(Paragraph(f"Generated: {report.get('generated_at') or 'In progress'}", styles["Normal"]))
    elements.append(
        Paragraph(f"Limits in export: {len(export_frame.index)}", styles["Normal"])
    )
    elements.append(Spacer(1, 12))

    preview_columns = ["region", "service_label", "limit_name", "scope_type", "allotted", "used", "available"]
    available_columns = [column for column in preview_columns if column in export_frame.columns]
    preview = export_frame[available_columns].head(40)
    table_rows = [available_columns] + preview.astype(str).values.tolist() if available_columns else [["No limit rows available"]]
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
    elements.append(Paragraph("Service limits preview", styles["Heading2"]))
    elements.append(table)

    document.build(elements)
    return buffer.getvalue(), None


def _build_limit_detail_pdf_bytes(limit_row: dict[str, Any], title: str) -> tuple[bytes | None, str | None]:
    """Build a PDF document for a single service-limit detail view."""
    try:
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
    except ImportError:
        return None, "Install `reportlab` to enable PDF export."

    buffer = BytesIO()
    document = SimpleDocTemplate(buffer, leftMargin=32, rightMargin=32, topMargin=32, bottomMargin=32)
    styles = getSampleStyleSheet()
    elements: list[Any] = [Paragraph(title, styles["Title"]), Spacer(1, 12)]

    normalized = _json_ready(limit_row)
    for key in (
        "region",
        "service_label",
        "service_name",
        "limit_name",
        "scope_type",
        "availability_domain",
        "allotted",
        "used",
        "available",
        "effective_quota_value",
        "availability_status",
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
    """Normalize report resources into a searchable dataframe."""
    resources = report.get("resources", [])
    frame = pd.DataFrame(resources, columns=RESOURCE_COLUMNS)
    if frame.empty:
        frame["_search_blob"] = pd.Series(dtype="string")
        return frame

    frame["state"] = frame["state"].fillna("Unknown")
    frame["time_created"] = frame["time_created"].fillna("")
    frame["age"] = frame.apply(lambda row: _resource_age_label(row.get("state"), row.get("time_created")), axis=1)
    frame["_search_blob"] = (
        frame[["service", "resource_type", "region", "compartment_name", "name", "ocid", "state", "age"]]
        .astype(str)
        .agg(" ".join, axis=1)
        .str.lower()
    )
    return frame


def _limit_frame(report: dict[str, Any]) -> pd.DataFrame:
    """Normalize service limits into a searchable dataframe."""
    limits = report.get("limits", [])
    frame = pd.DataFrame(limits, columns=LIMIT_COLUMNS)
    if frame.empty:
        frame["_search_blob"] = pd.Series(dtype="string")
        return frame

    for column in ("service_name", "service_label", "limit_name", "scope_type", "availability_domain", "availability_status"):
        frame[column] = frame[column].fillna("")
    frame["region"] = frame["region"].fillna("")
    for column in ("allotted", "used", "available", "effective_quota_value"):
        frame[column] = frame[column].fillna("")
    frame["_search_blob"] = (
        frame[
            [
                "region",
                "service_name",
                "service_label",
                "limit_name",
                "scope_type",
                "availability_domain",
                "availability_status",
                "allotted",
                "used",
                "available",
            ]
        ]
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
    """Parse an ISO timestamp into a timezone-aware datetime when possible."""
    if not timestamp:
        return None
    normalized = timestamp.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed


def _is_active_resource_state(state: str | None) -> bool:
    """Return whether a resource state should surface an aging value."""
    normalized = (state or "").strip().upper().replace(" ", "_")
    return normalized in ACTIVE_RESOURCE_STATES


def _format_resource_age(timestamp: str | None) -> str:
    """Convert a creation timestamp into a compact age string."""
    created_at = _parse_time(timestamp)
    if created_at is None:
        return ""

    age_seconds = max(int((datetime.now(timezone.utc) - created_at.astimezone(timezone.utc)).total_seconds()), 0)
    days, remainder = divmod(age_seconds, 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes, _ = divmod(remainder, 60)

    if days:
        return f"{days}d {hours}h"
    if hours:
        return f"{hours}h {minutes}m"
    if minutes:
        return f"{minutes}m"
    return "<1m"


def _resource_age_label(state: str | None, timestamp: str | None) -> str:
    """Return an aging label only for resources that appear active."""
    if not _is_active_resource_state(state):
        return ""
    return _format_resource_age(timestamp)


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
        f"{metadata['resource_count']} resources | {metadata['collection_mode']} | "
        f"r={metadata['parallelism']} | d={metadata.get('deep_service_parallelism', 1)}"
    )


def _load_snapshot_report(snapshot_id: str | None) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    wrapper = load_saved_collection(snapshot_id)
    if wrapper is None:
        return None, None
    return wrapper.get("report"), wrapper


def _show_run_status(job: dict[str, Any] | None, report_mode: str, report: dict[str, Any] | None) -> None:
    if job is None:
        snapshot_parallelism = (report or {}).get("collection_options", {}).get("parallelism", "-")
        snapshot_deep_parallelism = (report or {}).get("collection_options", {}).get("deep_service_parallelism", "-")
        snapshot_mode = (report or {}).get("collection_options", {}).get("collection_mode", "-")
        st.markdown(
            f"""
            <section class="run-shell">
                <strong>No active refresh.</strong><br/>
                <strong>Displayed data:</strong> {report_mode}<br/>
                <strong>Snapshot parallelism:</strong> {snapshot_parallelism}<br/>
                <strong>Deep service workers:</strong> {snapshot_deep_parallelism}<br/>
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

    metrics = st.columns(8)
    metrics[0].metric("Elapsed", _format_elapsed(job.get("started_at"), job.get("finished_at")))
    metrics[1].metric("Parallelism", str(job.get("parallelism", 1)))
    metrics[2].metric("Deep workers", str(job.get("deep_service_parallelism", 1)))
    metrics[3].metric("Mode", str(job.get("collection_mode", "search")))
    metrics[4].metric(
        "SDK calls",
        f"{completed:,}",
        delta=(f"of {estimated_total:,}" if estimated_total else None),
    )
    metrics[5].metric("Regions", f"{job.get('regions_completed', 0)}/{job.get('regions_total', 0)}")
    metrics[6].metric("Resources", f"{job.get('resource_count', 0):,}")
    metrics[7].metric("Live errors", f"{len(job.get('live_errors', [])):,}")

    if estimated_total:
        st.progress(progress, text=f"Estimated SDK call progress: {completed}/{estimated_total}")
    elif job["status"] in {"queued", "running"}:
        st.info("Discovery is still estimating the full sweep size.")

    st.caption(
        "The explorer uses the OCI Python SDK. Parallelism controls how many regions are collected at the same time. "
        "Saved collections are retained on disk, up to the latest 5 snapshots."
    )


def _show_overview(report: dict[str, Any], filtered: pd.DataFrame, all_resources: pd.DataFrame) -> None:
    summary = report.get("summary", {})
    total_resources = len(all_resources.index)
    filtered_resources = len(filtered.index)
    total_regions = len(report.get("regions", []))
    total_compartments = len(report.get("compartments", []))
    parallelism = report.get("collection_options", {}).get("parallelism", "-")
    deep_service_parallelism = report.get("collection_options", {}).get("deep_service_parallelism", "-")
    collection_mode = report.get("collection_options", {}).get("collection_mode", "-")

    metrics = st.columns(7)
    metrics[0].metric("Visible resources", f"{filtered_resources:,}", delta=f"of {total_resources:,}")
    metrics[1].metric("Regions", total_regions)
    metrics[2].metric("Compartments", total_compartments)
    metrics[3].metric("Collection errors", len(report.get("errors", [])))
    metrics[4].metric("Parallelism", str(parallelism))
    metrics[5].metric("Deep workers", str(deep_service_parallelism))
    metrics[6].metric("Mode", str(collection_mode))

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
            width="stretch",
            hide_index=True,
        )
    else:
        st.info("No service data is available in this report.")

def _show_resources(filtered: pd.DataFrame, all_resources: pd.DataFrame, report: dict[str, Any]) -> None:
    """Render the resource browser with exports, active aging, and modal detail views."""
    if filtered.empty:
        st.info("No resources found for the current search and filters.")
        return

    browser_frame = (
        filtered.sort_values(by=["resource_type", "name", "region", "compartment_name"])
        .drop(columns=["_search_blob"], errors="ignore")
        .reset_index(drop=True)
    )
    display_frame = browser_frame[
        ["service", "resource_type", "name", "compartment_name", "region", "state", "age", "time_created", "ocid"]
    ].copy()

    toolbar = st.columns([1.4, 1, 1, 1])
    toolbar[0].caption(f"Showing {len(filtered.index):,} filtered resources from {len(all_resources.index):,} total.")
    with toolbar[1]:
        filtered_excel_bytes, filtered_excel_error = _build_excel_bytes(filtered, "Filtered Resources")
        if filtered_excel_bytes is not None:
            st.download_button(
                "Download filtered Excel",
                data=filtered_excel_bytes,
                file_name="oci-tenancy-filtered-report.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                width="stretch",
            )
        else:
            st.caption(filtered_excel_error)
    with toolbar[2]:
        pdf_report = {
            "tenancy": {"name": (report.get("tenancy") or {}).get("name", "Filtered export")},
            "generated_at": report.get("generated_at"),
            "config": report.get("config") or {"profile_name": "Filtered view"},
            "summary": report.get("summary") or {"resource_count": len(all_resources.index)},
            "collection_options": report.get("collection_options") or {},
        }
        filtered_pdf_bytes, filtered_pdf_error = _build_report_pdf_bytes(pdf_report, filtered, "OCI Filtered Resource Export")
        if filtered_pdf_bytes is not None:
            st.download_button(
                "Download filtered PDF",
                data=filtered_pdf_bytes,
                file_name="oci-tenancy-filtered-report.pdf",
                mime="application/pdf",
                width="stretch",
            )
        else:
            st.caption(filtered_pdf_error)
    with toolbar[3]:
        all_excel_bytes, all_excel_error = _build_excel_bytes(all_resources, "All Resources")
        if all_excel_bytes is not None:
            st.download_button(
                "Download all Excel",
                data=all_excel_bytes,
                file_name="oci-tenancy-all-resources.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                width="stretch",
            )
        else:
            st.caption(all_excel_error)

    browser_frame = _sort_resource_frame(browser_frame)

    browser_controls = st.columns([1, 1, 2])
    with browser_controls[0]:
        page_size = st.selectbox("Rows per page", options=[10, 20, 50], index=1, key="resource_page_size")
    total_pages = max(1, math.ceil(len(browser_frame.index) / page_size))
    current_page = min(int(st.session_state.get("resource_page", 1)), total_pages)
    with browser_controls[1]:
        current_page = st.number_input("Page", min_value=1, max_value=total_pages, value=current_page, step=1)
    st.session_state["resource_page"] = int(current_page)
    browser_controls[2].markdown(
        """
        <div class="section-heading">Resource browser</div>
        <div class="section-caption">
            Use the eye action in each row to open a full popup with overview, JSON, and per-resource exports.
            Click a column header to sort. Aging is shown only for resources whose lifecycle state appears active.
        </div>
        """,
        unsafe_allow_html=True,
    )

    page_start = (int(current_page) - 1) * page_size
    page_end = min(page_start + page_size, len(browser_frame.index))
    page_frame = browser_frame.iloc[page_start:page_end].reset_index(drop=True)
    st.caption(f"Rows {page_start + 1}-{page_end} of {len(browser_frame.index):,}")

    with st.container(border=True):
        header_cols = st.columns([0.42, 0.95, 1.15, 1.45, 1.35, 0.85, 0.8, 0.8, 1.0, 1.75], gap="small")
        header_cols[0].markdown("<div class='resource-header-label'>View</div>", unsafe_allow_html=True)
        sortable_headers = [
            ("service", "Service"),
            ("resource_type", "Type"),
            ("name", "Name"),
            ("compartment_name", "Compartment"),
            ("region", "Region"),
            ("state", "State"),
            ("age", "Age"),
            ("time_created", "Created"),
            ("ocid", "OCID"),
        ]
        for index, (column_name, label) in enumerate(sortable_headers, start=1):
            if header_cols[index].button(
                _resource_sort_label(label, column_name),
                key=f"resource_sort_{column_name}",
                width="stretch",
                type="secondary",
            ):
                _toggle_resource_sort(column_name)
                st.rerun()
        st.markdown("<div class='resource-table-divider'></div>", unsafe_allow_html=True)

        for row_index, resource_row in page_frame.iterrows():
            resource_payload = resource_row.to_dict()
            row_cols = st.columns([0.42, 0.95, 1.15, 1.45, 1.35, 0.85, 0.8, 0.8, 1.0, 1.75], gap="small")
            with row_cols[0]:
                if st.button(
                    "",
                    icon=":material/visibility:",
                    key=f"resource_view_{current_page}_{page_size}_{row_index}_{resource_payload.get('ocid', 'resource')}",
                    help="Open resource details",
                    width="content",
                    type="secondary",
                ):
                    _queue_resource_dialog(resource_payload, size="expanded")
            row_cols[1].markdown(_resource_cell_markup(resource_payload.get("service"), limit=16), unsafe_allow_html=True)
            row_cols[2].markdown(_resource_cell_markup(resource_payload.get("resource_type"), limit=24), unsafe_allow_html=True)
            row_cols[3].markdown(_resource_cell_markup(resource_payload.get("name"), limit=28), unsafe_allow_html=True)
            row_cols[4].markdown(
                _resource_cell_markup(resource_payload.get("compartment_name"), limit=24),
                unsafe_allow_html=True,
            )
            row_cols[5].markdown(_resource_cell_markup(resource_payload.get("region"), limit=14), unsafe_allow_html=True)
            row_cols[6].markdown(_resource_cell_markup(resource_payload.get("state"), limit=14), unsafe_allow_html=True)
            row_cols[7].markdown(
                _resource_cell_markup(resource_payload.get("age"), limit=10, muted=not bool(resource_payload.get("age"))),
                unsafe_allow_html=True,
            )
            row_cols[8].markdown(_resource_cell_markup(resource_payload.get("time_created"), limit=19), unsafe_allow_html=True)
            with row_cols[9]:
                _copyable_text_widget(
                    resource_payload.get("ocid"),
                    key=f"resource-ocid-{current_page}-{page_size}-{row_index}",
                    limit=40,
                )
            st.markdown("<div class='resource-table-divider'></div>", unsafe_allow_html=True)

    _show_queued_resource_dialog()


def _show_limits(report: dict[str, Any], limits_frame: pd.DataFrame) -> None:
    """Render the service-limits browser with search, sorting, exports, and popup details."""
    if limits_frame.empty:
        st.info("No OCI service limits were collected for this report.")
        return

    search_cols = st.columns(2)
    service_search = search_cols[0].text_input(
        "Search service",
        placeholder="Compute, Networking, Database",
        key="limits_service_search_text",
    )
    limit_search = search_cols[1].text_input(
        "Search limit name",
        placeholder="vm-standard, public-ips, load-balancers",
        key="limits_limit_search_text",
    )
    browser_frame = limits_frame
    if service_search:
        browser_frame = browser_frame[
            _contains_filter(browser_frame["service_label"], service_search)
            | _contains_filter(browser_frame["service_name"], service_search)
        ]
    if limit_search:
        browser_frame = browser_frame[
            _contains_filter(browser_frame["limit_name"], limit_search)
        ]
    browser_frame = _sort_limit_frame(browser_frame)
    if browser_frame.empty:
        st.info("No service limits match the current service or limit search.")
        return

    toolbar = st.columns([1.4, 1, 1, 1])
    toolbar[0].caption(f"Showing {len(browser_frame.index):,} limits from {len(limits_frame.index):,} collected rows.")
    with toolbar[1]:
        filtered_excel_bytes, filtered_excel_error = _build_excel_bytes(browser_frame, "Filtered Limits")
        if filtered_excel_bytes is not None:
            st.download_button(
                "Download filtered Excel",
                data=filtered_excel_bytes,
                file_name="oci-tenancy-filtered-limits.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                width="stretch",
                key="limits_filtered_excel",
            )
        else:
            st.caption(filtered_excel_error)
    with toolbar[2]:
        filtered_pdf_bytes, filtered_pdf_error = _build_limits_pdf_bytes(report, browser_frame, "OCI Filtered Limits Export")
        if filtered_pdf_bytes is not None:
            st.download_button(
                "Download filtered PDF",
                data=filtered_pdf_bytes,
                file_name="oci-tenancy-filtered-limits.pdf",
                mime="application/pdf",
                width="stretch",
                key="limits_filtered_pdf",
            )
        else:
            st.caption(filtered_pdf_error)
    with toolbar[3]:
        all_excel_bytes, all_excel_error = _build_excel_bytes(limits_frame, "All Limits")
        if all_excel_bytes is not None:
            st.download_button(
                "Download all Excel",
                data=all_excel_bytes,
                file_name="oci-tenancy-all-limits.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                width="stretch",
                key="limits_all_excel",
            )
        else:
            st.caption(all_excel_error)

    limit_summary = report.get("limits_summary") or {}
    summary_cols = st.columns(4)
    summary_cols[0].metric("Visible limits", f"{len(browser_frame.index):,}", delta=f"of {len(limits_frame.index):,}")
    summary_cols[1].metric("Regions", len(limit_summary.get("regions", {})))
    summary_cols[2].metric("Supported availability", limit_summary.get("availability_statuses", {}).get("Available", 0))
    summary_cols[3].metric("Unsupported availability", limit_summary.get("availability_statuses", {}).get("Availability unsupported", 0))

    browser_controls = st.columns([1, 1, 2])
    with browser_controls[0]:
        page_size = st.selectbox("Rows per page", options=[10, 20, 50], index=1, key="limit_page_size")
    total_pages = max(1, math.ceil(len(browser_frame.index) / page_size))
    current_page = min(int(st.session_state.get("limit_page", 1)), total_pages)
    with browser_controls[1]:
        current_page = st.number_input("Page", min_value=1, max_value=total_pages, value=current_page, step=1, key="limit_page_input")
    st.session_state["limit_page"] = int(current_page)
    browser_controls[2].markdown(
        """
        <div class="section-heading">Service limits</div>
        <div class="section-caption">
            Click a column header to sort. Use the eye action to open limit details, raw JSON, and per-row exports.
        </div>
        """,
        unsafe_allow_html=True,
    )

    page_start = (int(current_page) - 1) * page_size
    page_end = min(page_start + page_size, len(browser_frame.index))
    page_frame = browser_frame.iloc[page_start:page_end].reset_index(drop=True)
    st.caption(f"Rows {page_start + 1}-{page_end} of {len(browser_frame.index):,}")

    with st.container(border=True):
        header_cols = st.columns([0.42, 0.9, 1.15, 1.2, 0.9, 1.0, 0.72, 0.72, 0.72, 0.9], gap="small")
        header_cols[0].markdown("<div class='resource-header-label'>View</div>", unsafe_allow_html=True)
        sortable_headers = [
            ("region", "Region"),
            ("service_label", "Service"),
            ("limit_name", "Limit"),
            ("scope_type", "Scope"),
            ("availability_domain", "AD"),
            ("allotted", "Allotted"),
            ("used", "Used"),
            ("available", "Avail"),
            ("availability_status", "Status"),
        ]
        for index, (column_name, label) in enumerate(sortable_headers, start=1):
            if header_cols[index].button(
                _limit_sort_label(label, column_name),
                key=f"limit_sort_{column_name}",
                width="stretch",
                type="secondary",
            ):
                _toggle_limit_sort(column_name)
                st.rerun()
        st.markdown("<div class='resource-table-divider'></div>", unsafe_allow_html=True)

        for row_index, limit_row in page_frame.iterrows():
            limit_payload = limit_row.to_dict()
            row_cols = st.columns([0.42, 0.9, 1.15, 1.2, 0.9, 1.0, 0.72, 0.72, 0.72, 0.9], gap="small")
            with row_cols[0]:
                if st.button(
                    "",
                    icon=":material/visibility:",
                    key=f"limit_view_{current_page}_{page_size}_{row_index}_{limit_payload.get('service_name', 'service')}_{limit_payload.get('limit_name', 'limit')}",
                    help="Open limit details",
                    width="content",
                    type="secondary",
                ):
                    _queue_limit_dialog(limit_payload, size="expanded")
            row_cols[1].markdown(_resource_cell_markup(limit_payload.get("region"), limit=18), unsafe_allow_html=True)
            row_cols[2].markdown(_resource_cell_markup(limit_payload.get("service_label"), limit=22), unsafe_allow_html=True)
            row_cols[3].markdown(_resource_cell_markup(limit_payload.get("limit_name"), limit=28), unsafe_allow_html=True)
            row_cols[4].markdown(_resource_cell_markup(limit_payload.get("scope_type"), limit=14), unsafe_allow_html=True)
            row_cols[5].markdown(_resource_cell_markup(limit_payload.get("availability_domain"), limit=18), unsafe_allow_html=True)
            row_cols[6].markdown(_resource_cell_markup(limit_payload.get("allotted"), limit=14), unsafe_allow_html=True)
            row_cols[7].markdown(_resource_cell_markup(limit_payload.get("used"), limit=14), unsafe_allow_html=True)
            row_cols[8].markdown(_resource_cell_markup(limit_payload.get("available"), limit=14), unsafe_allow_html=True)
            row_cols[9].markdown(_resource_cell_markup(limit_payload.get("availability_status"), limit=18), unsafe_allow_html=True)
            st.markdown("<div class='resource-table-divider'></div>", unsafe_allow_html=True)

    _show_queued_limit_dialog()


def _render_resource_dialog(resource_payload: dict[str, Any], *, expanded: bool) -> None:
    """Render the content shared by the compact and expanded resource dialogs."""
    normalized = _json_ready(resource_payload)
    resource_json = _json_text(normalized)
    resource_frame = pd.DataFrame([normalized])
    detail_title = str(normalized.get("name") or "Unnamed resource")

    header_cols = st.columns([2.6, 0.95, 0.95, 0.8])
    with header_cols[0]:
        st.markdown(f"### {html.escape(detail_title)}")
        st.markdown(
            "<div class='detail-note'>Overview, raw JSON, and per-resource downloads are available from this dialog.</div>",
            unsafe_allow_html=True,
        )
    with header_cols[1]:
        toggle_label = "Minimize" if expanded else "Maximize"
        toggle_icon = ":material/close_fullscreen:" if expanded else ":material/open_in_full:"
        if st.button(toggle_label, icon=toggle_icon, key=f"resource_dialog_toggle_{normalized.get('ocid', 'resource')}"):
            _queue_resource_dialog(normalized, size="compact" if expanded else "expanded")
            st.rerun()
    with header_cols[2]:
        st.download_button(
            "Download JSON",
            data=resource_json,
            file_name="oci-selected-resource.json",
            mime="application/json",
            key=f"dialog_json_header_{normalized.get('ocid', 'resource')}",
            width="stretch",
        )
    with header_cols[3]:
        if st.button("Close", icon=":material/close:", key=f"resource_dialog_close_{normalized.get('ocid', 'resource')}"):
            _clear_resource_dialog()
            st.rerun()

    summary_cols = st.columns(4)
    summary_cols[0].metric("Type", str(normalized.get("resource_type") or "Unknown"))
    summary_cols[1].metric("State", str(normalized.get("state") or "Unknown"))
    summary_cols[2].metric("Region", str(normalized.get("region") or "Unknown"))
    summary_cols[3].metric("Age", str(normalized.get("age") or "-"))

    overview_tab, json_tab = st.tabs(["Overview", "JSON"])
    with overview_tab:
        meta_rows = pd.DataFrame(
            [
                {"field": "Service", "value": normalized.get("service") or "Unknown"},
                {"field": "Compartment", "value": normalized.get("compartment_name") or "Unknown"},
                {"field": "Created", "value": normalized.get("time_created") or "-"},
            ]
        )
        if expanded:
            meta_cols = st.columns([1.1, 1.6])
            with meta_cols[0]:
                st.dataframe(meta_rows, width="stretch", hide_index=True)
                st.caption("OCID")
                _copyable_text_widget(
                    normalized.get("ocid"),
                    key=f"dialog-ocid-expanded-{normalized.get('ocid', 'resource')}",
                    show_full_text=True,
                    height=58,
                )
            details_payload = normalized.get("details") or {}
            with meta_cols[1]:
                if details_payload:
                    detail_rows = [
                        {
                            "field": key,
                            "value": _json_text(value) if isinstance(value, (dict, list, tuple)) else value,
                        }
                        for key, value in details_payload.items()
                    ]
                    st.caption("Additional details")
                    st.dataframe(pd.DataFrame(detail_rows), width="stretch", hide_index=True)
                else:
                    st.info("No additional details are available for this resource.")
        else:
            st.dataframe(meta_rows, width="stretch", hide_index=True)
            st.caption("OCID")
            _copyable_text_widget(
                normalized.get("ocid"),
                key=f"dialog-ocid-compact-{normalized.get('ocid', 'resource')}",
                show_full_text=True,
                height=58,
            )

            details_payload = normalized.get("details") or {}
            if details_payload:
                detail_rows = [
                    {
                        "field": key,
                        "value": _json_text(value) if isinstance(value, (dict, list, tuple)) else value,
                    }
                    for key, value in details_payload.items()
                ]
                st.caption("Additional details")
                st.dataframe(pd.DataFrame(detail_rows), width="stretch", hide_index=True)
    with json_tab:
        st.code(resource_json, language="json")
        st.caption("Use the copy action in the code block toolbar for the raw JSON payload.")

    action_cols = st.columns(3)
    detail_excel_bytes, detail_excel_error = _build_excel_bytes(resource_frame, "Selected Resource")
    detail_pdf_bytes, detail_pdf_error = _build_resource_detail_pdf_bytes(normalized, "OCI Selected Resource Detail")

    with action_cols[0]:
        if detail_excel_bytes is not None:
            st.download_button(
                "Download Excel",
                data=detail_excel_bytes,
                file_name="oci-selected-resource.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key=f"dialog_excel_{normalized.get('ocid', 'resource')}",
                width="stretch",
            )
        else:
            st.caption(detail_excel_error)
    with action_cols[1]:
        if detail_pdf_bytes is not None:
            st.download_button(
                "Download PDF",
                data=detail_pdf_bytes,
                file_name="oci-selected-resource.pdf",
                mime="application/pdf",
                key=f"dialog_pdf_{normalized.get('ocid', 'resource')}",
                width="stretch",
            )
        else:
            st.caption(detail_pdf_error)
    with action_cols[2]:
        st.caption("Use Maximize for a wider detail view.")


@st.dialog("Resource details")
def _show_resource_dialog(resource_payload: dict[str, Any]) -> None:
    """Render the compact resource detail dialog."""
    _render_resource_dialog(resource_payload, expanded=False)


@st.dialog("Resource details", width="large")
def _show_resource_dialog_expanded(resource_payload: dict[str, Any]) -> None:
    """Render the expanded resource detail dialog."""
    _render_resource_dialog(resource_payload, expanded=True)


def _render_limit_dialog(limit_payload: dict[str, Any], *, expanded: bool) -> None:
    """Render the content shared by the compact and expanded limit dialogs."""
    normalized = _json_ready(limit_payload)
    limit_json = _json_text(normalized)
    limit_frame = pd.DataFrame([normalized])
    detail_title = str(normalized.get("limit_name") or "Unnamed limit")

    header_cols = st.columns([2.4, 0.95, 0.95, 0.8])
    with header_cols[0]:
        st.markdown(f"### {html.escape(detail_title)}")
        st.markdown(
            "<div class='detail-note'>Service-limit overview, raw JSON, and per-row downloads are available from this dialog.</div>",
            unsafe_allow_html=True,
        )
    with header_cols[1]:
        toggle_label = "Minimize" if expanded else "Maximize"
        toggle_icon = ":material/close_fullscreen:" if expanded else ":material/open_in_full:"
        if st.button(toggle_label, icon=toggle_icon, key=f"limit_dialog_toggle_{normalized.get('service_name', 'service')}_{normalized.get('limit_name', 'limit')}"):
            _queue_limit_dialog(normalized, size="compact" if expanded else "expanded")
            st.rerun()
    with header_cols[2]:
        st.download_button(
            "Download JSON",
            data=limit_json,
            file_name="oci-service-limit.json",
            mime="application/json",
            key=f"limit_dialog_json_header_{normalized.get('service_name', 'service')}_{normalized.get('limit_name', 'limit')}",
            width="stretch",
        )
    with header_cols[3]:
        if st.button("Close", icon=":material/close:", key=f"limit_dialog_close_{normalized.get('service_name', 'service')}_{normalized.get('limit_name', 'limit')}"):
            _clear_limit_dialog()
            st.rerun()

    summary_cols = st.columns(5)
    summary_cols[0].metric("Allotted", str(normalized.get("allotted") or "-"))
    summary_cols[1].metric("Used", str(normalized.get("used") or "-"))
    summary_cols[2].metric("Available", str(normalized.get("available") or "-"))
    summary_cols[3].metric("Scope", str(normalized.get("scope_type") or "-"))
    summary_cols[4].metric("Status", str(normalized.get("availability_status") or "-"))

    overview_tab, json_tab = st.tabs(["Overview", "JSON"])
    with overview_tab:
        meta_rows = pd.DataFrame(
            [
                {"field": "Region", "value": normalized.get("region") or "Unknown"},
                {"field": "Service", "value": normalized.get("service_label") or normalized.get("service_name") or "Unknown"},
                {"field": "Service key", "value": normalized.get("service_name") or "Unknown"},
                {"field": "Availability domain", "value": normalized.get("availability_domain") or "-"},
                {"field": "Effective quota", "value": normalized.get("effective_quota_value") or "-"},
            ]
        )
        if expanded:
            meta_cols = st.columns([1.0, 1.6])
            with meta_cols[0]:
                st.dataframe(meta_rows, width="stretch", hide_index=True)
            with meta_cols[1]:
                details_payload = normalized.get("details") or {}
                if details_payload:
                    detail_rows = [
                        {
                            "field": key,
                            "value": _json_text(value) if isinstance(value, (dict, list, tuple)) else value,
                        }
                        for key, value in details_payload.items()
                    ]
                    st.caption("Additional details")
                    st.dataframe(pd.DataFrame(detail_rows), width="stretch", hide_index=True)
                else:
                    st.info("No additional details are available for this service limit.")
        else:
            st.dataframe(meta_rows, width="stretch", hide_index=True)
    with json_tab:
        st.code(limit_json, language="json")
        st.caption("Use the copy action in the code block toolbar for the raw JSON payload.")

    action_cols = st.columns(3)
    detail_excel_bytes, detail_excel_error = _build_excel_bytes(limit_frame, "Selected Limit")
    detail_pdf_bytes, detail_pdf_error = _build_limit_detail_pdf_bytes(normalized, "OCI Service Limit Detail")

    with action_cols[0]:
        if detail_excel_bytes is not None:
            st.download_button(
                "Download Excel",
                data=detail_excel_bytes,
                file_name="oci-service-limit.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key=f"limit_dialog_excel_{normalized.get('service_name', 'service')}_{normalized.get('limit_name', 'limit')}",
                width="stretch",
            )
        else:
            st.caption(detail_excel_error)
    with action_cols[1]:
        if detail_pdf_bytes is not None:
            st.download_button(
                "Download PDF",
                data=detail_pdf_bytes,
                file_name="oci-service-limit.pdf",
                mime="application/pdf",
                key=f"limit_dialog_pdf_{normalized.get('service_name', 'service')}_{normalized.get('limit_name', 'limit')}",
                width="stretch",
            )
        else:
            st.caption(detail_pdf_error)
    with action_cols[2]:
        st.caption("Use Maximize for a wider detail view.")


@st.dialog("Service limit")
def _show_limit_dialog(limit_payload: dict[str, Any]) -> None:
    """Render the compact service-limit detail dialog."""
    _render_limit_dialog(limit_payload, expanded=False)


@st.dialog("Service limit", width="large")
def _show_limit_dialog_expanded(limit_payload: dict[str, Any]) -> None:
    """Render the expanded service-limit detail dialog."""
    _render_limit_dialog(limit_payload, expanded=True)


def _show_activity(logs: list[dict[str, Any]]) -> None:
    """Render searchable SDK activity logs together with inspection and exports."""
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
        width="stretch",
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

    export_left, export_right = st.columns(2)
    with export_left:
        st.download_button(
            "Download activity log JSON",
            data=_json_text(logs),
            file_name="oci-tenancy-activity-log.json",
            mime="application/json",
        )
    with export_right:
        excel_bytes, excel_error = _build_excel_bytes(filtered, "Activity Log")
        if excel_bytes is not None:
            st.download_button(
                "Download activity log Excel",
                data=excel_bytes,
                file_name="oci-tenancy-activity-log.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        else:
            st.caption(excel_error)


def _show_errors(report: dict[str, Any] | None, job: dict[str, Any] | None) -> None:
    """Render collection errors and fatal background job failures with detail."""
    errors: list[dict[str, Any]] = []
    if report:
        errors = report.get("errors", [])
    if not errors and job:
        errors = job.get("live_errors", [])

    if job and job.get("status") == "failed":
        st.error("The background collection job failed.")
        if job.get("error_message"):
            st.code(job["error_message"], language="text")
        if job.get("error_details"):
            with st.expander("Job failure details", expanded=True):
                st.json(_json_ready(job["error_details"]))

    if not errors:
        st.success("No collection errors were reported.")
        return

    error_frame = pd.DataFrame(errors)
    st.warning(
        "Some OCI APIs returned errors while collecting the inventory. The report remains usable, but it may be incomplete."
    )
    summary_columns = [
        column
        for column in ["service", "phase", "operation", "region", "compartment", "error_type", "status", "code", "message"]
        if column in error_frame.columns
    ]
    if summary_columns:
        st.dataframe(error_frame[summary_columns], width="stretch", hide_index=True)
    else:
        st.dataframe(error_frame, width="stretch", hide_index=True)

    detail_index = st.selectbox(
        "Inspect error detail",
        options=list(range(len(errors))),
        format_func=lambda idx: (
            f"{errors[idx].get('service', 'Unknown')} | "
            f"{errors[idx].get('region', 'Unknown')} | "
            f"{errors[idx].get('message', 'No message')[:120]}"
        ),
    )
    st.json(_json_ready(errors[detail_index]))


def _show_raw(report: dict[str, Any] | None, job: dict[str, Any] | None, snapshot_wrapper: dict[str, Any] | None) -> None:
    """Show raw report payloads and top-level report export actions."""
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
            excel_bytes, excel_error = _build_report_excel_bytes(report)
            if excel_bytes is not None:
                st.download_button(
                    "Download full report Excel",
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
    """Entry point for the Streamlit application."""
    st.session_state.setdefault("theme_name", "dune-light")
    st.session_state.setdefault("config_path", DEFAULT_OCI_CONFIG_PATH)
    st.session_state.setdefault("profile_name", DEFAULT_OCI_PROFILE)
    st.session_state.setdefault("parallelism", _env_int("OCI_EXPLORER_REGION_PARALLELISM", DEFAULT_PARALLELISM))
    st.session_state.setdefault(
        "deep_service_parallelism",
        _env_int("OCI_EXPLORER_DEEP_SERVICE_PARALLELISM", DEFAULT_DEEP_SERVICE_PARALLELISM),
    )
    st.session_state.setdefault("collection_mode", DEFAULT_COLLECTION_MODE)
    st.session_state.setdefault("authenticated", False)
    st.session_state.setdefault("resource_dialog_size", "expanded")
    st.session_state.setdefault("resource_sort_column", "resource_type")
    st.session_state.setdefault("resource_sort_ascending", True)
    st.session_state.setdefault("limit_dialog_size", "expanded")
    st.session_state.setdefault("limit_sort_column", "service_label")
    st.session_state.setdefault("limit_sort_ascending", True)
    st.session_state.setdefault("live_auto_refresh", False)
    if st.session_state["theme_name"] not in THEMES:
        st.session_state["theme_name"] = "dune-light"

    _inject_styles(st.session_state["theme_name"])
    credentials = get_basic_auth_credentials()
    auth_session = _query_param_value("auth_session")
    ctx = get_script_run_ctx(suppress_warning=True)
    session_id = ctx.session_id if ctx else None
    authenticated_user = verify_auth_session(auth_session, credentials)
    if authenticated_user:
        st.session_state["authenticated"] = True
        st.session_state["authenticated_user"] = authenticated_user
        touch_session(session_id, authenticated_user)
    elif st.session_state.get("authenticated_user") != credentials["username"]:
        st.session_state["authenticated"] = False
        st.session_state["authenticated_user"] = None

    if not st.session_state["authenticated"]:
        remove_session(session_id)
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
        theme_name = st.selectbox(
            "Theme",
            options=list(THEMES.keys()),
            index=list(THEMES.keys()).index(st.session_state["theme_name"]),
            format_func=lambda key: THEMES[key]["label"],
        )
        st.subheader("Session")
        st.caption(f"Signed in as `{html.escape(st.session_state['authenticated_user'])}`")
        st.metric("Active users", f"{active_user_count():,}")
        if st.button("Sign out", width="stretch"):
            remove_session(session_id)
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
        deep_service_parallelism = st.number_input(
            "Deep service workers",
            min_value=1,
            max_value=8,
            step=1,
            value=int(st.session_state["deep_service_parallelism"]),
            help="In deep mode, run service-specific collectors in parallel within each region.",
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
            width="stretch",
            type="primary",
            disabled=active_running,
        )
        refresh_live_view = st.button(
            "Refresh live view",
            width="stretch",
            disabled=not active_running or selected_source != "live",
        )
        if active_running:
            st.info("A background collection is already running.")
        st.checkbox(
            "Auto-refresh live collection",
            key="live_auto_refresh",
            disabled=not active_running or selected_source != "live",
            help="Enable polling only when you want the live page to refresh itself continuously.",
        )

    if theme_name != st.session_state["theme_name"]:
        st.session_state["theme_name"] = theme_name
        st.rerun()

    st.session_state["config_path"] = config_path
    st.session_state["profile_name"] = profile_name
    st.session_state["parallelism"] = int(parallelism)
    st.session_state["deep_service_parallelism"] = int(deep_service_parallelism)
    st.session_state["collection_mode"] = collection_mode

    if start_refresh:
        active_job_id = start_collection_job(
            config_path=config_path,
            profile_name=profile_name,
            parallelism=int(parallelism),
            deep_service_parallelism=int(deep_service_parallelism),
            collection_mode=collection_mode,
        )
        active_job = get_job_snapshot(active_job_id)
        active_running = bool(active_job and active_job["status"] in {"queued", "running"})
        if selected_snapshot_id:
            selected_source = "snapshot"
        else:
            selected_source = "live"

    if refresh_live_view:
        st.rerun()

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

    if active_running and selected_source == "live" and st.session_state.get("live_auto_refresh", True):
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
        f"Deep workers `{report.get('collection_options', {}).get('deep_service_parallelism', '-')}` | "
        f"Limits `{(report.get('limits_summary') or {}).get('limit_count', 0)}` across "
        f"`{len((report.get('limits_summary') or {}).get('regions', {}))}` regions | "
        f"Mode `{report.get('collection_options', {}).get('collection_mode', '-')}`"
        f"{snapshot_note}"
    )

    all_resources = _resource_frame(report)
    filtered = _filter_resource_frame(all_resources)
    all_limits = _limit_frame(report)

    overview_tab, resources_tab, limits_tab, activity_tab, errors_tab, raw_tab = st.tabs(
        ["Overview", "Resources", "Service Limits", "Activity", "Errors", "Raw JSON"]
    )
    with overview_tab:
        _show_overview(report, filtered, all_resources)
    with resources_tab:
        _show_resources(filtered, all_resources, report)
    with limits_tab:
        _show_limits(report, all_limits)
    with activity_tab:
        _show_activity(activity_logs)
    with errors_tab:
        _show_errors(report, active_job)
    with raw_tab:
        _show_raw(report, active_job, snapshot_wrapper)

    st.markdown(
        f"""
        <div class="app-footer">
            Version {__version__} | Creator: GenaiSolutions
        </div>
        """,
        unsafe_allow_html=True,
    )


if __name__ == "__main__":
    main()
