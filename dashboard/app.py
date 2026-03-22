"""
dashboard/app.py — Streamlit dashboard for MotionWatch.

Reads scalar movement scores from SQLite and renders a time-series
visualization.  Auto-refreshes every few seconds.

Run with:
    streamlit run dashboard/app.py

Privacy note: this app only reads numeric scores from the local database.
No camera access, no image data, no network requests.
"""

import json
import os
import sqlite3
import time
from datetime import datetime, timedelta, timezone

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import streamlit.components.v1 as components

# ── Path resolution ────────────────────────────────────────────────────────────
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH       = os.path.join(_ROOT, "data", "movement.db")
SETTINGS_PATH = os.path.join(_ROOT, "data", "settings.json")

REFRESH_SECONDS = 5
WINDOW_HOURS = 2

# ── Settings persistence ───────────────────────────────────────────────────────
_DEFAULTS = {"alerts_enabled": True, "alert_threshold": 2.0, "alert_window": 3}

def _load_settings() -> dict:
    try:
        with open(SETTINGS_PATH) as f:
            return {**_DEFAULTS, **json.load(f)}
    except (FileNotFoundError, json.JSONDecodeError):
        return dict(_DEFAULTS)

def _save_settings() -> None:
    data = {
        "alerts_enabled": st.session_state.alerts_enabled,
        "alert_threshold": st.session_state.alert_threshold,
        "alert_window":    st.session_state.alert_window,
    }
    with open(SETTINGS_PATH, "w") as f:
        json.dump(data, f)

# ── Page config ────────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="MotionWatch",
    page_icon="◎",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ── Session state — load persisted settings on first run ──────────────────────
if "settings_loaded" not in st.session_state:
    saved = _load_settings()
    st.session_state.alerts_enabled  = saved["alerts_enabled"]
    st.session_state.alert_threshold = saved["alert_threshold"]
    st.session_state.alert_window    = saved["alert_window"]
    st.session_state.last_notif_time = None
    st.session_state.notif_dismissed = False
    st.session_state.settings_loaded = True

