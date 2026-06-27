from langchain_ollama import OllamaEmbeddings
from langchain_chroma import Chroma
from pathlib import Path

# Instantiate the path to find the project root and the database path
PROJECT_ROOT = Path(__file__).resolve().parents[1]
DB_PATH = PROJECT_ROOT / "chroma_db"

embeddings = OllamaEmbeddings(model="nomic-embed-text")

# Create a Chroma vector database using the specified embedding function and persist it to the defined directory
db = Chroma(
    persist_directory=DB_PATH,
    embedding_function=embeddings,
)

# Perform a similarity search on the vector database for a given query and return the top k results
queries = [
    "artificial intelligence trends",
    "GPU demand for AI",
    "cloud computing infrastructure",
]

# Perform a similarity search on the vector database for each query and print the results
for query in queries:
    print(f"\n\n🔎 QUERY: {query}")

    results = db.similarity_search_with_score(query, k=3)

    for i, (doc, score) in enumerate(results, start=1):
        print(f"\n--- Result {i} | Score: {score:.4f} ---")
        print(doc.page_content[:500])
        print("METADATA:", doc.metadata)