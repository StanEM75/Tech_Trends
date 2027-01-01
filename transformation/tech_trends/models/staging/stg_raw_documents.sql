SELECT
    relative_path,
    gcs_uri,
    content_hash,
    size_bytes,
    title as document_title,
    source_url,
    newsletter_url,
    document_id,
    document_text,
    publication_date,
    source_domain,
    ingested_at
FROM
    {{ source('tech_trends_raw', 'raw_documents') }}