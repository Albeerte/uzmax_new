#!/usr/bin/env bash
# Start the local inference stack on login; the browser is opened separately.
set -euo pipefail
ROBOT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
ACTION="${1:-install}"
PROFILE="${2:-rpi5-ai-hat}"
case "$PROFILE" in rpi5-ai-hat|jetson-orin-nano) ;; *) echo 'Unknown profile'; exit 1;; esac
if [ "${EUID:-$(id -u)}" -eq 0 ]; then echo 'Run this as your desktop user, without sudo.'; exit 1; fi
case "$ACTION" in
  install)
    "$ROBOT_ROOT/.venv/bin/python" "$ROBOT_ROOT/deploy/offline/run.py" --profile "$PROFILE" --check
    UNIT_DIR="$HOME/.config/systemd/user"
    mkdir -p "$UNIT_DIR"
    # Quote paths using systemd's own argument rules (including spaces and %).
    "$ROBOT_ROOT/.venv/bin/python" - "$ROBOT_ROOT" "$PROFILE" "$UNIT_DIR/robomed-offline.service" <<'PY'
import sys
from pathlib import Path
root, profile, output = sys.argv[1:]
def quoted(value):
    return '"' + value.replace('\\', '\\\\').replace('"', '\\"').replace('%', '%%') + '"'
command = ' '.join(quoted(value) for value in [root + '/.venv/bin/python', '-u', root + '/deploy/offline/run.py', '--profile', profile])
Path(output).write_text('[Unit]\nDescription=RoboMed local voice and hospital robot\n'
    '\n[Service]\nType=simple\nWorkingDirectory=' + quoted(root) + '\nExecStart=' + command + '\n'
    'Restart=on-failure\nRestartSec=10\nTimeoutStopSec=45\nKillMode=control-group\n'
    '\n[Install]\nWantedBy=default.target\n', encoding='utf-8')
PY
    systemctl --user daemon-reload
    systemctl --user enable --now robomed-offline.service
    echo 'RoboMed starts when this user logs in. Logs: journalctl --user -u robomed-offline -f'
    ;;
  stop) systemctl --user stop robomed-offline.service ;;
  start) systemctl --user start robomed-offline.service ;;
  disable) systemctl --user disable --now robomed-offline.service ;;
  status) systemctl --user status robomed-offline.service ;;
  *) echo 'Use service.sh install|start|stop|disable|status [profile]'; exit 1 ;;
esac
