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

### Preparing GCS embedding storage

The current pipeline still uses ChromaDB. The storage helpers in
[`storage/gcs.py`](src/tech_trends/storage/gcs.py) reserve the logical prefix
`embeddings/` for future vector batches and manifests. No bucket directory
needs to be created. Neither Airflow nor Streamlit invokes these helpers yet.

- Pass a relative object name and `expected_generation=0` to create a new object.
- To replace a manifest, pass the generation returned by `read_embedding_object`.
  On a precondition failure, read the current state and reconcile changes before retrying.
- The client requests CRC32C transfer checks. Each read pins the generation and
  verifies SHA-256 against object metadata. For batches, also supply
  `expected_sha256` from the validated manifest. Reject missing or mismatched digests.

#### Estimated monthly GCS cost for embeddings

This scenario covers Standard storage in Paris (`europe-west9`, flat namespace)
and downloads to a Mac in Europe. The 10,781 vectors at 768 float32 values each
occupy 31.6 MiB before text and metadata. Assume 64 MiB total for planning.
Measure actual Parquet sizes before migrating. These are illustrative USD rates
for budgeting. Verify [Google Cloud Storage pricing](https://cloud.google.com/storage/pricing)
and the billing account currency before transferring data.

| Item | Monthly assumption | Estimated USD |
| --- | --- | ---: |
| Storage | 0.0625 GiB at $0.03/GiB-month (budget allowance) | 0.001875 |
| Class A operations | 100 writes or lists at $0.005 per 1,000 | 0.000500 |
| Class B operations | 2,000 metadata reads or downloads at $0.0004 per 1,000 | 0.000800 |
| Internet transfer | 30 full downloads × 0.0625 GiB at $0.12/GiB | 0.225000 |
| Total | One cold load per day over 30 days | 0.228175 |

Each extra full download adds about $0.0075 in transfer costs. Reuse the
in-memory cache across questions. This estimate excludes BigQuery, existing
documents, retained object versions, soft deletes, retries, taxes and other
projects. It assumes no free allowances. A billing alert cannot enforce the
overall EUR 15 monthly budget.
