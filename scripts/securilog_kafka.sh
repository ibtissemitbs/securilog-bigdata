#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
exec docker compose -p securilog -f compose.yaml -f compose.windows-live.yaml -f compose.kafka.yaml -f compose.auth-interface.yaml "$@"
