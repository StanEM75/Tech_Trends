from langchain_chroma import Chroma
from langchain_core.documents import Document


def retrieve_context(db: Chroma, query: str, k: int = 3) -> tuple[str, list[Document]]:
    """Return passages along with the documents displayed by Streamlit."""
    docs = db.similarity_search(query, k=k)

    context = "\n\n".join(
        [
            f"[{i}] Source: {doc.metadata.get('source', 'unknown')}\n{doc.page_content}"
            for i, doc in enumerate(docs, start=1)
        ]
    )

    return context, docs
