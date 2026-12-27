# Operating the Tech Trends pipeline

Follow the [project setup](../README.md) to start Astro and download the Ollama models. The [DAG](dags/get_data_for_rag.py) runs daily at 07:05 Europe/Paris, with catchup disabled and one active run at a time. Keep Docker, the Mac and Ollama available throughout the run. The optional one-hour Ollama launcher may stop too early for a large index.

## What runs

```mermaid
flowchart LR
    A[scrape_sources] --> B[build_vector_database]
    B --> C[Compare chunk IDs]
    C --> D[Write missing vectors in batches of 64]
    D --> E[Remove obsolete IDs]
```

The scheduler mounts the package from `../src` read-only and writes documents to `../data`. Task imports are deferred until execution. Airflow passes small summaries through XCom. Documents stay on disk.

The scraper checks nine HTML sources and five TLDR feeds. It can revisit newsletter pages to discover links. An existing article file is skipped in its destination directory. Review per-source failures even when the overall task succeeds.

## Connections

| Service | Scheduler container | Mac |
| --- | --- | --- |
| ChromaDB | `chroma:8000` | `127.0.0.1:8010` |
| Ollama | `host.docker.internal:11434` | `127.0.0.1:11434` |

Both clients use the `tech_trends` collection and `nomic-embed-text`. Only the Chroma server mounts `../chroma_db` at `/data`. Never open the same directory with an embedded writer. See the [Compose configuration](docker-compose.override.yml) and [shared settings](../src/tech_trends/storage/settings.py) for environment overrides.

## Index existing documents

Run the following command from the repository root with Astro and Ollama running, the DAG idle and the full corpus in place. It skips web collection.

```bash
PYTHONPATH=src uv run --locked python -m tech_trends.ingestion.ingest_and_chunk
```

The loader reads PDF, UTF-8 TXT and DOCX files. It splits text into chunks of up to 800 characters with up to 150 characters of overlap. Stable identifiers include the relative source path, page, position, embedding model and text. Keep these inputs stable when moving a corpus.

## Monitor and resume

The index plan logs total, reused and pending chunks. Each completed batch reports work completed in this run, remaining work, elapsed time, throughput and estimated seconds left. The estimate changes with machine load. A refresh with no new chunks skips embedding calls.

If indexing fails, verify that Chroma and Ollama respond and that no worker is still writing. When collection succeeded, select the failed run in Airflow and clear only `build_vector_database` with upstream tasks excluded. The next attempt reloads the files and skips persisted IDs. An empty corpus stops the refresh. A partial corpus can still remove missing documents, so restore missing files first.

Use the [project test commands](../README.md#development) for isolated checks. To verify the deployed DAG, check the Astro UI for import errors and confirm the two tasks and their dependency before running it.
