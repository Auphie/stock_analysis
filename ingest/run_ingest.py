"""CLI entrypoint for the ingestion layer.

Examples
--------
    python -m ingest.run_ingest symbols            # build symbol universe + indices ref
    python -m ingest.run_ingest prices --sample    # POC: indices + a few tickers
    python -m ingest.run_ingest prices --all        # full US-listed universe, 10y
    python -m ingest.run_ingest prices --tickers AAPL MSFT ^GSPC
"""
from __future__ import annotations

import argparse

from ingest import indices, prices, symbols


def main() -> None:
    p = argparse.ArgumentParser(prog="ingest")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("symbols", help="build the US-listed symbol universe + macro index reference")

    pp = sub.add_parser("prices", help="download daily OHLCV")
    g = pp.add_mutually_exclusive_group(required=True)
    g.add_argument("--sample", action="store_true", help="small POC set")
    g.add_argument("--all", action="store_true", help="full US-listed universe")
    g.add_argument("--tickers", nargs="+", help="explicit ticker list")
    pp.add_argument("--years", type=int, default=None, help="override HISTORY_YEARS")

    args = p.parse_args()

    if args.cmd == "symbols":
        symbols.write_symbol_universe()
        indices.write_macro_indices()
    elif args.cmd == "prices":
        if args.sample:
            prices.ingest_sample(years=args.years)
        elif args.all:
            prices.ingest_all(years=args.years)
        else:
            prices.ingest_prices(args.tickers, years=args.years)


if __name__ == "__main__":
    main()
