#!/usr/bin/env bash
set -euo pipefail
ROBOT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ ! -x "$ROBOT_ROOT/.venv/bin/python" ]; then echo 'Run bash INSTALL_RPI5_CLOUD.sh first.'; exit 1; fi
exec "$ROBOT_ROOT/.venv/bin/python" "$ROBOT_ROOT/deploy/cloud/run.py" "$@"
