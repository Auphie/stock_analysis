with source as (
    select * from {{ source('raw', 'symbols') }}
)

select
    symbol,
    yahoo_symbol,
    security_name,
    exchange,
    security_type,           -- 'STOCK' | 'ETF'
    coalesce(is_etf, false)  as is_etf
from source
