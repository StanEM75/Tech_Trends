# Tech Trends

Search technology reports, research and newsletter summaries from a local Streamlit app. Ask a question in any language, then compare the answer with the numbered passages retrieved from ChromaDB.

[Optional Google Cloud setup](airflow_orchestration/README.md#optional-google-cloud-sync) adds a private document archive and a searchable document table. Inference runs locally. Airflow refreshes the migrated GCS vector index. Streamlit still searches the local ChromaDB snapshot.

## 🛠️ Start the workflow

Use Python 3.11, uv, Docker Desktop, the Astro CLI and Ollama on macOS. Run these commands from the repository root with Docker Desktop and Ollama running.

```bash
uv sync --locked
ollama pull nomic-embed-text
ollama pull llama3.2
mkdir -p data chroma_db
(cd airflow_orchestration && astro dev start)
```

Open the Airflow URL printed by Astro. Enable `rag_pipeline` and check for an active run before triggering one. With GCP disabled, only scraping runs. Cloud indexing requires an initial `embeddings/current.json` from the [one-time migration](#one-time-chromadb-migration-to-gcs). For a new local collection, follow the [local indexing instructions](airflow_orchestration/README.md#index-existing-documents).

The Technology Radar reads the latest dbt snapshot with Google ADC and caches it for 15 minutes. Build it with `uv run dbt build --select +mart_technology_trends` from `transformation/tech_trends`. Only the AI Assistant needs local ChromaDB and Ollama.

Launch from the repository root.

```bash
PYTHONPATH=src uv run --locked --env-file airflow_orchestration/.env python -m streamlit run app/streamlit_app.py
```

Try asking “Which technologies could reduce power consumption in data centers?” Expand the numbered sources to check the evidence. The model receives an English response instruction even for questions in other languages. It may occasionally answer in another language. The application checks that reference numbers exist. Read the passages to verify that they support each claim.

[Technology and company metrics](src/tech_trends/technology_insights/README.md) can be built separately from local TLDR articles.

## Architecture

```mermaid
flowchart LR
    Fetch --> Insights[Manual TLDR extraction with Ollama or Gemini]
    Insights --> Metrics[Two optional BigQuery snapshots]
    Web[9 HTML sources and 5 TLDR feeds] --> Fetch[Airflow scrape_sources]
    Fetch --> Data[Local corpus]
    Data --> Sync[Optional incremental GCS upload]
    Sync --> Manifest[JSONL manifest in GCS]
    Manifest --> Extract[Verify files and extract text]
    Data --> Extract
    Extract --> BQ[BigQuery raw_documents]
    Manifest --> Index[Airflow build_vector_database]
    Index -->|Passages| Embed[Ollama nomic-embed-text]
    Embed -->|New vectors| Snapshot[GCS embeddings and manifest]
    DB[(Local ChromaDB)] -.->|Manual read-only export| Export[Parquet migration]
    Export --> Snapshot[GCS embeddings and manifest]
    BQ --> Flags[dbt document flags] --> Radar[Daily technology trends] --> UI[Streamlit]
    UI -->|Question| Embed
    UI -->|Similarity search| DB
    DB -->|Numbered passages| UI
    UI -->|Question and evidence| Chat[Ollama llama3.2]
    Chat -->|Answer| UI
```

Trigger the DAG manually in Airflow. Airflow publishes to GCS. Streamlit continues to use the local Chroma server until its reader is migrated. Scraping and initial downloads need internet access. Once the models and documents are available, retrieval and generation run locally.

## Project layout

| Location | Purpose |
| --- | --- |
| [Airflow](airflow_orchestration/) | Scheduling, container configuration and recovery instructions |
| [Ingestion](src/tech_trends/ingestion/) | HTML and RSS collection, PDF, TXT and DOCX loading, chunking and incremental indexing |
| [Storage](src/tech_trends/storage/) | Shared Chroma client, collection and model settings |
| [Retrieval](src/tech_trends/retrieval/) | Passage selection and source numbering |
| [Generation](src/tech_trends/llm/) | English answer instructions and reference checks |
| [Streamlit](app/streamlit_app.py) | Technology Radar and AI Assistant |
| [Tests](tests/) | Isolated tests with temporary indexes and mocked services |

Keep the full corpus in `data/` and the persistent index in `chroma_db/`. Both directories are excluded from Git. A new clone needs its own corpus or a consistent backup. Never run ingestion against an incomplete copy of the corpus. A successful refresh removes obsolete chunks.

## Development

Follow [AGENTS.md](AGENTS.md). Run these checks from the repository root. Tests use synthetic inputs and do not require live Ollama or Chroma services.

```bash
PYTHONPATH=src uv run --locked python -m unittest discover -s tests
uvx ruff check .
uvx ruff format --check .
```

### One-time ChromaDB migration to GCS

The manual export initializes the GCS index once. Airflow then updates the active
manifest after each successful source sync. Do not rerun the initial export
over an incrementally updated index. Airflow does not modify the local collection.

1. Complete the [Google Cloud setup](airflow_orchestration/README.md#optional-google-cloud-sync).
   Use the same private bucket and synchronized raw corpus. Keep ChromaDB running
   and avoid concurrent ingestion. The export includes full chunk text and source paths.
2. From the repository root, run the dry run below. It checks document hashes
   against GCS raw metadata and validates chunk IDs, dimensions, and Parquet
   round trips without uploading anything.
3. Use the second command to publish. The explicit flag is required independently
   of the Airflow cloud setting.

```bash
PYTHONPATH=src uv run --locked --env-file airflow_orchestration/.env python -m tech_trends.migrations.migrate_chroma_to_gcs
PYTHONPATH=src uv run --locked --env-file airflow_orchestration/.env python -m tech_trends.migrations.migrate_chroma_to_gcs --publish
```

The migration reads up to 512 vectors at a time in sorted ID order. It recovers
each chunk's position by matching its original ID against possible positions on
the source page. Zstandard-compressed Parquet parts store the ID, source path,
document SHA-256, page, chunk index, text and 768 float64 values as returned by
the HTTP client. The collection uses L2 distance.

Each part under `embeddings/nomic-embed-text/parts/` is named by SHA-256.
The command reads each part back and compares every field with the source.
It checks the inventory again before publishing `embeddings/current.json`.
Part names in the manifest are relative to `embeddings/`. If interrupted,
rerun with the same locked environment and source. Existing matching parts are
verified and reused. A different published snapshot blocks this initial importer.
Investigate mismatches before retrying. Never delete the collection to retry.

- Pass a relative object name and `expected_generation=0` to create a new object.
- To replace a manifest, pass the generation returned by `read_embedding_object`.
  On a precondition failure, read the current state and reconcile changes before retrying.
- The client requests CRC32C transfer checks. Each read pins the generation and
  verifies SHA-256 against object metadata. For batches, also supply
  `expected_sha256` from the validated manifest. Reject missing or mismatched digests.

#### Estimated monthly GCS cost for embeddings

This scenario covers Standard storage in Paris (`europe-west9`, flat namespace)
and downloads to a Mac in Europe. The initial 10,781 vectors produced 22 compressed parts totaling about 64.15 MiB.
The table uses 64 MiB for planning. Each full verification downloads the parts. These are illustrative USD rates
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
