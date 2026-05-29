with source as (
    select * from {{ source('raw', 'macro_indices') }}
)

select
    yahoo_symbol,
    index_name,
    category                 -- equity_broad | volatility | rates | fx
from source
