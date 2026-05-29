"""Macro / market indices reference.

These are the broad-market and rates/volatility benchmarks. yfinance exposes
them via the same chart API as ordinary tickers, using the '^' caret prefix.
They are kept separate from the equity universe because they are *not* tradable
securities — they have no shares, no exchange listing, and feed dashboards as
context series rather than holdings.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from config import settings

# yahoo_symbol, display name, category
MACRO_INDICES: list[tuple[str, str, str]] = [
    ("^GSPC", "S&P 500", "equity_broad"),
    ("^DJI", "Dow Jones Industrial Average", "equity_broad"),
    ("^IXIC", "NASDAQ Composite", "equity_broad"),
    ("^NDX", "NASDAQ-100", "equity_broad"),
    ("^RUT", "Russell 2000", "equity_broad"),
    ("^VIX", "CBOE Volatility Index", "volatility"),
    ("^TNX", "Treasury Yield 10 Years", "rates"),
    ("^TYX", "Treasury Yield 30 Years", "rates"),
    ("^FVX", "Treasury Yield 5 Years", "rates"),
    ("DX-Y.NYB", "US Dollar Index (DXY)", "fx"),
]


def macro_indices_df() -> pd.DataFrame:
    return pd.DataFrame(
        MACRO_INDICES, columns=["yahoo_symbol", "index_name", "category"]
    )


def write_macro_indices() -> Path:
    out = settings.reference_dir / "macro_indices.csv"
    macro_indices_df().to_csv(out, index=False)
    print(f"✅ wrote {len(MACRO_INDICES)} macro indices -> {out}")
    return out


if __name__ == "__main__":
    write_macro_indices()
