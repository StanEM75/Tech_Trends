def retrieve_context(db, query: str, k: int = 3):
    docs = db.similarity_search(query, k=k)

    context = "\n\n".join(
        [
            f"[Source: {doc.metadata.get('source', 'unknown')}]\n{doc.page_content}"
            for doc in docs
        ]
    )

    return context, docs
