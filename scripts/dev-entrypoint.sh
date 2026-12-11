#!/bin/sh
# Installs the frontend's packages into the node_modules volume when package-lock.json changed, then runs the command.
set -eu
js=/work/src/js
if ! cmp -s "$js/package-lock.json" "$js/node_modules/.lock-stamp"; then
	(cd "$js" && npm install --no-audit --no-fund) >&2
	cp "$js/package-lock.json" "$js/node_modules/.lock-stamp"
fi
exec "$@"
