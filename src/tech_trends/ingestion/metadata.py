"""Load a complete document manifest without transferring article text to BigQuery."""

import logging
import re
from time import monotonic

from google.cloud.bigquery import SchemaField

from tech_trends.storage import settings
from tech_trends.storage.bigquery import merge_records

SCHEMA = [
    SchemaField("relative_path", "STRING", mode="REQUIRED"),
    SchemaField("gcs_uri", "STRING", mode="REQUIRED"),
    SchemaField("content_hash", "STRING", mode="REQUIRED"),
    SchemaField("size_bytes", "INTEGER", mode="REQUIRED"),
    SchemaField("title", "STRING"),
    SchemaField("source_url", "STRING"),
    SchemaField("newsletter_url", "STRING"),
]


def load_metadata(manifest_uri: str) -> None:
    started = monotonic()
    prefix = (
        f"gs://{settings.GCS_BUCKET_NAME}/{settings.GCS_PROCESSED_PREFIX}/manifests/"
    )
    if not re.fullmatch(re.escape(prefix) + r"[a-f0-9]{64}\.jsonl", manifest_uri):
        raise ValueError("Expected a single manifest in the configured bucket")
    merge_records(manifest_uri, "raw_documents", SCHEMA, "relative_path")
    logging.getLogger(__name__).info(
        "Document metadata merged in %.2fs", monotonic() - started
    )
