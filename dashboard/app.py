"""
First-Touch Attribution dashboard for the Irvine Apartments project.

Reads the dbt marts straight out of Postgres and visualizes which marketing
channel earns the most first-touch credit, plus how each channel converts.

Run it:
    source .venv/bin/activate
    streamlit run dashboard/app.py
"""

import os
from pathlib import Path

import pandas as pd
import plotly.express as px
import psycopg2
import streamlit as st

# ---------------------------------------------------------------------------
# Connection (defaults match our local Postgres; override via env vars)
# ---------------------------------------------------------------------------
DB = {
    "host": os.environ.get("PGHOST", "localhost"),
    "port": os.environ.get("PGPORT", "5432"),
    "dbname": os.environ.get("PGDATABASE", "irvine_fta"),
    "user": os.environ.get("PGUSER", os.environ.get("USER", "postgres")),
    "password": os.environ.get("PGPASSWORD", ""),
}


# Committed mart snapshots, used when no live Postgres is reachable (e.g. on
# Streamlit Community Cloud, which can't see your localhost database).
DATA_DIR = Path(__file__).parent / "data"


@st.cache_data(ttl=600)
def load_data():
    """Prefer the live dbt marts in Postgres; fall back to committed CSV snapshots."""
    try:
        conn = psycopg2.connect(connect_timeout=3, **DB)
        try:
            channels = pd.read_sql("select * from dbt.fct_fta_channel_report order by journeys desc", conn)
            journeys = pd.read_sql("select * from dbt.fct_fta_journeys", conn)
        finally:
            conn.close()
        return channels, journeys, "Postgres (live dbt marts)"
    except Exception:
        channels = pd.read_csv(DATA_DIR / "fct_fta_channel_report.csv").sort_values("journeys", ascending=False)
        journeys = pd.read_csv(DATA_DIR / "fct_fta_journeys.csv")
        return channels, journeys, "CSV snapshot (committed marts)"


# ---------------------------------------------------------------------------
# Page setup
# ---------------------------------------------------------------------------
st.set_page_config(page_title="Irvine FTA Dashboard", page_icon="🏢", layout="wide")

st.title("🏢 First-Touch Attribution — Irvine Apartments")
st.caption(
    "Which marketing channel *acquires* the journeys that convert? "
    "Built with dbt on Postgres; this dashboard reads the final marts."
)

# Pull the marts (live DB if available, else committed snapshots)
channels, journeys, source = load_data()
st.caption(f"Data source: **{source}**")

# ---------------------------------------------------------------------------
# KPI row
# ---------------------------------------------------------------------------
total_journeys = int(journeys.shape[0])
total_leads = int(journeys["lead_credited"].sum())
total_tours = int(journeys["tour_credited"].sum())
total_leases = int(journeys["lease_signed"].sum())
out_of_window = int(journeys["tour_outside_window"].sum())

c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Journeys", f"{total_journeys}")
c2.metric("Credited leads (≤30d)", f"{total_leads}")
c3.metric("Credited tours (≤60d)", f"{total_tours}")
c4.metric("Leases signed", f"{total_leases}")
c5.metric("Out-of-window tours", f"{out_of_window}", help="Tour inside the journey but past the 60-day credit window")

st.divider()

# ---------------------------------------------------------------------------
# Headline: which channel gets the most first-touch credit?
# ---------------------------------------------------------------------------
left, right = st.columns(2)

with left:
    st.subheader("Which channel earns the most credit?")
    top = channels.iloc[0]
    st.markdown(f"**🏆 {top['fta_channel_group']}** — {int(top['journeys'])} journeys acquired")
    fig = px.bar(
        channels.sort_values("journeys"),
        x="journeys",
        y="fta_channel_group",
        orientation="h",
        text="journeys",
        labels={"journeys": "Journeys acquired", "fta_channel_group": ""},
        color="journeys",
        color_continuous_scale="Blues",
    )
    fig.update_layout(showlegend=False, coloraxis_showscale=False, height=380, margin=dict(l=0, r=0, t=10, b=0))
    st.plotly_chart(fig, use_container_width=True)

with right:
    st.subheader("Credited conversions by channel")
    melted = channels.melt(
        id_vars="fta_channel_group",
        value_vars=["leads_credited", "tours_credited", "leases"],
        var_name="metric",
        value_name="count",
    )
    label = {"leads_credited": "Leads", "tours_credited": "Tours", "leases": "Leases"}
    melted["metric"] = melted["metric"].map(label)
    fig2 = px.bar(
        melted,
        x="fta_channel_group",
        y="count",
        color="metric",
        barmode="group",
        labels={"fta_channel_group": "", "count": "Credited count", "metric": ""},
    )
    fig2.update_layout(height=380, margin=dict(l=0, r=0, t=10, b=0), legend=dict(orientation="h", y=1.1))
    st.plotly_chart(fig2, use_container_width=True)

st.divider()

# ---------------------------------------------------------------------------
# Conversion rates + the raw report table
# ---------------------------------------------------------------------------
left2, right2 = st.columns(2)

with left2:
    st.subheader("Conversion rates by channel")
    rates = channels.melt(
        id_vars="fta_channel_group",
        value_vars=["lead_rate", "tour_rate"],
        var_name="metric",
        value_name="rate",
    )
    rates["metric"] = rates["metric"].map({"lead_rate": "Lead rate", "tour_rate": "Tour rate"})
    fig3 = px.bar(
        rates,
        x="fta_channel_group",
        y="rate",
        color="metric",
        barmode="group",
        labels={"fta_channel_group": "", "rate": "Rate (credited / journeys)", "metric": ""},
    )
    fig3.update_layout(height=360, margin=dict(l=0, r=0, t=10, b=0), legend=dict(orientation="h", y=1.1))
    fig3.update_yaxes(tickformat=".0%")
    st.plotly_chart(fig3, use_container_width=True)

with right2:
    st.subheader("Channel report (the dbt mart)")
    st.dataframe(channels, use_container_width=True, hide_index=True)

st.divider()

# ---------------------------------------------------------------------------
# Journey explorer
# ---------------------------------------------------------------------------
st.subheader("Journey explorer")
pick = st.multiselect(
    "Filter by first-touch channel group",
    options=sorted(journeys["fta_channel_group"].unique()),
    default=[],
)
view = journeys if not pick else journeys[journeys["fta_channel_group"].isin(pick)]
st.caption(f"{view.shape[0]} journeys")
st.dataframe(
    view[
        [
            "journey_id", "user_id", "first_touch_ts", "fta_channel_group",
            "fta_campaign", "n_events", "n_sessions", "lead_credited",
            "tour_credited", "tour_outside_window", "lease_signed",
        ]
    ].sort_values("first_touch_ts"),
    use_container_width=True,
    hide_index=True,
)
