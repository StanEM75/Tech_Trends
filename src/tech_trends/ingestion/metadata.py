"""Enrich synchronized documents for BigQuery without invoking the vector pipeline."""

import argparse
import hashlib
import json
import logging
import re
from datetime import date
from io import BytesIO
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit

from docx import Document
from google.api_core.exceptions import NotFound
from google.cloud.bigquery import Client, SchemaField
from pypdf import PdfReader

from tech_trends.ingestion.progress import Progress
from tech_trends.storage import gcs, settings
from tech_trends.storage.bigquery import (
    execute_query,
    get_bigquery_client,
    merge_documents,
)

logger = logging.getLogger(__name__)
MANIFEST_SCHEMA = [
    SchemaField("relative_path", "STRING", mode="REQUIRED"),
    SchemaField("gcs_uri", "STRING", mode="REQUIRED"),
    SchemaField("content_hash", "STRING", mode="REQUIRED"),
    SchemaField("size_bytes", "INTEGER", mode="REQUIRED"),
    SchemaField("title", "STRING"),
    SchemaField("source_url", "STRING"),
    SchemaField("newsletter_url", "STRING"),
]
SCHEMA = [
    *MANIFEST_SCHEMA,
    SchemaField("document_id", "STRING"),
    SchemaField("document_text", "STRING"),
    SchemaField("publication_date", "DATE"),
    SchemaField("source_domain", "STRING"),
    SchemaField("ingested_at", "TIMESTAMP"),
]


def document_text(data: bytes, suffix: str) -> str | None:
    if suffix == ".txt":
        text = data.decode("utf-8-sig").replace("\r\n", "\n")
        # Strip only the scraper's leading headers, never lines inside the body.
        text = re.sub(r"\ASource: [^\n]+\n\n", "", text)
        text = re.sub(r"\A(?:TLDR: [^\n]+\n)?Title: [^\n]+\n\n", "", text)
    elif suffix == ".pdf":
        text = "\n".join(
            page.extract_text() or "" for page in PdfReader(BytesIO(data)).pages
        )
    elif suffix == ".docx":
        word = Document(BytesIO(data))
        lines = [p.text for p in word.paragraphs]
        lines.extend(
            " | ".join(c.text for c in row.cells)
            for table in word.tables
            for row in table.rows
        )
        text = "\n".join(lines)
    else:
        return None
    return text.strip() or None


def enrich(row: dict, path: Path) -> dict:
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != row["content_hash"]:
        raise ValueError(
            f"Local file differs from synchronized snapshot: {row['relative_path']}"
        )
    url = (row.get("source_url") or "").strip().split("#", 1)[0]
    domain = urlsplit(url).hostname
    key = "url:" + url if domain else "path:" + row["relative_path"]
    issue = row.get("newsletter_url")
    publication = None
    if issue:
        publication = date.fromisoformat(
            urlsplit(issue).path.rstrip("/").split("/")[-1]
        ).isoformat()
    return {
        **row,
        "document_id": hashlib.sha256(key.encode()).hexdigest(),
        "document_text": document_text(data, path.suffix.lower()),
        "publication_date": publication,
        "source_domain": domain.removeprefix("www.") if domain else None,
    }


def build_rows(rows: list[dict], root: Path) -> list[dict]:
    files = {p.relative_to(root).as_posix(): p for p in gcs.eligible_files(root)}
    progress = Progress("Extracting document text", len(rows))
    results = []
    for row in rows:
        path = files.get(row["relative_path"])
        if not path:
            raise ValueError(
                f"Missing or ineligible synchronized document: {row['relative_path']}"
            )
        results.append(enrich(row, path))
        if len(results) % 100 == 0 or len(results) == len(rows):
            progress.report(len(results))
    return results


def sync_rows(rows: list[dict], client: Client) -> None:
    started = monotonic()
    target = f"{client.project}.{settings.BQ_RAW_DATASET}.raw_documents"
    try:
        table = client.get_table(target)
    except NotFound:
        table = None
    pending = rows
    if table is not None and {f.name for f in SCHEMA} <= {f.name for f in table.schema}:
        fields = [f.name for f in MANIFEST_SCHEMA]
        previous = execute_query(
            f"SELECT {', '.join(fields)} FROM `{target}` WHERE document_id IS NOT NULL AND ingested_at IS NOT NULL",
            client=client,
        )
        indexed = {r["relative_path"]: r for r in previous}
        pending = [r for r in rows if indexed.get(r["relative_path"]) != r]
    if pending:
        merge_documents(build_rows(pending, settings.DATA_ROOT), SCHEMA, client=client)
    logger.info(
        "Document ingestion completed in %.2fs: total=%d processed=%d skipped=%d",
        monotonic() - started,
        len(rows),
        len(pending),
        len(rows) - len(pending),
    )


def load_metadata(manifest_uri: str) -> None:
    sync_rows(gcs.read_manifest(manifest_uri), get_bigquery_client())


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Backfill existing raw_documents from matching local files."
    )
    parser.add_argument(
        "--publish",
        action="store_true",
        help="Apply schema changes and merge new or changed documents",
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    client = get_bigquery_client()
    fields = ", ".join(f.name for f in MANIFEST_SCHEMA)
    rows = execute_query(
        f"SELECT {fields} FROM `{client.project}.{settings.BQ_RAW_DATASET}.raw_documents`",
        client=client,
    )
    if not rows or len({r["relative_path"] for r in rows}) != len(rows):
        raise ValueError("Empty or duplicate document inventory")
    if args.publish:
        sync_rows(rows, client)
    else:
        results = build_rows(rows, settings.DATA_ROOT)
        print(
            json.dumps(
                {
                    "documents": len(results),
                    "distinct_ids": len({r["document_id"] for r in results}),
                    "with_text": sum(bool(r["document_text"]) for r in results),
                    "dated": sum(bool(r["publication_date"]) for r in results),
                    "text_bytes": sum(
                        len((r["document_text"] or "").encode()) for r in results
                    ),
                }
            )
        )


if __name__ == "__main__":
    main()
