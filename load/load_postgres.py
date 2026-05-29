"""Bulk-load the ingested CSVs into Postgres `raw` schema.

Uses psycopg2's COPY (the fast path — Postgres' native bulk loader) rather than
row-by-row INSERTs. Price partitions are loaded into a staging table and then
UPSERTed into raw.daily_prices so re-running is idempotent.
"""
from __future__ import annotations

from pathlib import Path

import psycopg2
from psycopg2 import sql

from config import settings


def _conn():
    return psycopg2.connect(
        host=settings.pghost,
        port=settings.pgport,
        dbname=settings.pgdatabase,
        user=settings.pguser,
        password=settings.pgpassword,
    )


def _copy_csv(cur, table: str, csv_path: Path, columns: list[str]) -> None:
    cols = sql.SQL(", ").join(map(sql.Identifier, columns))
    stmt = sql.SQL("COPY {}.{} ({}) FROM STDIN WITH (FORMAT csv, HEADER true)").format(
        sql.Identifier(settings.pgschema_raw), sql.Identifier(table), cols
    )
    with open(csv_path, "r") as fh:
        cur.copy_expert(stmt.as_string(cur), fh)


def load_reference(cur) -> None:
    ref = settings.reference_dir
    if (ref / "symbols.csv").exists():
        cur.execute("TRUNCATE raw.symbols")
        _copy_csv(cur, "symbols", ref / "symbols.csv",
                  ["symbol", "security_name", "exchange", "is_etf",
                   "is_test_issue", "source_file", "yahoo_symbol", "security_type"])
        print("  • loaded raw.symbols")
    if (ref / "macro_indices.csv").exists():
        cur.execute("TRUNCATE raw.macro_indices")
        _copy_csv(cur, "macro_indices", ref / "macro_indices.csv",
                  ["yahoo_symbol", "index_name", "category"])
        print("  • loaded raw.macro_indices")
    if (ref / "index_membership.csv").exists():
        cur.execute("TRUNCATE raw.index_membership")
        _copy_csv(cur, "index_membership", ref / "index_membership.csv",
                  ["parent_symbol", "parent_type", "member_symbol", "weight", "as_of_date"])
        print("  • loaded raw.index_membership")


def load_prices(cur) -> None:
    price_dir = settings.csv_dir / "prices"
    parts = sorted(price_dir.glob("prices_part_*.csv")) if price_dir.exists() else []
    if not parts:
        print("  • no price partitions found — skipping")
        return

    # Idempotent UPSERT via a TEMP staging table.
    cur.execute(
        "CREATE TEMP TABLE _stage_prices (LIKE raw.daily_prices INCLUDING DEFAULTS) "
        "ON COMMIT DROP"
    )
    for part in parts:
        with open(part, "r") as fh:
            cur.copy_expert(
                "COPY _stage_prices (symbol, date, open, high, low, close, adj_close, volume) "
                "FROM STDIN WITH (FORMAT csv, HEADER true)",
                fh,
            )
    cur.execute(
        """
        INSERT INTO raw.daily_prices AS d
            (symbol, date, open, high, low, close, adj_close, volume)
        SELECT symbol, date, open, high, low, close, adj_close, volume FROM _stage_prices
        ON CONFLICT (symbol, date) DO UPDATE SET
            open = EXCLUDED.open, high = EXCLUDED.high, low = EXCLUDED.low,
            close = EXCLUDED.close, adj_close = EXCLUDED.adj_close,
            volume = EXCLUDED.volume
        """
    )
    cur.execute("SELECT count(*) FROM raw.daily_prices")
    print(f"  • loaded prices ({len(parts)} partitions); raw.daily_prices now {cur.fetchone()[0]:,} rows")


def main() -> None:
    print("▶ loading CSVs into Postgres")
    with _conn() as conn:
        with conn.cursor() as cur:
            load_reference(cur)
            load_prices(cur)
        conn.commit()
    print("✅ load complete")


if __name__ == "__main__":
    main()
