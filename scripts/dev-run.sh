#!/bin/sh
# Runs a command in the development container (compose.dev.yml), or on the host with HOST=1 (it then needs uv and
# Node 24 itself). DEV_SERVICE picks a container that publishes a port: api, web or mock.
#   scripts/dev-run.sh uv run --frozen ruff check .      scripts/dev-run.sh --build   (rebuild the image)
set -eu
[ "${HOST:-}" = 1 ] && exec "$@"
cd "$(dirname "$0")/.."
PW_VERSION=$(grep -A1 '"node_modules/@playwright/test"' src/js/package-lock.json | sed -n 's/.*"version": "\([^"]*\)".*/\1/p')
DEV_UID=$(id -u)
DEV_GID=$(id -g)
export PW_VERSION DEV_UID DEV_GID
if [ "${1:-}" = --build ]; then
	exec docker compose -f compose.dev.yml build dev
fi
tty=-T
[ -t 0 ] && tty=
exec docker compose -f compose.dev.yml run --rm $tty "${DEV_SERVICE:-dev}" "$@"
