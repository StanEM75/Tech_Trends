# Tech Trends

Search technology reports, research and newsletter summaries from a local Streamlit app. Ask a question in any language, then compare the answer with the numbered passages retrieved from ChromaDB.

[Optional Google Cloud setup](airflow_orchestration/README.md#optional-google-cloud-sync) adds a private document archive and a searchable metadata table. Embeddings and inference stay local.

## 🛠️ Start the workflow

Use Python 3.11, uv, Docker Desktop, the Astro CLI and Ollama on macOS. Run these commands from the repository root with Docker Desktop and Ollama running.

```bash
uv sync --locked
ollama pull nomic-embed-text
ollama pull llama3.2
mkdir -p data chroma_db
(cd airflow_orchestration && astro dev start)
```

Open the Airflow URL printed by Astro. Enable `rag_pipeline` and check for an active run before triggering one. The first run downloads public articles and builds the index. To start from your own files instead, follow the [local indexing instructions](airflow_orchestration/README.md).

After indexing, launch the app from the repository root.

```bash
PYTHONPATH=src uv run --locked python -m streamlit run app/streamlit_app.py
```

Try asking “Which technologies could reduce power consumption in data centers?” Expand the numbered sources to check the evidence. The model receives an English response instruction even for questions in other languages. It may occasionally answer in another language. The application checks that reference numbers exist. Read the passages to verify that they support each claim.

## Architecture

```mermaid
flowchart LR
    Web[9 HTML sources and 5 TLDR feeds] --> Fetch[Airflow scrape_sources]
    Fetch --> Data[Local corpus]
    Data --> Sync[Optional incremental GCS upload]
    Sync --> Manifest[JSONL manifest in GCS]
    Manifest --> BQ[BigQuery raw_documents]
    Data --> Index[Airflow build_vector_database]
    Index -->|Passages| Embed[Ollama nomic-embed-text]
    Embed -->|Vectors| DB[(ChromaDB tech_trends)]
    UI[Streamlit] -->|Question| Embed
    UI -->|Similarity search| DB
    DB -->|Numbered passages| UI
    UI -->|Question and evidence| Chat[Ollama llama3.2]
    Chat -->|Answer| UI
```

The scheduler runs daily at 07:05 Europe/Paris. Airflow and Streamlit share the Python package and one Chroma server. Scraping and initial downloads need internet access. Once the models and documents are available, retrieval and generation run locally.

## Project layout

| Location | Purpose |
| --- | --- |
| [Airflow](airflow_orchestration/) | Scheduling, container configuration and recovery instructions |
| [Ingestion](src/tech_trends/ingestion/) | HTML and RSS collection, PDF, TXT and DOCX loading, chunking and incremental indexing |
| [Storage](src/tech_trends/storage/) | Shared Chroma client, collection and model settings |
| [Retrieval](src/tech_trends/retrieval/) | Passage selection and source numbering |
| [Generation](src/tech_trends/llm/) | English answer instructions and reference checks |
| [Streamlit](app/streamlit_app.py) | Question form, answers and original passages |
| [Tests](tests/) | Isolated tests with temporary indexes and mocked services |

Keep the full corpus in `data/` and the persistent index in `chroma_db/`. Both directories are excluded from Git. A new clone needs its own corpus or a consistent backup. Never run ingestion against an incomplete copy of the corpus. A successful refresh removes obsolete chunks.

## Development

Follow [AGENTS.md](AGENTS.md). Run these checks from the repository root. Tests use synthetic inputs and do not require live Ollama or Chroma services.

```bash
PYTHONPATH=src uv run --locked python -m unittest discover -s tests
uvx ruff check .
uvx ruff format --check .
```
