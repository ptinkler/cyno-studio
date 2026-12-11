#!/bin/sh
# Writes src/js/src/api/schema.d.ts from the backend's OpenAPI schema (make gen-api).
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp)
data=$(mktemp -d)
trap 'rm -rf "$tmp" "$data"' EXIT
PYTHONPATH=src/py CYNO_DATA_DIR=$data uv run --frozen python -m scripts.export_openapi "$tmp" >/dev/null
npm --prefix src/js run --silent gen:api -- "$tmp"
