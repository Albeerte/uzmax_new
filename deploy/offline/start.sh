#!/usr/bin/env bash
set -euo pipefail
ROBOT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PROFILE="${1:-}"
if [ -z "$PROFILE" ] && [ -f "$ROBOT_ROOT/deploy/offline/active-profile.txt" ]; then PROFILE="$(cat "$ROBOT_ROOT/deploy/offline/active-profile.txt")"; fi
exec "$ROBOT_ROOT/.venv/bin/python" "$ROBOT_ROOT/deploy/offline/run.py" --profile "$PROFILE" "${@:2}"
