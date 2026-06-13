# ── stock_analysis Makefile ─────────────────────────────────────────────
# All targets assume the venv is active (source .venv/bin/activate)
# and a .env file exists (cp .env.example .env).

DBT_DIR := dbt/stock_analytics

# Load .env so PG* vars reach the recipes (psql, dbt). Make does NOT read .env
# by default — only Python/pydantic does. `export` passes them to subprocesses.
ifneq (,$(wildcard .env))
include .env
export
endif

.PHONY: help setup db-init db-reset symbols ingest-sample ingest-full \
        ingest-resume ingest-sample-csv load dbt-deps dbt-build dbt-test clean

help:
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
	  awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

setup: ## Create venv + install deps
	bash setup.sh

db-init: ## Create schemas + landing tables if missing (safe; never drops data)
	PGPASSWORD=$(PGPASSWORD) psql -h $(PGHOST) -p $(PGPORT) -U $(PGUSER) -d $(PGDATABASE) -f sql/schema.sql

db-reset: ## DESTRUCTIVE: drop raw + analytics schemas, then recreate (wipes data)
	PGPASSWORD=$(PGPASSWORD) psql -h $(PGHOST) -p $(PGPORT) -U $(PGUSER) -d $(PGDATABASE) \
	  -c "DROP SCHEMA IF EXISTS raw CASCADE; DROP SCHEMA IF EXISTS analytics CASCADE;"
	$(MAKE) db-init

symbols: ## Load US-listed symbol universe + macro indices -> Postgres (raw.*)
	python -m ingest.run_ingest symbols

ingest-sample: ## POC: macro indices + a handful of tickers -> Postgres (raw.daily_prices)
	python -m ingest.run_ingest prices --sample

ingest-full: ## Full run: ALL US-listed symbols, HISTORY_YEARS of bars -> Postgres
	python -m ingest.run_ingest prices --all

ingest-resume: ## Resume a full run: skip symbols already in raw.daily_prices
	python -m ingest.run_ingest prices --all --resume

ingest-sample-csv: ## POC writing CSV partitions instead of the DB (debugging)
	python -m ingest.run_ingest prices --sample --sink csv

load: ## Legacy: bulk-load existing data/csv partitions into Postgres (COPY)
	python -m load.load_postgres

dbt-deps: ## Install dbt packages
	cd $(DBT_DIR) && dbt deps

dbt-build: ## Run + test all dbt models
	cd $(DBT_DIR) && dbt build

dbt-test: ## Run dbt tests only
	cd $(DBT_DIR) && dbt test

clean: ## Remove generated CSVs and dbt artifacts
	rm -rf data/csv/* $(DBT_DIR)/target $(DBT_DIR)/dbt_packages
