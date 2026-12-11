#!/bin/sh
# Runs a command in the development container (compose.dev.yml); `make <target> DOCKER=1` goes through here.
# DEV_SERVICE=serve publishes the dev servers' ports (:5000, :5173). `scripts/dev-run.sh --build` rebuilds the image.
set -eu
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
exec docker compose -f compose.dev.yml run --rm --service-ports $tty -e ARGS -e msg "${DEV_SERVICE:-dev}" "$@"
