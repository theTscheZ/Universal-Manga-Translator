#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm ci --ignore-scripts --no-audit --no-fund
.venv/bin/python scripts/setup_assets.py
.venv/bin/python -m manga_translator baberu-install
