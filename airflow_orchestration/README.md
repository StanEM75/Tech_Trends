# Operating the Tech Trends pipeline

Follow the [project setup](../README.md) to start Astro and download the Ollama models. The [DAG](dags/get_data_for_rag.py) runs daily at 07:05 Europe/Paris, with catchup disabled and one active run at a time. Keep Docker, the Mac and Ollama available throughout the run. The optional one-hour Ollama launcher may stop too early for a large index.

## What runs

```mermaid
flowchart LR
    A[scrape_sources] --> B[build_vector_database]
    A --> F[sync_data_to_gcs]
    F --> G[load_metadata_to_bigquery]
    B --> C[Compare chunk IDs]
    C --> D[Write missing vectors in batches of 64]
    D --> E[Remove obsolete IDs]
```

The scheduler mounts the package from `../src` read-only and writes documents to `../data`. Task imports are deferred until execution. Airflow passes small summaries through XCom. Cloud tasks are skipped by default. Local indexing runs independently of the cloud branch.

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

## Optional Google Cloud sync

1. Use a private Standard bucket and the existing BigQuery dataset `tech_trends_raw` in Paris (`europe-west9`). Enable the Storage and BigQuery APIs. Grant the runtime identity Storage Object User on the bucket, BigQuery Job User on the project and BigQuery Data Editor on the raw dataset. The intermediate and marts datasets are reserved for later transformations.
2. Run `gcloud auth application-default login` locally. In the ignored `.env` file in this directory, set `GCP_PROJECT_ID`, `GCP_REGION` and `GCS_BUCKET_NAME` (bucket name without the URI prefix). Set `GCP_ADC_FILE` to the absolute path printed by the login command. Only the scheduler mounts that file, read-only. Leave the path empty to avoid mounting credentials for local-only use. The Secret Manager helper is optional and the DAG never calls it.
3. Review the entire corpus before enabling uploads. The task copies eligible TXT, PDF, DOCX, JPEG and PNG files, including manually added documents. Keep sensitive data outside the corpus. Set `TECH_TRENDS_GCP_ENABLED=true` when ready. With no active run, run `astro dev restart` from this directory to rebuild the image and apply configuration. Check the next run in Airflow.
4. Verify the upload counters in the task log and inspect `tech_trends_raw.raw_documents` in BigQuery. Each row contains the relative path, GCS URI, SHA-256 hash, size in bytes, title (filename stem fallback) and optional article and newsletter URLs.

Objects retain relative paths under `raw/`. A failed upload stops publication of the manifest. Clear the failed sync task and its downstream task to resume. Matching hashes skip transfers. Each complete snapshot has a content-addressed JSONL manifest under `processed/manifests/`. BigQuery loads a fresh staging table that expires after six hours and merges by relative path. Retry only the BigQuery task for a failed load. Avoid replaying an older manifest after a newer run. Local removals leave archived objects and metadata intact. The DAG does not export vectors. See the [one-time migration](../README.md#one-time-chromadb-migration-to-gcs) for the separate manual command.

### Cost estimate

For a 0.06 GiB corpus, 1,700 initial writes and 30 daily runs per month, budget roughly USD 0.02 in the first month under these illustrative assumptions. At USD 0.03/GiB-month, storage costs about USD 0.002/month. At USD 0.006 per 1,000 writes, initial uploads cost about USD 0.01. At USD 7/TiB, 30 merges scanning 20 MiB each cost about USD 0.004 before free allowances. Each merge has a 100,000,000-byte billing limit. This does not cap monthly spend. Allow for growth, retained manifests, object versions, reads, retries, downloads and taxes. Check the current Paris rates for [Storage](https://cloud.google.com/storage/pricing) and [BigQuery](https://cloud.google.com/bigquery/pricing).
