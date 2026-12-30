import hashlib
import logging
from collections.abc import Iterable, Iterator
from pathlib import Path

from chromadb.errors import ChromaError
from docx import Document as WordDocument
from httpx import HTTPError
from langchain_community.document_loaders import PyPDFLoader
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from ollama import RequestError, ResponseError

from tech_trends.ingestion.progress import Progress
from tech_trends.storage import settings
from tech_trends.storage.chroma import connect

logger = logging.getLogger(__name__)


def load_documents(
    root: Path, paths: Iterable[Path] | None = None
) -> Iterator[Document]:
    """Use paths relative to the corpus so host and container share stable IDs."""
    for path in sorted(root.rglob("*") if paths is None else paths):
        if not path.is_file() or path.name.startswith(("~$", ".")):
            continue
        pages: Iterable[Document]
        suffix = path.suffix.lower()
        if suffix == ".pdf":
            pages = PyPDFLoader(str(path)).lazy_load()
        elif suffix == ".txt":
            pages = [Document(page_content=path.read_text(encoding="utf-8"))]
        elif suffix == ".docx":
            word = WordDocument(path)
            lines = [p.text for p in word.paragraphs]
            lines.extend(
                " | ".join(c.text for c in row.cells)
                for table in word.tables
                for row in table.rows
            )
            pages = [Document(page_content="\n".join(lines))]
        else:
            continue
        for page in pages:
            if page.page_content.strip():
                page.metadata = {
                    "source": path.relative_to(root).as_posix(),
                    "page": page.metadata.get("page", 0),
                }
                yield page


def iter_chunks(documents: Iterable[Document]) -> Iterator[tuple[str, int, Document]]:
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=settings.CHUNK_SIZE,
        chunk_overlap=settings.CHUNK_OVERLAP,
        separators=["\n\n", "\n", ".", " ", ""],
    )
    for doc in documents:
        for index, chunk in enumerate(splitter.split_documents([doc])):
            key = (
                doc.metadata["source"],
                doc.metadata["page"],
                index,
                settings.EMBEDDING_MODEL,
                chunk.page_content,
            )
            yield hashlib.sha256(repr(key).encode()).hexdigest(), index, chunk


def build_tech_trends_vector_db() -> dict[str, int | str]:
    """Write new chunks before removing obsolete ones in this dedicated collection."""
    documents = list(load_documents(settings.DATA_ROOT))
    if not documents:
        raise ValueError("No documents found in the configured data directory")
    chunks = {key: chunk for key, _, chunk in iter_chunks(documents)}
    if not chunks:
        raise ValueError("Empty index, keeping previous collection")

    db = connect()
    existing = set(db.get(include=[])["ids"])
    new = sorted(chunks.keys() - existing)
    logger.info(
        "Index plan: documents=%d chunks=%d reused=%d pending=%d",
        len(documents),
        len(chunks),
        len(chunks) - len(new),
        len(new),
    )
    progress = Progress("Embedding chunks", len(new))
    for start in range(0, len(new), settings.EMBEDDING_BATCH_SIZE):
        ids = new[start : start + settings.EMBEDDING_BATCH_SIZE]
        try:
            db.add_documents([chunks[key] for key in ids], ids=ids)
        except (
            OSError,
            ValueError,
            RuntimeError,
            ChromaError,
            HTTPError,
            ResponseError,
            RequestError,
        ) as error:
            logger.error(
                "Embedding batch failed: completed=%d remaining=%d error=%s",
                start,
                len(new) - start,
                type(error).__name__,
            )
            raise RuntimeError(
                "Embedding batch failed. Check Ollama and ChromaDB before resuming."
            ) from None
        progress.report(start + len(ids))
    stale = sorted(existing - chunks.keys())
    for start in range(0, len(stale), 500):
        db.delete(ids=stale[start : start + 500])
    logger.info(
        "Index complete: added=%d removed=%d total=%d",
        len(new),
        len(stale),
        len(chunks),
    )
    return {
        "documents_loaded": len(documents),
        "chunks_created": len(new),
        "chunks_total": len(chunks),
        "chunks_removed": len(stale),
        "collection": settings.COLLECTION,
        "embedding_model": settings.EMBEDDING_MODEL,
    }


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    print(build_tech_trends_vector_db())
