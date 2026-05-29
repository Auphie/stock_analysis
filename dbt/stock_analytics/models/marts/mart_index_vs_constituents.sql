-- Compares an index/ETF's own daily return against the (weighted) average
-- return of its constituents — useful for tracking-error and "what's driving
-- the index" dashboards. Relies on the curated hierarchy seed.
with membership as (
    select * from {{ ref('stg_index_membership') }}
),

returns as (
    select symbol, trade_date, daily_return
    from {{ ref('fct_daily_prices') }}
    where daily_return is not null
),

-- Parent (index/ETF) return per day
parent_ret as (
    select
        m.parent_symbol,
        m.parent_type,
        r.trade_date,
        r.daily_return as parent_return
    from membership m
    join returns r on r.symbol = m.parent_symbol
    group by 1, 2, 3, 4
),

-- (Weighted) average constituent return per parent per day
member_ret as (
    select
        m.parent_symbol,
        r.trade_date,
        avg(r.daily_return)                                            as avg_member_return,
        sum(r.daily_return * coalesce(m.weight, 1))
            / nullif(sum(coalesce(m.weight, 1)), 0)                    as wavg_member_return,
        count(*)                                                       as n_constituents_priced
    from membership m
    join returns r on r.symbol = m.member_symbol
    group by 1, 2
)

select
    p.parent_symbol,
    p.parent_type,
    p.trade_date,
    p.parent_return,
    mr.avg_member_return,
    mr.wavg_member_return,
    mr.n_constituents_priced,
    p.parent_return - mr.wavg_member_return as tracking_diff
from parent_ret p
left join member_ret mr
    on mr.parent_symbol = p.parent_symbol
   and mr.trade_date = p.trade_date
