{% macro document_matches(seed, mapping, entity) %}
with entities as (
    select {{ entity }}_id as entity_id, {{ entity }}_name as entity_name
    from {{ ref(seed) }}
),

names as (
    select entity_id, entity_name as term from entities
    union distinct
    select e.entity_id, trim(m.raw_name)
    from {{ ref(mapping) }} m
    join entities e on lower(trim(m.standardized_name)) = lower(e.entity_name)
    where trim(m.raw_name) != ''
),

terms as (
    select
        entity_id,
        term,
        concat('%', replace(replace(replace(lower(term), chr(92), repeat(chr(92), 2)), '_', r'\_'), '%', r'\%'), '%') as pattern
    from names
),

documents as (
    select
        document_id,
        publication_date,
        concat(coalesce(document_title, ''), '\n', coalesce(document_text, '')) as content
    from {{ ref('int_raw_documents') }}
),

matches as (
    select distinct d.document_id, t.entity_id
    from documents d
    cross join terms t
    where case
        when lower(d.content) not like t.pattern then false
        -- A standalone letter may be an initial, a funding round or a formula.
        when t.term in ('C', 'P', 'R') then
            regexp_contains(
                d.content,
                concat(
                    r'(?i:\b(?:written in|coded in|programming in|using|in|with|learning|language|for)\s+)',
                    t.term, r'($|[^\pL\pN_+#])',
                    r'|(^|[^\pL\pN_])', t.term,
                    r'(?i:\s+(?:language|programming|compiler|package|code|library|bindings|runtime|developer|scripts?)\b)'
                )
            )
        else
            -- Match literal names at word boundaries, including C++ and names with dots.
            regexp_contains(
                d.content,
                concat(
                    if(t.term in ('TURN', 'STUN', 'Go', 'Arm', 'Ray', 'Hex', 'Block', 'Wing', 'Lean', 'Cube', 'Vera'), '', '(?i)'),
                    r'(^|[^\pL\pN_])\Q', t.term, r'\E',
                    r'($|[^\pL\pN_])'
                )
            )
    end
)

select d.document_id, d.publication_date, m.entity_id
from (
    select document_id, min(publication_date) as publication_date
    from documents
    group by document_id
) d
left join matches m using (document_id)
{% endmacro %}

{% macro entity_flag_columns(seed, entity) %}
    {% set lookup %}
        select {{ entity }}_id, {{ entity }}_name
        from {{ ref(seed) }}
        order by 1
    {% endset %}
    {% set columns = {} %}
    {% set used = [] %}
    {% if execute %}
        {% for id, name in run_query(lookup).rows %}
            {% set slug = modules.re.sub('[^a-z0-9]+', '_', name.lower().replace('++', ' plus plus ')).strip('_') %}
            {% if not slug or slug in used or not modules.re.fullmatch('[A-Za-z0-9_]+', id) %}
                {{ exceptions.raise_compiler_error('Invalid ID or duplicate flag name in ' ~ seed ~ ': ' ~ name) }}
            {% endif %}
            {% do used.append(slug) %}
            {% do columns.update({id: "flag_" ~ slug}) %}
        {% endfor %}
        {% if not columns %}
            {{ exceptions.raise_compiler_error('Empty seed: ' ~ seed) }}
        {% endif %}
    {% endif %}

    {{ return(columns) }}
{% endmacro %}

{% macro document_flags(seed, mapping, entity) %}
    {% set columns = entity_flag_columns(seed, entity) %}
    with document_entities as (
        {{ document_matches(seed, mapping, entity) }}
    )

    -- Each matched pair is unique, so COUNT yields 0 or 1 even across feeds.
    select *
    from document_entities
    pivot (count(*) for entity_id in (
        {% for id, flag in columns.items() %}
            '{{ id }}' as {{ flag }}{{ ',' if not loop.last }}
        {% endfor %}
    ))
{% endmacro %}
