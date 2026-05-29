-- The curated hierarchy (index/ETF -> constituents) lives as a version-
-- controlled dbt seed so it ships with the project and is easy to diff.
with seed as (
    select * from {{ ref('index_membership') }}
)

select
    parent_symbol,
    parent_type,             -- 'INDEX' | 'ETF'
    member_symbol,
    weight,
    as_of_date
from seed
