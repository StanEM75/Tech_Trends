"""Refresh a migrated GCS index with immutable Parquet parts and a single commit point."""

import hashlib
import json
import logging
import re
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from google.api_core.exceptions import NotFound, PreconditionFailed
from langchain_ollama import OllamaEmbeddings

from tech_trends.ingestion.ingest_and_chunk import iter_chunks, load_documents
from tech_trends.ingestion.progress import Progress
from tech_trends.storage import gcs, settings
from tech_trends.storage.vector_format import CURRENT, DIMENSION, SCHEMA, encode

logger = logging.getLogger(__name__)
Row = dict[str, Any]


def inventory(uri: str, expected_count: int) -> dict[str, str]:
    prefix = f"{settings.GCS_PROCESSED_PREFIX}/manifests/"
    match = re.fullmatch(
        re.escape(f"gs://{settings.GCS_BUCKET_NAME}/{prefix}")
        + r"([a-f0-9]{64})\.jsonl",
        uri,
    )
    if not match:
        raise ValueError("Invalid source manifest URI")
    digest = match.group(1)
    data = (
        gcs.get_bucket()
        .blob(f"{prefix}{digest}.jsonl")
        .download_as_bytes(checksum="crc32c")
    )
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Source manifest checksum mismatch")
    rows = [json.loads(line) for line in data.splitlines()]
    sources = {r["relative_path"]: r["content_hash"] for r in rows}
    if not sources or len(sources) != len(rows) or len(rows) != expected_count:
        raise ValueError("Incomplete or duplicate source inventory")
    return sources


def check_files(sources: dict[str, str]) -> None:
    root = settings.DATA_ROOT
    local = {
        p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in gcs.eligible_files(root)
    }
    if local != sources:
        raise ValueError(
            "Local files differ from the synchronized snapshot. Run source sync again."
        )


def read_part(name: str, digest: str | None = None) -> tuple[pa.Table, Row]:
    obj = gcs.read_embedding_object(name, expected_sha256=digest)
    table = pq.read_table(pa.BufferReader(obj.data))
    if (
        not table.schema.equals(SCHEMA)
        or not len(table)
        or any(col.null_count for col in table.columns)
    ):
        raise ValueError("Invalid Parquet schema or missing values")
    for array in table["embedding"].chunks:
        if not np.isfinite(array.values.to_numpy()).all():
            raise ValueError("Invalid vector values")
    return table, {
        "name": name,
        "sha256": obj.sha256,
        "rows": len(table),
        "bytes": len(obj.data),
    }


def load_index(manifest: Row) -> tuple[list[pa.Table], dict[str, str], set[str]]:
    expected = {
        "version": 1,
        "model": settings.EMBEDDING_MODEL,
        "dimension": DIMENSION,
        "metric": "l2",
        "dtype": "float64",
        "collection": settings.COLLECTION,
    }
    if any(manifest.get(k) != v for k, v in expected.items()) or not manifest["parts"]:
        raise ValueError("Incompatible or empty embedding manifest")
    tables = []
    hashes = {}
    ids = set()
    progress = Progress("Verifying GCS index", manifest["rows"])
    for part in manifest["parts"]:
        table, actual = read_part(part["name"], part["sha256"])
        if actual != part:
            raise ValueError("Part metadata mismatch")
        for row in table.select(
            ["embedding_id", "relative_path", "document_hash"]
        ).to_pylist():
            source = row["relative_path"]
            if (
                row["embedding_id"] in ids
                or hashes.setdefault(source, row["document_hash"])
                != row["document_hash"]
            ):
                raise ValueError("Duplicate ID or inconsistent document hash")
            ids.add(row["embedding_id"])
        tables.append(table)
        progress.report(len(ids))
    if len(ids) != manifest["rows"] or len(hashes) != manifest["documents"]:
        raise ValueError("Incomplete embedding index")
    return tables, hashes, ids


