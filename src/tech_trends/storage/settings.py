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
