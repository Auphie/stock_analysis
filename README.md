# stock_analysis

A reproducible pipeline that dumps historical US equity-market data into
PostgreSQL and models it with **dbt**. yfinance → CSV → Postgres (`raw`) → dbt
(`analytics`). CSV is the quick-POC path; the same CSVs load straight into
Postgres for the production path.

```
 Nasdaq Trader dir ─┐
 yfinance OHLCV  ───┼─▶ ingest/  ──▶ data/csv/*.csv ──▶ load/ ──▶ Postgres.raw ──▶ dbt ──▶ Postgres.analytics
 macro indices  ────┘                                                                      (staging→intermediate→marts)
```

## Layout

| Path | What |
|---|---|
| `config/settings.py` | Typed env settings (pydantic), reads `.env` |
| `ingest/symbols.py` | Full US-listed universe from Nasdaq Trader symbol directory |
| `ingest/indices.py` | Macro indices (`^GSPC`, `^DJI`, `^IXIC`, `^TYX`, `^VIX`, …) |
| `ingest/prices.py` | Batched, threaded, retrying yfinance OHLCV → partitioned CSV |
| `ingest/run_ingest.py` | CLI: `symbols` / `prices --sample|--all|--tickers` |
| `load/load_postgres.py` | Bulk `COPY` CSV → `raw`, idempotent UPSERT for prices |
| `sql/schema.sql` | `raw` + `analytics` schemas and landing tables |
| `dbt/stock_analytics/` | dbt project (sources, staging, intermediate, marts, tests) |
| `docs/hierarchy.md` | Index ↔ stock ↔ ETF relationships + authoritative sources |
| `tests/test_ingest.py` | Offline unit tests for the ingestion transforms |

## Quickstart

```bash
cd stock_analysis
make setup                         # creates ./.venv (prompt: stock_analysis) + installs requirements
source .venv/bin/activate
cp .env.example .env               # set your Postgres creds

# Postgres must be running and the DB created:
#   createdb stock_analysis
make db-init                       # schemas + landing tables

make symbols                       # ~8,000+ symbols + macro indices -> data/reference
make ingest-sample                 # POC: indices + a handful of tickers -> data/csv
make load                          # COPY CSVs into raw.*
cd dbt/stock_analytics && dbt deps && cd ../..   # one-time: fetch dbt_utils
make dbt-build                     # build + test analytics models
```

### Full historical dump (all US-listed, 10 years)

```bash
make symbols
make ingest-full      # downloads the whole universe — minutes to hours, ~GBs of CSV
make load
make dbt-build
```

`HISTORY_YEARS`, `BATCH_SIZE`, `MAX_THREADS` are tunable in `.env`.

## Analytics models (`analytics` schema)

- `dim_securities` — unified dimension: stocks, ETFs, indices.
- `fct_daily_prices` — **incremental** fact, one row per security/day, with daily + log returns.
- `mart_moving_averages` — SMA 20/50/200, annualised 21-day realised vol, 50d-vs-200d regime.
- `mart_index_vs_constituents` — index/ETF return vs its constituents' (weighted) average return; tracking diff.

The index/ETF → constituent hierarchy is a curated, version-controlled dbt seed
(`seeds/index_membership.csv`) — see `docs/hierarchy.md` for why it's a
many-to-many graph and where to source the full lists.

## Verified

- `dbt parse` — all models, sources, refs, Jinja and macros compile cleanly.
- `pytest` — ingestion transforms (symbol parsing, ETF flag, `BRK.B→BRK-B`,
  exchange mapping, wide→long price reshape) pass on synthetic data.

> Note: live yfinance/Nasdaq fetches require normal internet (your Mac is fine).
> The transforms were validated offline with synthetic fixtures.
