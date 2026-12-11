#!/bin/sh
# Installs the packages into the venv and node_modules volumes when a lock file changed, then runs the command.
set -eu
cd /work
if ! cmp -s uv.lock .venv/.lock-stamp; then
	uv sync --frozen >&2
	cp uv.lock .venv/.lock-stamp
fi
js=src/js
if ! cmp -s "$js/package-lock.json" "$js/node_modules/.lock-stamp"; then
	(cd "$js" && npm install --no-audit --no-fund) >&2
	cp "$js/package-lock.json" "$js/node_modules/.lock-stamp"
fi
exec "$@"
