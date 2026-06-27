# RAG Project - Tech & AI Knowledge

![Project Image](https://justenergy.com/wp-content/uploads/2023/08/energy-production-and-consumption-on-the-environment.jpeg)

Access the application here:

## 🚀 Introduction

A Retrieval-Augmented Generation (RAG) application that enables users to query a curated knowledge base of technology trends using natural language. 
The project indexes local documents into a vector database with Ollama embeddings and retrieves the most relevant context to generate grounded answers with a local LLM.
The application includes a Streamlit interface for interactive exploration and is fully runnable offline.

## 🛠️ Technos Used

- **Python**
- **LangChain**
- **Llama 3.2**
- **ChromaDB**
- **Streamlit**
- **BeautifulSoup**
- **Requests**
- **uv**

## 🔑 Project Organization

# data/ folder 
Contains all the data used by the RAG application in different formats, including PDF, TXT and JSON files.
The folder is organized by technology themes and includes content from multiple sources such as APIs, parsed websites and documents I read.

# src/scrape_sources.py
Automates the collection of data from external links and stores the extracted content in the data/ folder.

# src/ingest.py
Loads documents from the data/ folder, splits them into chunks, generates embeddings and stores them in the local ChromaDB vector database.

# src/test_retrieval.py
Tests whether the vector database has been correctly populated and whether relevant documents can be retrieved from a user query.

# src/ask.py
Runs the Streamlit application, allowing users to ask questions and receive answers based on the documents uploaded in the /data folder.

