SELECT
    document_id,
    document_title,
    document_text,
    publication_date,
    DATE(ingested_at) as ingested_date
FROM
    {{ ref('stg_raw_documents') }}