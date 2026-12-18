#!/usr/bin/env bash
set -euo pipefail
ROBOT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PROFILE="${1:-}"
case "$PROFILE" in rpi5-ai-hat|jetson-orin-nano) ;; *) echo 'Use install.sh rpi5-ai-hat or jetson-orin-nano'; exit 1;; esac
if [ "$#" -gt 2 ] || { [ "$#" -eq 2 ] && [ "$2" != --with-hailo ]; }; then echo 'Optional flag: --with-hailo'; exit 1; fi
if [ "$(uname -m)" != aarch64 ]; then echo 'This installer targets aarch64 Linux.'; exit 1; fi
sudo apt-get update
sudo apt-get install -y git cmake build-essential pkg-config python3-dev python3-venv libsndfile1 libportaudio2 nodejs npm libopenblas-dev curl unzip libjpeg-dev zlib1g-dev alsa-utils v4l-utils i2c-tools
PYTHON="$(python3 "$ROBOT_ROOT/deploy/offline/python_env.py" --profile "$PROFILE")"
"$PYTHON" --version
"$PYTHON" -m pip install --upgrade pip wheel setuptools cython
# Build InsightFace against the same NumPy ABI used at runtime.
"$PYTHON" -m pip install 'numpy>=1.26,<2'
"$PYTHON" -m pip install --no-build-isolation -r "$ROBOT_ROOT/deploy/offline/requirements.txt"
if [ "$PROFILE" = rpi5-ai-hat ]; then
  # A Python 3.13 apt binding cannot be loaded by the private Python 3.11.
  "$PYTHON" -m pip install --only-binary=:all: 'lgpio==0.2.2.0'
fi
BUILD_ROOT="$ROBOT_ROOT/deploy/offline/build"
BIN_ROOT="$ROBOT_ROOT/deploy/offline/bin"
mkdir -p "$BUILD_ROOT" "$BIN_ROOT"
CUDA=OFF
if [ "$PROFILE" = jetson-orin-nano ]; then
  if [ ! -x /usr/local/cuda/bin/nvcc ]; then echo 'CUDA toolkit missing. Install NVIDIA JetPack 6.2.x first.'; exit 1; fi
  export PATH="/usr/local/cuda/bin:$PATH"
  CUDA=ON
fi
if [ ! -d "$BUILD_ROOT/llama.cpp/.git" ]; then git clone --depth 1 --branch b13171 https://github.com/ggml-org/llama.cpp.git "$BUILD_ROOT/llama.cpp"; fi
if [ ! -d "$BUILD_ROOT/whisper.cpp/.git" ]; then git clone --depth 1 --branch b5130 https://github.com/ggml-org/whisper.cpp.git "$BUILD_ROOT/whisper.cpp"; fi
cmake -S "$BUILD_ROOT/llama.cpp" -B "$BUILD_ROOT/llama.cpp/build" -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF -DGGML_BACKEND_DL=OFF -DGGML_CUDA="$CUDA" -DCMAKE_CUDA_ARCHITECTURES=87 -DLLAMA_OPENSSL=OFF
cmake --build "$BUILD_ROOT/llama.cpp/build" --config Release -j 2 --target llama-server
cmake -S "$BUILD_ROOT/whisper.cpp" -B "$BUILD_ROOT/whisper.cpp/build" -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF -DGGML_BACKEND_DL=OFF -DGGML_CUDA="$CUDA" -DCMAKE_CUDA_ARCHITECTURES=87
cmake --build "$BUILD_ROOT/whisper.cpp/build" --config Release -j 2 --target whisper-server
cp "$BUILD_ROOT/llama.cpp/build/bin/llama-server" "$BIN_ROOT/llama-server"
cp "$BUILD_ROOT/whisper.cpp/build/bin/whisper-server" "$BIN_ROOT/whisper-server"
"$PYTHON" "$ROBOT_ROOT/deploy/offline/prepare.py" --profile "$PROFILE"
if [ "$PROFILE" = rpi5-ai-hat ] && [ "${2:-}" = --with-hailo ]; then
  "$PYTHON" -c 'import hailo_platform' || { echo 'HailoRT Python bindings must match the project Python. First use the CPU path: bash INSTALL_RPI5.sh'; exit 1; }
  "$PYTHON" -m pip install 'hailo-apps[speech-rec] @ git+https://github.com/hailo-ai/hailo-apps.git@26.10.0'
  "$PYTHON" "$ROBOT_ROOT/deploy/offline/prepare_hailo.py"
fi
"$PYTHON" "$ROBOT_ROOT/deploy/offline/run.py" --profile "$PROFILE" --check
printf '%s\n' "$PROFILE" > "$ROBOT_ROOT/deploy/offline/active-profile.txt"
ROBOT_USER="${SUDO_USER:-$USER}"
for group in dialout video audio i2c gpio; do
  if getent group "$group" >/dev/null; then sudo usermod -a -G "$group" "$ROBOT_USER"; fi
done
echo 'Log out and back in (or reboot) to apply hardware group permissions.'
echo "Ready. Start with bash deploy/offline/start.sh $PROFILE"
