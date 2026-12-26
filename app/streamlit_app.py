import logging

import streamlit as st
from chromadb.errors import ChromaError
from httpx import HTTPError
from langchain_chroma import Chroma
from ollama import RequestError, ResponseError

from tech_trends.llm.answer import generate_answer
from tech_trends.retrieval.retriever import retrieve_context
from tech_trends.storage.chroma import connect

logger = logging.getLogger(__name__)


@st.cache_resource
def load_vector_db() -> Chroma:
    return connect()


st.set_page_config(page_title="Tech Trends RAG", page_icon="🧠", layout="wide")
st.title("🧠 Tech Trends RAG")
st.caption(
    "Ask a question in any language. Answers are in English. Sources retain their original wording."
)

try:
    db = load_vector_db()
except (
    OSError,
    ValueError,
    ChromaError,
    HTTPError,
    RequestError,
    ResponseError,
) as error:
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
        except (
            OSError,
            ValueError,
            ChromaError,
            HTTPError,
            RequestError,
            ResponseError,
        ) as error:
            logger.error("Retrieval failed (%s)", type(error).__name__)
            st.error("Search failed. Check ChromaDB and the Ollama embedding model.")
            st.stop()

    if not docs:
        st.info("No passages found. Check the index or run the rag_pipeline DAG.")
        st.stop()

    with st.spinner("Generating an answer..."):
        try:
            answer = generate_answer(query, context, len(docs))
        except (
            OSError,
            ValueError,
            ChromaError,
            HTTPError,
            RequestError,
            ResponseError,
        ) as error:
            logger.error("Answer generation failed (%s)", type(error).__name__)
            st.error("Could not generate an answer. Check Ollama and the chat model.")
            st.stop()

    st.subheader("Answer")
    st.write(answer)
    st.subheader("Retrieved sources")
    for i, doc in enumerate(docs, start=1):
        with st.expander(f"[{i}] — {doc.metadata.get('source', 'unknown')}"):
            st.text(doc.page_content)
