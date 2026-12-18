"""Configuration shared by the offline speech and language engines."""
import ipaddress
import os
from pathlib import Path
from urllib.parse import urlsplit


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def offline_enabled() -> bool:
    return os.getenv("UZMAX_OFFLINE", "0").lower() in {"1", "true", "yes"}


def local_voice_enabled() -> bool:
    return offline_enabled() or os.getenv("UZMAX_VOICE_BACKEND", "").lower() == "fotima"


def model_root() -> Path:
    path = Path(os.getenv("UZMAX_MODELS_DIR", "models/offline")).expanduser()
    return path.resolve() if path.is_absolute() else (PROJECT_ROOT / path).resolve()


def loopback_url(value: str) -> str:
    parsed = urlsplit(value)
    hostname = parsed.hostname or ""
    try:
        local = ipaddress.ip_address(hostname).is_loopback
    except ValueError:
        local = hostname == "localhost"
    if parsed.scheme != "http" or not local or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("Offline inference requires an http://127.0.0.1 or localhost endpoint")
    return value.rstrip("/")
