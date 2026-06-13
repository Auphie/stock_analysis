"""Daily OHLCV ingestion via yfinance.

Design notes
------------
* yfinance can download many tickers in a single call (`yf.download([...])`),
  which is far faster and friendlier to Yahoo than one request per symbol.
  We chunk the universe into BATCH_SIZE groups and parallelise with threads.
* The output is tidy/long format (one row per symbol-date) written as CSV,
  partitioned per batch so a failure mid-run never corrupts earlier output and
  the loader can COPY each file independently.
* `auto_adjust=False` keeps both raw `close` and `adj_close` so dbt can compute
  split/dividend-adjusted returns downstream.
* Indices ('^GSPC', ...) flow through exactly the same path.
"""
from __future__ import annotations

import datetime as dt
import logging
from pathlib import Path

import pandas as pd
import yfinance as yf
from tenacity import retry, stop_after_attempt, wait_exponential
from tqdm import tqdm

from config import settings
from ingest.indices import MACRO_INDICES
from load import db

# yfinance logs a noisy "possibly delisted / no timezone found" line for every
# unresolvable ticker. We expect a few (recent IPOs, odd symbols), so quiet it
# to errors-only — the per-batch summary below reports real failures.
logging.getLogger("yfinance").setLevel(logging.CRITICAL)

# A small, well-known set for the --sample POC (stocks + ETFs + indices).
SAMPLE_TICKERS = [
    "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA",  # mega-cap stocks
    "SPY", "QQQ", "DIA", "IWM", "SOXQ", "VTI",                # major ETFs
] + [idx[0] for idx in MACRO_INDICES]                          # macro indices

PRICE_COLUMNS = ["symbol", "date", "open", "high", "low", "close", "adj_close", "volume"]


def _start_date(years: int) -> str:
    return (dt.date.today() - dt.timedelta(days=365 * years + 5)).isoformat()


def _chunks(seq: list[str], size: int):
    for i in range(0, len(seq), size):
        yield seq[i : i + size]


def _tidy(raw: pd.DataFrame, tickers: list[str]) -> pd.DataFrame:
    """Reshape yfinance's wide (MultiIndex column) frame to long/tidy rows."""
    if raw.empty:
        return pd.DataFrame(columns=PRICE_COLUMNS)

    # Single-ticker downloads come back without the ticker column level.
    if not isinstance(raw.columns, pd.MultiIndex):
        raw.columns = pd.MultiIndex.from_product([raw.columns, [tickers[0]]])

    long = (
        raw.stack(level=1, future_stack=True)
        .rename_axis(index=["date", "symbol"])
        .reset_index()
        .rename(
            columns={
                "Open": "open",
                "High": "high",
                "Low": "low",
                "Close": "close",
                "Adj Close": "adj_close",
                "Volume": "volume",
            }
        )
    )
    for col in PRICE_COLUMNS:
        if col not in long.columns:
            long[col] = pd.NA
    long = long.dropna(subset=["open", "high", "low", "close"], how="all")
    # Normalise to a plain YYYY-MM-DD string so it loads cleanly into a
    # Postgres `date` column (avoids a trailing '00:00:00' time component).
    long["date"] = pd.to_datetime(long["date"]).dt.strftime("%Y-%m-%d")
    return long[PRICE_COLUMNS].sort_values(["symbol", "date"])


@retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=2, max=60))
def _download_batch(tickers: list[str], start: str) -> pd.DataFrame:
    raw = yf.download(
        tickers=tickers,
        start=start,
        interval="1d",
        auto_adjust=False,
        actions=False,
        group_by="column",
        threads=settings.max_threads,
        progress=False,
    )
    return _tidy(raw, tickers)


def _already_loaded_symbols(conn) -> set[str]:
    """Symbols that already have at least one row in raw.daily_prices."""
    with conn.cursor() as cur:
        cur.execute(f"SELECT DISTINCT symbol FROM {settings.pgschema_raw}.daily_prices")
        return {r[0] for r in cur.fetchall()}


