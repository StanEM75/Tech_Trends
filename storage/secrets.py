from google.cloud import secretmanager

from tech_trends.storage import settings


def get_secret(secret_id: str) -> str:
    """Retrieve a secret from Google Cloud Secret Manager."""
    client = secretmanager.SecretManagerServiceClient()

    name = (
        f"projects/{settings.GCP_PROJECT_ID}"
        f"/secrets/{secret_id}/versions/latest"
    )

    response = client.access_secret_version(
        request={"name": name}
    )

    return response.payload.data.decode("UTF-8")