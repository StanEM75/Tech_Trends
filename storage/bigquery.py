from google.cloud import bigquery

from tech_trends.storage import settings


def get_bigquery_client() -> bigquery.Client:
    """Initialize the BigQuery client."""
    return bigquery.Client(
        project=settings.GCP_PROJECT_ID,
        location=settings.GCP_REGION,
    )


def execute_query(sql: str) -> list[dict]:
    """Execute a SQL query and return the results."""
    client = get_bigquery_client()

    query_job = client.query(sql)

    return [
        dict(row)
        for row in query_job.result()
    ]


def table_exists(table_id: str) -> bool:
    """Check whether a BigQuery table exists."""
    from google.api_core.exceptions import NotFound

    client = get_bigquery_client()

    try:
        client.get_table(table_id)
        return True
    except NotFound:
        return False


def load_from_gcs(
    source_uri: str,
    table_id: str,
    schema: list[bigquery.SchemaField],
) -> None:
    """Load newline-delimited JSON files from GCS."""
    client = get_bigquery_client()

    job_config = bigquery.LoadJobConfig(
        source_format=bigquery.SourceFormat.NEWLINE_DELIMITED_JSON,
        schema=schema,
        write_disposition=bigquery.WriteDisposition.WRITE_APPEND,
    )

    load_job = client.load_table_from_uri(
        source_uri,
        table_id,
        job_config=job_config,
    )

    load_job.result()