def ingest_prices(
    tickers: list[str],
    years: int | None = None,
    sink: str = "db",
    resume: bool = False,
) -> int:
    """Download `years` of daily bars for `tickers` and load them.

    sink="db"   -> UPSERT each batch directly into raw.daily_prices (default)
    sink="csv"  -> write partitioned CSVs to data/csv/prices
    sink="both" -> do both
    resume=True -> skip symbols already present in raw.daily_prices (db sinks)

    Each batch is loaded and committed independently, so interrupting the run
    (Ctrl-C) or a single bad batch never loses what's already ingested — just
    re-run with --resume to continue.
    """
    years = years or settings.history_years
    start = _start_date(years)
    to_db = sink in ("db", "both")
    to_csv = sink in ("csv", "both")
    if not (to_db or to_csv):
        raise ValueError(f"invalid sink {sink!r}; use 'db', 'csv' or 'both'")

    out_dir = settings.csv_dir / "prices"
    if to_csv:
        out_dir.mkdir(parents=True, exist_ok=True)

    conn = None
    if to_db:
        conn = db.connect()
        db.ensure_schema(conn)  # make sure raw.daily_prices exists

    if resume and to_db:
        done = _already_loaded_symbols(conn)
        kept = [t for t in tickers if t not in done]
        print(f"  • resume: skipping {len(tickers) - len(kept):,} already-loaded symbols")
        tickers = kept

    batches = list(_chunks(tickers, settings.batch_size))
    print(f"▶ {len(tickers):,} tickers in {len(batches)} batches, from {start} -> sink={sink}")

    total_rows = 0
    failed: list[str] = []
    interrupted = False
    try:
        for i, batch in enumerate(tqdm(batches, desc="batches")):
            try:
                frame = _download_batch(batch, start)
            except Exception as exc:  # noqa: BLE001 — log & continue, don't lose the run
                print(f"  ⚠ batch {i} failed after retries: {exc}")
                failed.extend(batch)
                continue
            if frame.empty:
                continue
            got = set(frame["symbol"].unique())
            failed.extend(t for t in batch if t not in got)
            if to_csv:
                frame.to_csv(out_dir / f"prices_part_{i:05d}.csv", index=False)
            if to_db:
                db.upsert(conn, "daily_prices", frame, PRICE_COLUMNS, ["symbol", "date"])
            total_rows += len(frame)
    except KeyboardInterrupt:
        interrupted = True
        print("\n⏹ interrupted — progress so far is committed. "
              "Re-run with `--resume` to continue.")
    finally:
        if conn is not None:
            conn.close()

    dest = []
    if to_db:
        dest.append(f"{settings.pgschema_raw}.daily_prices")
    if to_csv:
        dest.append(str(out_dir))
    status = "partial (interrupted)" if interrupted else "complete"
    print(f"✅ ingest {status}: {total_rows:,} price rows -> {', '.join(dest)}")
    if failed:
        print(f"  • {len(failed):,} symbols returned no data "
              f"(delisted / no history): {', '.join(failed[:10])}"
              f"{' …' if len(failed) > 10 else ''}")
    return total_rows


def ingest_sample(years: int | None = None, sink: str = "db", resume: bool = False) -> int:
    return ingest_prices(SAMPLE_TICKERS, years=years, sink=sink, resume=resume)


def ingest_all(years: int | None = None, sink: str = "db", resume: bool = False) -> int:
    """Ingest the full US-listed universe + macro indices."""
    return ingest_prices(_universe_tickers(), years=years, sink=sink, resume=resume)


def _universe_tickers() -> list[str]:
    """Pull the ticker universe from raw.symbols (preferred), else the CSV."""
    macro = [idx[0] for idx in MACRO_INDICES]
    try:
        conn = db.connect()
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT yahoo_symbol FROM {settings.pgschema_raw}.symbols "
                "WHERE yahoo_symbol IS NOT NULL"
            )
            rows = [r[0] for r in cur.fetchall()]
        conn.close()
        if rows:
            return rows + macro
    except Exception:  # noqa: BLE001 — DB not populated yet; fall back to CSV
        pass

    sym_csv = settings.reference_dir / "symbols.csv"
    if sym_csv.exists():
        universe = pd.read_csv(sym_csv)
        return universe["yahoo_symbol"].dropna().unique().tolist() + macro
    raise FileNotFoundError(
        "No symbol universe found — run `make symbols` first (loads raw.symbols)."
    )


if __name__ == "__main__":
    ingest_sample()
