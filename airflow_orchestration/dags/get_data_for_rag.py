from airflow.sdk import dag, task
from pendulum import datetime


@dag(
    start_date=datetime(2026, 7, 1, tz="Europe/Paris"),
    schedule="5 7 * * *",
    catchup=False,
    tags=["tech-trends", "rag", "gcp"],
    max_active_runs=1,
)
def rag_pipeline() -> None:
    @task(multiple_outputs=False)
    def scrape_sources() -> list[dict[str, str | int]]:
        from tech_trends.ingestion.scrape_sources import get_data_from_sources

        results = get_data_from_sources()
        if not any(row["links_found"] for row in results):
            raise RuntimeError("No source returned any links")
        return [dict(row) for row in results]

    @task(multiple_outputs=False)
    def build_vector_database() -> dict[str, str | int]:
        from tech_trends.ingestion.ingest_and_chunk import build_tech_trends_vector_db

        return build_tech_trends_vector_db()

    @task(multiple_outputs=False)
    def sync_data_to_gcs() -> dict[str, str | int]:
        import os

        from airflow.exceptions import AirflowSkipException

        if os.getenv("TECH_TRENDS_GCP_ENABLED", "false").lower() != "true":
            raise AirflowSkipException("Cloud synchronization is disabled")
        from tech_trends.storage.gcs import sync_data_to_gcs as sync

        return sync()

    @task
    def load_metadata_to_bigquery(summary: dict[str, str | int]) -> None:
        from tech_trends.ingestion.metadata import load_metadata

        load_metadata(str(summary["manifest_uri"]))

    cloud = sync_data_to_gcs()
    scrape_sources() >> [build_vector_database(), cloud]
    load_metadata_to_bigquery(cloud)


dag_instance = rag_pipeline()
