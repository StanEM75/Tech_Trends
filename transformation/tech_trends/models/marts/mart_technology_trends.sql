{% set flags = entity_flag_columns('seed_technologies', 'technology') %}

with daily as (
    select
        publication_date,
        count(*) as total_documents,
        {% for flag in flags.values() %}
            sum({{ flag }}) as {{ flag }}{{ ',' if not loop.last }}
        {% endfor %}
    from {{ ref('mart_document_technologies') }}
    where publication_date is not null
    group by publication_date
),

mentions as (
    select *
    from daily
    unpivot (number_of_mentions for technology_id in (
        {% for id, flag in flags.items() %}
            {{ flag }} as '{{ id }}'{{ ',' if not loop.last }}
        {% endfor %}
    ))
)

select
    publication_date,
    technology_id,
    technology_name,
    number_of_mentions,
    total_documents,
    safe_divide(number_of_mentions, total_documents) as share_of_voice
from mentions
join {{ ref('seed_technologies') }} using (technology_id)
