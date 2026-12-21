#!/bin/sh
set -e

exec pnpm exec concurrently --kill-others \
  "pnpm run watch --write-to-disk --host 0.0.0.0 ${WEBPACK_DEV_SERVER_PORT:+--public-port $WEBPACK_DEV_SERVER_PORT}" \
  "pnpm run python-devserver" \
  "pnpm run sandbox-dev"
