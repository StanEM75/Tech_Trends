import streamlit as st
import ollama

from langchain_ollama import OllamaEmbeddings
from langchain_chroma import Chroma

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DB_PATH = PROJECT_ROOT / "chroma_db"

EMBEDDING_MODEL = "nomic-embed-text"
LLM_MODEL = "llama3.2"


@st.cache_resource
def load_vector_db():
    embeddings = OllamaEmbeddings(model=EMBEDDING_MODEL)

    db = Chroma(
        persist_directory=DB_PATH,
        embedding_function=embeddings,
    )

    return db


def retrieve_context(db, query: str, k: int = 3):
    docs = db.similarity_search(query, k=k)

    context = "\n\n".join(
        [f"[Source: {doc.metadata.get('source', 'unknown')}]\n{doc.page_content}" for doc in docs]
    )

    return context, docs


def generate_answer(query: str, context: str):
    prompt = f"""
Tu réponds uniquement à partir du contexte ci-dessous.
Si l'information n'est pas présente, dis-le clairement.

Contexte :
{context}

Question :
{query}
"""

    response = ollama.chat(
        model=LLM_MODEL,
        options={"num_predict": 300},
        messages=[{"role": "user", "content": prompt}],
    )

    return response["message"]["content"]


st.set_page_config(
    page_title="Tech Trends RAG",
    page_icon="🧠",
    layout="wide",
)

st.title("🧠 Tech Trends RAG")
st.caption("Pose une question à ta base documentaire locale.")

db = load_vector_db()

query = st.text_input("Question", placeholder="Ex: What are the main trends in AI infrastructure?")

k = st.slider("Nombre de chunks récupérés", min_value=1, max_value=10, value=3)

if st.button("Répondre") and query:
    with st.spinner("Recherche dans la base vectorielle..."):
        context, docs = retrieve_context(db, query, k=k)

    with st.spinner("Génération de la réponse..."):
        answer = generate_answer(query, context)

    st.subheader("Réponse")
    st.write(answer)

    st.subheader("Sources récupérées")

    for i, doc in enumerate(docs, start=1):
        with st.expander(f"Source {i} — {doc.metadata.get('source', 'unknown')}"):
            st.write(doc.page_content)
            st.json(doc.metadata)