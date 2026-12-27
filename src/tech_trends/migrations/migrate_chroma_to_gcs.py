"""One-time, read-only Chroma export. Run without --publish for a dry run."""

import argparse
import hashlib
import json
import logging
from collections import Counter
from pathlib import Path
from typing import Any

import chromadb
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from google.api_core.exceptions import NotFound, PreconditionFailed

from tech_trends.ingestion.progress import Progress
from tech_trends.storage import gcs, settings

logger = logging.getLogger(__name__)
DIMENSION = 768
BATCH_SIZE = 512
CURRENT = "current.json"
SCHEMA = pa.schema(
    [
        ("embedding_id", pa.string()),
        ("relative_path", pa.string()),
        ("document_hash", pa.string()),
        ("page_number", pa.int32()),
        ("chunk_index", pa.int32()),
        ("text", pa.string()),
        ("embedding", pa.list_(pa.float64(), DIMENSION)),
    ]
)


def document_hashes(paths: set[str], root: Path) -> dict[str, str]:
    """Fail closed if a source differs from the synchronized raw corpus."""
    prefix = settings.GCS_RAW_PREFIX + "/"
    remote = {
        obj.name[len(prefix) :]: (obj.metadata or {}).get("sha256")
        for obj in gcs.get_bucket().list_blobs(prefix=prefix)
    }
    hashes = {}
    root = root.resolve()
    for name in paths:
        path = (root / name).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError("Missing or unsafe source path")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if remote.get(name) != digest:
            raise ValueError("Source differs from the GCS raw inventory")
        hashes[name] = digest
    return hashes


def inventory(collection: chromadb.Collection) -> dict[str, tuple[str, int]]:
    result = collection.get(include=["metadatas"])
    entries = {}
    for key, meta in zip(result["ids"], result["metadatas"], strict=True):
        if (
            not meta
            or set(meta) != {"source", "page"}
            or not isinstance(meta["source"], str)
            or not isinstance(meta["page"], int)
        ):
            raise ValueError("Unsupported Chroma metadata")
        entries[key] = (meta["source"], meta["page"])
    if (
        not entries
        or len(entries) != len(result["ids"])
        or len(entries) != collection.count()
    ):
        raise ValueError("Empty, duplicate or incomplete Chroma inventory")
    return entries


def chunk_position(key: str, source: str, page: int, text: str, count: int) -> int:
    """Recover the original page offset from the ID without re-parsing PDFs."""
    for position in range(count):
        identity = (source, page, position, settings.EMBEDDING_MODEL, text)
        if hashlib.sha256(repr(identity).encode()).hexdigest() == key:
            return position
    raise ValueError("Chunk ID does not match its text, position or model")


def read_batch(
    collection: chromadb.Collection,
    ids: list[str],
    entries: dict[str, tuple[str, int]],
    counts: Counter[tuple[str, int]],
    hashes: dict[str, str],
) -> pa.Table:
    result = collection.get(ids=ids, include=["documents", "embeddings", "metadatas"])
    if sorted(result["ids"]) != ids:
        raise ValueError("Chroma batch changed during migration")
    rows = {}
    for key, text, vector, meta in zip(
        result["ids"],
        result["documents"],
        result["embeddings"],
        result["metadatas"],
        strict=True,
    ):
        source, page = entries[key]
        if not text or meta != {"source": source, "page": page}:
            raise ValueError("Missing text or inconsistent metadata")
        values = np.asarray(vector, dtype=np.float64)
        if (
            values.shape != (DIMENSION,)
            or not np.isfinite(values).all()
            or not np.array_equal(values, vector)
        ):
            raise ValueError("Invalid or lossy embedding")
        position = chunk_position(key, source, page, text, counts[source, page])
        rows[key] = {
            "embedding_id": key,
            "relative_path": source,
            "document_hash": hashes[source],
            "page_number": page,
            "chunk_index": position,
            "text": text,
            "embedding": values,
        }
    return pa.Table.from_pylist([rows[key] for key in ids], schema=SCHEMA)