# ── Design system ──────────────────────────────────────────────────────────────
st.markdown(
    """
<style>
@import url('https://fonts.googleapis.com/css2?family=Rajdhani:wght@400;500;600;700&family=Space+Mono:wght@400;700&display=swap');

/* ── Base ── */
*, *::before, *::after { box-sizing: border-box; }

html, body,
[data-testid="stApp"],
[data-testid="stAppViewContainer"],
[data-testid="stMain"],
section.main { background-color: #07080d !important; }

[data-testid="stAppViewContainer"] {
    background:
        radial-gradient(ellipse 60% 40% at 15% 8%,  rgba(240,192,64,.05) 0%, transparent 60%),
        radial-gradient(ellipse 50% 30% at 85% 92%, rgba(240,120,40,.04) 0%, transparent 60%),
        #07080d !important;
}

/* Hide Streamlit chrome */
#MainMenu, footer, header { visibility: hidden; }
[data-testid="stToolbar"]  { display: none !important; }
[data-testid="stDecoration"] { display: none !important; }

.block-container {
    padding: 2.2rem 2.8rem 3rem !important;
    max-width: 1440px !important;
}

/* ── Typography base ── */
body, p, div, span, label, li {
    font-family: 'Rajdhani', sans-serif !important;
    color: #dce1f0 !important;
}

/* ── Header ── */
.mw-header {
    display: flex;
    align-items: flex-end;
    gap: 1.4rem;
    padding-bottom: 1.4rem;
    border-bottom: 1px solid #151926;
    margin-bottom: 1.8rem;
}
.mw-wordmark {
    font-family: 'Rajdhani', sans-serif;
    font-weight: 700;
    font-size: 3rem;
    letter-spacing: 0.18em;
    color: #f0c040 !important;
    text-transform: uppercase;
    line-height: 1;
}
.mw-wordmark span {
    color: #c8a030 !important;
    font-weight: 400;
}
.mw-descriptor {
    font-family: 'Space Mono', monospace;
    font-size: 0.65rem;
    color: #5a6280 !important;
    letter-spacing: 0.18em;
    text-transform: uppercase;
    padding-bottom: 0.35rem;
}

/* ── Status bar ── */
.mw-status-bar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 2rem;
}
.mw-status-left {
    display: flex;
    align-items: center;
    gap: 0.75rem;
}
.mw-dot {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: #2ecc71;
    box-shadow: 0 0 6px #2ecc71, 0 0 14px rgba(46,204,113,.3);
    animation: blink 2.4s ease-in-out infinite;
    flex-shrink: 0;
}
.mw-dot.offline {
    background: #e74c3c;
    box-shadow: 0 0 6px #e74c3c, 0 0 14px rgba(231,76,60,.3);
    animation: none;
}
@keyframes blink {
    0%, 100% { opacity: 1; }
    50%       { opacity: 0.35; }
}
.mw-status-text {
    font-family: 'Space Mono', monospace !important;
    font-size: 0.63rem !important;
    color: #9199bb !important;
    letter-spacing: 0.12em;
    text-transform: uppercase;
}
.mw-refresh-text {
    font-family: 'Space Mono', monospace !important;
    font-size: 0.63rem !important;
    color: #7880a0 !important;
    letter-spacing: 0.08em;
    text-transform: uppercase;
}

/* ── Metric cards ── */
.mw-cards {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 1px;
    background: #111420;
    border: 1px solid #111420;
    border-radius: 3px;
    overflow: hidden;
    margin-bottom: 2rem;
}
.mw-card {
    background: #0b0d16;
    padding: 1.3rem 1.6rem 1.2rem;
    position: relative;
}
.mw-card::before {
    content: '';
    position: absolute;
    top: 0; left: 0; right: 0;
    height: 2px;
    background: #f0c040;
    opacity: 0.6;
}
.mw-card:first-child::before { opacity: 1; }
.mw-card-label {
    font-family: 'Space Mono', monospace !important;
    font-size: 0.58rem !important;
    color: #9199bb !important;
    text-transform: uppercase;
    letter-spacing: 0.18em;
    margin-bottom: 0.6rem;
}
.mw-card-value {
    font-family: 'Space Mono', monospace !important;
    font-size: 2rem !important;
    font-weight: 700 !important;
    color: #f0c040 !important;
    line-height: 1;
    letter-spacing: -0.02em;
}
.mw-card-value.dim {
    font-size: 1.6rem !important;
    color: #8890a8 !important;
}
.mw-card-sub {
    font-family: 'Space Mono', monospace !important;
    font-size: 0.58rem !important;
    color: #7880a0 !important;
    margin-top: 0.5rem;
    letter-spacing: 0.05em;
}

/* ── Alert controls panel ── */
.mw-controls-panel {
    background: #0b0d16;
    border: 1px solid #151926;
    border-top: 2px solid #1e2433;
    border-radius: 3px;
    padding: 1rem 1.6rem 1.2rem;
    margin-bottom: 1.6rem;
}
.mw-controls-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 0.9rem;
}
.mw-controls-title {
    font-family: 'Space Mono', monospace !important;
    font-size: 0.58rem !important;
    color: #9199bb !important;
    text-transform: uppercase;
    letter-spacing: 0.22em;
}
.mw-controls-status {
    font-family: 'Space Mono', monospace !important;
    font-size: 0.58rem !important;
    letter-spacing: 0.1em;
    text-transform: uppercase;
}
.mw-controls-status.on  { color: #f0c040 !important; }
.mw-controls-status.off { color: #7880a0 !important; }

/* Column divider inside controls */
[data-testid="stColumns"] > div + div {
    border-left: 1px solid #111926;
}

/* Streamlit widget label overrides inside controls */
[data-testid="stToggle"] label p,
[data-testid="stSlider"] label p {
    font-family: 'Space Mono', monospace !important;
    font-size: 0.6rem !important;
    color: #a0a8c4 !important;
    text-transform: uppercase;
    letter-spacing: 0.15em;
}

/* Slider accent colour */
[data-testid="stSlider"] input[type="range"] {
    accent-color: #f0c040;
}
[data-testid="stSlider"] [data-testid="stTickBarMin"],
[data-testid="stSlider"] [data-testid="stTickBarMax"] {
    font-family: 'Space Mono', monospace !important;
    font-size: 0.6rem !important;
    color: #7880a0 !important;
}

/* Toggle accent */
[data-testid="stToggle"] input { accent-color: #f0c040; }

/* ── Chart section ── */
.mw-chart-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 0.7rem;
}
.mw-section-label {
    font-family: 'Space Mono', monospace !important;
    font-size: 0.6rem !important;
    color: #9199bb !important;
    text-transform: uppercase;
    letter-spacing: 0.22em;
}
.mw-window-label {
    font-family: 'Space Mono', monospace !important;
    font-size: 0.58rem !important;
    color: #7880a0 !important;
    letter-spacing: 0.08em;
}

/* ── Empty state ── */
.mw-empty {
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    padding: 6rem 2rem;
    border: 1px dashed #111926;
    border-radius: 3px;
}
.mw-empty-glyph {
    font-size: 2rem;
    color: #2e3548 !important;
    margin-bottom: 1.2rem;
    font-family: 'Space Mono', monospace;
}
.mw-empty-title {
    font-family: 'Space Mono', monospace !important;
    font-size: 0.72rem !important;
    color: #7880a0 !important;
    text-transform: uppercase;
    letter-spacing: 0.2em;
    margin-bottom: 0.6rem;
}
.mw-empty-hint {
    font-family: 'Rajdhani', sans-serif !important;
    font-size: 0.9rem !important;
    color: #353c55 !important;
    letter-spacing: 0.05em;
}

/* ── Alert strip ── */
.mw-alert {
    background: rgba(231,76,60,.08);
    border: 1px solid rgba(231,76,60,.25);
    border-left: 3px solid #e74c3c;
    border-radius: 2px;
    padding: 0.8rem 1.2rem;
    margin-top: 1.2rem;
    font-family: 'Space Mono', monospace;
    font-size: 0.68rem;
    color: #c0665e !important;
    letter-spacing: 0.08em;
    text-transform: uppercase;
}
</style>
""",
    unsafe_allow_html=True,
)


