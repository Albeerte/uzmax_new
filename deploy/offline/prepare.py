"""Download versioned models once. Runtime engines only open local files."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
import time
import urllib.error
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[2]


def digest(path):
    hasher = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            hasher.update(block)
    return hasher.hexdigest()


def copy_download(response, destination, offset, total):
    """Show live progress; read1 also reports data on slower connections."""
    started = last_report = time.monotonic()
    downloaded = offset

    def report(now):
        size = f"{downloaded / 1048576:.1f} MiB"
        if total:
            size = f"{downloaded / total:.1%} | {downloaded / 1048576:.1f}/{total / 1048576:.1f} MiB"
        speed = (downloaded - offset) / max(now - started, 0.001) / 1048576
        print(f"  {size} | {speed:.2f} MiB/s", flush=True)

    report(started)
    read = getattr(response, "read1", response.read)
    while True:
        block = read(65536)
        if not block:
            break
        destination.write(block)
        downloaded += len(block)
        now = time.monotonic()
        if now - last_report >= 1:
            report(now)
            last_report = now
    report(time.monotonic())


def download(item, output):
    target = output / item["target"]
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_file() and (not item.get("sha256") or digest(target) == item["sha256"]):
        print("Ready", item["target"], flush=True)
        return
    if item.get("derived") and not item.get("url"):
        raise RuntimeError("Converted model missing or checksum mismatch. Restore " + item["target"] + " from the verified UZMAX device ZIP. Conversion provenance is in deploy/offline/models.json.")
    url = item.get("url") or f"https://huggingface.co/{item['repo']}/resolve/{item['revision']}/{item['file']}"
    temporary = target.with_suffix(target.suffix + ".partial")
    if temporary.is_file() and item.get("sha256") and digest(temporary) == item["sha256"]:
        temporary.replace(target)
        print("Recovered", item["target"], flush=True)
        return
    print("Downloading", item["target"], flush=True)
    for attempt in range(3):
        offset = temporary.stat().st_size if temporary.is_file() else 0
        headers = {"User-Agent": "UZMAX-offline-setup"}
        if offset:
            headers["Range"] = f"bytes={offset}-"
        request = urllib.request.Request(url, headers=headers)
        try:
            print(f"Connecting (attempt {attempt + 1}/3)", flush=True)
            with urllib.request.urlopen(request, timeout=90) as response:
                resumed = offset and response.status == 206
                if resumed and not response.headers.get("Content-Range", "").startswith(f"bytes {offset}-"):
                    raise RuntimeError("Invalid download resume response: " + item["target"])
                initial = offset if resumed else 0
                total = item.get("bytes", 0)
                try:
                    if resumed:
                        total = int(response.headers.get("Content-Range", "").rsplit("/", 1)[-1])
                    elif response.headers.get("Content-Length"):
                        total = int(response.headers["Content-Length"])
                except ValueError:
                    pass
                if resumed:
                    print("Resuming", item["target"], flush=True)
                with temporary.open("ab" if resumed else "wb") as destination:
                    copy_download(response, destination, initial, total)
            break
        except OSError as exc:
            if isinstance(exc, urllib.error.HTTPError) and exc.code == 416:
                temporary.unlink(missing_ok=True)
            if attempt == 2:
                raise
            print(f"Retrying download {item['target']}: {exc}", flush=True)
            time.sleep(2 ** attempt)
    print("Verifying", item["target"], flush=True)
    if item.get("sha256") and digest(temporary) != item["sha256"]:
        temporary.unlink()
        raise RuntimeError("Model checksum mismatch: " + item["target"])
    temporary.replace(target)
    print("Ready", item["target"], flush=True)


def prepare_faces(manifest, output, source):
    """Provision only the two runtime models, even if an empty cache exists."""
    folder = output / "face/models/buffalo_s"
    folder.mkdir(parents=True, exist_ok=True)
    expected = manifest["face_files"]
    for name, checksum in expected.items():
        cached = source / name
        target = folder / name
        if not target.is_file() and cached.is_file() and digest(cached) == checksum:
            shutil.copy2(cached, target)
    if all((folder / name).is_file() and digest(folder / name) == checksum for name, checksum in expected.items()):
        print("Ready face detection and recognition models", flush=True)
        return
    download(manifest["face_pack"], output)
    with zipfile.ZipFile(output / manifest["face_pack"]["target"]) as archive:
        for name, checksum in expected.items():
            target = folder / name
            if target.is_file() and digest(target) == checksum:
                continue
            temporary = target.with_suffix(".onnx.partial")
            with archive.open(name) as incoming, temporary.open("wb") as destination:
                shutil.copyfileobj(incoming, destination, 1024 * 1024)
            if digest(temporary) != checksum:
                temporary.unlink()
                raise RuntimeError("Face model checksum mismatch: " + name)
            temporary.replace(target)
    print("Prepared verified face models", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", choices=["rpi5-ai-hat", "jetson-orin-nano", "both"], required=True)
    parser.add_argument("--models", type=Path, default=ROOT / "models/offline")
    args = parser.parse_args()
    manifest = json.loads(Path(__file__).with_name("models.json").read_text())
    profiles = ["rpi5-ai-hat", "jetson-orin-nano"] if args.profile == "both" else [args.profile]
    items = manifest["speech"] + [item for profile in profiles for item in manifest[profile]]
    for item in items:
        download(item, args.models)
    # Model agreements and conversion provenance travel with every installation.
    notices = Path(__file__).with_name("model-notices")
    if notices.is_dir():
        shutil.copytree(notices, args.models, dirs_exist_ok=True)
    face_source = ROOT / "uzmax_server/data/insightface/models/buffalo_s"
    prepare_faces(manifest, args.models, face_source)
    report = [{"path": item["target"], "sha256": digest(args.models / item["target"])} for item in items]
    (args.models / "manifest.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("Prepared", len(report), "verified local files", flush=True)


if __name__ == "__main__":
    main()
