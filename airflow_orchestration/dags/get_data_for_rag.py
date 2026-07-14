# Mandatory imports for Airflow DAGs to work properly
from airflow.sdk import dag, task
from pendulum import datetime

# Import the function defined in 'include/scrape_sources.py' to call the source scraping
from include.scrape_sources import get_data_from_sources

# Import the function defined in 'include/ingest_and_chunk.py' to call the ingestion and chunking process
from include.ingest_and_chunk import build_tech_trends_vector_db

@dag(
    start_date=datetime(2026,7,1),
    schedule="@daily",
    catchup=False
)

def rag_pipeline():

    # Define the Airflow task to retrieve data from various sources
    @task
    def fetch_business_france_data():
        get_data_from_sources()

    # Define the Airflow task to convert this data into vectors and store them in a Chroma database for RAG
    @task
    def build_vector_database():
        return build_tech_trends_vector_db()