# Tech Trends local pipeline

The Astro scheduler runs the two tasks in `rag_pipeline` daily with the local executor.
The scheduler mounts the repository's `src` read-only and writes to the same `data`
directory as local commands. Task imports are deferred until execution.

## Start on macOS

Start Docker Desktop and Ollama. From the repository root, run the following commands.

```bash
uv sync --locked
ollama pull nomic-embed-text
ollama pull llama3.2
(cd airflow_orchestration && astro dev start)
PYTHONPATH=src uv run --locked python -m streamlit run app/streamlit_app.py
```

Open the Airflow UI, enable `rag_pipeline` and trigger the first run. For an initial
index of existing files without scraping, run this from the repository root while
the DAG is idle and Chroma is running.

```bash
PYTHONPATH=src uv run --locked python -m tech_trends.ingestion.ingest_and_chunk
```

## Storage

Only the Chroma server mounts `chroma_db` at /data. The scheduler uses chroma:8000
and Streamlit uses 127.0.0.1:8010. Both use the dedicated `tech_trends` collection.
Previous collections remain separate. Re-index once before querying.
Do not start an embedded Chroma client on this directory or run concurrent indexers.
Each successful refresh reconciles this collection against the entire data directory.
An empty input aborts the refresh. Ollama must be reachable from the scheduler
at host.docker.internal:11434.

## Tests

```bash
PYTHONPATH=src uv run --locked python -m unittest discover -s tests
```
