import logging

import streamlit as st
from chromadb.errors import ChromaError
from httpx import HTTPError
from langchain_chroma import Chroma
from ollama import RequestError, ResponseError

from tech_trends.llm import answer as llm
from tech_trends.retrieval.retriever import retrieve_context
from tech_trends.storage import chroma

logger = logging.getLogger(__name__)
SERVICE_ERRORS = (
    OSError,
    ValueError,
    ChromaError,
    HTTPError,
    RequestError,
    ResponseError,
)


@st.cache_resource
def load_vector_db() -> Chroma:
    return chroma.connect()


def render() -> None:
    st.caption(
        "Ask a question in any language. Answers are in English. Sources retain their original wording."
    )

    try:
        db = load_vector_db()
    except SERVICE_ERRORS as error:
        logger.error("ChromaDB connection failed (%s)", type(error).__name__)
        st.error(
            "Could not connect to ChromaDB. Check that the Astro services are running."
        )
        st.stop()

    query = st.text_input(
        "Question", placeholder="What are the main trends in AI infrastructure?"
    )
    k = st.slider("Number of passages to retrieve", min_value=1, max_value=10, value=3)

    if st.button("Answer") and query.strip():
        with st.spinner("Searching the document collection..."):
            try:
                context, docs = retrieve_context(db, query, k=k)
            except SERVICE_ERRORS as error:
                logger.error("Retrieval failed (%s)", type(error).__name__)
                st.error(
                    "Search failed. Check ChromaDB and the Ollama embedding model."
                )
                st.stop()

        if not docs:
            st.info("No passages found. Check the index or run the rag_pipeline DAG.")
            st.stop()

        with st.spinner("Generating an answer..."):
            try:
                answer = llm.generate_answer(query, context, len(docs))
            except SERVICE_ERRORS as error:
                logger.error("Answer generation failed (%s)", type(error).__name__)
                st.error(
                    "Could not generate an answer. Check Ollama and the chat model."
                )
                st.stop()

        st.subheader("Answer")
        st.text(answer)
        st.subheader("Retrieved sources")
        for i, doc in enumerate(docs, start=1):
            with st.expander(f"[{i}] — {doc.metadata.get('source', 'unknown')}"):
                st.text(doc.page_content)
