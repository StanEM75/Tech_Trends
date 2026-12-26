import chromadb
from langchain_chroma import Chroma
from langchain_ollama import OllamaEmbeddings

from tech_trends.storage import settings


def connect() -> Chroma:
    """Connect to the shared server. Never start a second embedded writer."""
    client = chromadb.HttpClient(host=settings.CHROMA_HOST, port=settings.CHROMA_PORT)
    return Chroma(
        client=client,
        collection_name=settings.COLLECTION,
        embedding_function=OllamaEmbeddings(
            model=settings.EMBEDDING_MODEL, base_url=settings.OLLAMA_URL
        ),
    )
