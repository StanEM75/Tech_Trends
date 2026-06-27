from pathlib import Path

from langchain_community.document_loaders import DirectoryLoader, PyPDFLoader, TextLoader, UnstructuredWordDocumentLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_ollama import OllamaEmbeddings
from langchain_chroma import Chroma

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_PATH = PROJECT_ROOT / "data"
DB_PATH = PROJECT_ROOT / "chroma_db"
MAX_DOCUMENTS = None

def load_documents():

    # --- Load PDFs ---
    pdf_loader = DirectoryLoader(
        str(DATA_PATH),
        glob="**/*.pdf",
        loader_cls=PyPDFLoader,
        show_progress=True,
        use_multithreading=True,
    )

    # --- Load TXT ---
    txt_loader = DirectoryLoader(
        str(DATA_PATH),
        glob="**/*.txt",
        loader_cls=TextLoader,
        loader_kwargs={"encoding": "utf-8"},
        show_progress=True,
        use_multithreading=True,
    )

    # --- Load DOCX ---
    docx_loader = DirectoryLoader(
        str(DATA_PATH),
        glob="**/*.docx",
        loader_cls=UnstructuredWordDocumentLoader,
        show_progress=True,
        use_multithreading=True,
    )

    documents = []
    documents.extend(pdf_loader.load())
    documents.extend(txt_loader.load())
    documents.extend(docx_loader.load())
    
    # Remove empty documents and documents with less than 50 characters
    documents = [
        doc for doc in documents
        if doc.page_content and len(doc.page_content.strip()) > 50
    ]

    if MAX_DOCUMENTS:
        documents = documents[:MAX_DOCUMENTS]

    return documents

# Chunking step: dividing documents into smaller pieces for embedding and indexing
def split_documents(documents):
    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=800,
        chunk_overlap=150,
        separators=["\n\n", "\n", ".", " ", ""],
    )

    return text_splitter.split_documents(documents)

# Build the vector database using Chroma and Ollama to convert chunks into vectors
def build_vector_db(chunks):
    embeddings = OllamaEmbeddings(model="nomic-embed-text")

    db = Chroma.from_documents(
        documents=chunks,
        embedding=embeddings,
        persist_directory=DB_PATH,
    )

    return db

# Main function to orchestrate the loading, splitting, and indexing of documents
def main():
    documents = load_documents()
    print(f"{len(documents)} documents loaded")

    chunks = split_documents(documents)
    print(f"{len(chunks)} chunks generated")

    build_vector_db(chunks)
    print("Indexing complete.")

if __name__ == "__main__":
    main()