# ── Data loading ───────────────────────────────────────────────────────────────

def load_data(hours: float = WINDOW_HOURS) -> pd.DataFrame:
    """Read recent movement scores from SQLite.  Returns empty DataFrame on any error."""
    if not os.path.exists(DB_PATH):
        return pd.DataFrame(columns=["timestamp", "score"])
    try:
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
        conn = sqlite3.connect(DB_PATH)
        df = pd.read_sql_query(
            "SELECT timestamp, score FROM movement WHERE timestamp >= ? ORDER BY timestamp",
            conn,
            params=(cutoff,),
        )
        conn.close()
        if not df.empty:
            df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
            df["timestamp"] = df["timestamp"].dt.tz_localize(None)
        return df
    except Exception:
        return pd.DataFrame(columns=["timestamp", "score"])


# ── Chart builder ──────────────────────────────────────────────────────────────

def build_chart(df: pd.DataFrame, threshold: float | None = None) -> go.Figure:
    """Oscilloscope-style amber line on dark background."""
    fig = go.Figure()

    fig.add_trace(
        go.Scatter(
            x=df["timestamp"],
            y=df["score"],
            mode="lines",
            line=dict(color="#f0c040", width=1.8, shape="spline", smoothing=0.6),
            fill="tozeroy",
            fillcolor="rgba(240,192,64,0.05)",
            name="Movement",
            hovertemplate=(
                "<span style='font-family:Space Mono;font-size:11px'>"
                "%{x|%H:%M:%S}</span>"
                "<br><b>%{y:.3f}</b><extra></extra>"
            ),
        )
    )

    # Most recent point
    if not df.empty:
        fig.add_trace(
            go.Scatter(
                x=[df["timestamp"].iloc[-1]],
                y=[df["score"].iloc[-1]],
                mode="markers",
                marker=dict(color="#f0c040", size=7, line=dict(color="#07080d", width=1.5)),
                showlegend=False,
                hoverinfo="skip",
            )
        )

    # Threshold line — drawn when alert controls are active
    if threshold is not None:
        fig.add_hline(
            y=threshold,
            line=dict(color="rgba(231,76,60,0.4)", width=1, dash="dot"),
            annotation_text="threshold",
            annotation_position="right",
            annotation=dict(
                font=dict(color="#6a3030", size=8, family="Space Mono"),
                bgcolor="rgba(0,0,0,0)",
                bordercolor="rgba(0,0,0,0)",
            ),
        )

    fig.update_layout(
        paper_bgcolor="#07080d",
        plot_bgcolor="#0a0b14",
        font=dict(family="Space Mono", color="#353c55", size=9),
        margin=dict(l=0, r=0, t=8, b=0),
        height=360,
        hovermode="x unified",
        showlegend=False,
        xaxis=dict(
            gridcolor="#0f1120",
            tickcolor="#151926",
            linecolor="#151926",
            title="",
            tickfont=dict(size=8, color="#353c55"),
            tickformat="%H:%M",
            showspikes=True,
            spikecolor="#353c55",
            spikethickness=1,
            spikedash="dot",
        ),
        yaxis=dict(
            gridcolor="#0f1120",
            tickcolor="#151926",
            linecolor="#151926",
            title="",
            tickfont=dict(size=8, color="#353c55"),
            zeroline=True,
            zerolinecolor="#151926",
            zerolinewidth=1,
            rangemode="tozero",
        ),
        hoverlabel=dict(
            bgcolor="#0d0f1a",
            bordercolor="#2a3050",
            font=dict(family="Space Mono", size=11, color="#f0c040"),
        ),
    )
    return fig


