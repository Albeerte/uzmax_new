#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [ "$#" -ne 1 ]; then echo 'Use: bash hand/upload-rpi.sh /dev/serial/by-id/your-ESP32'; exit 1; fi
PORT="$1"
command -v arduino-cli >/dev/null || { echo 'Install Arduino CLI first (see hand/README_UZ.md).'; exit 1; }
# Stop RoboMed and close Serial Monitor before upload. No automatic port scan/flash.
arduino-cli core update-index --additional-urls https://espressif.github.io/arduino-esp32/package_esp32_index.json
arduino-cli core install esp32:esp32@4.0.0 --additional-urls https://espressif.github.io/arduino-esp32/package_esp32_index.json
arduino-cli compile --fqbn esp32:esp32:esp32 "$ROOT/hand"
arduino-cli upload --port "$PORT" --fqbn esp32:esp32:esp32 "$ROOT/hand"
echo 'HAND v2 uploaded. On reboot outputs stay off until ARM and a movement command.'
