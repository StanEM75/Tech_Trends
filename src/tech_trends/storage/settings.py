import os
from pathlib import Path

DATA_ROOT = Path(
    os.getenv("TECH_TRENDS_OUTPUT_ROOT", Path(__file__).resolve().parents[3] / "data")
)
CHROMA_HOST = os.getenv("TECH_TRENDS_CHROMA_HOST", "127.0.0.1")
CHROMA_PORT = int(os.getenv("TECH_TRENDS_CHROMA_PORT", "8010"))
COLLECTION = "tech_trends"
OLLAMA_URL = os.getenv("TECH_TRENDS_OLLAMA_URL", "http://127.0.0.1:11434")
EMBEDDING_MODEL = "nomic-embed-text"

LLM_MODEL = "llama3.2"
CHUNK_SIZE = 800
CHUNK_OVERLAP = 150
EMBEDDING_BATCH_SIZE = 64

GCP_PROJECT_ID = os.getenv("GCP_PROJECT_ID", "")
GCP_REGION = os.getenv("GCP_REGION", "europe-west9")
GCS_BUCKET_NAME = os.getenv("GCS_BUCKET_NAME", "")
GCS_RAW_PREFIX = "raw"
GCS_PROCESSED_PREFIX = "processed"
GCS_EMBEDDINGS_PREFIX = "embeddings"
BQ_RAW_DATASET = "tech_trends_raw"
BQ_INTERMEDIATE_DATASET = "tech_trends_intermediate"
BQ_MARTS_DATASET = "tech_trends_marts"


def require_cloud_config() -> None:
    if not all((GCP_PROJECT_ID, GCP_REGION, GCS_BUCKET_NAME)):
        raise ValueError("Configure GCP_PROJECT_ID, GCP_REGION and GCS_BUCKET_NAME")
