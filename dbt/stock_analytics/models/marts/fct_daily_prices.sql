{{
  config(
    materialized = 'incremental',
    unique_key = ['security_key', 'trade_date'],
    incremental_strategy = 'delete+insert',
    indexes = [
      {'columns': ['trade_date']},
      {'columns': ['security_key']},
    ]
  )
}}

-- Grain: one row per security per trading day, with returns pre-computed.
-- Incremental so daily refreshes only process new dates, not 10y every run.
with returns as (
    select * from {{ ref('int_daily_returns') }}
),

dim as (
    select security_key, symbol, security_type from {{ ref('dim_securities') }}
)

select
    d.security_key,
    r.symbol,
    d.security_type,
    r.trade_date,
    r.close,
    r.adj_close,
    r.volume,
    r.daily_return,
    r.log_return
from returns r
join dim d using (symbol)

{% if is_incremental() %}
where r.trade_date > (select coalesce(max(trade_date), '1900-01-01') from {{ this }})
{% endif %}
