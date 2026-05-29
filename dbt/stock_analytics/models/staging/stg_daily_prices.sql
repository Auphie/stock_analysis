with source as (
    select * from {{ source('raw', 'daily_prices') }}
)

select
    symbol,
    date::date                                as trade_date,
    open::numeric                             as open,
    high::numeric                             as high,
    low::numeric                              as low,
    close::numeric                            as close,
    adj_close::numeric                        as adj_close,
    volume::numeric                           as volume,
    -- indices carry a '^' prefix in Yahoo's namespace
    case when symbol like '^%' or symbol like '%-Y.NYB'
         then true else false end             as is_index
from source
where close is not null
