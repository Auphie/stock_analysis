-- One row per tradable/observable series: stocks, ETFs and macro indices,
-- unified so facts can join to a single dimension.
with equities as (
    select
        symbol,
        security_name        as name,
        exchange,
        security_type        as security_type   -- STOCK | ETF
    from {{ ref('stg_symbols') }}
),

indices as (
    select
        yahoo_symbol         as symbol,
        index_name           as name,
        'INDEX'              as exchange,
        'INDEX'              as security_type
    from {{ ref('stg_macro_indices') }}
),

unioned as (
    select * from equities
    union all
    select * from indices
)

select
    {{ dbt_utils.generate_surrogate_key(['symbol']) }} as security_key,
    symbol,
    name,
    exchange,
    security_type
from unioned
