# Technology insights

From the repository root, start Ollama with the configured model installed.
Preview five local TLDR articles, then optionally publish the full corpus using Google ADC.

```bash
PYTHONPATH=src uv run python -m tech_trends.technology_insights --limit 5
PYTHONPATH=src uv run --env-file airflow_orchestration/.env python -m tech_trends.technology_insights --publish
```

Only `--publish` writes to BigQuery. It replaces both snapshots together in
`tech_trends_raw`. Run it only with the complete local corpus. Without flags,
the script processes all articles locally and previews five rows per table.
Reruns reuse extractions from `~/.cache/tech_trends/technology_insights` when
the article text, configured model name, prompt and schema match.

## Optional parallel Gemini extraction

Enable the Vertex AI API, set GCP_PROJECT_ID and configure Application Default
Credentials. Gemini sends article titles and summaries to the global endpoint.
Ollama remains the default. Neither branch recalculates embeddings.

```bash
PYTHONPATH=src uv run --env-file airflow_orchestration/.env python -m tech_trends.technology_insights --provider gemini --benchmark
```

The benchmark uses a seeded sample of 20 distinct URLs, ignores cache reads,
writes validated results to the model-specific cache and never publishes.
Replace `--benchmark` with `--limit 5` for a cached preview or `--publish` to
process the complete local corpus and replace both BigQuery snapshots.
Use `--workers 1` through `--workers 10` (default 10) to control concurrency.

The estimate uses [global standard pricing](https://cloud.google.com/model-garden/pricing)
for Gemini 3.5 Flash-Lite at USD 0.30 per million input tokens, 0.03 for
cached input and 2.50 for output including reasoning. It excludes taxes
and other services. Actual charges appear in Cloud Billing.

On 2026-12-31, 20 uncached calls took 2.462 seconds for extraction and
3.729 seconds including setup and aggregation. Vertex returned 8,418 input
and 1,316 output tokens (estimated USD 0.0058154). At the same token mix,
1,451 articles would cost about USD 0.42. Throughput may vary with quotas.

## raw_technologies

### Granularity

One row per technology (`technology_id`). Each article URL counts once per
technology, regardless of how many companies the article mentions.

### Content

- **Coverage** — Technology name, category, first and last appearance dates, and article counts across all editions and rolling windows.
- **Sources** — Number of distinct hostnames across article URLs.
- **Adoption** — Number of articles containing a verbatim quote the model selected as evidence of use. This reflects reported use and does not establish market adoption.

### Freshness

BigQuery updates only when you run the script with `--publish`. Each URL uses
the date of its earliest TLDR edition. All windows use the Paris calendar date
at the start of the run.

| Window | Days included |
|---|---|
| Past two weeks | Today and the preceding 13 days |
| Previous two weeks | 14 to 27 days ago, inclusive |
| Past three months | Today and the preceding 89 days |

### Example

*Fictional data as of 2026-12-31. IDs are abbreviated.*

| technology_id | technology_name | technology_category | first_appearance_date | last_appearance_date | number_of_appearances | number_of_appearances_over_past_two_weeks | number_of_appearances_over_previous_two_weeks | number_of_appearances_over_past_three_months | number_of_distinct_sources | number_of_adoption_mentions |
|---|---|---|---|---|---:|---:|---:|---:|---:|---:|
| T1 | Kubernetes | Infrastructure | 2026-09-11 | 2026-12-31 | 42 | 8 | 6 | 38 | 19 | 14 |
| T2 | Apache Spark | Data | 2026-10-12 | 2026-12-29 | 26 | 5 | 7 | 26 | 12 | 9 |
| T3 | MCP | AI | 2026-11-03 | 2026-12-30 | 22 | 12 | 5 | 22 | 10 | 6 |
| T4 | WebAssembly | Runtime | 2026-12-01 | 2026-12-16 | 9 | 0 | 7 | 9 | 6 | 3 |
| T5 | Apache Iceberg | Data | 2026-12-20 | 2026-12-31 | 5 | 5 | 0 | 5 | 4 | 2 |

## raw_company_technologies

### Granularity

One row per company–technology pair (`company_id`, `technology_id`).
Join to `raw_technologies` on `technology_id`.

### Content

- **Relationships** — Company name and all roles the model identified for the pair.
- **Coverage** — First and last appearance dates, total article count and article count over the past 14 days. Each URL counts once per pair when the model explicitly links the company to the technology.
- **Identifiers** — IDs are SHA-256 hashes of case-folded names with normalized whitespace. Different aliases can still produce separate IDs.

### Freshness

The script refreshes both tables together on `--publish`. The 14-day window
includes the run date in Paris and the preceding 13 days. Each URL uses the
date of its earliest TLDR edition.

### Example

*Fictional data as of 2026-12-31. IDs are abbreviated.*

| company_id | company_name | technology_id | relationship_type | first_appearance_date | last_appearance_date | number_of_joint_appearances | number_of_joint_appearances_over_past_two_weeks |
|---|---|---|---|---|---|---:|---:|
| C1 | Northwind | T1 | user | 2026-10-02 | 2026-12-21 | 6 | 2 |
| C1 | Northwind | T2 | user | 2026-11-14 | 2026-12-28 | 4 | 1 |
| C2 | Contoso | T3 | developer, user | 2026-12-01 | 2026-12-30 | 7 | 5 |
| C3 | Fabrikam | T3 | supplier | 2026-11-10 | 2026-12-19 | 3 | 1 |
| C3 | Fabrikam | T5 | user | 2026-12-22 | 2026-12-29 | 2 | 2 |
