"""Publish both aggregates atomically without a persistent mentions table."""

import json
import re
from typing import Any

from google.cloud import bigquery

from tech_trends.storage import settings
from tech_trends.storage.bigquery import get_bigquery_client

DATES = {"first_appearance_date": "DATE", "last_appearance_date": "DATE"}
TABLES = {
    "raw_technologies": dict(
        technology_id="STRING",
        technology_name="STRING",
        technology_category="STRING",
        **DATES,
        number_of_appearances="INT64",
        number_of_appearances_over_past_two_weeks="INT64",
        number_of_appearances_over_previous_two_weeks="INT64",
        number_of_appearances_over_past_three_months="INT64",
        number_of_distinct_sources="INT64",
        number_of_adoption_mentions="INT64",
    ),
    "raw_company_technologies": dict(
        company_id="STRING",
        company_name="STRING",
        technology_id="STRING",
        relationship_type="STRING",
        **DATES,
        number_of_joint_appearances="INT64",
        number_of_joint_appearances_over_past_two_weeks="INT64",
    ),
}


def publish(technologies: list[dict[str, Any]], pairs: list[dict[str, Any]]) -> None:
    if not technologies or not pairs:
        raise ValueError("Refusing to publish empty snapshots")
    client = get_bigquery_client()
    if not re.fullmatch(r"[a-z0-9-]+", client.project):
        raise ValueError("Invalid project ID")
    statements = ["BEGIN TRANSACTION;"]
    params = []
    for (name, fields), rows in zip(TABLES.items(), (technologies, pairs), strict=True):
        target = f"{client.project}.{settings.BQ_RAW_DATASET}.{name}"
        schema = [
            bigquery.SchemaField(k, v, mode="REQUIRED") for k, v in fields.items()
        ]
        client.create_table(bigquery.Table(target, schema=schema), exists_ok=True)
        params.append(bigquery.ScalarQueryParameter(name, "STRING", json.dumps(rows)))
        values = ", ".join(
            f"CAST(JSON_VALUE(item, '$.{k}') AS {v})" for k, v in fields.items()
        )
        statements.extend(
            [
                f"DELETE FROM `{target}` WHERE TRUE;",
                f"INSERT INTO `{target}` ({', '.join(fields)}) SELECT {values} FROM UNNEST(JSON_QUERY_ARRAY(@{name})) AS item;",
            ]
        )
    statements.append("COMMIT TRANSACTION;")
    config = bigquery.QueryJobConfig(
        query_parameters=params, maximum_bytes_billed=100_000_000
    )
    client.query("\n".join(statements), job_config=config).result()
