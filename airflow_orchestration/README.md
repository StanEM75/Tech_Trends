# Operating the Tech Trends pipeline

## Run the pipeline manually

Follow the [project setup](../README.md) to start Astro and download the Ollama models.
Start Ollama if needed, open Airflow, unpause `rag_pipeline` and click **Trigger**.
The [DAG](dags/get_data_for_rag.py) has no schedule and allows one active run at a time.
Keep Docker, the Mac and Ollama available until the run finishes.

On macOS, if Ollama is stopped, you can run `caffeinate -i ollama serve` in a
terminal to prevent idle sleep while it runs. Press Ctrl+C when you finish
using both the pipeline and Streamlit. The DAG does not stop Ollama.

## What runs

```mermaid
flowchart LR
    A[scrape_sources] --> F[sync_data_to_gcs]
    F --> B[build_vector_database]
    F --> G[load_metadata_to_bigquery]
    B --> C[Compare chunk IDs]
    C --> D[Write verified Parquet batches to GCS]
    D --> E[Publish embeddings/current.json]
```

The scheduler mounts the package from `../src` read-only and writes documents to `../data`. Task imports are deferred until execution. Airflow passes small summaries through XCom. Cloud tasks are skipped by default. When GCP is disabled, only scraping runs. The DAG never falls back to local index writes.

The scraper checks nine HTML sources and five TLDR feeds. It can revisit newsletter pages to discover links. An existing article file is skipped in its destination directory. Review per-source failures even when the overall task succeeds.

## Connections

| Service | Scheduler container | Mac |
| --- | --- | --- |
| ChromaDB | `chroma:8000` | `127.0.0.1:8010` |
| Ollama | `host.docker.internal:11434` | `127.0.0.1:11434` |

Streamlit still reads the local `tech_trends` collection. Airflow uses `nomic-embed-text` and the GCS index. Only the Chroma server mounts `../chroma_db` at `/data`. Never open the same directory with an embedded writer. See the [Compose configuration](docker-compose.override.yml) and [shared settings](../src/tech_trends/storage/settings.py) for environment overrides.

## Index existing documents

This optional command updates local ChromaDB for Streamlit only. Run it from the repository root with Astro and Ollama running, the DAG idle and the full corpus in place. It skips web collection.

```bash
PYTHONPATH=src uv run --locked python -m tech_trends.ingestion.ingest_and_chunk
```

The loader reads PDF, UTF-8 TXT and DOCX files. It splits text into chunks of up to 800 characters with up to 150 characters of overlap. Stable identifiers include the relative source path, page, position, embedding model and text. Keep these inputs stable when moving a corpus.

## Monitor and resume

Rebuild Astro after installing the new PyArrow and NumPy requirements. Initialize
the GCS index with the [one-time migration](../README.md#one-time-chromadb-migration-to-gcs)
before enabling cloud indexing. The task checks the synchronized JSONL manifest
against local files and verifies every active Parquet part. Each verification
downloads the index, about 64 MiB at migration time. See the [transfer estimate](../README.md#estimated-monthly-gcs-cost-for-embeddings).

Only changed or new files are split. Ollama processes missing IDs in batches of up
to 64. Retries reuse verified batches for the same inputs. Airflow rewrites affected
parts and publishes the manifest only if its generation is unchanged. Old objects
remain unreferenced until a separate cleanup. No vector data travels through XCom.

If a complete document disappears, indexing stops to protect against a partial
corpus. Restore missing files and rerun source synchronization with both downstream
tasks. For an Ollama interruption with unchanged inputs, clear only
`build_vector_database`. After a generation conflict, verify the newest snapshot
before retrying. The two downstream tasks independently update the vector index
and BigQuery document text and metadata.

## Optional Google Cloud sync

1. Use a private Standard bucket and the existing BigQuery dataset `tech_trends_raw` in Paris (`europe-west9`). Enable the Storage and BigQuery APIs. Grant the runtime identity Storage Object User on the bucket, BigQuery Job User on the project and BigQuery Data Editor on the raw dataset. The intermediate and marts datasets are reserved for later transformations.
2. Run `gcloud auth application-default login` locally. In the ignored `.env` file in this directory, set `GCP_PROJECT_ID`, `GCP_REGION` and `GCS_BUCKET_NAME` (bucket name without the URI prefix). Create an ignored symlink at the repository root with `ln -s "$HOME/.config/gcloud/application_default_credentials.json" ../application_default_credentials.json` from this directory. Use the actual ADC path if different. Only the scheduler mounts the file, read-only. Astro injects the .env values directly. Compose resolves bind mounts separately, so a GCP_ADC_FILE entry in .env alone cannot configure this mount. For local-only use leave the cloud flag false and omit the symlink. The Secret Manager helper is optional and the DAG never calls it.
3. Review the entire corpus before enabling uploads. The task copies eligible TXT, PDF, DOCX, JPEG and PNG files, including manually added documents. Keep sensitive data outside the corpus. Set `TECH_TRENDS_GCP_ENABLED=true` when ready. With no active run, run `astro dev restart` from this directory to rebuild the image and apply configuration. Check the next run in Airflow.
4. Verify the upload counters in the task log and inspect `tech_trends_raw.raw_documents` in BigQuery. Each row represents one file. Use `COUNT(DISTINCT document_id)` to count articles across feeds.

Objects retain relative paths under `raw/`. A failed upload stops publication of the manifest. Clear the failed sync task and its downstream tasks to resume. Matching hashes skip transfers. Each complete snapshot has a content-addressed JSONL manifest under `processed/manifests/`. BigQuery loads a fresh staging table that expires after six hours and merges by relative path. Retry only the BigQuery task for a failed load. Avoid replaying an older manifest after a newer run. Local removals leave archived objects and metadata intact. The loader checks file hashes before sending text directly to BigQuery. Unchanged rows are skipped. Vectors are stored under `embeddings/` in GCS.

### Backfill raw_documents

From the repository root, preview the extraction using the existing BigQuery inventory and local files. Append `--publish` to apply the schema and merge changes without scraping or embedding.

```bash
PYTHONPATH=src uv run --env-file airflow_orchestration/.env python -m tech_trends.ingestion.metadata
```

| Field | Meaning |
|---|---|
| `document_id` | SHA-256 of the source URL without its fragment, falling back to the relative path |
| `document_text` | TLDR summary or extracted TXT, PDF or DOCX text. Images have no text. |
| `publication_date` | TLDR issue date, otherwise NULL |
| `source_domain` | Source hostname without the www prefix |
| `ingested_at` | Timestamp of the latest insert or change, including the initial backfill |

## Cost estimate

For a 0.06 GiB corpus, 1,700 initial writes and 30 manual runs per month, budget roughly USD 0.02 in the first month under these illustrative assumptions. At USD 0.03/GiB-month, storage costs about USD 0.002/month. At USD 0.006 per 1,000 writes, initial uploads cost about USD 0.01. At USD 7/TiB, 30 merges scanning 20 MiB each cost about USD 0.004 before free allowances. Each merge has a 100,000,000-byte billing limit. This does not cap monthly spend. Allow for growth, retained manifests, object versions, reads, retries, downloads and taxes. Check the current Paris rates for [Storage](https://cloud.google.com/storage/pricing) and [BigQuery](https://cloud.google.com/bigquery/pricing).
