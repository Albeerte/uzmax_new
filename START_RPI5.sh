#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
bash deploy/offline/start.sh rpi5-ai-hat "$@"
