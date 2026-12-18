#!/usr/bin/env bash
set -euo pipefail
ROBOT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
if [ "$(uname -m)" != aarch64 ]; then echo 'This installer targets Raspberry Pi OS 64-bit (aarch64).'; exit 1; fi
sudo apt-get update
sudo apt-get install -y git build-essential pkg-config python3-dev python3-venv libsndfile1 libportaudio2 libopenblas-dev libjpeg-dev zlib1g-dev ffmpeg alsa-utils v4l-utils i2c-tools
PYTHON="$(python3 "$ROBOT_ROOT/deploy/offline/python_env.py" --profile rpi5-ai-hat)"
"$PYTHON" -m pip install --upgrade pip wheel setuptools cython
"$PYTHON" -m pip install 'numpy>=1.26,<2'
"$PYTHON" -m pip install --no-build-isolation -r "$ROBOT_ROOT/deploy/cloud/requirements.txt"
"$PYTHON" -m pip install --only-binary=:all: 'lgpio==0.2.2.0'
"$PYTHON" "$ROBOT_ROOT/deploy/cloud/run.py" --prepare-faces
ROBOT_USER="${SUDO_USER:-$USER}"
for group in dialout video audio i2c gpio; do
  if getent group "$group" >/dev/null; then sudo usermod -a -G "$group" "$ROBOT_USER"; fi
done
echo 'Cloud packages ready. Log out/in or reboot if hardware groups were added.'
echo 'Configure keys privately: .venv/bin/python deploy/cloud/configure.py'
echo 'Start: bash START_RPI5_CLOUD.sh'