def ensure_part(rows: list[Row], *, embed: bool) -> Row:
    """Key new batches by input so retries can reuse completed embeddings."""
    identity = [(r["embedding_id"], r["document_hash"]) for r in rows]
    digest = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
    name = f"{settings.EMBEDDING_MODEL}/parts/batch-{digest}.parquet"
    try:
        table, part = read_part(name)
    except NotFound:
        if embed:
            model = OllamaEmbeddings(
                model=settings.EMBEDDING_MODEL, base_url=settings.OLLAMA_URL
            )
            vectors = np.asarray(
                model.embed_documents([r["text"] for r in rows]), dtype=np.float64
            )
            if (
                vectors.shape != (len(rows), DIMENSION)
                or not np.isfinite(vectors).all()
            ):
                raise ValueError("Ollama returned invalid vectors")
            for row, vector in zip(rows, vectors, strict=True):
                row["embedding"] = vector
        payload = encode(pa.Table.from_pylist(rows, schema=SCHEMA))
        try:
            gcs.write_embedding_object(
                name,
                payload,
                expected_generation=0,
                content_type="application/vnd.apache.parquet",
            )
        except PreconditionFailed:
            logger.info("Checking a concurrently uploaded part")
        table, part = read_part(name, hashlib.sha256(payload).hexdigest())
    columns = SCHEMA.names[:-1]
    if table.select(columns).to_pylist() != [{k: r[k] for k in columns} for r in rows]:
        raise ValueError("Uploaded part does not match the requested chunks")
    if not embed and not table.equals(pa.Table.from_pylist(rows, schema=SCHEMA)):
        raise ValueError("Reused vectors changed")
    return part


def refresh_index(uri: str, expected_count: int) -> dict[str, str | int]:
    current = gcs.read_embedding_object(CURRENT)
    manifest = json.loads(current.data)
    sources = inventory(uri, expected_count)
    check_files(sources)
    tables, previous, existing = load_index(manifest)
    if previous.keys() - sources.keys():
        raise ValueError(
            "Previously indexed documents are missing. Restore the complete corpus before retrying."
        )
    changed = {
        p
        for p, h in sources.items()
        if Path(p).suffix.lower() in {".txt", ".docx", ".pdf"} and previous.get(p) != h
    }
    chunks = {}
    for path in sorted(changed):
        pages = load_documents(settings.DATA_ROOT, [settings.DATA_ROOT / path])
        before = len(chunks)
        for key, index, doc in iter_chunks(pages):
            chunks[key] = {
                "embedding_id": key,
                "relative_path": path,
                "page_number": doc.metadata["page"],
                "chunk_index": index,
                "document_hash": sources[path],
                "text": doc.page_content,
            }
        if len(chunks) == before:
            raise ValueError("An indexable document produced no chunks")
    parts = []
    removed = 0
    for part, table in zip(manifest["parts"], tables, strict=True):
        if not changed.intersection(table["relative_path"].to_pylist()):
            parts.append(part)
            continue
        retained = []
        for row in table.to_pylist():
            path = row["relative_path"]
            if path in changed:
                if row["embedding_id"] not in chunks:
                    removed += 1
                    continue
                row["document_hash"] = sources[path]
            retained.append(row)
        if retained:
            parts.append(ensure_part(retained, embed=False))
    pending = sorted(chunks.keys() - existing)
    progress = Progress("Indexing missing chunks", len(pending))
    size = settings.EMBEDDING_BATCH_SIZE
    for offset in range(0, len(pending), size):
        batch = [chunks[k] for k in pending[offset : offset + size]]
        parts.append(ensure_part(batch, embed=True))
        progress.report(offset + len(batch))
    total = len(existing) - removed + len(pending)
    if not total or total != sum(p["rows"] for p in parts):
        raise ValueError("Refusing to publish an incomplete index")
    updated = {
        **manifest,
        "parts": parts,
        "rows": total,
        "documents": len(previous.keys() | changed),
    }
    check_files(sources)
    if updated != manifest:
        gcs.write_embedding_object(
            CURRENT,
            json.dumps(updated, sort_keys=True).encode(),
            expected_generation=current.generation,
            content_type="application/json",
        )
    elif gcs.read_embedding_object(CURRENT).generation != current.generation:
        raise RuntimeError("The active manifest changed during verification")
    result = {
        "manifest_uri": f"gs://{settings.GCS_BUCKET_NAME}/{settings.GCS_EMBEDDINGS_PREFIX}/{CURRENT}",
        "chunks_created": len(pending),
        "chunks_removed": removed,
        "chunks_reused": len(existing) - removed,
        "chunks_total": total,
    }
    logger.info(
        "GCS refresh completed: created=%d removed=%d reused=%d total=%d",
        len(pending),
        removed,
        len(existing) - removed,
        total,
    )
    return result
