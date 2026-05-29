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
from pathlib import Path

import pandas as pd
import yfinance as yf
from tenacity import retry, stop_after_attempt, wait_exponential
from tqdm import tqdm

from config import settings
from ingest.indices import MACRO_INDICES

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


def ingest_prices(tickers: list[str], years: int | None = None) -> Path:
    """Download `years` of daily bars for `tickers`, writing partitioned CSVs.

    Returns the directory containing the CSV partitions.
    """
    years = years or settings.history_years
    start = _start_date(years)
    out_dir = settings.csv_dir / "prices"
    out_dir.mkdir(parents=True, exist_ok=True)

    batches = list(_chunks(tickers, settings.batch_size))
    print(f"▶ {len(tickers):,} tickers in {len(batches)} batches, from {start}")

    total_rows = 0
    for i, batch in enumerate(tqdm(batches, desc="batches")):
        try:
            frame = _download_batch(batch, start)
        except Exception as exc:  # noqa: BLE001 — log & continue, don't lose the run
            print(f"  ⚠ batch {i} failed after retries: {exc}")
            continue
        if frame.empty:
            continue
        part = out_dir / f"prices_part_{i:05d}.csv"
        frame.to_csv(part, index=False)
        total_rows += len(frame)

    print(f"✅ wrote {total_rows:,} price rows -> {out_dir}")
    return out_dir


def ingest_sample(years: int | None = None) -> Path:
    return ingest_prices(SAMPLE_TICKERS, years=years)


def ingest_all(years: int | None = None) -> Path:
    """Ingest the full US-listed universe + macro indices."""
    sym_csv = settings.reference_dir / "symbols.csv"
    if not sym_csv.exists():
        raise FileNotFoundError(
            "symbols.csv not found — run `make symbols` (ingest.run_ingest symbols) first."
        )
    universe = pd.read_csv(sym_csv)
    tickers = universe["yahoo_symbol"].dropna().unique().tolist()
    tickers += [idx[0] for idx in MACRO_INDICES]
    return ingest_prices(tickers, years=years)


if __name__ == "__main__":
    ingest_sample()
