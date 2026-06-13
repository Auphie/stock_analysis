"""Reusable PostgreSQL writer — load DataFrames straight into Postgres.

This is the direct-to-DB path (no CSV intermediate). It uses Postgres' native
bulk loader (COPY) from an in-memory buffer, which is far faster than row-by-row
INSERTs, plus an idempotent UPSERT via a TEMP staging table so re-running an
ingest never duplicates rows.

Identifiers passed here (schema/table/column names) are internal code constants,
not user input, so they are quoted and interpolated directly.
"""
from __future__ import annotations

import io

import pandas as pd
import psycopg2

from config import settings
from config.settings import PROJECT_ROOT


# ── connection ──────────────────────────────────────────────────────────
def connect():
    return psycopg2.connect(
        host=settings.pghost,
        port=settings.pgport,
        dbname=settings.pgdatabase,
        user=settings.pguser,
        password=settings.pgpassword,
    )


# ── identifier helpers ──────────────────────────────────────────────────
def _qident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _qualified(schema: str, table: str) -> str:
    return f"{_qident(schema)}.{_qident(table)}"


# ── SQL builders (pure functions — unit-testable without a DB) ───────────
def build_copy_sql(target: str, columns: list[str]) -> str:
    cols = ", ".join(_qident(c) for c in columns)
    return f"COPY {target} ({cols}) FROM STDIN WITH (FORMAT csv, NULL '')"


def build_upsert_sql(
    schema: str, table: str, columns: list[str], conflict_cols: list[str], stage: str
) -> str:
    cols = ", ".join(_qident(c) for c in columns)
    conf = ", ".join(_qident(c) for c in conflict_cols)
    updates = [c for c in columns if c not in conflict_cols]
    if updates:
        sets = ", ".join(f"{_qident(c)} = EXCLUDED.{_qident(c)}" for c in updates)
        action = f"DO UPDATE SET {sets}"
    else:
        action = "DO NOTHING"
    return (
        f"INSERT INTO {_qualified(schema, table)} ({cols})\n"
        f"SELECT {cols} FROM {_qident(stage)}\n"
        f"ON CONFLICT ({conf}) {action}"
    )


# ── COPY a DataFrame ────────────────────────────────────────────────────
def _df_to_buffer(df: pd.DataFrame, columns: list[str]) -> io.StringIO:
    buf = io.StringIO()
    df[columns].to_csv(buf, index=False, header=False, na_rep="")
    buf.seek(0)
    return buf


def copy_into(cur, target: str, df: pd.DataFrame, columns: list[str]) -> None:
    cur.copy_expert(build_copy_sql(target, columns), _df_to_buffer(df, columns))


# ── high-level operations ───────────────────────────────────────────────
def replace_table(
    conn, table: str, df: pd.DataFrame, columns: list[str], schema: str | None = None
) -> int:
    """Full refresh: TRUNCATE then COPY. Use for reference tables."""
    schema = schema or settings.pgschema_raw
    target = _qualified(schema, table)
    with conn.cursor() as cur:
        cur.execute(f"TRUNCATE {target}")
        copy_into(cur, target, df, columns)
    conn.commit()
    return len(df)


def upsert(
    conn,
    table: str,
    df: pd.DataFrame,
    columns: list[str],
    conflict_cols: list[str],
    schema: str | None = None,
) -> int:
    """Idempotent load: COPY into a TEMP stage, then INSERT ... ON CONFLICT."""
    schema = schema or settings.pgschema_raw
    if df.empty:
        return 0
    stage = f"_stage_{table}"
    with conn.cursor() as cur:
        cur.execute(
            f"CREATE TEMP TABLE {_qident(stage)} "
            f"(LIKE {_qualified(schema, table)} INCLUDING DEFAULTS) ON COMMIT DROP"
        )
        copy_into(cur, _qident(stage), df, columns)
        cur.execute(build_upsert_sql(schema, table, columns, conflict_cols, stage))
        affected = cur.rowcount
    conn.commit()
    return affected


def ensure_schema(conn=None) -> None:
    """Run sql/schema.sql (idempotent) so the target tables exist."""
    own = conn is None
    conn = conn or connect()
    schema_sql = (PROJECT_ROOT / "sql" / "schema.sql").read_text()
    with conn.cursor() as cur:
        cur.execute(schema_sql)
    conn.commit()
    if own:
        conn.close()
