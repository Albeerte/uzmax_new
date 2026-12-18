"""Package each device profile with its matching local models and robot code."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    manifest = json.loads(Path(__file__).with_name("models.json").read_text())
    code = [ROOT / "requirements.txt", ROOT / ".gitignore"]
    for folder in ["uzmax_server", "head", "hand", "movements", "firmware_versions", "scripts/rpi", "deploy/offline", "tests"]:
        for path in (ROOT / folder).rglob("*"):
            relative = path.relative_to(ROOT)
            if not path.is_file() or any(part in {"data", "images", "__pycache__", "bin", "build"} for part in relative.parts):
                continue
            if path.name.endswith((".env", ".pyc")) or path.name.startswith(".env"):
                continue
            code.append(path)
    results = []
    for profile, title in [("rpi5-ai-hat", "UZMAX_RPi5_AI_HAT_Local"), ("jetson-orin-nano", "UZMAX_Jetson_Orin_Nano_Local")]:
        archive = args.output / (title + ".zip")
        model_files = [ROOT / "models/offline" / item["target"] for item in manifest["speech"] + manifest[profile]]
        for folder in ["models/offline/face", "models/offline/licenses"]:
            model_files.extend(path for path in (ROOT / folder).rglob("*") if path.is_file())
        model_files.extend((ROOT / "models/offline/llm").glob("alloma-*-MODEL_CARD.md"))
        model_files.extend((ROOT / "models/offline/stt").glob("Uzbek-ASR-*"))
        model_files.extend((ROOT / "models/offline/llm").glob("Qwen3-LICENSE"))
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1, allowZip64=True) as output:
            for path in sorted(set(code + model_files)):
                output.write(path, title + "/" + path.relative_to(ROOT).as_posix())
            output.write(Path(__file__).with_name("README.md"), title + "/README.md")
            output.writestr(title + "/deploy/offline/active-profile.txt", profile + "\n")
            output.writestr(title + "/INSTALL.sh", f'#!/usr/bin/env bash\nset -euo pipefail\ncd "$(dirname "$0")"\nbash deploy/offline/install.sh {profile} "$@"\n')
            output.writestr(title + "/START.sh", f'#!/usr/bin/env bash\nset -euo pipefail\ncd "$(dirname "$0")"\nbash deploy/offline/start.sh {profile} "$@"\n')
            relevant = [{"path": item["target"], "sha256": item.get("sha256"), "revision": item["revision"]}
                        for item in manifest["speech"] + manifest[profile]]
            output.writestr(title + "/models/offline/manifest.json", json.dumps(relevant, indent=2))
        with zipfile.ZipFile(archive) as verify:
            assert not any("/data/" in name or name.endswith(".env") or "secret" in name.lower() for name in verify.namelist())
            assert len([name for name in verify.namelist() if name.endswith(".gguf")]) == 2
            assert verify.testzip() is None
        hasher = hashlib.sha256()
        with archive.open("rb") as data:
            for block in iter(lambda: data.read(1024 * 1024), b""):
                hasher.update(block)
        results.append({"profile": profile, "file": archive.name, "bytes": archive.stat().st_size, "sha256": hasher.hexdigest()})
        print(json.dumps(results[-1]), flush=True)
    (args.output / "releases.json").write_text(json.dumps(results, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
