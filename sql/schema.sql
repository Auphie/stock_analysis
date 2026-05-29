-- ────────────────────────────────────────────────────────────────────────
-- stock_analysis :: raw landing schema
-- Run once:  psql ... -f sql/schema.sql   (or `make db-init`)
--
-- These tables receive the CSVs produced by the ingestion layer verbatim.
-- All transformation/modelling happens downstream in dbt (analytics schema),
-- so this layer stays a thin, append/replace-able landing zone.
-- ────────────────────────────────────────────────────────────────────────

CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS analytics;

-- Symbol universe (from Nasdaq Trader symbol directory) ------------------
-- Idempotent: re-running db-init will NOT drop data. Use `make db-reset`
-- when you deliberately want to rebuild the schema from scratch.
CREATE TABLE IF NOT EXISTS raw.symbols (
    symbol         text PRIMARY KEY,
    security_name  text,
    exchange       text,
    is_etf         boolean,
    is_test_issue  boolean,
    source_file    text,
    yahoo_symbol   text,
    security_type  text          -- 'STOCK' | 'ETF'
);

-- Macro / market indices reference --------------------------------------
CREATE TABLE IF NOT EXISTS raw.macro_indices (
    yahoo_symbol text PRIMARY KEY,
    index_name   text,
    category     text             -- equity_broad | volatility | rates | fx
);

-- Index / ETF -> constituent membership (many-to-many) ------------------
CREATE TABLE IF NOT EXISTS raw.index_membership (
    parent_symbol  text,          -- index or ETF (e.g. ^GSPC, QQQ, SOXQ)
    parent_type    text,          -- 'INDEX' | 'ETF'
    member_symbol  text,          -- constituent ticker (e.g. AAPL)
    weight         numeric,       -- portfolio weight if known (ETFs), else NULL
    as_of_date     date,
    PRIMARY KEY (parent_symbol, member_symbol)
);

-- Daily OHLCV for stocks, ETFs AND indices ------------------------------
CREATE TABLE IF NOT EXISTS raw.daily_prices (
    symbol     text     NOT NULL,
    date       date     NOT NULL,
    open       double precision,
    high       double precision,
    low        double precision,
    close      double precision,
    adj_close  double precision,
    volume     double precision,
    PRIMARY KEY (symbol, date)
);

-- Helpful indexes for the analytics layer
CREATE INDEX IF NOT EXISTS idx_daily_prices_date   ON raw.daily_prices (date);
CREATE INDEX IF NOT EXISTS idx_daily_prices_symbol ON raw.daily_prices (symbol);
