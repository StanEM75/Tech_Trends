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

## raw_technologies

One row per technology. Each source URL counts once, regardless of how many
companies appear. Dates use the earliest TLDR edition for each URL.
The last 14 days include today in Paris. The previous window covers days
14–27 ago. Three months means 90 days. Sources are distinct hostnames.
Adoption counts articles with a model-selected quote found in the text.
It measures reported use, not verified market adoption.

Fictional examples as of 2026-12-31, with abbreviated IDs.

| technology_id | technology_name | technology_category | first_appearance_date | last_appearance_date | number_of_appearances | number_of_appearances_over_past_two_weeks | number_of_appearances_over_previous_two_weeks | number_of_appearances_over_past_three_months | number_of_distinct_sources | number_of_adoption_mentions |
|---|---|---|---|---|---:|---:|---:|---:|---:|---:|
| T1 | Kubernetes | Infrastructure | 2026-09-11 | 2026-12-31 | 42 | 8 | 6 | 38 | 19 | 14 |
| T2 | Apache Spark | Data | 2026-10-12 | 2026-12-29 | 26 | 5 | 7 | 26 | 12 | 9 |
| T3 | MCP | AI | 2026-11-03 | 2026-12-30 | 22 | 12 | 5 | 22 | 10 | 6 |
| T4 | WebAssembly | Runtime | 2026-12-01 | 2026-12-16 | 9 | 0 | 7 | 9 | 6 | 3 |
| T5 | Apache Iceberg | Data | 2026-12-20 | 2026-12-31 | 5 | 5 | 0 | 5 | 4 | 2 |

## raw_company_technologies

One row per company and technology. Joint counts include only articles where
the model links the two. Multiple roles are combined. Join on technology_id.
IDs use SHA-256 of case-folded names with normalized whitespace. Different
aliases can still produce separate IDs. Examples below are fictional.

| company_id | company_name | technology_id | relationship_type | first_appearance_date | last_appearance_date | number_of_joint_appearances | number_of_joint_appearances_over_past_two_weeks |
|---|---|---|---|---|---|---:|---:|
| C1 | Northwind | T1 | user | 2026-10-02 | 2026-12-21 | 6 | 2 |
| C1 | Northwind | T2 | user | 2026-11-14 | 2026-12-28 | 4 | 1 |
| C2 | Contoso | T3 | developer, user | 2026-12-01 | 2026-12-30 | 7 | 5 |
| C3 | Fabrikam | T3 | supplier | 2026-11-10 | 2026-12-19 | 3 | 1 |
| C3 | Fabrikam | T5 | user | 2026-12-22 | 2026-12-29 | 2 | 2 |
