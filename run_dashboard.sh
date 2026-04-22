#!/bin/sh
set -eu
cd "$(dirname "$0")"
export JARVIS_DASHBOARD_PORT="${JARVIS_DASHBOARD_PORT:-8767}"
python3 dashboard/server.py
