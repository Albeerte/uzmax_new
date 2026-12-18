"""Enter API keys privately on the robot. Existing application settings are kept."""
import getpass
import os
from pathlib import Path

from dotenv import dotenv_values, set_key

ROOT = Path(__file__).resolve().parents[2]


def main():
    path = ROOT / "uzmax_server/.env"
    saved = dotenv_values(path, encoding="utf-8-sig")
    values = {}
    for key in ("YANDEX_API_KEY", "DEEPSEEK_API_KEY"):
        suffix = " (Enter: keep saved key)" if saved.get(key) else ""
        value = getpass.getpass(key + suffix + ": ").strip() or saved.get(key, "")
        if not value or any(marker in value.upper() for marker in ("YOUR", "_HERE")):
            raise SystemExit(key + " is required; no changes saved.")
        values[key] = value
    print("Yandex key must belong to a service account with STT and TTS roles.")
    values["YANDEX_CATALOG_ID"] = input("Yandex folder ID (optional; Enter keeps saved value): ").strip() or saved.get("YANDEX_CATALOG_ID", "")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT, 0o600)
    os.close(fd)
    for key, value in values.items():
        set_key(str(path), key, value, quote_mode="always", encoding="utf-8-sig")
    if os.name != "nt":
        path.chmod(0o600)
    print("Saved to uzmax_server/.env. Keys were not printed. Run bash START_RPI5_CLOUD.sh")


if __name__ == "__main__":
    main()
