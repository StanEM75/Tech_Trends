"""Synchronize documents and handle versioned embedding objects in GCS."""

import hashlib
import json
import logging
import mimetypes
import re
from dataclasses import dataclass
from pathlib import Path
from time import monotonic

from google.cloud import storage

from tech_trends.ingestion.progress import Progress
from tech_trends.storage import settings

logger = logging.getLogger(__name__)
DOCUMENT_TYPES = {".txt", ".pdf", ".docx", ".jpg", ".jpeg", ".png"}


def get_gcs_client() -> storage.Client:
    settings.require_cloud_config()
    return storage.Client(project=settings.GCP_PROJECT_ID)


def get_bucket() -> storage.Bucket:
    return get_gcs_client().bucket(settings.GCS_BUCKET_NAME)


def download_file(source: str, local_path: Path) -> None:
    local_path.parent.mkdir(parents=True, exist_ok=True)
    get_bucket().blob(source).download_to_filename(str(local_path))


def list_files(prefix: str) -> list[str]:
    return [blob.name for blob in get_bucket().list_blobs(prefix=prefix)]


def _write(
    bucket: storage.Bucket,
    name: str,
    data: bytes,
    digest: str,
    previous: storage.Blob | None,
    content_type: str,
) -> str:
    if previous and (previous.metadata or {}).get("sha256") == digest:
        return "skipped"
    blob = bucket.blob(name)
    blob.metadata = {"sha256": digest}
    blob.upload_from_string(
        data,
        content_type=content_type,
        if_generation_match=int(previous.generation) if previous else 0,
    )
    return "updated" if previous else "uploaded"


def upload_file(local_path: Path, destination: str) -> str:
    bucket = get_bucket()
    data = local_path.read_bytes()
    _write(
        bucket,
        destination,
        data,
        hashlib.sha256(data).hexdigest(),
        bucket.get_blob(destination),
        mimetypes.guess_type(destination)[0] or "application/octet-stream",
    )
    return f"gs://{bucket.name}/{destination}"


def eligible_files(root: Path) -> list[Path]:
    return sorted(
        p
        for p in root.rglob("*")
        if p.suffix.lower() in DOCUMENT_TYPES
        and not any(part.startswith((".", "~")) for part in p.relative_to(root).parts)
        and p.is_file()
        and not p.is_symlink()
        and p.resolve().is_relative_to(root.resolve())
        and p.stem.lower()
        not in {"credentials", "passwords", "secrets", "token", "api_key"}
    )


def upload_directory(root: Path) -> dict[str, str | int]:
    started = monotonic()
    files = eligible_files(root)
    if not files:
        raise ValueError("No eligible documents found")
    bucket = get_bucket()
    prefix = settings.GCS_RAW_PREFIX + "/"
    existing = {b.name: b for b in bucket.list_blobs(prefix=prefix)}
    counts = {"uploaded": 0, "updated": 0, "skipped": 0, "bytes_uploaded": 0}
    rows = []
    progress = Progress("GCS synchronization", len(files))
    for index, path in enumerate(files, 1):
        relative = path.relative_to(root).as_posix()
        name = prefix + relative
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        status = _write(
            bucket,
            name,
            data,
            digest,
            existing.get(name),
            mimetypes.guess_type(name)[0] or "application/octet-stream",
        )
        counts[status] += 1
        if status != "skipped":
            counts["bytes_uploaded"] += len(data)
        headers = {}
        if path.suffix.lower() == ".txt":
            for line in data[:4096].decode("utf-8", errors="replace").splitlines()[:5]:
                key, _, value = line.partition(": ")
                if key in {"Source", "Title", "TLDR"} and value:
                    headers.setdefault(key, value)
        rows.append(
            json.dumps(
                {
                    "relative_path": relative,
                    "gcs_uri": f"gs://{bucket.name}/{name}",
                    "content_hash": digest,
                    "size_bytes": len(data),
                    "title": headers.get("Title", path.stem),
                    "source_url": headers.get("Source"),
                    "newsletter_url": headers.get("TLDR"),
                },
                sort_keys=True,
            )
        )
        if index % 100 == 0 or index == len(files):
            progress.report(index)
    payload = ("\n".join(rows) + "\n").encode()
    digest = hashlib.sha256(payload).hexdigest()
    manifest = f"{settings.GCS_PROCESSED_PREFIX}/manifests/{digest}.jsonl"
    _write(
        bucket,
        manifest,
        payload,
        digest,
        bucket.get_blob(manifest),
        "application/x-ndjson",
    )
    logger.info(
        "GCS synchronization completed in %.2fs: %s", monotonic() - started, counts
    )
    return {
        **counts,
        "documents": len(files),
        "manifest_uri": f"gs://{bucket.name}/{manifest}",
    }


def read_manifest(uri: str) -> list[dict]:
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
        get_bucket()
        .blob(f"{prefix}{digest}.jsonl")
        .download_as_bytes(checksum="crc32c")
    )
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Source manifest checksum mismatch")
    rows = [json.loads(line) for line in data.splitlines()]
    paths = {r["relative_path"] for r in rows}
    if not paths or len(paths) != len(rows):
        raise ValueError("Incomplete or duplicate source inventory")
    return rows


def sync_data_to_gcs() -> dict[str, str | int]:
    return upload_directory(settings.DATA_ROOT)


@dataclass(frozen=True)
class EmbeddingObject:
    """A verified payload and the generation to use for its next update."""

    data: bytes
    generation: int
    sha256: str


def _embedding_key(relative_name: str) -> str:
    if any(part in {"", ".", ".."} for part in relative_name.split("/")) or any(
        char in relative_name for char in "\\:\r\n\x00"
    ):
        raise ValueError("Expected a relative embedding object name")
    return f"{settings.GCS_EMBEDDINGS_PREFIX}/{relative_name}"


def write_embedding_object(
    relative_name: str,
    data: bytes,
    *,
    expected_generation: int,
    content_type: str = "application/octet-stream",
) -> EmbeddingObject:
    """Use zero for creation or the last observed generation for replacement.

    Propagate PreconditionFailed so stale writers must reconcile before retrying.
    """
    key = _embedding_key(relative_name)
    if not data or type(expected_generation) is not int or expected_generation < 0:
        raise ValueError("Expected nonempty data and a nonnegative generation")
    digest = hashlib.sha256(data).hexdigest()
    blob = get_bucket().blob(key)
    blob.metadata = {"sha256": digest}
    blob.upload_from_string(
        data,
        content_type=content_type,
        if_generation_match=expected_generation,
        checksum="crc32c",
    )
    if not blob.generation:
        raise RuntimeError("Embedding upload returned no generation")
    return EmbeddingObject(data, int(blob.generation), digest)


def read_embedding_object(
    relative_name: str, *, expected_sha256: str | None = None
) -> EmbeddingObject:
    """Pin reads to one generation and optionally compare with a manifest digest."""
    key = _embedding_key(relative_name)
    blob = get_bucket().blob(key)
    blob.reload()
    if not blob.generation:
        raise RuntimeError("Embedding object has no generation")
    generation = int(blob.generation)
    digest = (blob.metadata or {}).get("sha256")
    if not digest or (expected_sha256 is not None and digest != expected_sha256):
        raise ValueError("Missing or unexpected embedding object checksum")
    data = blob.download_as_bytes(
        if_generation_match=generation, checksum="crc32c", raw_download=True
    )
    if not data or hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Embedding object integrity check failed")
    return EmbeddingObject(data, generation, digest)
