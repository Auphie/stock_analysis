"""Typed, env-driven settings shared by the ingestion and loading layers.

Reads from a .env file (see .env.example). Using pydantic-settings keeps the
config validated and in one place, instead of scattering os.getenv() calls.
"""
from __future__ import annotations

from functools import cached_property
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Postgres
    pghost: str = "localhost"
    pgport: int = 5432
    pgdatabase: str = "stock_analysis"
    pguser: str = "postgres"
    pgpassword: str = "postgres"
    pgschema_raw: str = "raw"
    pgschema_analytics: str = "analytics"

    # Ingestion
    history_years: int = 10
    batch_size: int = 200
    max_threads: int = 8
    data_dir: Path = Field(default=PROJECT_ROOT / "data")

    @cached_property
    def sqlalchemy_url(self) -> str:
        return (
            f"postgresql+psycopg2://{self.pguser}:{self.pgpassword}"
            f"@{self.pghost}:{self.pgport}/{self.pgdatabase}"
        )

    @cached_property
    def csv_dir(self) -> Path:
        p = Path(self.data_dir) / "csv"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @cached_property
    def reference_dir(self) -> Path:
        p = Path(self.data_dir) / "reference"
        p.mkdir(parents=True, exist_ok=True)
        return p


settings = Settings()
