#!/usr/bin/env bash
set -euo pipefail
ROBOT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
mkdir -p "$ROBOT_ROOT/.runtime/offline"
if ! curl -fs --max-time 2 http://127.0.0.1:1324/health >/dev/null; then
  nohup "$ROBOT_ROOT/.venv/bin/python" "$ROBOT_ROOT/deploy/offline/run.py" --profile "${1:?profile required}" >"$ROBOT_ROOT/.runtime/offline/supervisor.log" 2>&1 &
  for attempt in $(seq 1 180); do
    if curl -fs --max-time 2 http://127.0.0.1:1324/health >/dev/null; then break; fi
    sleep 1
  done
fi
if ! curl -fs --max-time 2 http://127.0.0.1:1324/health >/dev/null; then
  echo "UZMAX did not start. Read $ROBOT_ROOT/.runtime/offline/supervisor.log" >&2
  exit 1
fi
BROWSER="$(command -v chromium || command -v chromium-browser || true)"
if [ -z "$BROWSER" ]; then xdg-open http://127.0.0.1:1324/; exit; fi
exec "$BROWSER" --user-data-dir="$HOME/.config/uzmax-offline-chromium" --app=http://127.0.0.1:1324/ --start-fullscreen --use-fake-ui-for-media-stream --autoplay-policy=no-user-gesture-required --no-first-run
