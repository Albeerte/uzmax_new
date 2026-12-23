#!/usr/bin/env bash
# Run as the Pi desktop user; the installer requests sudo only where needed.
set -euo pipefail
ROBOT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ ! -x "$ROBOT_ROOT/.venv/bin/python" ]; then
  echo 'Run bash INSTALL_RPI5_CLOUD.sh first.' >&2
  exit 1
fi
exec "$ROBOT_ROOT/.venv/bin/python" "$ROBOT_ROOT/deploy/cloud/autostart.py" "$@"
