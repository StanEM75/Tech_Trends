import logging
from pathlib import Path

from google.cloud import storage

from tech_trends.storage import settings

logger = logging.getLogger(__name__)


def get_gcs_client() -> storage.Client:
    """Initialize the Google Cloud Storage client."""
    return storage.Client(project=settings.GCP_PROJECT_ID)


def get_bucket() -> storage.Bucket:
    """Return the configured GCS bucket."""
    client = get_gcs_client()
    return client.bucket(settings.GCS_BUCKET_NAME)


def upload_file(
    local_path: Path,
    destination: str,
) -> str:
    """Upload a file to Google Cloud Storage."""
    bucket = get_bucket()
    blob = bucket.blob(destination)

    blob.upload_from_filename(str(local_path))

    logger.info("File uploaded successfully: %s", destination)

    return f"gs://{bucket.name}/{destination}"


def download_file(
    source: str,
    local_path: Path,
) -> None:
    """Download a file from Google Cloud Storage."""
    bucket = get_bucket()
    blob = bucket.blob(source)

    local_path.parent.mkdir(parents=True, exist_ok=True)

    blob.download_to_filename(str(local_path))

    logger.info("File downloaded successfully: %s", source)


def list_files(prefix: str) -> list[str]:
    """List objects under a GCS prefix."""
    bucket = get_bucket()

    return [
        blob.name
        for blob in bucket.list_blobs(prefix=prefix)
    ]