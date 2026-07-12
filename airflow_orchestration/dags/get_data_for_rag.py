# Mandatory imports for Airflow DAGs to work properly
from airflow.sdk import dag, task
from pendulum import datetime

# Import the function defined in 'include/scrape_sources.py' to call the source scraping
from include.scrape_sources import get_data_from_sources

@dag(
    start_date=datetime(2026,7,1),
    schedule="@daily",
    catchup=False
)

def rag_pipeline():

    # Define the Airflow task to retrieve data from Business France
    @task
    def fetch_business_france_data():
        get_data_from_sources()