-- Technical-indicator mart: rolling moving averages, annualised volatility and
-- a golden/death-cross flag. Drives "price vs trend" dashboard tiles.
with f as (
    select * from {{ ref('fct_daily_prices') }}
)

select
    security_key,
    symbol,
    security_type,
    trade_date,
    adj_close,
    daily_return,

    avg(adj_close) over (partition by symbol order by trade_date
        rows between 19 preceding and current row)   as sma_20,
    avg(adj_close) over (partition by symbol order by trade_date
        rows between 49 preceding and current row)   as sma_50,
    avg(adj_close) over (partition by symbol order by trade_date
        rows between 199 preceding and current row)  as sma_200,

    -- 21-day (≈1 month) realised volatility, annualised (√252)
    stddev_samp(daily_return) over (partition by symbol order by trade_date
        rows between 20 preceding and current row) * sqrt(252) as vol_21d_annualised,

    case
        when avg(adj_close) over (partition by symbol order by trade_date
                 rows between 49 preceding and current row)
           > avg(adj_close) over (partition by symbol order by trade_date
                 rows between 199 preceding and current row)
        then 'above'  -- 50d > 200d : bullish regime
        else 'below'
    end as sma50_vs_sma200
from f
