# stock_analysis

A reproducible pipeline that dumps historical US equity-market data into
PostgreSQL and models it with **dbt**. Ingestion writes **directly into
Postgres** (`raw`) via fast COPY + idempotent UPSERT; dbt builds the
`analytics` layer. Writing CSV partitions instead is an opt-in (`--sink csv`)
for debugging.

```
 Nasdaq Trader dir ─┐
 yfinance OHLCV  ───┼─▶ ingest/ ──(COPY + UPSERT)──▶ Postgres.raw ──▶ dbt ──▶ Postgres.analytics
 macro indices  ────┘            └ optional: --sink csv ──▶ data/csv/*.csv ──▶ load/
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
| `load/db.py` | Reusable Postgres writer: in-memory COPY + idempotent UPSERT |
| `tests/` | Offline unit tests for the ingestion transforms + DB writer |

## Quickstart

```bash
cd stock_analysis
make setup                         # creates ./.venv (prompt: stock_analysis) + installs requirements
source .venv/bin/activate
cp .env.example .env               # set your Postgres creds

# Postgres must be running and the DB created:
#   createdb stock_analysis
make db-init                       # schemas + landing tables (idempotent)

make symbols                       # ~8,000+ symbols + macro indices -> Postgres raw.*
make ingest-sample                 # POC: indices + a handful of tickers -> raw.daily_prices
cd dbt/stock_analytics && dbt deps && cd ../..   # one-time: fetch dbt_utils
make dbt-build                     # build + test analytics models
```

Ingestion writes straight to Postgres — no separate load step. (Want CSVs for
debugging? `make ingest-sample-csv` writes partitions, then `make load` COPYs
them in.)

### Full historical dump (all US-listed, 10 years)

```bash
make symbols          # ~9–10k common stocks + ETFs (preferreds/warrants/units/rights filtered out)
make ingest-full      # whole universe straight into raw.daily_prices — ~10–20 min
make ingest-resume    # if interrupted (Ctrl-C / dropped connection), continue where it left off
make dbt-build
```

Notes:

- `make symbols` keeps only common stocks and ETFs. Preferred shares (`ABR$F`),
  warrants (`ACHR.W`), units (`AIIA.U`) and rights are dropped — Yahoo 404s on
  them, so including them only wastes requests and floods the log.
- The full run takes ~10–20 min and prints a tidy progress bar; per-ticker
  "delisted / no data" noise from yfinance is silenced and summarised at the end.
- Re-running is safe and resumable: each batch UPSERTs (`ON CONFLICT
  (symbol, date)`) and commits independently, so Ctrl-C never corrupts data —
  just `make ingest-resume` to skip what's already loaded.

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
