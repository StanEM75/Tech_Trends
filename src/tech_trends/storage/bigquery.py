"""Bound query costs and isolate batch loads by attempt."""

import re
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from google.api_core.exceptions import NotFound
from google.cloud import bigquery

from tech_trends.storage import settings


def get_bigquery_client() -> bigquery.Client:
    settings.require_cloud_config()
    return bigquery.Client(
        project=settings.GCP_PROJECT_ID, location=settings.GCP_REGION
    )


def execute_query(sql: str, *, client: bigquery.Client | None = None) -> list[dict]:
    job = (client or get_bigquery_client()).query(
        sql, job_config=bigquery.QueryJobConfig(maximum_bytes_billed=100_000_000)
    )
    return [dict(row) for row in job.result()]


def table_exists(table_id: str) -> bool:
    try:
        get_bigquery_client().get_table(table_id)
    except NotFound:
        return False
    return True


def merge_documents(
    rows: list[dict], schema: list[bigquery.SchemaField], *, client: bigquery.Client
) -> None:
    """Add nullable fields in place and merge only successfully extracted rows."""
    if not rows:
        return
    target = f"{client.project}.{settings.BQ_RAW_DATASET}.raw_documents"
    if not re.fullmatch(r"[a-z0-9-]+\.[a-zA-Z0-9_]+\.raw_documents", target):
        raise ValueError("Invalid BigQuery identifier")
    stage = f"{target}_stage_{uuid4().hex}"
    columns = [f for f in schema if f.name != "ingested_at"]
    temporary = bigquery.Table(stage, schema=columns)
    temporary.expires = datetime.now(timezone.utc) + timedelta(hours=6)
    client.create_table(temporary)
    config = bigquery.LoadJobConfig(
        schema=columns, write_disposition=bigquery.WriteDisposition.WRITE_EMPTY
    )
    client.load_table_from_json(rows, stage, job_config=config).result()

    client.create_table(bigquery.Table(target, schema=schema), exists_ok=True)
    table = client.get_table(target)
    existing = {field.name for field in table.schema}
    missing = [f for f in schema if f.name not in existing]
    if missing:
        table.schema = [*table.schema, *missing]
        client.update_table(table, ["schema"])

    names = [f.name for f in columns]
    changes = [name for name in names if name != "relative_path"]
    updates = ", ".join(f"{name} = S.{name}" for name in changes)
    condition = " OR ".join(f"T.{name} IS DISTINCT FROM S.{name}" for name in changes)
    values = ", ".join(f"S.{name}" for name in names)
    execute_query(
        f"""MERGE `{target}` T USING `{stage}` S ON T.relative_path = S.relative_path
        WHEN MATCHED AND (T.ingested_at IS NULL OR {condition})
        THEN UPDATE SET {updates}, ingested_at = CURRENT_TIMESTAMP()
        WHEN NOT MATCHED THEN INSERT ({", ".join(names)}, ingested_at)
        VALUES ({values}, CURRENT_TIMESTAMP())""",
        client=client,
    )
