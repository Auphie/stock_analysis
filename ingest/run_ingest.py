"""CLI entrypoint for the ingestion layer.

Examples
--------
    python -m ingest.run_ingest symbols            # load symbol universe + indices -> Postgres
    python -m ingest.run_ingest prices --sample    # POC: indices + a few tickers -> Postgres
    python -m ingest.run_ingest prices --all        # full US-listed universe, 10y -> Postgres
    python -m ingest.run_ingest prices --tickers AAPL MSFT ^GSPC
    python -m ingest.run_ingest prices --sample --sink csv   # write CSVs instead

Default sink is the database (Postgres). Use --sink {db,csv,both}.
"""
from __future__ import annotations

import argparse

from ingest import indices, prices, symbols


def main() -> None:
    p = argparse.ArgumentParser(prog="ingest")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("symbols", help="load the US-listed symbol universe + macro index reference")
    sp.add_argument("--sink", choices=["db", "csv", "both"], default="db")

    pp = sub.add_parser("prices", help="download daily OHLCV")
    g = pp.add_mutually_exclusive_group(required=True)
    g.add_argument("--sample", action="store_true", help="small POC set")
    g.add_argument("--all", action="store_true", help="full US-listed universe")
    g.add_argument("--tickers", nargs="+", help="explicit ticker list")
    pp.add_argument("--years", type=int, default=None, help="override HISTORY_YEARS")
    pp.add_argument("--sink", choices=["db", "csv", "both"], default="db",
                    help="where to load: Postgres (default), CSV, or both")
    pp.add_argument("--resume", action="store_true",
                    help="skip symbols already present in raw.daily_prices")

    args = p.parse_args()

    if args.cmd == "symbols":
        symbols.write_symbol_universe(sink=args.sink)
        indices.write_macro_indices(sink=args.sink)
    elif args.cmd == "prices":
        if args.sample:
            prices.ingest_sample(years=args.years, sink=args.sink, resume=args.resume)
        elif args.all:
            prices.ingest_all(years=args.years, sink=args.sink, resume=args.resume)
        else:
            prices.ingest_prices(args.tickers, years=args.years,
                                 sink=args.sink, resume=args.resume)


if __name__ == "__main__":
    main()
