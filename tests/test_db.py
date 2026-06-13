"""Offline unit tests for the direct-to-Postgres writer (no DB needed).

Validates the pure SQL builders and the in-memory COPY buffer serialization.
Run:  source .venv/bin/activate && pytest -q
"""
import pandas as pd

import ingest.prices as P
from load import db


def test_build_copy_sql():
    copy = db.build_copy_sql('"raw"."daily_prices"', P.PRICE_COLUMNS)
    assert copy.startswith('COPY "raw"."daily_prices" ("symbol", "date"')
    assert "FORMAT csv, NULL ''" in copy


def test_build_upsert_sql_prices():
    up = db.build_upsert_sql(
        "raw", "daily_prices", P.PRICE_COLUMNS, ["symbol", "date"], "_stage_daily_prices"
    )
    assert 'INSERT INTO "raw"."daily_prices"' in up
    assert 'ON CONFLICT ("symbol", "date") DO UPDATE SET' in up
    assert '"close" = EXCLUDED."close"' in up
    # conflict-key columns must NOT appear in the SET clause
    assert '"symbol" = EXCLUDED."symbol"' not in up


def test_build_upsert_sql_all_keys_do_nothing():
    up = db.build_upsert_sql("raw", "t", ["a", "b"], ["a", "b"], "_stage_t")
    assert "DO NOTHING" in up


def test_df_to_buffer_nulls_and_dates():
    df = pd.DataFrame(
        {
            "symbol": ["AAPL", "AAPL"],
            "date": ["2024-01-02", "2024-01-03"],
            "open": [1.0, None],
            "high": [2.0, 2.0],
            "low": [1.0, 1.0],
            "close": [1.5, 1.6],
            "adj_close": [1.5, 1.6],
            "volume": [100, None],
        }
    )
    lines = db._df_to_buffer(df, P.PRICE_COLUMNS).getvalue().strip().split("\n")
    assert lines[0] == "AAPL,2024-01-02,1.0,2.0,1.0,1.5,1.5,100.0"
    # NaN open & volume serialize to empty fields -> loaded as SQL NULL
    assert lines[1] == "AAPL,2024-01-03,,2.0,1.0,1.6,1.6,"
