"""Streamlit view for the weekly technology ranking."""

import logging

import pandas as pd
import streamlit as st
from google.api_core.exceptions import GoogleAPIError
from google.auth.exceptions import GoogleAuthError

from tech_trends.analytics import technology_trends


@st.cache_data(ttl=900, show_spinner="Loading technology mentions…")
def load_trends() -> pd.DataFrame:
    return technology_trends.read_trends()


def render() -> None:
    st.subheader("Top 20 technologies")
    try:
        data = load_trends()
    except (GoogleAPIError, GoogleAuthError, ValueError, OSError) as exc:
        logging.getLogger(__name__).error("Radar unavailable (%s)", type(exc).__name__)
        st.error(
            "Could not load the radar. Check Google credentials, GCP_PROJECT_ID and the mart_technology_trends table."
        )
        return
    if data.empty:
        st.info("No dated articles are available yet.")
        return
    dates = data["publication_date"]
    first, last = dates.min(), dates.max()
    period, metric = st.columns(2)
    selected = period.date_input(
        "Publication dates",
        (first, last),
        min_value=first,
        max_value=last,
        format="DD/MM/YYYY",
    )
    mode = metric.radio(
        "Weekly trend", ["Mentions", "Share of articles (%)"], horizontal=True
    )
    if len(selected) != 2:
        st.info("Choose an end date to update the ranking.")
        return
    percentage = mode != "Mentions"
    table, total = technology_trends.top_technologies(
        data, *selected, percentage=percentage
    )
    if table.empty:
        st.info("No technology mentions in this period.")
        return
    st.caption(
        f"{total:,} dated articles · Ranked by articles mentioning each technology · Weeks start on Monday"
    )
    st.dataframe(
        table,
        hide_index=True,
        width="stretch",
        height=38 + 35 * len(table),
        column_config={
            "Rank": st.column_config.NumberColumn("#", width="small"),
            "Technology": st.column_config.TextColumn(width="medium"),
            "Mentions": st.column_config.NumberColumn(
                "Articles", format="%d", width="small"
            ),
            "Trend": st.column_config.LineChartColumn(
                "Weekly share (%)" if percentage else "Weekly mentions",
                width="large",
                y_min=0,
                color="#108579",
                help="Weekly counts divided by all articles published that week, including articles without a match."
                if percentage
                else "One mention per article and technology.",
            ),
        },
    )
    st.caption(
        "Each row has its own scale. First and last weeks may be partial. Articles without a publication date are excluded."
    )
