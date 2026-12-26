import streamlit as st

from tech_trends.llm.answer import generate_answer
from tech_trends.retrieval.retriever import retrieve_context
from tech_trends.storage.chroma import connect


@st.cache_resource
def load_vector_db():
    return connect()


st.set_page_config(
    page_title="Tech Trends RAG",
    page_icon="🧠",
    layout="wide",
)

st.title("🧠 Tech Trends RAG")
st.caption("Pose une question à ta base documentaire locale.")

try:
    db = load_vector_db()
except (ConnectionError, ValueError) as error:
    st.error(f"ChromaDB inaccessible. Démarre les services Astro. {error}")
    st.stop()

query = st.text_input(
    "Question", placeholder="Ex: What are the main trends in AI infrastructure?"
)

k = st.slider("Nombre de chunks récupérés", min_value=1, max_value=10, value=3)

if st.button("Répondre") and query:
    with st.spinner("Recherche dans la base vectorielle..."):
        context, docs = retrieve_context(db, query, k=k)

    if not docs:
        st.info("Aucun document indexé. Lance le DAG rag_pipeline.")
        st.stop()

    with st.spinner("Génération de la réponse..."):
        answer = generate_answer(query, context)

    st.subheader("Réponse")
    st.write(answer)

    st.subheader("Sources récupérées")

    for i, doc in enumerate(docs, start=1):
        with st.expander(f"Source {i} — {doc.metadata.get('source', 'unknown')}"):
            st.write(doc.page_content)
            st.json(doc.metadata)