def encode(table: pa.Table) -> bytes:
    output = pa.BufferOutputStream()
    pq.write_table(table, output, compression="zstd", use_dictionary=False)
    return output.getvalue().to_pybytes()


def verify(data: bytes, table: pa.Table) -> None:
    restored = pq.read_table(pa.BufferReader(data))
    if not table.equals(restored):
        raise ValueError("Parquet data differs from Chroma")


def create_verified(name: str, payload: bytes, content_type: str) -> bytes:
    """Resume immutable uploads and verify the winning generation on conflict."""
    digest = hashlib.sha256(payload).hexdigest()
    try:
        return gcs.read_embedding_object(name, expected_sha256=digest).data
    except NotFound:
        pass
    try:
        gcs.write_embedding_object(
            name, payload, expected_generation=0, content_type=content_type
        )
    except PreconditionFailed:
        logger.info("Object already exists, checking integrity before reuse")
    return gcs.read_embedding_object(name, expected_sha256=digest).data


def migrate(
    collection: chromadb.Collection, *, publish: bool = False
) -> dict[str, Any]:
    if collection.configuration["hnsw"]["space"] != "l2":
        raise ValueError("Expected an L2 collection")
    entries = inventory(collection)
    counts = Counter(entries.values())
    paths = {source for source, _ in counts}
    hashes = document_hashes(paths, settings.DATA_ROOT)
    try:
        current = gcs.read_embedding_object(CURRENT).data
    except NotFound:
        current = None
    ids = sorted(entries)
    progress = Progress("Checking Chroma batches", len(ids))
    parts = []
    for start in range(0, len(ids), BATCH_SIZE):
        batch = ids[start : start + BATCH_SIZE]
        table = read_batch(collection, batch, entries, counts, hashes)
        data = encode(table)
        verify(data, table)
        digest = hashlib.sha256(data).hexdigest()
        name = f"{settings.EMBEDDING_MODEL}/parts/{digest}.parquet"
        if publish:
            if current is None:
                saved = create_verified(name, data, "application/vnd.apache.parquet")
            else:
                saved = gcs.read_embedding_object(name, expected_sha256=digest).data
            verify(saved, table)
        parts.append(
            {"name": name, "sha256": digest, "rows": len(batch), "bytes": len(data)}
        )
        progress.report(start + len(batch))
    manifest = {
        "version": 1,
        "collection": settings.COLLECTION,
        "model": settings.EMBEDDING_MODEL,
        "dimension": DIMENSION,
        "metric": "l2",
        "dtype": "float64",
        "rows": len(ids),
        "documents": len(paths),
        "parts": parts,
    }
    payload = json.dumps(manifest, sort_keys=True).encode()
    if current is not None and current != payload:
        raise ValueError("A different manifest is already published")
    if publish:
        if (
            inventory(collection) != entries
            or document_hashes(paths, settings.DATA_ROOT) != hashes
        ):
            raise ValueError("Source inventory changed before publication")
        if current is None:
            create_verified(CURRENT, payload, "application/json")
        elif gcs.read_embedding_object(CURRENT).data != payload:
            raise ValueError("Manifest changed during verification")
    logger.info(
        "Migration %s: rows=%d documents=%d parts=%d bytes=%d",
        "verified in GCS" if publish else "dry run",
        len(ids),
        len(paths),
        len(parts),
        sum(p["bytes"] for p in parts),
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--publish",
        action="store_true",
        help="Upload, verify and publish the initial manifest",
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    settings.require_cloud_config()
    client = chromadb.HttpClient(host=settings.CHROMA_HOST, port=settings.CHROMA_PORT)
    collection = client.get_collection(settings.COLLECTION, embedding_function=None)
    migrate(collection, publish=args.publish)


if __name__ == "__main__":
    main()
