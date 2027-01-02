"""Rank dated articles and calculate weekly technology coverage."""

from datetime import date

import pandas as pd
from google.cloud import bigquery

from tech_trends.storage import settings
from tech_trends.storage.bigquery import execute_query


def read_trends() -> pd.DataFrame:
    if not settings.GCP_PROJECT_ID:
        raise ValueError("Missing GCP_PROJECT_ID")
    client = bigquery.Client(
        project=settings.GCP_PROJECT_ID, location=settings.GCP_REGION
    )
    rows = execute_query(
        f"""SELECT publication_date, technology_name, number_of_mentions, total_documents
            FROM `{settings.BQ_MARTS_DATASET}.mart_technology_trends`
            WHERE publication_date IS NOT NULL""",
        client=client,
    )
    return pd.DataFrame(rows)


def top_technologies(
    data: pd.DataFrame, start: date, end: date, *, percentage: bool
) -> tuple[pd.DataFrame, int]:
    daily = data.loc[data["publication_date"].between(start, end)].copy()
    if daily.empty:
        return pd.DataFrame(), 0
    daily["week"] = (
        pd.to_datetime(daily["publication_date"]).dt.to_period("W-SUN").dt.start_time
    )
    volumes = (
        daily.drop_duplicates("publication_date")
        .groupby("week")["total_documents"]
        .sum()
    )
    counts = daily.pivot_table(
        index="technology_name",
        columns="week",
        values="number_of_mentions",
        aggfunc="sum",
        fill_value=0,
    )
    totals = counts.sum(axis=1)
    # Pivot sorts names alphabetically. Preserve that order for ties.
    ranking = totals[totals > 0].sort_values(ascending=False, kind="stable").head(20)
    weekly = counts.loc[ranking.index]
    if percentage:
        weekly = weekly.div(volumes, axis="columns") * 100
    weeks = pd.date_range(volumes.index.min(), volumes.index.max(), freq="W-MON")
    weekly = weekly.reindex(columns=weeks)
    result = pd.DataFrame(
        {
            "Rank": range(1, len(ranking) + 1),
            "Technology": ranking.index,
            "Mentions": ranking.to_numpy(),
            "Trend": [
                [None if pd.isna(x) else round(float(x), 2) for x in row]
                for row in weekly.to_numpy()
            ],
        }
    )
    return result, int(volumes.sum())
