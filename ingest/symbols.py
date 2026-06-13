"""Build the universe of US-listed securities.

Source: Nasdaq Trader's official Symbol Directory (updated nightly, free):
    https://www.nasdaqtrader.com/dynamic/symdir/nasdaqlisted.txt   (Nasdaq)
    https://www.nasdaqtrader.com/dynamic/symdir/otherlisted.txt    (NYSE/AMEX/ARCA/...)

These pipe-delimited files are the authoritative list of every common stock,
ETF, and other security currently listed on the major US exchanges (~8,000+).
We normalise them into one tidy reference table:

    symbol | security_name | exchange | is_etf | is_test_issue | source_file

The `symbol` is also rewritten into the form yfinance expects
(BRK.B -> BRK-B), so it can flow straight into the price ingestion step.
"""
from __future__ import annotations

import io
import re
from pathlib import Path

import pandas as pd
import requests
from tenacity import retry, stop_after_attempt, wait_exponential

from config import settings
from load import db

NASDAQ_URL = "https://www.nasdaqtrader.com/dynamic/symdir/nasdaqlisted.txt"
OTHER_URL = "https://www.nasdaqtrader.com/dynamic/symdir/otherlisted.txt"

# otherlisted.txt 'Exchange' column codes -> human-readable venue
_EXCHANGE_MAP = {
    "A": "NYSE American",   # formerly AMEX
    "N": "NYSE",
    "P": "NYSE Arca",
    "Z": "Cboe BZX",
    "V": "IEX",
}


@retry(stop=stop_after_attempt(4), wait=wait_exponential(multiplier=1, max=30))
def _fetch(url: str) -> str:
    resp = requests.get(url, timeout=30, headers={"User-Agent": "stock_analysis/1.0"})
    resp.raise_for_status()
    return resp.text


def _drop_footer(text: str) -> str:
    """The files end with a 'File Creation Time: ...' line — strip it."""
    lines = [ln for ln in text.splitlines() if not ln.startswith("File Creation Time")]
    return "\n".join(lines)


def _parse_nasdaq(text: str) -> pd.DataFrame:
    df = pd.read_csv(io.StringIO(_drop_footer(text)), sep="|", dtype=str)
    return pd.DataFrame(
        {
            "symbol": df["Symbol"].str.strip(),
            "security_name": df["Security Name"].str.strip(),
            "exchange": "Nasdaq",
            "is_etf": df["ETF"].str.strip().eq("Y"),
            "is_test_issue": df["Test Issue"].str.strip().eq("Y"),
            "source_file": "nasdaqlisted",
        }
    )


def _parse_other(text: str) -> pd.DataFrame:
    df = pd.read_csv(io.StringIO(_drop_footer(text)), sep="|", dtype=str)
    return pd.DataFrame(
        {
            "symbol": df["ACT Symbol"].str.strip(),
            "security_name": df["Security Name"].str.strip(),
            "exchange": df["Exchange"].str.strip().map(_EXCHANGE_MAP).fillna("Other"),
            "is_etf": df["ETF"].str.strip().eq("Y"),
            "is_test_issue": df["Test Issue"].str.strip().eq("Y"),
            "source_file": "otherlisted",
        }
    )


def _to_yahoo_symbol(symbol: str) -> str:
    """Yahoo uses '-' where Nasdaq uses '.' for share classes (BRK.B -> BRK-B)."""
    return symbol.replace(".", "-")


# Suffixes (after a '.') that mark NON-common instruments Yahoo can't serve as a
# plain ticker: warrants, units, rights, when-issued/when-distributed.
_NON_COMMON_SUFFIXES = {"U", "UN", "W", "WS", "WT", "R", "RT", "WI", "WD", "CV"}


def _is_tradable_equity(symbol: str) -> bool:
    """Keep common stocks / ETFs; drop preferreds, warrants, units, rights.

    Yahoo Finance returns a 404 for these (e.g. preferred 'ABR$F', warrant
    'ACHR.W', unit 'AIIA.U', right 'AIIA.R'), so including them only wastes
    requests and floods the log. We keep plain tickers and genuine share
    classes like BRK.B.
    """
    if not symbol or "$" in symbol:          # '$' = preferred share
        return False
    if "." in symbol:
        _, _, suffix = symbol.partition(".")
        if suffix.upper() in _NON_COMMON_SUFFIXES:
            return False
    # plain alphabetic ticker, optionally one dotted share-class suffix
    return bool(re.fullmatch(r"[A-Z]+(\.[A-Z]{1,3})?", symbol))


def build_symbol_universe(
    drop_test_issues: bool = True, common_and_etf_only: bool = True
) -> pd.DataFrame:
    """Return the de-duplicated US-listed symbol universe.

    By default this restricts to common stocks and ETFs (the things Yahoo can
    actually serve), dropping preferreds/warrants/units/rights/test issues.
    Set common_and_etf_only=False to keep the raw directory.
    """
    frames = [_parse_nasdaq(_fetch(NASDAQ_URL)), _parse_other(_fetch(OTHER_URL))]
    universe = pd.concat(frames, ignore_index=True)

    universe = universe[universe["symbol"].notna() & (universe["symbol"] != "")]
    if drop_test_issues:
        universe = universe[~universe["is_test_issue"]]
    if common_and_etf_only:
        before = len(universe)
        universe = universe[universe["symbol"].map(_is_tradable_equity)]
        print(f"  • filtered {before - len(universe):,} non-common symbols "
              f"(preferreds/warrants/units/rights)")

    universe["yahoo_symbol"] = universe["symbol"].map(_to_yahoo_symbol)
    universe["security_type"] = universe["is_etf"].map({True: "ETF", False: "STOCK"})

    # Nasdaq sometimes lists a name on multiple feeds — keep the first.
    universe = universe.drop_duplicates(subset=["symbol"]).sort_values("symbol")
    return universe.reset_index(drop=True)


SYMBOL_COLUMNS = [
    "symbol", "security_name", "exchange", "is_etf",
    "is_test_issue", "source_file", "yahoo_symbol", "security_type",
]


def write_symbol_universe(sink: str = "db") -> pd.DataFrame:
    """Build the universe and load it (DB by default; CSV optional)."""
    universe = build_symbol_universe()
    summary = (
        f"{len(universe):,} symbols "
        f"({int(universe['is_etf'].sum()):,} ETFs, "
        f"{int((~universe['is_etf']).sum()):,} stocks)"
    )

    if sink in ("db", "both"):
        conn = db.connect()
        db.ensure_schema(conn)
        db.replace_table(conn, "symbols", universe, SYMBOL_COLUMNS)
        conn.close()
        print(f"✅ loaded {summary} -> {settings.pgschema_raw}.symbols")
    if sink in ("csv", "both"):
        out = settings.reference_dir / "symbols.csv"
        universe.to_csv(out, index=False)
        print(f"✅ wrote {summary} -> {out}")
    return universe


if __name__ == "__main__":
    write_symbol_universe()
