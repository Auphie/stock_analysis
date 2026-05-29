-- Per-symbol daily metrics derived with window functions over the price
-- series. Adjusted close is used for returns so splits/dividends don't create
-- artificial jumps.
with prices as (
    select * from {{ ref('stg_daily_prices') }}
),

with_lag as (
    select
        symbol,
        trade_date,
        close,
        adj_close,
        volume,
        is_index,
        lag(adj_close) over w as prev_adj_close
    from prices
    window w as (partition by symbol order by trade_date)
)

select
    symbol,
    trade_date,
    close,
    adj_close,
    volume,
    is_index,
    prev_adj_close,
    case when prev_adj_close > 0
         then adj_close / prev_adj_close - 1
    end as daily_return,
    case when prev_adj_close > 0
         then ln(adj_close / prev_adj_close)
    end as log_return
from with_lag
