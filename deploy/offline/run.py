"""Supervise local inference servers and UZMAX as one offline application."""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[2]


def ready(url):
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(url, timeout=2) as response:
            return response.status == 200
    except OSError:
        return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", choices=["rpi5-ai-hat", "jetson-orin-nano"], required=True)
    parser.add_argument("--cpu", action="store_true", help="Use CPU inference for development or a CUDA diagnostic")
    parser.add_argument("--port", type=int, default=1324)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--brain-dir", type=Path, help="Enable the local robot-brain knowledge service")
    args = parser.parse_args()
    config = json.loads((Path(__file__).parent / args.profile / "profile.json").read_text())
    brain = args.brain_dir.resolve() if args.brain_dir else None
    if brain:
        config.update(context=4096, llm_family="qwen", llm_file="llm/Qwen3-1.7B-Q4_K_M.gguf")
    models = Path(os.getenv("UZMAX_MODELS_DIR", ROOT / "models/offline")).resolve()
    suffix = ".exe" if os.name == "nt" else ""
    binary = Path(os.getenv("UZMAX_BIN_DIR", Path(__file__).parent / "bin")).resolve()
    llama = binary / ("llama-server" + suffix)
    whisper = binary / ("whisper-server" + suffix)
    if (binary / "llama" / llama.name).is_file():
        llama = binary / "llama" / llama.name
    if (binary / "whisper" / whisper.name).is_file():
        whisper = binary / "whisper" / whisper.name
    required = [llama, whisper, models / config["llm_file"], models / config["stt_file"],
                models / "stt/ggml-small-uzbek-q5_1.bin",
                models / "llm/Qwen3-1.7B-Q4_K_M.gguf",
                models / "tts/uz/ovoz-tts-v1.onnx", models / "tts/uz/uz-frontend.mjs",
                models / "tts/uz/ovoz-tts-v1.json",
                models / "tts/ru/ru_RU-irina-medium.onnx", models / "tts/en/en_US-lessac-medium.onnx",
                models / "tts/ru/ru_RU-irina-medium.onnx.json",
                models / "tts/en/en_US-lessac-medium.onnx.json",
                models / "face/models/buffalo_s/det_500m.onnx",
                models / "face/models/buffalo_s/w600k_mbf.onnx"]
    missing = [str(path) for path in required if not path.is_file()]
    if brain:
        missing.extend(str(path) for path in [brain / "app/main.py", brain / "models/e5/model.onnx",
                                             brain / "models/e5/tokenizer.json"] if not path.is_file())
    if missing:
        raise SystemExit("Missing local files. Run install.sh or prepare.py first.\n" + "\n".join(missing))
    if args.check:
        print(json.dumps({"profile": args.profile, "files_ready": True, "cuda_requested": config["cuda"] and not args.cpu}))
        return
    env = dict(os.environ, UZMAX_OFFLINE="1", UZMAX_VOICE_BACKEND="local", UZMAX_MODELS_DIR=str(models),
        UZMAX_PROFILE=args.profile, UZMAX_HOST=args.host, UZMAX_PORT=str(args.port),
        LOCAL_LLM_MODEL="uzmax-local", LOCAL_LLM_URL="http://127.0.0.1:8090/v1",
        LOCAL_LLM_FAMILY=config["llm_family"],
        LOCAL_LLM_MULTILINGUAL_MODEL="uzmax-multilingual",
        LOCAL_STT_URL="http://127.0.0.1:8091/inference",
        LOCAL_UZ_STT_URL="http://127.0.0.1:8094/inference",
        LOCAL_STT_BACKEND="whisper_cpp" if args.cpu else config["stt_backend"],
        HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
        TOKENIZERS_PARALLELISM="false", OMP_NUM_THREADS=str(config["threads"]),
        OPENBLAS_NUM_THREADS="1", LOCAL_TTS_THREADS="2")
    env.setdefault("FACE_EMBED_ROOT", str(models / "face"))
    env.setdefault("FACE_EMBED_MODEL", "buffalo_s")
    if brain:
        env.update(ROBOT_BRAIN_URL="http://127.0.0.1:8095", BRAIN_LLM_URL="http://127.0.0.1:8090",
                   BRAIN_LLM_MODEL="uzmax-local", BRAIN_EMBEDDING_DIR=str(brain / "models/e5"),
                   BRAIN_DATA_DIR=str(brain / "data"))
    threads = str(config["threads"])
    cuda = config["cuda"] and not args.cpu
    logs = ROOT / ".runtime/offline"
    logs.mkdir(parents=True, exist_ok=True)
    presets = logs / "llm-models.ini"
    llm_threads = "4" if brain else threads
    presets.write_text("version = 1\n[*]\nc = " + str(config["context"]) + "\nthreads = " + llm_threads
        + "\nparallel = 1\nn-gpu-layers = " + ("99" if cuda else "0") + "\njinja = true\nstop-timeout = 3\n"
        + "[uzmax-local]\nmodel = " + (models / config["llm_file"]).as_posix() + "\nload-on-startup = true\n"
        + ('chat-template-kwargs = {"enable_thinking":false}\n' if brain else "")
        + "[uzmax-multilingual]\nmodel = " + (models / "llm/Qwen3-1.7B-Q4_K_M.gguf").as_posix()
        + '\nchat-template-kwargs = {"enable_thinking":false}\n', encoding="utf-8")
    llm_command = [str(llama), "--models-preset", str(presets), "--models-max", "1",
                   "--host", "127.0.0.1", "--port", "8090"]
    stt_command = [str(whisper), "-m", str(models / config["stt_file"]), "--host", "127.0.0.1", "--port", "8091",
                   "-t", threads, "-l", "uz", "-nt", "--max-context", "0",
                   "--public", str(ROOT / "uzmax_server/static")]
    if not cuda:
        stt_command.append("--no-gpu")
    uz_stt_command = list(stt_command)
    uz_stt_command[uz_stt_command.index("-m") + 1] = str(models / "stt/ggml-small-uzbek-q5_1.bin")
    uz_stt_command[uz_stt_command.index("--port") + 1] = "8094"
    commands = [(llm_command, "http://127.0.0.1:8090/health", "llm"),
                (stt_command, "http://127.0.0.1:8091/", "stt"),
                (uz_stt_command, "http://127.0.0.1:8094/", "stt-uz"),
                ([sys.executable, "-u", str(ROOT / "uzmax_server/main.py")],
                 f"http://127.0.0.1:{args.port}/health", "robot")]
    if brain:
        brain_python = brain / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        interpreter = os.getenv("BRAIN_PYTHON", str(brain_python) if brain_python.is_file() else sys.executable)
        commands.insert(-1, ([interpreter, "-m", "uvicorn", "app.main:app", "--app-dir", str(brain),
                              "--host", "127.0.0.1", "--port", "8095", "--workers", "1"],
                             "http://127.0.0.1:8095/health", "brain"))
    processes = []
    handles = []
    def stop(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    try:
        for command, url, label in commands:
            if ready(url):
                raise RuntimeError(f"{label} port already has a running server. Stop it before starting this profile.")
            handle = (logs / (label + ".log")).open("ab")
            handles.append(handle)
            child = subprocess.Popen(command, cwd=ROOT, env=env, stdout=handle, stderr=subprocess.STDOUT,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            processes.append(child)
            deadline = time.monotonic() + 180
            while not ready(url):
                if child.poll() is not None:
                    raise RuntimeError(f"{label} exited with {child.returncode}. Read {logs / (label + '.log')}")
                if time.monotonic() >= deadline:
                    raise RuntimeError(f"{label} did not become ready. Read {logs / (label + '.log')}")
                time.sleep(0.5)
            print(label, "ready", flush=True)
        print(f"UZMAX offline ready at http://127.0.0.1:{args.port}/", flush=True)
        while all(child.poll() is None for child in processes):
            time.sleep(1)
        raise RuntimeError("An offline service stopped. See .runtime/offline/*.log")
    except KeyboardInterrupt:
        print("Stopping offline services", flush=True)
    finally:
        if processes and processes[0].poll() is None:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            for model in ["uzmax-local", "uzmax-multilingual"]:
                request = urllib.request.Request("http://127.0.0.1:8090/models/unload",
                    data=json.dumps({"model": model}).encode(), headers={"Content-Type": "application/json"})
                try:
                    with opener.open(request, timeout=8) as response:
                        response.read()
                except OSError:
                    pass
        for child in reversed(processes):
            if child.poll() is None:
                child.terminate()
        for child in reversed(processes):
            try:
                child.wait(timeout=8)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=8)
        for handle in handles:
            handle.close()


if __name__ == "__main__":
    for attempt in range(3):
        try:
            main()
            break
        except RuntimeError as exc:
            print(str(exc), file=sys.stderr, flush=True)
            if attempt == 2:
                raise SystemExit(1) from exc
            print("Restarting local services in 3 seconds", file=sys.stderr, flush=True)
            time.sleep(3)
