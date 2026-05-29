#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────
# setup.sh — create the `stock_analysis` virtual environment and install deps
#
# Usage:   bash setup.sh
# Result:  ./.venv  (prompt name: stock_analysis)
# Activate: source .venv/bin/activate
# ─────────────────────────────────────────────────────────────────────────
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_ROOT"

VENV_DIR=".venv"
VENV_PROMPT="stock_analysis"

echo "▶ Creating virtual environment '${VENV_PROMPT}' at ${PROJECT_ROOT}/${VENV_DIR}"
python3 -m venv "$VENV_DIR" --prompt "$VENV_PROMPT"

# shellcheck disable=SC1091
source "${VENV_DIR}/bin/activate"

echo "▶ Upgrading pip"
python -m pip install --upgrade pip wheel >/dev/null

echo "▶ Installing requirements.txt"
pip install -r requirements.txt

echo
echo "✅ Done. Activate with:"
echo "     source ${VENV_DIR}/bin/activate"
echo
echo "Next steps:"
echo "  1. cp .env.example .env   # then fill in your Postgres credentials"
echo "  2. make db-init           # create schema in Postgres"
echo "  3. make ingest-sample     # quick POC: indices + a few tickers -> CSV"
echo "  4. make load              # load CSVs into Postgres"
echo "  5. make dbt-build         # run dbt models + tests"