# ── Helpers ────────────────────────────────────────────────────────────────────

def fmt_score(v: float) -> str:
    return f"{v:.3f}"


def fmt_duration(df: pd.DataFrame) -> str:
    if df.empty or len(df) < 2:
        return "—"
    delta = df["timestamp"].iloc[-1] - df["timestamp"].iloc[0]
    total = int(delta.total_seconds())
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h}h {m:02d}m"
    return f"{m}m {s:02d}s"


def fmt_window(minutes: int) -> str:
    return f"{minutes} min" if minutes < 60 else f"{minutes // 60}h {minutes % 60:02d}m"


def is_still(df: pd.DataFrame, threshold: float, window_minutes: int) -> bool:
    """True if every score in the last `window_minutes` minutes is below threshold."""
    if df.empty:
        return False
    cutoff = df["timestamp"].iloc[-1] - pd.Timedelta(minutes=window_minutes)
    recent = df[df["timestamp"] >= cutoff]
    # Require at least half the expected samples to avoid false positives on sparse data
    min_samples = max(5, window_minutes * 60 // 2)
    if len(recent) < min_samples:
        return False
    return bool((recent["score"] < threshold).all())


def fire_browser_notification(window_label: str) -> None:
    """Inject a JS snippet that fires a browser Notification (requires user permission).

    A unique timestamp comment is embedded so Streamlit treats each call as a
    distinct component and doesn't skip re-rendering identical HTML.
    """
    ts = int(time.time() * 1000)
    components.html(
        f"""
<script>
// ts={ts}
(function() {{
    const title = "MotionWatch";
    const body  = "No movement for {window_label} — time to stretch!";
    if (!("Notification" in window)) return;
    if (Notification.permission === "granted") {{
        new Notification(title, {{ body }});
    }} else if (Notification.permission !== "denied") {{
        Notification.requestPermission().then(p => {{
            if (p === "granted") new Notification(title, {{ body }});
        }});
    }}
}})();
</script>
""",
        height=0,
    )


# ── Layout ─────────────────────────────────────────────────────────────────────

df = load_data()
now_str = datetime.now().strftime("%H:%M:%S")

# Header
st.markdown(
    """
<div class="mw-header">
  <div class="mw-wordmark">MOTION<span>WATCH</span></div>
  <div class="mw-descriptor">Desk movement monitor &nbsp;·&nbsp; local &amp; private</div>
</div>
""",
    unsafe_allow_html=True,
)

# Status bar
dot_class = "mw-dot" if not df.empty else "mw-dot offline"
status_text = (
    f"recording &nbsp;·&nbsp; {len(df)} samples in window"
    if not df.empty
    else "no data — start recorder"
)
st.markdown(
    f"""
<div class="mw-status-bar">
  <div class="mw-status-left">
    <div class="{dot_class}"></div>
    <span class="mw-status-text">{status_text}</span>
  </div>
  <span class="mw-refresh-text">refreshes every {REFRESH_SECONDS}s &nbsp;·&nbsp; {now_str}</span>
</div>
""",
    unsafe_allow_html=True,
)

# Metric cards
current  = fmt_score(df["score"].iloc[-1]) if not df.empty else "—"
peak     = fmt_score(df["score"].max())    if not df.empty else "—"
samples  = str(len(df))                    if not df.empty else "0"
duration = fmt_duration(df)

st.markdown(
    f"""
<div class="mw-cards">
  <div class="mw-card">
    <div class="mw-card-label">Current score</div>
    <div class="mw-card-value">{current}</div>
    <div class="mw-card-sub">mean abs. diff</div>
  </div>
  <div class="mw-card">
    <div class="mw-card-label">Peak score</div>
    <div class="mw-card-value">{peak}</div>
    <div class="mw-card-sub">in window</div>
  </div>
  <div class="mw-card">
    <div class="mw-card-label">Samples</div>
    <div class="mw-card-value">{samples}</div>
    <div class="mw-card-sub">last {WINDOW_HOURS}h</div>
  </div>
  <div class="mw-card">
    <div class="mw-card-label">Duration</div>
    <div class="mw-card-value">{duration}</div>
    <div class="mw-card-sub">recording span</div>
  </div>
</div>
""",
    unsafe_allow_html=True,
)

# ── Alert controls ─────────────────────────────────────────────────────────────
alerts_status_class = "on" if st.session_state.alerts_enabled else "off"
alerts_status_text  = "● active" if st.session_state.alerts_enabled else "○ off"

st.markdown(
    f"""
<div class="mw-controls-panel">
  <div class="mw-controls-header">
    <span class="mw-controls-title">Alert settings</span>
    <span class="mw-controls-status {alerts_status_class}">{alerts_status_text}</span>
  </div>
""",
    unsafe_allow_html=True,
)

col_toggle, col_thresh, col_window = st.columns([1, 2, 2])

with col_toggle:
    st.toggle(
        "Notifications",
        key="alerts_enabled",
        on_change=_save_settings,
    )

with col_thresh:
    st.slider(
        "Stillness threshold",
        min_value=0.5,
        max_value=15.0,
        step=0.5,
        key="alert_threshold",
        on_change=_save_settings,
        help="Scores below this value are considered 'no movement'",
        disabled=not st.session_state.alerts_enabled,
    )

with col_window:
    st.slider(
        "Time window (minutes)",
        min_value=1,
        max_value=60,
        step=1,
        key="alert_window",
        on_change=_save_settings,
        help="Alert after this many consecutive minutes below the threshold",
        disabled=not st.session_state.alerts_enabled,
    )

st.markdown("</div>", unsafe_allow_html=True)

# ── Chart ──────────────────────────────────────────────────────────────────────
st.markdown(
    f"""
<div class="mw-chart-header">
  <span class="mw-section-label">Movement score over time</span>
  <span class="mw-window-label">window &nbsp;·&nbsp; {WINDOW_HOURS}h</span>
</div>
""",
    unsafe_allow_html=True,
)

if df.empty:
    st.markdown(
        """
<div class="mw-empty">
  <div class="mw-empty-glyph">◎</div>
  <div class="mw-empty-title">No data yet</div>
  <div class="mw-empty-hint">uv run recorder</div>
</div>
""",
        unsafe_allow_html=True,
    )
else:
    threshold_line = st.session_state.alert_threshold if st.session_state.alerts_enabled else None
    fig = build_chart(df, threshold=threshold_line)
    st.plotly_chart(fig, width="stretch", theme=None)

    # ── Stillness detection & notification ────────────────────────────────────
    still = st.session_state.alerts_enabled and is_still(
        df,
        threshold=st.session_state.alert_threshold,
        window_minutes=st.session_state.alert_window,
    )

    if still:
        window_seconds = st.session_state.alert_window * 60
        last = st.session_state.last_notif_time
        due = last is None or (time.time() - last) >= window_seconds
        if due:
            window_label = fmt_window(st.session_state.alert_window)
            fire_browser_notification(window_label)
            st.session_state.last_notif_time = time.time()
            st.session_state.notif_dismissed = False

        if not st.session_state.notif_dismissed:
            window_label = fmt_window(st.session_state.alert_window)
            col_msg, col_btn = st.columns([10, 1])
            with col_msg:
                st.markdown(
                    f'<div class="mw-alert">⚠ &nbsp; No significant movement for {window_label} — consider taking a break.</div>',
                    unsafe_allow_html=True,
                )
            with col_btn:
                if st.button("✕", key="dismiss_alert", help="Dismiss"):
                    st.session_state.notif_dismissed = True
                    st.rerun()
    else:
        # Movement resumed — reset so next stillness episode starts fresh
        st.session_state.last_notif_time = None
        st.session_state.notif_dismissed = False

# ── Auto-refresh ───────────────────────────────────────────────────────────────
time.sleep(REFRESH_SECONDS)
st.rerun()
