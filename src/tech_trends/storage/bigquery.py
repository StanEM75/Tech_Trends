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


def load_from_gcs(
    source_uri: str,
    table_id: str,
    schema: list[bigquery.SchemaField],
    *,
    client: bigquery.Client | None = None,
) -> None:
    config = bigquery.LoadJobConfig(
        source_format=bigquery.SourceFormat.NEWLINE_DELIMITED_JSON,
        schema=schema,
        write_disposition=bigquery.WriteDisposition.WRITE_EMPTY,
    )
    (client or get_bigquery_client()).load_table_from_uri(
        source_uri, table_id, job_config=config
    ).result()


def merge_records(
    source_uri: str, table_name: str, schema: list[bigquery.SchemaField], key: str
) -> None:
    client = get_bigquery_client()
    names = [field.name for field in schema]
    if (
        key not in names
        or not all(
            re.fullmatch(r"[a-zA-Z0-9_]+", s)
            for s in [table_name, *names, settings.BQ_RAW_DATASET]
        )
        or not re.fullmatch(r"[a-z0-9-]+", client.project)
    ):
        raise ValueError("Invalid BigQuery identifier")
    target = f"{client.project}.{settings.BQ_RAW_DATASET}.{table_name}"
    stage = f"{target}_stage_{uuid4().hex}"
    temporary = bigquery.Table(stage, schema=schema)
    temporary.expires = datetime.now(timezone.utc) + timedelta(hours=6)
    client.create_table(temporary)
    load_from_gcs(source_uri, stage, schema, client=client)
    client.create_table(bigquery.Table(target, schema=schema), exists_ok=True)
    values = ", ".join(f"S.{name}" for name in names)
    changes = [name for name in names if name != key]
    updates = ", ".join(f"{name} = S.{name}" for name in changes)
    condition = " OR ".join(f"T.{name} IS DISTINCT FROM S.{name}" for name in changes)
    execute_query(
        f"""MERGE `{target}` T USING `{stage}` S ON T.{key} = S.{key}
        WHEN MATCHED AND ({condition}) THEN UPDATE SET {updates}
        WHEN NOT MATCHED THEN INSERT ({", ".join(names)}) VALUES ({values})""",
        client=client,
    )
