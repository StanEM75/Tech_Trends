from airflow.sdk import dag, task
from pendulum import datetime


@dag(
    start_date=datetime(2026, 7, 1, tz="Europe/Paris"),
    schedule="5 7 * * *",
    catchup=False,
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

    scrape_sources() >> build_vector_database()


dag_instance = rag_pipeline()
