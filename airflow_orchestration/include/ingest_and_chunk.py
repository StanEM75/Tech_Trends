from pathlib import Path
import shutil

from langchain_community.document_loaders import (
    DirectoryLoader,
    PyPDFLoader,
    TextLoader,
    UnstructuredWordDocumentLoader,
)
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_ollama import OllamaEmbeddings
from langchain_chroma import Chroma


def build_tech_trends_vector_db(
    data_path: str = "/usr/local/airflow/include/data",
    db_path: str = "/usr/local/airflow/include/chroma_db",
    ollama_base_url: str = "http://host.docker.internal:11434",
    embedding_model: str = "nomic-embed-text",
    max_documents: int | None = None,
    recreate_database: bool = True,
) -> dict:
    """
    Charge les documents, crée les chunks et construit la base Chroma.

    Cette fonction est destinée à être appelée depuis un DAG Airflow.
    """

    data_directory = Path(data_path)
    database_directory = Path(db_path)

    def load_documents():
        if not data_directory.exists():
            raise FileNotFoundError(
                f"Le dossier de données n'existe pas : {data_directory}"
            )

        loaders = [
            DirectoryLoader(
                str(data_directory),
                glob="**/*.pdf",
                loader_cls=PyPDFLoader,
                show_progress=True,
                use_multithreading=True,
            ),
            DirectoryLoader(
                str(data_directory),
                glob="**/*.txt",
                loader_cls=TextLoader,
                loader_kwargs={
                    "encoding": "utf-8",
                    "autodetect_encoding": True,
                },
                show_progress=True,
                use_multithreading=True,
            ),
            DirectoryLoader(
                str(data_directory),
                glob="**/*.docx",
                loader_cls=UnstructuredWordDocumentLoader,
                show_progress=True,
                use_multithreading=True,
            ),
        ]

        documents = []

        for loader in loaders:
            documents.extend(loader.load())

        documents = [
            document
            for document in documents
            if document.page_content
            and len(document.page_content.strip()) > 50
        ]

        if max_documents is not None:
            documents = documents[:max_documents]

        return documents

    def split_documents(documents):
        text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=800,
            chunk_overlap=150,
            separators=["\n\n", "\n", ".", " ", ""],
        )

        return text_splitter.split_documents(documents)

    def create_vector_database(chunks):
        if recreate_database and database_directory.exists():
            shutil.rmtree(database_directory)

        database_directory.mkdir(parents=True, exist_ok=True)

        embeddings = OllamaEmbeddings(
            model=embedding_model,
            base_url=ollama_base_url,
        )

        database = Chroma.from_documents(
            documents=chunks,
            embedding=embeddings,
            persist_directory=str(database_directory),
        )

        return database

    documents = load_documents()

    if not documents:
        raise ValueError(
            f"Aucun document exploitable trouvé dans {data_directory}"
        )

    chunks = split_documents(documents)

    if not chunks:
        raise ValueError("Aucun chunk n'a été généré.")

    create_vector_database(chunks)

    # Airflow stockera cette petite valeur de retour dans XCom.
    # On ne retourne pas l'objet Chroma, car il n'est pas adapté à XCom.
    return {
        "documents_loaded": len(documents),
        "chunks_created": len(chunks),
        "database_path": str(database_directory),
        "embedding_model": embedding_model,
    }