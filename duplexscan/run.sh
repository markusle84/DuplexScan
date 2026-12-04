#!/usr/bin/env bash
set -euo pipefail

export DUPLEXSCAN_DATA="${DUPLEXSCAN_DATA:-/data}"
export DUPLEXSCAN_SHARE="${DUPLEXSCAN_SHARE:-/share}"

exec python -m uvicorn app.main:app --host 0.0.0.0 --port 8099 --no-access-log
