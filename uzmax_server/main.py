"""
UzMAX — Unified Medical AI + Robot Control Server
===================================================
Single FastAPI server that combines:
  • Voice AI assistant  (Yandex STT/TTS + DeepSeek/OpenAI LLM)
  • Face recognition    (InsightFace embeddings + Qdrant vector store)
  • ESP32 robot control (HAND / HEAD / MOVE via USB serial)

Protocol for ESP32_HAND  (new firmware):
    R 1 90       → right servo #1 to 90°
    L 6 120      → left servo #6 to 120°

Protocol for ESP32_HEAD:
    HEAD LEFT 15       -> move head 15 degrees left
    HEAD RIGHT 15      -> move head 15 degrees right
    HEAD STOP          -> hold current angle
    HEAD CENTER        -> move to 90 degrees
    HEAD SERVO 90      -> set head angle 0..180
    HEAD NEUTRAL 90    -> set custom neutral/angle 0..180
    HEAD LED 255 0 0
    HEAD LED_OFF
    HEAD RAINBOW

Protocol for ESP32_MOVE:
    MOVE FWD 150 / MOVE BACK 150 / MOVE LEFT 120 / MOVE RIGHT 120 / MOVE STOP

Run:
    python uzmax_server/main.py
    # or
    cd uzmax_server
    uvicorn main:app --host 0.0.0.0 --port 5000 --reload

.env keys needed:
    YANDEX_CATALOG_ID
    YANDEX_API_KEY
    DEEPSEEK_API_KEY or OPENAI_API_KEY
    FACE_EMBED_MODEL     (optional, default: buffalo_s)
"""

import os
import re
import json
import gc
import base64
import asyncio
import logging
import shutil
import socket
import subprocess
import sys
import threading
import time
import uuid
import queue as pyqueue
from contextlib import asynccontextmanager
from pathlib import Path
from datetime import datetime
from urllib.parse import quote

# Device archives carry a profile selector beside the offline launch scripts.
# Running the application's usual entry point starts the complete local stack.
_device_profile = Path(__file__).resolve().parents[1] / "deploy/offline/active-profile.txt"
if __name__ == "__main__" and _device_profile.is_file() and os.getenv("UZMAX_OFFLINE", "0").lower() not in {"1", "true", "yes"} and os.getenv("UZMAX_VOICE_BACKEND", "").lower() not in {"fotima", "cloud"}:
    _launcher = _device_profile.parent / "run.py"
    os.execv(sys.executable, [sys.executable, str(_launcher), "--profile", _device_profile.read_text().strip()])

import serial
import serial.tools.list_ports
import numpy as np
import requests
try:
    import cv2
except Exception:
    cv2 = None

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv

from agent.local_config import offline_enabled, local_voice_enabled, model_root
from copy import deepcopy
from agent.llm import OpenAIClient, safe_error, cloud_service_issue
from agent.face_encoder import FaceEncoder
from agent.face_store import FaceVectorStore
from agent.hand_serial import HandLink
from agent.hospital_knowledge import HospitalKnowledge, clean as clean_medical
from agent import medical_intent
from agent.contextual_rag import ContextualRag
from agent import voice_focus
from agent.medicine_registry import MedicineRegistry
from agent.uzvoice_stt import UzVoiceRecognizer, UzVoiceSttSession
from agent.uzvoice_tts import UzVoiceSynthesizer, UzVoiceTtsSession
from public_access import is_local_operator
from hospital_robot import get_patients as get_hospital_patients
from hospital_robot import get_visits as get_hospital_visits
from hospital_robot import init_db as init_hospital_robot_db
from hospital_robot import router as hospital_robot_router

BASE_DIR = Path(__file__).resolve().parent
os.chdir(BASE_DIR)

# ── MLX90640 Thermal Camera (optional — only works on RPi with I2C) ──
board = None
busio = None
adafruit_mlx90640 = None
_THERMAL_HW = False
_THERMAL_IMPORT_ERROR = None
THERMAL_INSTALL_COMMAND = (
    f"{sys.executable} -m pip install adafruit-circuitpython-mlx90640 adafruit-blinka"
)
_FACE_CASCADE = None


def _try_import_thermal_hw() -> bool:
    global board, busio, adafruit_mlx90640, _THERMAL_HW, _THERMAL_IMPORT_ERROR

    if os.name == "nt":
        _THERMAL_HW = False
        _THERMAL_IMPORT_ERROR = "Windows does not provide direct I2C access for MLX90640."
        return False

    try:
        import board as board_module
        import busio as busio_module
        import adafruit_mlx90640 as mlx_module
        board = board_module
        busio = busio_module
        adafruit_mlx90640 = mlx_module
        _THERMAL_HW = True
        _THERMAL_IMPORT_ERROR = None
        return True
    except Exception as exc:
        _THERMAL_HW = False
        _THERMAL_IMPORT_ERROR = str(exc)
        return False


class ThermalCamera:
    """Wrapper for MLX90640 32×24 IR sensor. Gracefully disabled when not connected."""

    ROWS, COLS = 24, 32

    def __init__(self):
        self.enabled = False
        self._mlx    = None
        self._frame  = [0.0] * (self.ROWS * self.COLS)
        self._lock   = threading.Lock()
        self.reason  = "not_connected"
        self.message = "MLX90640 sensor is not connected."
        self.initialize()

    def initialize(self) -> bool:
        if self.enabled and self._mlx is not None:
            return True

        self.enabled = False
        self._mlx = None
        self.reason = "not_connected"
        self.message = "MLX90640 sensor is not connected."

        if not _try_import_thermal_hw():
            logger_pre = logging.getLogger(__name__)
            import_error = _THERMAL_IMPORT_ERROR or ""
            if "WINDOWS" in import_error.upper() or "UNABLE TO IDENTIFY THE BOARD" in import_error.upper():
                self.reason = "unsupported_platform"
                self.message = (
                    "MLX90640 is an I2C sensor. This Windows machine has no supported I2C board "
                    "for Blinka. Run the server on the Raspberry Pi wired to the sensor, or use a "
                    "supported USB-I2C bridge such as FT232H."
                )
            else:
                self.reason = "missing_dependencies"
                self.message = (
                    "Python thermal libraries are missing in the server Python environment. "
                    "Run the install command below on the Raspberry Pi, using the same Python "
                    "that starts uzmax_server/main.py, then press Thermal ON again."
                )
            logger_pre.info("[THERMAL] local I2C unavailable: %s", _THERMAL_IMPORT_ERROR)
            return False

        try:
            i2c = busio.I2C(board.SCL, board.SDA, frequency=100_000)
            self._mlx = adafruit_mlx90640.MLX90640(i2c)
            self._mlx.refresh_rate = adafruit_mlx90640.RefreshRate.REFRESH_2_HZ
            self.enabled = True
            self.reason = None
            self.message = "MLX90640 ready."
            logging.getLogger(__name__).info("[THERMAL] MLX90640 ready (2 Hz)")
            return True
        except Exception as exc:
            self.reason = "init_failed"
            self.message = str(exc)
            logging.getLogger(__name__).warning("[THERMAL] MLX90640 init failed: %s", exc)
            return False

    def read(self) -> dict:
        """Read one 32×24 frame. Returns dict with stats + flat list."""
        if not self.enabled or self._mlx is None:
            return {
                "ok": False,
                "reason": self.reason or "not_connected",
                "message": self.message,
                "install": THERMAL_INSTALL_COMMAND,
            }
        try:
            with self._lock:
                self._mlx.getFrame(self._frame)
            arr   = np.array(self._frame, dtype=np.float32).reshape((self.ROWS, self.COLS))
            return {
                "ok":     True,
                "frame":  arr.flatten().tolist(),   # 768 float values
                "rows":   self.ROWS,
                "cols":   self.COLS,
                "max":    round(float(arr.max()),  1),
                "min":    round(float(arr.min()),  1),
                "avg":    round(float(arr.mean()), 1),
                "center": round(float(arr[self.ROWS//2, self.COLS//2]), 1),
            }
        except Exception as exc:
            return {"ok": False, "reason": str(exc)}


_thermal = ThermalCamera()
_remote_thermal = {"data": None, "updated_at": 0.0, "source": None}
_thermal_runtime = {"enabled": False, "updated_at": 0.0}
REMOTE_THERMAL_TTL_SECONDS = 8.0
HAND_SERVO_LIMITS = {
    "R": {
        1: (90, 180),
        2: (0, 180),
        3: (90, 180),
        4: (0, 180),
        5: (0, 110),
        6: (0, 110),
    },
    "L": {
        1: (0, 100),
        2: (0, 90),
        3: (0, 90),
        4: (0, 180),
        5: (60, 180),
        6: (0, 90),
    },
}


def _normalize_thermal_payload(payload: dict, source: str = "raspberry_pi") -> dict:
    frame = payload.get("frame")
    expected = ThermalCamera.ROWS * ThermalCamera.COLS
    if not isinstance(frame, list) or len(frame) != expected:
        raise ValueError(f"frame must contain {expected} temperature values")

    arr = np.array(frame, dtype=np.float32).reshape((ThermalCamera.ROWS, ThermalCamera.COLS))
    center_default = arr[ThermalCamera.ROWS // 2, ThermalCamera.COLS // 2]
    return {
        "ok": True,
        "source": source,
        "frame": arr.flatten().round(2).tolist(),
        "rows": ThermalCamera.ROWS,
        "cols": ThermalCamera.COLS,
        "max": round(float(payload.get("max", arr.max())), 1),
        "min": round(float(payload.get("min", arr.min())), 1),
        "avg": round(float(payload.get("avg", arr.mean())), 1),
        "center": round(float(payload.get("center", center_default)), 1),
        "timestamp": time.time(),
    }


def _read_thermal_source() -> dict:
    if not _thermal_runtime.get("enabled"):
        return {
            "ok": False,
            "reason": "disabled",
            "message": "Thermal camera is off. Turn it on from the dashboard.",
            "enabled": False,
        }

    local = _thermal.read()
    if local.get("ok"):
        local["source"] = "local_i2c"
        local["enabled"] = True
        return local

    remote = _remote_thermal.get("data")
    remote_age = time.time() - float(_remote_thermal.get("updated_at") or 0)
    if remote and remote_age <= REMOTE_THERMAL_TTL_SECONDS:
        data = dict(remote)
        data["source"] = _remote_thermal.get("source") or data.get("source") or "raspberry_pi"
        data["remote_age"] = round(remote_age, 2)
        data["enabled"] = True
        return data

    data = dict(local)
    data["enabled"] = True
    if remote:
        data["remote_reason"] = "stale"
        data["remote_age"] = round(remote_age, 2)
        data["message"] = (
            "Remote thermal agent is not sending fresh frames. Start the Raspberry Pi thermal "
            "agent and point it at this server link."
        )
    return data


def _set_thermal_enabled(enabled: bool) -> dict:
    if enabled:
        _thermal.initialize()

    _thermal_runtime["enabled"] = bool(enabled)
    _thermal_runtime["updated_at"] = time.time()
    return {
        "ok": True,
        "enabled": _thermal_runtime["enabled"],
        "hardware_ready": bool(_thermal.enabled),
        "reason": None if _thermal.enabled else _thermal.reason,
        "message": _thermal.message,
        "install": None if _thermal.enabled else THERMAL_INSTALL_COMMAND,
    }

# ──────────────────────────────────────────────────────────────────
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def load_runtime_env(path: Path) -> None:
    """Load .env robustly on Windows, including UTF-8 files with BOM."""

    preserve_profile = local_voice_enabled() or os.getenv("UZMAX_CLOUD_PROVIDER") == "yandex-deepseek"
    load_dotenv(path, override=not preserve_profile, encoding="utf-8-sig")
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        name = key.strip().lstrip("\ufeff")
        parsed = value.strip().strip('"').strip("'")
        if preserve_profile:
            os.environ.setdefault(name, parsed)
        else:
            os.environ[name] = parsed


load_runtime_env(BASE_DIR / ".env")
OFFLINE_MODE = offline_enabled()
LOCAL_VOICE_MODE = local_voice_enabled()
if LOCAL_VOICE_MODE:
    from agent.local_voice import create_stt_session, create_tts_session, get_synthesizer, get_recognizer
else:
    from agent.speech_to_text import YandexSpeechRecognizer, SttStreamingSession, WhisperSttSession, YandexSttSession
    from agent.text_to_speech import YandexStreamingSynthesizer, TtsStreamingSession

def configured_secret(value: str | None) -> str | None:
    if not value:
        return None
    upper = value.upper()
    if any(marker in upper for marker in ("YOUR_", "YOUR-", "YOUR", "_HERE", "KEY_HERE")):
        return None
    return value


FOLDER_ID            = configured_secret(os.getenv("YANDEX_CATALOG_ID"))
API_KEY              = configured_secret(os.getenv("YANDEX_API_KEY"))
GEMINI_API_KEY       = configured_secret(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"))
FACE_MATCH_THRESHOLD = float(os.getenv("FACE_MATCH_THRESHOLD", "0.45"))
FACE_MATCH_MIN_CONFIDENCE = float(os.getenv("FACE_MATCH_MIN_CONFIDENCE", "0.45"))
FACE_MATCH_MARGIN = float(os.getenv("FACE_MATCH_MARGIN", "0.04"))
SIMPLE_FACE_MATCH_THRESHOLD = float(os.getenv("SIMPLE_FACE_MATCH_THRESHOLD", "0.40"))
FACE_LOG_ALL         = os.getenv("FACE_LOG_ALL_COMPARISONS", "false").lower() == "true"
FACE_MIN_WIDTH_PX    = int(os.getenv("FACE_MIN_WIDTH_PX", "90"))
FACE_MIN_BLUR_VAR    = float(os.getenv("FACE_MIN_BLUR_VAR", "0"))
FACE_MIN_SAMPLES     = int(os.getenv("FACE_MIN_SAMPLES", "3"))
SIMPLE_FACE_MODE     = os.getenv("SIMPLE_FACE_MODE", "true").lower() != "false"
ENV_PATH             = Path(".env")
FEVER_THRESHOLD_C    = 37.5
YANDEX_TTS_VOICE     = os.getenv("YANDEX_TTS_VOICE", "yulduz")
YANDEX_TTS_VOICE_UZ  = os.getenv("YANDEX_TTS_VOICE_UZ", YANDEX_TTS_VOICE)
YANDEX_TTS_VOICE_EN  = os.getenv("YANDEX_TTS_VOICE_EN", "john")
YANDEX_TTS_VOICE_RU  = os.getenv("YANDEX_TTS_VOICE_RU", "yulduz_ru")
YANDEX_TTS_ROLE_UZ   = os.getenv("YANDEX_TTS_ROLE_UZ", "neutral")
YANDEX_TTS_SPEED     = float(os.getenv("YANDEX_TTS_SPEED", "1.1"))
YANDEX_TTS_SAMPLE_RATE = int(os.getenv("YANDEX_TTS_SAMPLE_RATE", "48000"))
DOCTOR_QUEUE_AVG_MINUTES = max(1, int(os.getenv("DOCTOR_QUEUE_AVG_MINUTES", "12")))

# Loaded from the editable hospital configuration below.
DOCTOR_DIRECTORY = []

DOCTOR_MULTILINGUAL_ALIASES = {
    1: [
        "doctor", "physician", "reception", "general checkup", "appointment", "queue",
        "врач", "доктор", "прием", "очередь", "осмотр", "регистратура",
    ],
    2: [
        "infectious disease", "infection", "fever", "cough", "flu", "sore throat", "diarrhea", "cold",
        "инфекционист", "инфекция", "температура", "жар", "кашель", "грипп", "горло", "боль в горле", "понос", "простуда",
    ],
    3: [
        "pediatrician", "child", "baby", "infant", "my child",
        "педиатр", "ребенок", "ребёнок", "малыш", "детский врач",
    ],
    4: [
        "laboratory", "lab", "analysis", "blood test", "pcr", "test",
        "лаборатория", "анализ", "анализ крови", "пцр", "тест",
    ],
    5: [
        "therapist", "general practitioner", "fever", "cough", "weakness", "cold", "headache", "body ache",
        "терапевт", "температура", "кашель", "слабость", "простуда", "головная боль", "ломота",
    ],
    6: [
        "cardiologist", "heart", "chest pain", "blood pressure", "pressure", "shortness of breath", "palpitations", "tachycardia",
        "кардиолог", "сердце", "боль в груди", "давление", "одышка", "сердцебиение", "тахикардия",
    ],
    7: [
        "neurologist", "dizziness", "nerve", "numbness", "hand numbness", "leg numbness", "back pain", "migraine", "fainting",
        "невролог", "головокружение", "нервы", "онемение", "немеет рука", "немеет нога", "боль в спине", "мигрень", "обморок",
    ],
    8: [
        "ent", "ear", "nose", "throat", "tonsillitis", "stuffy nose", "hearing", "sinusitis",
        "лор", "ухо", "нос", "горло", "ангина", "заложен нос", "слух", "синусит",
    ],
    9: [
        "gastroenterologist", "stomach pain", "abdominal pain", "stomach", "diarrhea", "constipation", "nausea", "liver", "digestion",
        "гастроэнтеролог", "живот", "боль в животе", "желудок", "понос", "запор", "тошнота", "печень", "пищеварение",
    ],
}

DOCTOR_SPECIALTY_LABELS = {
    1: {"uz-UZ": "Qabul shifokori", "en-US": "Reception doctor", "ru-RU": "Врач первичного приема"},
    2: {"uz-UZ": "Infeksionist", "en-US": "Infectious disease specialist", "ru-RU": "Инфекционист"},
    3: {"uz-UZ": "Pediatr", "en-US": "Pediatrician", "ru-RU": "Педиатр"},
    4: {"uz-UZ": "Laboratoriya", "en-US": "Laboratory", "ru-RU": "Лаборатория"},
    5: {"uz-UZ": "Terapevt", "en-US": "Therapist", "ru-RU": "Терапевт"},
    6: {"uz-UZ": "Kardiolog", "en-US": "Cardiologist", "ru-RU": "Кардиолог"},
    7: {"uz-UZ": "Nevrolog", "en-US": "Neurologist", "ru-RU": "Невролог"},
    8: {"uz-UZ": "LOR", "en-US": "ENT specialist", "ru-RU": "ЛОР"},
    9: {"uz-UZ": "Gastroenterolog", "en-US": "Gastroenterologist", "ru-RU": "Гастроэнтеролог"},
}

SETTINGS_KEYS = [
    "YANDEX_API_KEY",
    "YANDEX_CATALOG_ID",
    "DEEPSEEK_API_KEY",
    "LLM_PROVIDER",
    "OPENROUTER_API_KEY",
    "OPENROUTER_MODEL",
    "OPENROUTER_BASE_URL",
    "OPENROUTER_MAX_TOKENS",
    "OPENROUTER_HISTORY_TURNS",
    "OPENROUTER_REASONING",
    "DEEPSEEK_MODEL",
    "DEEPSEEK_BASE_URL",
    "OPENAI_API_KEY",
    "OPENAI_MODEL",
    "GEMINI_API_KEY",
    "FACE_EMBED_MODEL",
    "FACE_EMBED_DET_SIZE",
    "FACE_MATCH_THRESHOLD",
    "FACE_MATCH_MIN_CONFIDENCE",
    "FACE_MATCH_MARGIN",
    "FACE_MIN_SAMPLES",
    "FACE_MIN_WIDTH_PX",
    "FACE_MIN_BLUR_VAR",
    "YANDEX_TTS_VOICE",
    "YANDEX_TTS_VOICE_UZ",
    "YANDEX_TTS_VOICE_EN",
    "YANDEX_TTS_VOICE_RU",
    "YANDEX_TTS_ROLE_UZ",
    "YANDEX_TTS_SPEED",
    "YANDEX_TTS_SAMPLE_RATE",
    "STT_PROVIDER",
    "TTS_PROVIDER",
    "UZVOICE_API_BASE_URL",
    "UZVOICE_REALTIME_URL",
    "UZVOICE_WEBSOCKET_URL",
    "UZVOICE_API_KEY",
    "UZVOICE_API_KEY_ID",
    "UZVOICE_STT_TIMEOUT",
    "UZVOICE_TTS_TIMEOUT",
    "ARDUINO_CLI_PATH",
    "ESP32_FQBN",
]

SETTINGS_DEFAULTS = {
    "LLM_PROVIDER": "deepseek",
    "OPENROUTER_MODEL": "openrouter/free",
    "OPENROUTER_BASE_URL": "https://openrouter.ai/api/v1",
    "OPENROUTER_MAX_TOKENS": "256",
    "OPENROUTER_HISTORY_TURNS": "4",
    "OPENROUTER_REASONING": "false",
    "DEEPSEEK_MODEL": "deepseek-flash",
    "DEEPSEEK_BASE_URL": "https://api.deepseek.com",
    "OPENAI_MODEL": "gpt-4o-mini",
    "FACE_EMBED_MODEL": "buffalo_s",
    "FACE_EMBED_DET_SIZE": "640,640",
    "FACE_MATCH_THRESHOLD": "0.45",
    "FACE_MATCH_MIN_CONFIDENCE": "0.45",
    "FACE_MATCH_MARGIN": "0.04",
    "FACE_MIN_SAMPLES": "3",
    "FACE_MIN_WIDTH_PX": "90",
    "FACE_MIN_BLUR_VAR": "0",
    "YANDEX_TTS_VOICE": "yulduz",
    "YANDEX_TTS_VOICE_UZ": "yulduz",
    "YANDEX_TTS_VOICE_EN": "john",
    "YANDEX_TTS_VOICE_RU": "yulduz_ru",
    "YANDEX_TTS_ROLE_UZ": "neutral",
    "YANDEX_TTS_SPEED": "1.1",
    "YANDEX_TTS_SAMPLE_RATE": "48000",
    "STT_PROVIDER": "yandex_stream",
    "TTS_PROVIDER": "yandex",
    "UZVOICE_API_BASE_URL": "https://xabarnavis.uz/uzvoicelab/api/v1",
    "UZVOICE_REALTIME_URL": "https://xabarnavis.uz/uzvoicelab/api/v1/realtime",
    "UZVOICE_WEBSOCKET_URL": "wss://xabarnavis.uz/uzvoicelab/api/v1/realtime",
    "UZVOICE_STT_TIMEOUT": "12",
    "UZVOICE_TTS_TIMEOUT": "30",
}


def read_env_values() -> dict:
    values = {key: os.getenv(key, SETTINGS_DEFAULTS.get(key, "")) for key in SETTINGS_KEYS}
    if ENV_PATH.exists():
        for raw in ENV_PATH.read_text(encoding="utf-8").splitlines():
            line = raw.strip().lstrip("\ufeff")
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            if key in SETTINGS_KEYS:
                values[key] = value.strip().strip('"').strip("'")
    return values


def write_env_values(new_values: dict) -> None:
    existing = ENV_PATH.read_text(encoding="utf-8").splitlines() if ENV_PATH.exists() else []
    seen = set()
    output = []

    for raw in existing:
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or "=" not in raw:
            output.append(raw)
            continue
        key = raw.split("=", 1)[0].strip()
        if key in SETTINGS_KEYS:
            output.append(f"{key}={str(new_values.get(key, '')).strip()}")
            seen.add(key)
        else:
            output.append(raw)

    if output and output[-1].strip():
        output.append("")
    for key in SETTINGS_KEYS:
        if key not in seen:
            output.append(f"{key}={str(new_values.get(key, '')).strip()}")

    ENV_PATH.write_text("\n".join(output).rstrip() + "\n", encoding="utf-8")


SERVER_DIR          = Path(__file__).resolve().parent
PROJECT_ROOT        = SERVER_DIR.parent
STATIC_DIR          = SERVER_DIR / "static" if (SERVER_DIR / "static" / "index.html").exists() else (PROJECT_ROOT / "static" if (PROJECT_ROOT / "static" / "index.html").exists() else SERVER_DIR / "static")
STATIC_DIR.mkdir(parents=True, exist_ok=True)
IMAGES_DIR          = SERVER_DIR / "images"
IMAGES_DIR.mkdir(parents=True, exist_ok=True)
DATA_DIR            = Path(os.getenv("UZMAX_DATA_DIR", str(SERVER_DIR / "data"))).resolve()
DATA_DIR.mkdir(parents=True, exist_ok=True)
REGISTER_FACES_DIR  = DATA_DIR / "register_faces"
REGISTER_FACES_DIR.mkdir(parents=True, exist_ok=True)
REGISTER_FACES_JSON = REGISTER_FACES_DIR / "registry.json"
DOCTOR_QUEUE_FILE   = DATA_DIR / "doctor_queue.json"
HOSPITAL = HospitalKnowledge(DATA_DIR / "hospital_config.json" if (DATA_DIR / "hospital_config.json").exists() else None)
# Operational edits go to private runtime data; the bundled example remains reproducible.
HOSPITAL.path = DATA_DIR / "hospital_config.json"
DOCTOR_DIRECTORY = HOSPITAL.config["doctors"]
MEDICINE_REGISTRY = MedicineRegistry(DATA_DIR / "medicine_cache")
ARDUINO_CLI_DEFAULT = Path(r"C:\Program Files\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe")
ESP32_FQBN_DEFAULT  = os.getenv("ESP32_FQBN", "esp32:esp32:esp32")

@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        init_hospital_robot_db()
    except Exception as exc:
        logger.warning("Hospital robot DB init skipped: %s", exc)

    try:
        load_registered_faces()
    except Exception as exc:
        logger.warning("Face bootstrap skipped: %s", exc)
    hand_heartbeat = asyncio.create_task(_hand_heartbeat_loop())
    try:
        yield
    finally:
        hand_heartbeat.cancel()
        try:
            await hand_heartbeat
        except asyncio.CancelledError:
            pass
        if _serial_status("hand")["connected"]:
            await asyncio.to_thread(_serial_send, "hand", "HAND STOP")


app = FastAPI(title="RoboMed Server", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(hospital_robot_router)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

face_store = None
face_encoder = None

FIRMWARE_SKETCHES = {
    "hand": PROJECT_ROOT / "hand" / "hand.ino",
    "head": PROJECT_ROOT / "head" / "head.ino",
    "move": PROJECT_ROOT / "movements" / "move.ino",
}
FIRMWARE_VERSION_DIR = PROJECT_ROOT / "firmware_versions"
# ═══════════════════════════════════════════════════════════════════

SERIAL_BAUD = 115200

_devices: dict[str, dict] = {
    "hand": {"ser": None, "port": None, "lock": threading.Lock()},
    "head": {"ser": None, "port": None, "lock": threading.Lock()},
    "move": {"ser": None, "port": None, "lock": threading.Lock()},
}


def _hand_link():
    dev = _devices["hand"]
    with dev["lock"]:
        ser = dev["ser"]
        if ser is None or not ser.is_open:
            raise RuntimeError("HAND is not connected")
        if dev.get("link") is None or dev["link"].serial is not ser:
            dev["link"] = HandLink(ser, lock=dev["lock"])
        return dev["link"]


async def _hand_heartbeat_loop():
    while True:
        await asyncio.sleep(.4)
        link = _devices["hand"].get("link")
        if link and link.armed:
            try:
                await asyncio.to_thread(link.heartbeat)
            except Exception as exc:
                logger.warning("HAND heartbeat failed: %s", exc)


def _serial_error_message(port: str, exc: Exception) -> str:
    raw = str(exc)
    if "Access is denied" in raw or "PermissionError" in raw:
        return (
            f"{port} is busy. Close Arduino IDE Serial Monitor/Plotter, PuTTY, "
            "PlatformIO monitor, or any other serial app, then retry Auto Connect."
        )
    return raw


def _serial_port_owner(port: str, exclude_device: str | None = None) -> str | None:
    for name, dev in _devices.items():
        if name == exclude_device:
            continue
        ser = dev.get("ser")
        if dev.get("port") == port and ser is not None and ser.is_open:
            return name
    return None


def _serial_connect(device: str, port: str) -> dict:
    owner = _serial_port_owner(port, exclude_device=device)
    if owner:
        return {
            "ok": False,
            "message": f"{port} is already connected as {owner.upper()}. Disconnect it first.",
        }

    dev = _devices[device]
    with dev["lock"]:
        if dev["ser"] and dev["ser"].is_open:
            try:
                dev["ser"].close()
            except Exception:
                pass
        try:
            dev["ser"]  = serial.Serial(port, SERIAL_BAUD, timeout=.05, write_timeout=1)
            dev["port"] = port
            time.sleep(2)
            logger.info("[SERIAL] %s connected → %s", device.upper(), port)
            return {"ok": True, "message": f"Connected to {port}"}
        except Exception as e:
            dev["ser"]  = None
            dev["port"] = None
            message = _serial_error_message(port, e)
            logger.error("[SERIAL] %s failed on %s: %s", device.upper(), port, message)
            return {"ok": False, "message": message}


def _serial_auto_connect() -> dict:
    """Scan serial ports, PING each board, and keep HAND/HEAD/MOVE matches open."""
    found: dict[str, dict] = {}
    errors: list[dict] = []

    for device in _devices:
        _serial_disconnect(device)

    for port_info in serial.tools.list_ports.comports():
        port_name = port_info.device
        ser = None
        try:
            ser = serial.Serial(port_name, SERIAL_BAUD, timeout=.05, write_timeout=1)
            time.sleep(2)
            ser.write(b"PING\n")
            time.sleep(0.35)

            lines = []
            while ser.in_waiting:
                line = ser.readline().decode(errors="ignore").strip()
                if line:
                    lines.append(line)
            response = "\n".join(lines)

            matched = None
            for device_name in ("HAND", "HEAD", "MOVE"):
                if f"DEVICE:{device_name}" in response:
                    matched = device_name.lower()
                    break

            # Legacy hand sketches sometimes print only this banner and support
            # R/L servo commands, but do not identify as DEVICE:HAND.
            if not matched:
                legacy_hand_markers = (
                    "ESP32 12 SERVO CONTROL READY",
                    "USE: R 1 90",
                    "USE: L 6 0",
                    "ERROR FORMAT MUST BE: R 1 90",
                )
                if any(marker in response.upper() for marker in legacy_hand_markers):
                    matched = "hand"

            if not matched:
                legacy_head_markers = (
                    "DEVICE:HEAD",
                    "HEAD READY",
                    "LED SYSTEM READY",
                    "SERVO TEST READY",
                    "SEND ANGLE: 0 TO 180",
                    "COMMANDS:",
                    "RED, GREEN, BLUE, WHITE, OFF",
                )
                if any(marker in response.upper() for marker in legacy_head_markers):
                    matched = "head"

            if not matched:
                ser.close()
                continue

            dev = _devices[matched]
            with dev["lock"]:
                if dev["ser"] and dev["ser"].is_open:
                    dev["ser"].close()
                dev["ser"] = ser
                dev["port"] = port_name
            found[matched] = {
                "port": port_name,
                "description": port_info.description,
                "response": response,
            }
            logger.info("[SERIAL] Auto-connected %s on %s", matched.upper(), port_name)

        except Exception as exc:
            if ser is not None:
                try:
                    ser.close()
                except Exception:
                    pass
            errors.append({"port": port_name, "message": _serial_error_message(port_name, exc)})

    return {
        "ok": True,
        "found": found,
        "errors": errors,
        "status": {k: _serial_status(k) for k in _devices},
    }


def _serial_send(device: str, command: str) -> tuple[bool, str]:
    if device == "hand":
        try:
            return True, _hand_link().exchange(command)
        except Exception as exc:
            return False, str(exc)
    dev  = _devices[device]
    with dev["lock"]:
        ser = dev["ser"]
        if ser is None or not ser.is_open:
            return False, "Not connected"
        try:
            while ser.in_waiting:
                ser.readline()
            ser.write((command + "\n").encode("utf-8"))
            deadline = time.monotonic() + 0.25
            resp = ""
            while time.monotonic() < deadline:
                while ser.in_waiting:
                    resp += ser.readline().decode(errors="ignore").strip() + "\n"
                if resp:
                    break
                time.sleep(0.01)
            response = resp.strip() or "OK:NO_RESPONSE"
            response_upper = response.upper()
            accepted = not any(token in response_upper for token in ("ERR", "ERROR", "UNKNOWN"))
            return accepted, response
        except serial.SerialException as exc:
            logger.error("[SERIAL] %s lost: %s", device.upper(), exc)
            dev["ser"] = None
            return False, str(exc)


def _serial_send_move(command: str) -> tuple[bool, str]:
    """Send commands using the ESP32 MOVE v4 hold-to-move protocol."""

    dev = _devices["move"]
    command_upper = command.strip().upper()
    with dev["lock"]:
        ser = dev["ser"]
        if ser is None or not ser.is_open:
            return False, "Not connected"
        try:
            while ser.in_waiting:
                ser.readline()

            ser.write((command_upper + "\n").encode("utf-8"))

            if command_upper == "MOVE PING":
                return True, "OK:PING_SENT"

            expected = {
                "MOVE FWD": "OK:MOVE_FWD",
                "MOVE BACK": "OK:MOVE_BACK",
                "MOVE LEFT": "OK:MOVE_LEFT",
                "MOVE RIGHT": "OK:MOVE_RIGHT",
                "MOVE CW": "OK:MOVE_CW",
                "MOVE CCW": "OK:MOVE_CCW",
                "MOVE STOP": "OK:STOP",
                "MOVE ESTOP": "OK:STOP",
                "MOVE AUTO": "OK:AUTO",
                "MOVE STATUS": "STATUS:",
            }.get(command_upper)

            if command_upper.startswith("MOVE SPEED "):
                expected = "OK:SPEED"
            elif command_upper in {"LEFT_FWD", "LEFT_BACK", "RIGHT_FWD", "RIGHT_BACK"}:
                expected = "OK:" + command_upper
            elif command_upper == "DEMO":
                expected = "DEMO:END"
            elif command_upper == "PING":
                expected = "DEVICE:MOVE"

            timeout = 2.0 if command_upper.startswith("MOVE ") or command_upper in {"STOP", "DEMO"} else 0.8
            deadline = time.monotonic() + timeout
            lines: list[str] = []
            while time.monotonic() < deadline:
                while ser.in_waiting:
                    line = ser.readline().decode(errors="ignore").strip()
                    if line:
                        lines.append(line)
                response_upper = "\n".join(lines).upper()
                if expected and expected in response_upper:
                    return True, "\n".join(lines)
                if any(token in response_upper for token in ("ERR", "ERROR", "UNKNOWN")):
                    return False, "\n".join(lines)
                time.sleep(0.01)

            response = "\n".join(lines).strip()
            if command_upper in {"MOVE AUTO", "MOVE STATUS"}:
                return False, response or "NO_RESPONSE"
            if response:
                response_upper = response.upper()
                accepted = not any(token in response_upper for token in ("ERR", "ERROR", "UNKNOWN"))
                return accepted, response
            if command_upper.startswith("MOVE "):
                return True, "OK:SENT"
            return False, "OK:NO_RESPONSE"
        except serial.SerialException as exc:
            logger.error("[SERIAL] MOVE lost: %s", exc)
            dev["ser"] = None
            return False, str(exc)


def _legacy_head_led_command(command: str) -> str | None:
    parts = command.strip().split()
    upper = [part.upper() for part in parts]
    if len(parts) == 5 and upper[:2] == ["HEAD", "LED"]:
        return f"color {parts[2]} {parts[3]} {parts[4]}"
    if upper == ["HEAD", "LED_OFF"]:
        return "off"
    if upper == ["HEAD", "RAINBOW"]:
        return "rainbow"
    if len(parts) == 3 and upper[:2] == ["HEAD", "BRIGHTNESS"]:
        return f"brightness {parts[2]}"
    return None


def _normalize_head_command(command: str) -> str:
    parts = command.strip().split()
    upper = [part.upper() for part in parts]
    if len(parts) == 4 and upper[:2] == ["HEAD", "SERVO"]:
        # Old dashboard format was HEAD SERVO <servo_num> <angle>.
        # Current HEAD firmware has one 180-degree positional servo: HEAD SERVO <angle>.
        return f"HEAD SERVO {parts[3]}"
    return command


def _normalize_move_command(command: str) -> str:
    """Normalize dashboard and keyboard aliases to ESP32 MOVE v4 protocol."""

    cmd = " ".join(str(command or "").strip().upper().split())
    aliases = {
        "W": "MOVE FWD",
        "S": "MOVE BACK",
        "A": "MOVE LEFT",
        "D": "MOVE RIGHT",
        "ROBOT_FWD": "MOVE FWD",
        "ROBOT_BACK": "MOVE BACK",
        "SPIN_CW": "MOVE CW",
        "SPIN_CCW": "MOVE CCW",
        "STOP": "MOVE STOP",
    }
    if cmd in aliases:
        return aliases[cmd]
    if cmd in {"LEFT_FWD", "LEFT_BACK", "RIGHT_FWD", "RIGHT_BACK", "DEMO", "PING"}:
        return cmd
    if cmd.startswith("MOVE SPEED "):
        try:
            speed = max(0, min(100, int(cmd.split()[-1])))
        except (TypeError, ValueError):
            speed = 60
        return f"MOVE SPEED {speed}"
    if cmd.startswith("MOVE "):
        parts = cmd.split()
        if len(parts) >= 2 and parts[1] in {"FWD", "BACK", "LEFT", "RIGHT", "PING", "STOP", "CW", "CCW", "AUTO", "STATUS", "ESTOP"}:
            return f"MOVE {parts[1]}"
    return cmd


def _serial_disconnect(device: str):
    dev = _devices[device]
    if device == "hand" and dev.get("link") and dev["ser"] and dev["ser"].is_open:
        try:
            dev["link"].exchange("HAND STOP")
        except Exception:
            pass
    with dev["lock"]:
        if dev["ser"] and dev["ser"].is_open:
            dev["ser"].close()
        dev["ser"]  = None
        dev["port"] = None
        dev.pop("link", None)


def _serial_status(device: str) -> dict:
    dev       = _devices[device]
    connected = dev["ser"] is not None and dev["ser"].is_open
    return {"connected": connected, "port": dev["port"]}


def _arduino_cli_path() -> str | None:
    configured = os.getenv("ARDUINO_CLI_PATH", "").strip()
    candidates = [
        configured,
        shutil.which("arduino-cli"),
        str(ARDUINO_CLI_DEFAULT) if ARDUINO_CLI_DEFAULT.exists() else "",
        str(PROJECT_ROOT / ".runtime" / "tools" / "arduino-cli" / "arduino-cli.exe"),
    ]
    return next((path for path in candidates if path and Path(path).exists()), None)


def _run_arduino_command(args: list[str], timeout: int = 180) -> dict:
    cli = _arduino_cli_path()
    if not cli:
        return {
            "ok": False,
            "message": "arduino-cli not found. Install Arduino IDE or set ARDUINO_CLI_PATH in .env.",
            "stdout": "",
            "stderr": "",
        }

    cli_tmp = PROJECT_ROOT / "firmware_tmp" / "cli_tmp"
    cli_tmp.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["TMP"] = str(cli_tmp)
    env["TEMP"] = str(cli_tmp)
    env["TMPDIR"] = str(cli_tmp)
    cli_args = [cli, *args]
    project_cli = PROJECT_ROOT / ".runtime" / "tools" / "arduino-cli" / "arduino-cli.exe"
    project_config = project_cli.with_name("arduino-cli.yaml")
    if Path(cli).resolve() == project_cli.resolve() and project_config.exists():
        cli_args.extend(["--config-file", str(project_config)])

    proc = subprocess.run(
        cli_args,
        capture_output=True,
        text=True,
        timeout=timeout,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    return {
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
        "command": " ".join(cli_args),
    }


def _firmware_compile_upload(target: str, port: str, code: str, fqbn: str, compile_only: bool) -> dict:
    sketch_name = f"UZMAX_{target.upper()}_WEB"
    temp_root = PROJECT_ROOT / "firmware_tmp"
    temp_root.mkdir(parents=True, exist_ok=True)
    run_dir = temp_root / f"uzmax_firmware_{target}_{int(time.time() * 1000)}"
    sketch_dir = run_dir / sketch_name
    build_dir = run_dir / "build"
    sketch_dir.mkdir(parents=True, exist_ok=True)
    build_dir.mkdir(parents=True, exist_ok=True)
    (sketch_dir / f"{sketch_name}.ino").write_text(code, encoding="utf-8")
    if target == "hand":
        for header in ("hand_config.h", "hand_core.h"):
            shutil.copy2(PROJECT_ROOT / "hand" / header, sketch_dir / header)

    compile_result = _run_arduino_command([
        "compile",
        "--fqbn", fqbn,
        "--build-path", str(build_dir),
        str(sketch_dir),
    ])
    compile_result["workdir"] = str(sketch_dir)
    compile_result["build_dir"] = str(build_dir)
    if compile_only or not compile_result["ok"]:
        return {"ok": compile_result["ok"], "stage": "compile", **compile_result}

    if target in _devices and _serial_status(target).get("port") == port:
        _serial_disconnect(target)

    upload_result = _run_arduino_command(
        [
            "upload",
            "-p", port,
            "--fqbn", fqbn,
            "--input-dir", str(build_dir),
            str(sketch_dir),
        ],
        timeout=240,
    )
    upload_result["workdir"] = str(sketch_dir)
    return {
        "ok": upload_result["ok"],
        "stage": "upload",
        "compile": compile_result,
        **upload_result,
    }


def _firmware_assert_target(target: str) -> str:
    target = str(target or "").lower().strip()
    if target not in FIRMWARE_SKETCHES:
        raise ValueError("Unknown firmware target")
    return target


def _firmware_version_path(target: str) -> Path:
    target = _firmware_assert_target(target)
    return FIRMWARE_VERSION_DIR / f"{target}.json"


def _firmware_read_versions(target: str) -> list[dict]:
    path = _firmware_version_path(target)
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        versions = data if isinstance(data, list) else data.get("versions", [])
        return versions if isinstance(versions, list) else []
    except Exception:
        logging.exception("Could not read firmware versions: %s", path)
        return []


def _firmware_write_versions(target: str, versions: list[dict]) -> None:
    path = _firmware_version_path(target)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(versions, ensure_ascii=False, indent=2), encoding="utf-8")


def _firmware_canonical_code(target: str) -> str:
    target = _firmware_assert_target(target)
    path = FIRMWARE_SKETCHES[target]
    code = path.read_text(encoding="utf-8") if path.exists() else ""
    if target == "hand" and '#include "hand_core.h"' in code:
        config = path.with_name("hand_config.h").read_text(encoding="utf-8").replace("#pragma once", "")
        core = path.with_name("hand_core.h").read_text(encoding="utf-8").replace("#pragma once", "")
        core = core.replace('#include "hand_config.h"', config)
        code = code.replace('#include "hand_core.h"', core)
    return code


def _firmware_find_version(target: str, version_id: str) -> dict | None:
    for item in _firmware_read_versions(target):
        if str(item.get("id")) == str(version_id):
            return item
    return None


def _firmware_filename(target: str, version: dict | None = None) -> str:
    target = _firmware_assert_target(target)
    suffix = "latest"
    if version:
        suffix = re.sub(r"[^A-Za-z0-9_-]+", "_", str(version.get("name") or version.get("id") or "saved")).strip("_")[:40] or "saved"
    return f"UZMAX_{target.upper()}_{suffix}.ino"


# ═══════════════════════════════════════════════════════════════════
#  ROBOT CONTROL REST ENDPOINTS
# ═══════════════════════════════════════════════════════════════════

@app.get("/api/ports")
def list_ports():
    return JSONResponse([
        {"device": p.device, "description": p.description}
        for p in serial.tools.list_ports.comports()
    ])


@app.post("/api/connect")
async def connect_device(payload: dict):
    device = payload.get("device", "").lower()
    port   = payload.get("port", "")
    if device not in _devices:
        return JSONResponse({"ok": False, "message": "Unknown device"}, status_code=400)
    if not port:
        return JSONResponse({"ok": False, "message": "No port specified"}, status_code=400)
    result = await asyncio.to_thread(_serial_connect, device, port)
    return JSONResponse(result)


@app.post("/api/auto-connect")
async def auto_connect_devices():
    result = await asyncio.to_thread(_serial_auto_connect)
    return JSONResponse(result)


@app.post("/api/disconnect")
async def disconnect_device(payload: dict):
    device = payload.get("device", "").lower()
    if device not in _devices:
        return JSONResponse({"ok": False, "message": "Unknown device"}, status_code=400)
    await asyncio.to_thread(_serial_disconnect, device)
    return JSONResponse({"ok": True})


@app.get("/api/robot/status")
def robot_status():
    return JSONResponse({k: _serial_status(k) for k in _devices})


@app.get("/api/firmware/sketches")
def firmware_sketches():
    sketches = {}
    for target, path in FIRMWARE_SKETCHES.items():
        exists = path.exists()
        versions = _firmware_read_versions(target)
        latest = versions[0] if versions else None
        canonical_code = _firmware_canonical_code(target)
        sketches[target] = {
            "target": target,
            "path": str(path),
            "exists": exists,
            "code": latest.get("code", "") if latest else canonical_code,
            "canonical_code": canonical_code,
            "latest_version": latest,
            "version_count": len(versions),
        }
    return JSONResponse({
        "ok": True,
        "arduino_cli": _arduino_cli_path(),
        "default_fqbn": ESP32_FQBN_DEFAULT,
        "sketches": sketches,
    })


@app.get("/api/firmware/versions")
def firmware_versions(target: str = "move"):
    try:
        target = _firmware_assert_target(target)
    except ValueError as exc:
        return JSONResponse({"ok": False, "message": str(exc)}, status_code=400)
    versions = _firmware_read_versions(target)
    return JSONResponse({
        "ok": True,
        "target": target,
        "versions": versions,
        "canonical_code": _firmware_canonical_code(target),
    })


@app.post("/api/firmware/versions")
async def firmware_save_version(payload: dict):
    try:
        target = _firmware_assert_target(payload.get("target", "move"))
    except ValueError as exc:
        return JSONResponse({"ok": False, "message": str(exc)}, status_code=400)

    code = str(payload.get("code", "")).strip()
    if not code:
        return JSONResponse({"ok": False, "message": "Firmware code is empty"}, status_code=400)

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    version_id = datetime.now().strftime("%Y%m%d_%H%M%S")
    name = str(payload.get("name", "")).strip() or f"{target.upper()} {now}"
    fqbn = str(payload.get("fqbn", ESP32_FQBN_DEFAULT)).strip() or ESP32_FQBN_DEFAULT
    notes = str(payload.get("notes", "")).strip()
    item = {
        "id": version_id,
        "target": target,
        "name": name,
        "created_at": now,
        "fqbn": fqbn,
        "notes": notes,
        "code": code,
    }
    versions = _firmware_read_versions(target)
    versions.insert(0, item)
    _firmware_write_versions(target, versions[:200])
    return JSONResponse({"ok": True, "target": target, "version": item, "versions": versions[:200]})


@app.get("/api/firmware/download")
def firmware_download(target: str = "move", version_id: str = "latest"):
    try:
        target = _firmware_assert_target(target)
    except ValueError as exc:
        return JSONResponse({"ok": False, "message": str(exc)}, status_code=400)

    version = None
    code = ""
    if version_id == "canonical":
        code = _firmware_canonical_code(target)
    else:
        versions = _firmware_read_versions(target)
        if version_id and version_id != "latest":
            version = _firmware_find_version(target, version_id)
        elif versions:
            version = versions[0]
        code = version.get("code", "") if version else _firmware_canonical_code(target)

    if not code.strip():
        return JSONResponse({"ok": False, "message": "Firmware code is empty"}, status_code=404)

    return Response(
        content=code,
        media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{_firmware_filename(target, version)}"'},
    )


@app.post("/api/firmware/compile")
async def firmware_compile(payload: dict):
    target = str(payload.get("target", "move")).lower()
    code = str(payload.get("code", "")).strip()
    fqbn = str(payload.get("fqbn", ESP32_FQBN_DEFAULT)).strip() or ESP32_FQBN_DEFAULT
    if target not in FIRMWARE_SKETCHES:
        return JSONResponse({"ok": False, "message": "Unknown firmware target"}, status_code=400)
    if not code:
        return JSONResponse({"ok": False, "message": "Firmware code is empty"}, status_code=400)
    result = await asyncio.to_thread(_firmware_compile_upload, target, "", code, fqbn, True)
    return JSONResponse(result)


@app.post("/api/firmware/upload")
async def firmware_upload(payload: dict):
    target = str(payload.get("target", "move")).lower()
    port = str(payload.get("port", "")).strip()
    code = str(payload.get("code", "")).strip()
    fqbn = str(payload.get("fqbn", ESP32_FQBN_DEFAULT)).strip() or ESP32_FQBN_DEFAULT
    if target not in FIRMWARE_SKETCHES:
        return JSONResponse({"ok": False, "message": "Unknown firmware target"}, status_code=400)
    if not port:
        return JSONResponse({"ok": False, "message": "Select a COM port before upload"}, status_code=400)
    if not code:
        return JSONResponse({"ok": False, "message": "Firmware code is empty"}, status_code=400)
    result = await asyncio.to_thread(_firmware_compile_upload, target, port, code, fqbn, False)
    return JSONResponse(result)


@app.post("/api/hand/move")
async def hand_move(payload: dict):
    """
    New firmware protocol: R 1 90  /  L 6 120
    Payload: {hand: 'R'|'L', servo: 1-6, angle: 0-180}
    """
    try:
        hand = str(payload.get("hand", "R")).upper()
        for field in ("servo", "angle"):
            if field in payload and (isinstance(payload[field], bool) or not re.fullmatch(r"[0-9]{1,3}", str(payload[field]))):
                raise ValueError("Integer required")
        servo = int(payload.get("servo", 1))
        angle = int(payload.get("angle", 90))
    except (TypeError, ValueError):
        return JSONResponse({"ok": False, "message": "Servo and angle must be numbers"}, status_code=400)

    if hand not in ("R", "L") or not (1 <= servo <= 6):
        return JSONResponse({"ok": False, "message": "Invalid hand or servo"}, status_code=400)

    min_angle, max_angle = HAND_SERVO_LIMITS[hand][servo]
    if not min_angle <= angle <= max_angle:
        return JSONResponse({"ok": False, "message": f"{hand}{servo}: allowed {min_angle}..{max_angle} degrees"}, status_code=400)

    cmd = f"{hand} {servo} {angle}"
    ok, resp = await asyncio.to_thread(_serial_send, "hand", cmd)
    return JSONResponse({"ok": ok, "sent": cmd, "response": resp,
                         "connected": _serial_status("hand")["connected"]})


@app.get("/api/hand/status")
async def hand_status():
    ok, reply = await asyncio.to_thread(_serial_send, "hand", "HAND STATUS")
    data = None
    if ok and reply.startswith("STATUS:"):
        data = json.loads(reply[len("STATUS:"):])
    return {"ok": ok, "status": data, "response": reply,
            "connected": _serial_status("hand")["connected"]}


@app.post("/api/hand/pose")
async def hand_pose(payload: dict):
    angles = payload.get("angles")
    duration = payload.get("duration_ms", 1500)
    if not isinstance(angles, list) or len(angles) != 12 or any(type(value) is not int for value in angles) or type(duration) is not int or not 20 <= duration <= 60000:
        return JSONResponse({"ok": False, "message": "12 integer angles R1..R6,L1..L6 and duration_ms 20..60000 required"}, status_code=400)
    for index, angle in enumerate(angles):
        side, joint = ("R" if index < 6 else "L"), index % 6 + 1
        low, high = HAND_SERVO_LIMITS[side][joint]
        if not low <= angle <= high:
            return JSONResponse({"ok": False, "message": f"{side}{joint}: allowed {low}..{high} degrees"}, status_code=400)
    command = f"HAND FRAME {duration} " + " ".join(map(str, angles))
    ok, reply = await asyncio.to_thread(_serial_send, "hand", command)
    return {"ok": ok, "sent": command, "response": reply,
            "connected": _serial_status("hand")["connected"]}


@app.post("/api/hand/command")
async def hand_command(payload: dict):
    command = " ".join(str(payload.get("command", "")).upper().split())
    allowed = {"HAND ARM", "HAND STOP", "HAND ESTOP", "HAND DISARM", "HAND STATUS",
               "HAND HOME", "HAND HOME R", "HAND HOME L", "HAND HOME ALL"}
    if command not in allowed and not re.fullmatch(r"HAND SPEED (?:[5-9]|[1-8][0-9]|90)", command):
        return JSONResponse({"ok": False, "message": "Unsupported hand command"}, status_code=400)
    ok, reply = await asyncio.to_thread(_serial_send, "hand", command)
    return {"ok": ok, "sent": command, "response": reply,
            "connected": _serial_status("hand")["connected"]}


@app.post("/api/head/command")
async def head_command(payload: dict):
    """
    HEAD LEFT 15 / HEAD RIGHT 15 / HEAD STOP / HEAD CENTER / HEAD SERVO 90
    HEAD LED r g b / HEAD LED_OFF / HEAD RAINBOW
    Payload: {command: '...'}
    """
    requested = str(payload.get("command", "")).strip()
    if not requested:
        return JSONResponse({"ok": False, "message": "Empty command"}, status_code=400)
    cmd = _normalize_head_command(requested)
    ok, resp = await asyncio.to_thread(_serial_send, "head", cmd)
    fallback = _legacy_head_led_command(cmd)
    if fallback and (not ok or "UNKNOWN" in resp.upper()):
        ok, resp = await asyncio.to_thread(_serial_send, "head", fallback)
        return JSONResponse({
            "ok": ok,
            "sent": fallback,
            "requested": cmd,
            "response": resp,
            "fallback": True,
            "connected": _serial_status("head")["connected"],
        })
    return JSONResponse({"ok": ok, "sent": cmd, "response": resp,
                         "requested": requested if requested != cmd else None,
                         "connected": _serial_status("head")["connected"]})


@app.post("/api/move/command")
async def move_command(payload: dict):
    """
    ESP32 MOVE v4 protocol:
    MOVE SPEED 60 / MOVE FWD / MOVE BACK / MOVE LEFT / MOVE RIGHT / MOVE PING / MOVE STOP
    Also accepts W/A/S/D, ROBOT_FWD, ROBOT_BACK, SPIN_CW, SPIN_CCW and test commands.
    Payload: {command: '...'}
    """
    requested = str(payload.get("command", "")).strip()
    cmd = _normalize_move_command(requested)
    if not cmd:
        return JSONResponse({"ok": False, "message": "Empty command"}, status_code=400)
    ok, resp = await asyncio.to_thread(_serial_send_move, cmd)
    return JSONResponse({"ok": ok, "sent": cmd, "requested": requested if requested.upper() != cmd else None, "response": resp,
                         "connected": _serial_status("move")["connected"]})


@app.post("/api/raw")
async def raw_command(payload: dict):
    """Send any raw command to any device."""
    device  = str(payload.get("device", "hand")).lower()
    command = str(payload.get("command", "")).strip()
    if device not in _devices or not command:
        return JSONResponse({"ok": False, "message": "Bad device or empty command"}, status_code=400)
    ok, resp = await asyncio.to_thread(_serial_send, device, command)
    return JSONResponse({"ok": ok, "sent": command, "response": resp})


@app.get("/api/settings")
async def get_settings():
    """Return editable local runtime settings from uzmax_server/.env."""
    return JSONResponse({
        "ok": True,
        "offline": OFFLINE_MODE,
        "path": str(ENV_PATH.resolve()),
        "settings": read_env_values(),
    })


@app.post("/api/settings")
async def save_settings(payload: dict):
    """Persist dashboard settings to .env and refresh in-process config."""
    global FOLDER_ID, API_KEY, GEMINI_API_KEY, FACE_MATCH_THRESHOLD, FACE_MATCH_MIN_CONFIDENCE, FACE_MATCH_MARGIN, FACE_MIN_SAMPLES
    global FACE_MIN_WIDTH_PX, FACE_MIN_BLUR_VAR
    global YANDEX_TTS_VOICE, YANDEX_TTS_VOICE_UZ, YANDEX_TTS_VOICE_EN, YANDEX_TTS_VOICE_RU, YANDEX_TTS_ROLE_UZ, YANDEX_TTS_SPEED, YANDEX_TTS_SAMPLE_RATE
    global face_encoder, face_store

    incoming = payload.get("settings", payload)
    if not isinstance(incoming, dict):
        return JSONResponse({"ok": False, "message": "settings must be an object"}, status_code=400)

    values = read_env_values()
    for key in SETTINGS_KEYS:
        if key in incoming:
            values[key] = str(incoming.get(key, "") or "").strip()

    try:
        threshold = float(values.get("FACE_MATCH_THRESHOLD") or "0.45")
    except ValueError:
        return JSONResponse({"ok": False, "message": "FACE_MATCH_THRESHOLD must be a number"}, status_code=400)
    try:
        min_confidence = float(values.get("FACE_MATCH_MIN_CONFIDENCE") or "0.45")
    except ValueError:
        return JSONResponse({"ok": False, "message": "FACE_MATCH_MIN_CONFIDENCE must be a number"}, status_code=400)
    try:
        match_margin = float(values.get("FACE_MATCH_MARGIN") or "0.04")
    except ValueError:
        return JSONResponse({"ok": False, "message": "FACE_MATCH_MARGIN must be a number"}, status_code=400)
    try:
        face_min_samples = max(1, int(values.get("FACE_MIN_SAMPLES") or "1"))
    except ValueError:
        return JSONResponse({"ok": False, "message": "FACE_MIN_SAMPLES must be an integer"}, status_code=400)
    try:
        face_min_width = max(32, int(values.get("FACE_MIN_WIDTH_PX") or "90"))
    except ValueError:
        return JSONResponse({"ok": False, "message": "FACE_MIN_WIDTH_PX must be an integer"}, status_code=400)
    try:
        face_min_blur = max(0.0, float(values.get("FACE_MIN_BLUR_VAR") or "0"))
    except ValueError:
        return JSONResponse({"ok": False, "message": "FACE_MIN_BLUR_VAR must be a number"}, status_code=400)
    try:
        tts_speed = float(values.get("YANDEX_TTS_SPEED") or "1.1")
    except ValueError:
        return JSONResponse({"ok": False, "message": "YANDEX_TTS_SPEED must be a number"}, status_code=400)
    try:
        tts_sample_rate = int(values.get("YANDEX_TTS_SAMPLE_RATE") or "48000")
    except ValueError:
        return JSONResponse({"ok": False, "message": "YANDEX_TTS_SAMPLE_RATE must be a number"}, status_code=400)
    if tts_sample_rate not in (16000, 24000, 48000):
        return JSONResponse({"ok": False, "message": "YANDEX_TTS_SAMPLE_RATE must be 16000, 24000, or 48000"}, status_code=400)

    if (values.get('LLM_PROVIDER') or 'deepseek').lower() not in {'deepseek','openrouter','openai'}:
        return JSONResponse({'ok':False,'message':'LLM_PROVIDER: openrouter, deepseek yoki openai tanlang.'},status_code=400)
    for key,default,minimum,maximum in [('OPENROUTER_MAX_TOKENS','256',64,2048),
                                      ('OPENROUTER_HISTORY_TURNS','4',1,20)]:
        try:
            number=int(values.get(key) or default)
            if not minimum<=number<=maximum:
                raise ValueError()
        except (ValueError,TypeError):
            return JSONResponse({'ok':False,'message':f'{key}: {minimum}–{maximum} oralig‘ida butun son kiriting.'},status_code=400)
    if (values.get('OPENROUTER_REASONING') or 'false') not in {'true','false'}:
        return JSONResponse({'ok':False,'message':'OPENROUTER_REASONING: true yoki false tanlang.'},status_code=400)
    if (values.get('TTS_PROVIDER') or 'yandex').lower() not in {'yandex','uzvoice'}:
        return JSONResponse({'ok':False,'message':'TTS_PROVIDER: yandex yoki uzvoice tanlang.'},status_code=400)
    if 'uzvoice' in (values.get('STT_PROVIDER','').lower(), values.get('TTS_PROVIDER','').lower()):
        try:
            UzVoiceRecognizer(api_key=values.get('UZVOICE_API_KEY',''),
                realtime_url=values.get('UZVOICE_REALTIME_URL') or None,
                websocket_url=values.get('UZVOICE_WEBSOCKET_URL') or None,
                timeout=values.get('UZVOICE_STT_TIMEOUT') or 12)
            UzVoiceSynthesizer(api_key=values.get('UZVOICE_API_KEY',''),
                websocket_url=values.get('UZVOICE_WEBSOCKET_URL') or None,
                timeout=values.get('UZVOICE_TTS_TIMEOUT') or 30)
        except (ValueError,TypeError):
            return JSONResponse({'ok':False,'message':'UzVoice HTTPS/WSS manzili yoki timeout noto‘g‘ri. Kalitni URLga qo‘shmang.'},status_code=400)
    write_env_values(values)

    for key, value in values.items():
        if value:
            os.environ[key] = value
        else:
            os.environ.pop(key, None)

    FOLDER_ID = configured_secret(values.get("YANDEX_CATALOG_ID"))
    API_KEY = configured_secret(values.get("YANDEX_API_KEY"))
    GEMINI_API_KEY = configured_secret(values.get("GEMINI_API_KEY"))
    FACE_MATCH_THRESHOLD = threshold
    FACE_MATCH_MIN_CONFIDENCE = min_confidence
    FACE_MATCH_MARGIN = match_margin
    FACE_MIN_SAMPLES = face_min_samples
    FACE_MIN_WIDTH_PX = face_min_width
    FACE_MIN_BLUR_VAR = face_min_blur
    YANDEX_TTS_VOICE = values.get("YANDEX_TTS_VOICE") or "yulduz"
    YANDEX_TTS_VOICE_UZ = values.get("YANDEX_TTS_VOICE_UZ") or YANDEX_TTS_VOICE
    YANDEX_TTS_VOICE_EN = values.get("YANDEX_TTS_VOICE_EN") or "john"
    YANDEX_TTS_VOICE_RU = values.get("YANDEX_TTS_VOICE_RU") or "yulduz_ru"
    YANDEX_TTS_ROLE_UZ = values.get("YANDEX_TTS_ROLE_UZ") or "neutral"
    YANDEX_TTS_SPEED = tts_speed
    YANDEX_TTS_SAMPLE_RATE = tts_sample_rate

    # These helpers read environment config when created, so recreate lazily.
    face_encoder = None
    face_store = None

    return JSONResponse({
        "ok": True,
        "path": str(ENV_PATH.resolve()),
        "settings": values,
    })


def _test_yandex_speechkit() -> dict:
    """Verify configured Yandex SpeechKit STT and v3 TTS without exposing secrets."""

    result = {
        "ok": False,
        "folder_id_set": bool(FOLDER_ID),
        "api_key_set": bool(API_KEY),
        "stt_provider": os.getenv("STT_PROVIDER", "yandex"),
        "tts_voice_uz": YANDEX_TTS_VOICE_UZ,
        "tts_role_uz": YANDEX_TTS_ROLE_UZ,
        "tts_sample_rate": YANDEX_TTS_SAMPLE_RATE,
        "stt": {"ok": False},
        "tts": {"ok": False},
    }
    if not API_KEY:
        result["message"] = "YANDEX_API_KEY is required (service account API key)."
        return result

    try:
        stt_response = requests.post(
            "https://stt.api.cloud.yandex.net/speech/v1/stt:recognize",
            headers={"Authorization": "Api-Key " + API_KEY},
            params={
                "lang": "uz-UZ",
                "format": "lpcm",
                "sampleRateHertz": 16000,
            },
            data=b"\0" * 32000,
            timeout=12,
        )
        result["stt"] = {
            "ok": stt_response.status_code == 200,
            "status_code": stt_response.status_code,
            "message": "OK" if stt_response.status_code == 200 else stt_response.text[:220],
        }
    except Exception as exc:
        result["stt"] = {"ok": False, "message": str(exc)[:220]}

    try:
        text_queue = pyqueue.Queue()
        audio_queue = pyqueue.Queue()
        text_queue.put("salom")
        text_queue.put(None)
        synth = YandexStreamingSynthesizer(
            folder_id=FOLDER_ID,
            iam_token=API_KEY,
            role=YANDEX_TTS_ROLE_UZ,
        )
        synth.synthesize_streaming(
            text_queue,
            audio_queue,
            speed=YANDEX_TTS_SPEED,
            sample_rate=16000,
            voice=YANDEX_TTS_VOICE_UZ,
        )
        total_bytes = 0
        while not audio_queue.empty():
            chunk = audio_queue.get()
            if chunk:
                total_bytes += len(chunk)
        result["tts"] = {
            "ok": total_bytes > 0,
            "audio_bytes": total_bytes,
            "message": "OK" if total_bytes > 0 else (synth.last_error or "No audio received from Yandex TTS v3."),
        }
    except Exception as exc:
        result["tts"] = {"ok": False, "message": str(exc)[:220]}

    result["ok"] = bool(result["stt"].get("ok") and result["tts"].get("ok"))
    return result


@app.get("/api/yandex/speech-test")
async def yandex_speech_test():
    if OFFLINE_MODE:
        return JSONResponse({"ok": False, "message": "Lokal rejim faol. /api/local/status orqali tekshiring."}, status_code=409)
    return JSONResponse(await asyncio.to_thread(_test_yandex_speechkit))


# ═══════════════════════════════════════════════════════════════════
#  FACE RECOGNITION HELPERS
# ═══════════════════════════════════════════════════════════════════

def get_face_encoder() -> FaceEncoder:
    global face_encoder
    if face_encoder is None:
        face_encoder = FaceEncoder()
    return face_encoder


def get_face_store() -> FaceVectorStore:
    global face_store
    if face_store is None:
        face_store = FaceVectorStore(db_path=str(DATA_DIR / "faces" / "qdrant"))
    return face_store


def compact_thermal_screening(thermal: dict | None = None) -> dict:
    if not thermal:
        thermal = _read_thermal_source()

    now = datetime.now().isoformat(timespec="seconds")
    if not thermal or not thermal.get("ok"):
        return {
            "time": now,
            "ok": False,
            "source": (thermal or {}).get("source"),
            "reason": (thermal or {}).get("reason") or "thermal_unavailable",
            "message": (thermal or {}).get("message") or "Thermal camera data is not available.",
        }

    max_temp = float(thermal.get("max") or 0)
    center_temp = float(thermal.get("center") or max_temp)
    return {
        "time": now,
        "ok": True,
        "source": thermal.get("source") or "thermal",
        "max_c": round(max_temp, 1),
        "center_c": round(center_temp, 1),
        "avg_c": round(float(thermal.get("avg") or center_temp), 1),
        "min_c": round(float(thermal.get("min") or center_temp), 1),
        "status": "fever_screening" if max_temp >= FEVER_THRESHOLD_C else "normal_screening",
        "note": "Bu MLX90640 orqali dastlabki skrining, klinik tashxis emas.",
    }


def merge_patient_screening(metadata: dict | None, screening: dict) -> dict:
    merged = dict(metadata or {})
    screenings = list(merged.get("thermal_screenings") or [])
    screenings.append(screening)
    merged["thermal_screenings"] = screenings[-20:]
    merged["last_thermal_screening"] = screening
    merged["patient_type"] = "yuqumli_kasalliklar_shifoxonasi_bemori"
    merged["registered_by"] = "UzMAX robot"
    return merged


def attach_screening_to_person(person: dict | None, thermal: dict | None) -> dict | None:
    if not person or not person.get("person_id"):
        return person

    screening = compact_thermal_screening(thermal)
    metadata = merge_patient_screening(person.get("metadata") or {}, screening)
    updated = get_face_store().update_metadata(person["person_id"], metadata)
    return updated or {**person, "metadata": metadata}


def latest_thermal_text(person: dict | None) -> str:
    metadata = (person or {}).get("metadata") or {}
    screening = metadata.get("last_thermal_screening") or {}
    if not screening or not screening.get("ok"):
        return "Harorat hozircha olinmadi."
    max_temp = screening.get("max_c")
    status = screening.get("status")
    if max_temp is None:
        return "Thermal skrining bor, lekin harorat raqami aniq emas."
    note = "isitma ehtimoli bor" if status == "fever_screening" else "isitma belgisi yo'q"
    return f"Thermal skrining: {float(max_temp):.1f}°C, {note}."


def parse_person_name_locally(text: str) -> dict | None:
    cleaned = re.sub(r"[^A-Za-zÀ-žА-Яа-яЁё'\-\s]", " ", text or "").strip()
    if not cleaned:
        return None
    stop_words = {
        "men", "meni", "mening", "ismim", "familiyam", "ism", "familiya",
        "salom", "assalomu", "alaykum", "doktor", "shifokor", "bemor",
        "va", "ham", "esa", "is", "my", "name", "surname", "and",
        "yoq", "yo'q", "xa", "ha", "yes", "no",
    }
    words = [w.strip("'-").capitalize() for w in cleaned.split() if w.strip("'-")]
    names = [w for w in words if w.lower() not in stop_words and len(w) > 1]
    if not names:
        return None
    return {
        "first_name": names[0],
        "last_name": names[1] if len(names) > 1 else "",
        "is_confident": True,
    }


def is_affirmative(text: str) -> bool:
    q = clean_patient_text(text)
    compact = q.replace(" ", "").replace("'", "")
    words = set(q.split())
    phrases = {"ha", "xa", "aha", "yes", "yeah", "ok", "okay", "togri", "to'g'ri", "tasdiqlayman", "tasdiq", "da"}
    return q in phrases or any(word in words for word in phrases) or "to'g'ri" in q or "togri" in q or "togri" in compact


def is_negative(text: str) -> bool:
    q = clean_patient_text(text)
    compact = q.replace(" ", "").replace("'", "")
    words = set(q.split())
    phrases = {"yoq", "yo'q", "no", "notogri", "noto'g'ri", "xato", "net"}
    return q in phrases or any(word in words for word in phrases) or "noto'g'ri" in q or "notogri" in q or "notogri" in compact or compact == "yoq"


def extract_name_change(text: str) -> dict | None:
    q = (text or "").strip()
    low = q.lower()
    triggers = (
        "ismimni o'zgartir", "ismimni ozgartir", "ismimni o‘zgartir",
        "ismimni almashtir", "ismimni yangila", "ismim boshqa",
        "meni ", "deb saqla", "deb yoz", "ismim endi", "mening ismim endi",
        "change my name", "update my name", "my name is now",
        "измени имя", "поменяй имя", "меня зовут",
    )
    if not any(trigger in low for trigger in triggers):
        return None

    candidate = q
    replacements = [
        "ismimni o'zgartir", "ismimni ozgartir", "ismimni o‘zgartir",
        "ismimni almashtir", "ismimni yangila", "ismim boshqa",
        "mening ismim endi", "ismim endi", "meni", "deb saqla", "deb yoz",
        "change my name to", "update my name to", "my name is now",
        "измени имя на", "поменяй имя на", "меня зовут",
    ]
    for phrase in replacements:
        candidate = re.sub(re.escape(phrase), " ", candidate, flags=re.IGNORECASE)
    candidate = re.sub(r"[:=,\-]+", " ", candidate).strip()
    return parse_person_name_locally(candidate)


def clean_patient_text(text: str) -> str:
    cleaned = (text or "").lower()
    cleaned = cleaned.replace("ʻ", "'").replace("ʼ", "'").replace("‘", "'").replace("’", "'").replace("´", "'")
    cleaned = cleaned.replace("`", "'").replace("‘", "'").replace("’", "'")
    cleaned = re.sub(r"[^\w\s'\-]", " ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def normalize_chat_lang(lang: str | None, text: str = "") -> str:
    if lang in ("uz-UZ", "en-US", "ru-RU"):
        return lang
    if re.search(r"[А-Яа-яЁё]", text or ""):
        return "ru-RU"
    q = clean_patient_text(text)
    english_markers = (
        "hello", "hi", "doctor", "pain", "fever", "cough", "heart", "stomach",
        "chest", "pressure", "dizzy", "nausea", "throat", "nose", "ear",
    )
    if set(q.split()).intersection(english_markers):
        return "en-US"
    return "uz-UZ"


def is_patient_greeting(text: str) -> bool:
    return bool(set(clean_patient_text(text).split()).intersection({
        "salom", "assalomu", "alaykum", "hello", "hi", "здравствуйте", "привет",
        "alaikum", "salamu", "assalamualaikum", "as-salamu", "assalamu",
    }))


def patient_greeting(current_person: dict | None, lang: str) -> str:
    if current_person:
        name = patient_display_name(current_person)
        return {
            "uz-UZ": f"Assalomu alaykum, {name}! O‘zingizni qanday his qilyapsiz?",
            "en-US": f"Hello, {name}! How are you feeling?",
            "ru-RU": f"Здравствуйте, {name}! Как вы себя чувствуете?",
        }[lang]
    return {
        "uz-UZ": "Assalomu alaykum! Men RoboMed shifoxona robotiman. Sizni ro'yxatdan o'tkazishim uchun ism va familiyangizni ayting.",
        "en-US": "Hello. I am RoboMed hospital robot. Please tell me your first and last name so I can register you.",
        "ru-RU": "Здравствуйте. Я больничный робот RoboMed. Назовите, пожалуйста, имя и фамилию для регистрации.",
    }[lang]


def is_emergency_case(text: str) -> bool:
    q = clean_patient_text(text)
    emergency_keywords = [
        "hushdan ketdim",
        "hushdan ketish",
        "nafas ololmayapman",
        "nafas olmayapman",
        "ko'kragim juda og'riyapti",
        "kokragim juda ogrigyapti",
        "qattiq qon ketmoqda",
        "qon ketmoqda",
        "insult",
        "yurak xuruji",
        "zaharlanish",
        "og'ir jarohat",
        "ogir jarohat",
        "i fainted",
        "fainting",
        "i cannot breathe",
        "can't breathe",
        "severe chest pain",
        "heavy bleeding",
        "stroke",
        "heart attack",
        "poisoning",
        "serious injury",
        "я потерял сознание",
        "я потеряла сознание",
        "не могу дышать",
        "сильная боль в груди",
        "сильное кровотечение",
        "инсульт",
        "сердечный приступ",
        "отравление",
        "тяжелая травма",
        "тяжёлая травма",
    ]
    return any(keyword in q for keyword in emergency_keywords)


def doctor_router_retrieve(patient_text: str) -> tuple[dict | None, int, list[str]]:
    q = clean_patient_text(patient_text)
    if not q:
        return None, 0, []

    best_doctor = None
    best_score = 0
    best_matches = []

    for doctor in DOCTOR_DIRECTORY:
        score = 0
        matches = []
        searchable = [
            doctor.get("name", ""),
            doctor.get("specialty", ""),
            doctor.get("speciality", ""),
            doctor.get("use_for", ""),
            *doctor.get("keywords", []),
            *DOCTOR_MULTILINGUAL_ALIASES.get(doctor.get("id"), []),
        ]
        for keyword in searchable:
            keyword_clean = clean_patient_text(keyword)
            if not keyword_clean:
                continue
            if keyword_clean in q:
                weight = 3 if keyword_clean in (
                    clean_patient_text(doctor.get("name", "")),
                    clean_patient_text(doctor.get("specialty", "")),
                    clean_patient_text(doctor.get("speciality", "")),
                ) else 1
                if doctor.get("id") == 3 and keyword_clean in (
                    "bola", "bolam", "farzand", "chaqaloq", "child", "baby", "infant",
                    "my child", "ребенок", "ребёнок", "малыш",
                ):
                    weight += 4
                score += weight
                matches.append(keyword)
        if score > best_score:
            best_doctor = doctor
            best_score = score
            best_matches = matches

    if best_doctor:
        return best_doctor, best_score, best_matches

    if any(word in q for word in (
        "shifokor", "doktor", "vrach", "navbat", "qayerga boray", "kimga boray",
        "doctor", "appointment", "queue", "where should i go", "which doctor",
        "врач", "доктор", "очередь", "к какому врачу", "куда идти",
    )):
        return DOCTOR_DIRECTORY[0], 1, ["umumiy qabul"]

    return None, 0, []


def normalize_doctor_queue_item(item: dict) -> tuple[dict, bool]:
    normalized = dict(item or {})
    changed = False
    if not normalized.get("id"):
        raw = "|".join(str(normalized.get(key, "")) for key in (
            "date", "doctor_id", "queue_number", "person_id", "patient_name", "created_at",
        ))
        stable_id = uuid.uuid5(uuid.NAMESPACE_URL, "uzmax-doctor-queue:" + raw).hex[:16]
        normalized["id"] = stable_id
        changed = True
    if not normalized.get("status"):
        normalized["status"] = "waiting"
        changed = True
    return normalized, changed


def load_doctor_queue() -> list[dict]:
    if not DOCTOR_QUEUE_FILE.exists():
        return []
    try:
        data = json.loads(DOCTOR_QUEUE_FILE.read_text(encoding="utf-8"))
        queue = []
        changed = False
        for item in list(data.get("queue") or []):
            normalized, item_changed = normalize_doctor_queue_item(item)
            queue.append(normalized)
            changed = changed or item_changed
        if changed:
            save_doctor_queue(queue)
        return queue
    except Exception as exc:
        logger.warning("Could not read doctor queue: %s", exc)
        return []


def save_doctor_queue(queue: list[dict]) -> None:
    DOCTOR_QUEUE_FILE.parent.mkdir(parents=True, exist_ok=True)
    DOCTOR_QUEUE_FILE.write_text(
        json.dumps({"queue": queue}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def doctor_queue_summary(queue: list[dict] | None = None) -> dict:
    queue = queue if queue is not None else load_doctor_queue()
    today = datetime.now().strftime("%Y-%m-%d")
    summary = {
        "total_waiting": 0,
        "total_today": 0,
        "by_doctor": [],
    }
    by_doctor_id: dict[int, list[dict]] = {}
    for item in queue:
        if item.get("date") != today:
            continue
        summary["total_today"] += 1
        if item.get("status") == "waiting":
            summary["total_waiting"] += 1
        try:
            doctor_id = int(item.get("doctor_id"))
        except Exception:
            continue
        by_doctor_id.setdefault(doctor_id, []).append(item)

    for doctor in DOCTOR_DIRECTORY:
        items = by_doctor_id.get(int(doctor.get("id")), [])
        waiting = [item for item in items if item.get("status") == "waiting"]
        waiting.sort(key=lambda item: int(item.get("queue_number") or 0))
        next_patient = public_doctor_queue_item(waiting[0], queue, None) if waiting else None
        summary["by_doctor"].append({
            "doctor_id": doctor.get("id"),
            "doctor_name": doctor.get("name"),
            "specialty": doctor.get("specialty") or doctor.get("speciality"),
            "room": doctor.get("room"),
            "waiting": len(waiting),
            "total_today": len(items),
            "estimated_wait_minutes": len(waiting) * DOCTOR_QUEUE_AVG_MINUTES,
            "next_patient": next_patient,
        })
    return summary


def patient_display_name(current_person: dict | None) -> str:
    if not current_person:
        return "Bemor"
    full_name = (current_person.get("full_name") or "").strip()
    if full_name:
        return full_name
    first = (current_person.get("first_name") or "").strip()
    last = (current_person.get("last_name") or "").strip()
    return f"{first} {last}".strip() or "Bemor"


def required_registration_samples() -> int:
    return 1 if SIMPLE_FACE_MODE else FACE_MIN_SAMPLES


def doctor_specialty_label(doctor: dict, lang: str | None = None) -> str:
    lang = normalize_chat_lang(lang)
    if lang == 'uz-UZ':
        return doctor.get('specialty') or doctor.get('speciality') or 'Shifokor'
    labels = DOCTOR_SPECIALTY_LABELS.get(doctor.get("id"), {})
    return labels.get(lang) or doctor.get("specialty") or doctor.get("speciality") or "Shifokor"


def public_doctor_info(doctor: dict, lang: str | None = None) -> dict:
    return {
        "id": doctor.get("id"),
        "name": doctor.get("name"),
        "specialty": doctor_specialty_label(doctor, lang),
        "room": doctor.get("room"),
        "use_for": doctor.get("use_for"),
        "floor": doctor.get("floor"),
        "phone": doctor.get("phone"),
        "is_demo": HOSPITAL.config["is_demo"],
    }


def doctor_directory_public(lang: str | None = None) -> list[dict]:
    return [public_doctor_info(doctor, lang) for doctor in DOCTOR_DIRECTORY]


def estimate_queue_wait(queue: list[dict], item: dict, lang: str | None = None) -> dict:
    lang = normalize_chat_lang(lang)
    active_statuses = {"waiting", "called"}
    today = item.get("date") or datetime.now().strftime("%Y-%m-%d")
    doctor_id = item.get("doctor_id")
    active_items = [
        q_item for q_item in queue
        if q_item.get("date") == today
        and q_item.get("doctor_id") == doctor_id
        and (q_item.get("status") or "waiting") in active_statuses
    ]
    active_items.sort(key=lambda q_item: int(q_item.get("queue_number") or 0))
    item_id = str(item.get("id") or "")
    index = next((idx for idx, q_item in enumerate(active_items) if str(q_item.get("id") or "") == item_id), None)
    if index is None:
        try:
            index = max(0, int(item.get("queue_number") or 1) - 1)
        except Exception:
            index = 0

    ahead = max(0, index)
    minutes = 5 if ahead == 0 else max(DOCTOR_QUEUE_AVG_MINUTES, ahead * DOCTOR_QUEUE_AVG_MINUTES)
    if minutes > 5:
        minutes = ((minutes + 4) // 5) * 5

    if lang == "en-US":
        text = "about 5 minutes" if minutes <= 5 else f"about {minutes} minutes"
    elif lang == "ru-RU":
        text = "примерно 5 минут" if minutes <= 5 else f"примерно {minutes} минут"
    else:
        text = "taxminan 5 daqiqa" if minutes <= 5 else f"taxminan {minutes} daqiqa"

    return {
        "ahead": ahead,
        "minutes": minutes,
        "text": text,
    }


def public_doctor_queue_item(item: dict, queue: list[dict], lang: str | None = None) -> dict:
    public_item = dict(item or {})
    public_item.pop("work_time", None)
    doctor = next((doctor for doctor in DOCTOR_DIRECTORY if doctor['id'] == public_item.get('doctor_id')), None)
    if doctor:
        public_item.update(doctor_name=doctor['name'],room=doctor['room'],specialty=doctor_specialty_label(doctor,lang))
    estimate = estimate_queue_wait(queue, item, lang)
    public_item["estimated_wait_minutes"] = estimate["minutes"]
    public_item["estimated_wait_text"] = estimate["text"]
    public_item["patients_ahead"] = estimate["ahead"]
    return public_item


def patient_wants_queue(text: str) -> bool:
    intent = HOSPITAL.respond(text, {})
    if intent:
        return intent.get('action') == 'book'
    q = clean_patient_text(text)
    queue_words = (
        "navbatga ol", "navbatga qo'sh", "yozil", "yozing", "yozib qoy", "yozib qo'y",
        "qabul qilish", "ko'rinmoqchiman", "korinmoqchiman", "ko'rinish", "korinish",
        "book appointment", "book me", "join queue", "queue me", "put me in queue", "запишите", "записаться",
        "хочу к врачу",
        "ro'yxatga ol", "royxatga ol", "ro'yxatga yoz", "royxatga yoz",
    )
    return any(word in q for word in queue_words)


def is_new_patient_request(text: str) -> bool:
    q=clean_patient_text(text)
    if q in {
        "yangi bemor", "boshqa bemor", "yangi bemorni ro'yxatdan o'tkaz",
        "yangi bemorni royxatdan otkaz", "new patient", "start new patient", "новый пациент",
    }:
        return True
    q=q.replace("'",'')
    return bool(re.fullmatch(
        r'(?:iltimos )?(?:yangi|boshqa) bemorni royxatdan otkaz(?:moqchiman|ing|aylik|amiz)?'
        r'|(?:please )?(?:register (?:another|a new) patient|start (?:a )?new patient)'
        r'|(?:пожалуйста )?зарегистрируйте нового пациента',q))


def add_patient_to_doctor_queue(current_person: dict | None, doctor: dict, *, auto_check_in: bool = False) -> dict:
    queue = load_doctor_queue()
    today = datetime.now().strftime("%Y-%m-%d")
    person_id = (current_person or {}).get("person_id") or ""
    patient_name = patient_display_name(current_person)
    metadata = (current_person or {}).get("metadata") or {}
    patient_phone = metadata.get("phone") or metadata.get("patient_phone") or "Kiritilmagan"

    for item in queue:
        if (
            item.get("date") == today
            and item.get("doctor_id") == doctor.get("id")
            and (item.get("status") or "waiting") in {"waiting", "called"}
            and (
                (person_id and item.get("person_id") == person_id)
                or (not person_id and patient_name != "Bemor" and item.get("patient_name") == patient_name)
            )
        ):
            if item.get("auto_check_in") and not auto_check_in:
                item["auto_check_in"] = False
                save_doctor_queue(queue)
            return public_doctor_queue_item(item, queue, None)

    today_queue_for_doctor = [
        item for item in queue
        if item.get("doctor_id") == doctor.get("id") and item.get("date") == today
    ]
    # A symptom-based booking replaces an automatic reception slot for this visit.
    reception_slot = next((item for item in queue if (
        person_id and item.get("person_id") == person_id
        and item.get("date") == today and item.get("status") == "waiting"
        and item.get("auto_check_in") and not auto_check_in
    )), None)
    queue_item = {
        "id": reception_slot["id"] if reception_slot else uuid.uuid4().hex[:16],
        "queue_number": max((int(item.get("queue_number") or 0) for item in today_queue_for_doctor), default=0) + 1,
        "person_id": person_id,
        "patient_name": patient_name,
        "patient_phone": patient_phone,
        "doctor_id": doctor.get("id"),
        "doctor_name": doctor.get("name"),
        "specialty": doctor.get("specialty") or doctor.get("speciality"),
        "room": doctor.get("room"),
        "work_time": doctor.get("work_time"),
        "date": today,
        "status": "waiting",
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "auto_check_in": auto_check_in,
    }
    if reception_slot is not None:
        reception_slot.update(queue_item)
    else:
        queue.append(queue_item)
    save_doctor_queue(queue)
    return public_doctor_queue_item(queue_item, queue, None)


def check_in_recognized_patient(person: dict, lang: str) -> dict:
    queue = load_doctor_queue()
    today = datetime.now().strftime("%Y-%m-%d")
    existing = next((item for item in queue if (
        item.get("person_id") == person["person_id"]
        and item.get("date") == today
        and (item.get("status") or "waiting") in {"waiting", "called"}
    )), None)
    if existing:
        return public_doctor_queue_item(existing, queue, lang)
    item = add_patient_to_doctor_queue(person, DOCTOR_DIRECTORY[0], auto_check_in=True)
    return public_doctor_queue_item(item, load_doctor_queue(), lang)


def patient_queue_reply(person: dict, item: dict, lang: str) -> str:
    name = patient_display_name(person)
    doctor, room = item["doctor_name"], item["room"]
    number, wait = item["queue_number"], item["estimated_wait_text"]
    if lang == "en-US":
        return f"{name}, your queue number for {doctor} is {number}. Room: {room}. Estimated wait: {wait}."
    if lang == "ru-RU":
        return f"{name}, ваш номер очереди к врачу {doctor}: {number}. Кабинет: {room}. Ожидание: {wait}."
    return f"{name}, {doctor} uchun navbat raqamingiz: {number}. Xona: {room}. Kutish vaqti: {wait}."


def build_doctor_routing_result(text: str, current_person: dict | None, lang: str | None = None) -> dict | None:
    if not (text or "").strip():
        return None
    lang = normalize_chat_lang(lang, text)

    if is_emergency_case(text):
        emergency_messages = {
            "uz-UZ": (
                "Assalomu alaykum. Sizda shoshilinch holat belgilari bo'lishi mumkin. "
                "Iltimos, darhol navbatchi shifokorga murojaat qiling yoki 103 raqamiga qo'ng'iroq qiling."
            ),
            "en-US": (
                "Hello. You may have signs of an emergency condition. "
                "Please contact the duty doctor immediately or call 103."
            ),
            "ru-RU": (
                "Здравствуйте. У вас могут быть признаки экстренного состояния. "
                "Пожалуйста, срочно обратитесь к дежурному врачу или позвоните 103."
            ),
        }
        return {
            "status": "emergency",
            "lang": lang,
            "message": emergency_messages.get(lang, emergency_messages["uz-UZ"]),
        }

    doctor, score, matches = doctor_router_retrieve(text)
    if not doctor and patient_wants_queue(text):
        doctor, score, matches = DOCTOR_DIRECTORY[0], 1, ["umumiy qabul"]
    if not doctor:
        return None

    queue_item = add_patient_to_doctor_queue(current_person, doctor)
    original_specialty = doctor.get("specialty") or doctor.get("speciality")
    specialty = doctor_specialty_label(doctor, lang)
    advice = basic_patient_advice(text, lang)
    success_messages = {
        "uz-UZ": f"Assalomu alaykum. Sizning shikoyatingiz bo'yicha {specialty} shifokoriga uchrashish tavsiya qilinadi.",
        "en-US": f"Hello. Based on your complaint, a visit to a {specialty} specialist is recommended.",
        "ru-RU": f"Здравствуйте. По вашей жалобе рекомендуется обратиться к специалисту: {specialty}.",
    }
    return {
        "status": "success",
        "lang": lang,
        "message": success_messages.get(lang, success_messages["uz-UZ"]),
        "doctor": {
            "id": doctor.get("id"),
            "name": doctor.get("name"),
            "specialty": specialty,
            "specialty_original": original_specialty,
            "room": doctor.get("room"),
            "use_for": doctor.get("use_for"),
        },
        "queue": {
            "number": queue_item.get("queue_number"),
            "date": queue_item.get("date"),
            "status": queue_item.get("status"),
            "estimated_wait_minutes": queue_item.get("estimated_wait_minutes"),
            "estimated_wait_text": queue_item.get("estimated_wait_text"),
            "patients_ahead": queue_item.get("patients_ahead"),
        },
        "basic_advice": advice,
        "retrieval": {
            "score": score,
            "matches": matches[:6],
        },
    }


def format_doctor_routing_reply(result: dict, current_person: dict | None = None, lang: str | None = None) -> str:
    lang = normalize_chat_lang(lang or result.get("lang"), "")
    if result.get("status") == "emergency":
        return result["message"]

    doctor = result["doctor"]
    queue = result["queue"]
    advice = result.get("basic_advice")
    wait_text = queue.get("estimated_wait_text") or estimate_queue_wait(load_doctor_queue(), {
        "doctor_id": doctor.get("id"),
        "queue_number": queue.get("number"),
        "date": queue.get("date"),
        "status": queue.get("status"),
    }, lang).get("text")
    name = patient_display_name(current_person)
    has_name = name and name != "Bemor"
    if lang == "en-US":
        patient_prefix = f"{name}, " if has_name else ""
        advice_text = f"\nBasic advice: {advice}\n" if advice else ""
        return (
            f"Hello. {patient_prefix}this is not a diagnosis, only guidance to the right doctor.\n\n"
            f"Recommended specialist: {doctor['specialty']}.\n"
            f"Doctor: {doctor['name']}\n"
            f"Room: {doctor['room']}\n"
            f"Your queue number: {queue['number']}\n"
            f"Estimated wait: {wait_text}\n"
            f"Date: {queue['date']}\n\n"
            f"{advice_text}"
            "Please go to the indicated room and wait for your turn."
        )
    if lang == "ru-RU":
        patient_prefix = f"{name}, " if has_name else ""
        advice_text = f"\nБазовая рекомендация: {advice}\n" if advice else ""
        return (
            f"Здравствуйте. {patient_prefix}это не диагноз, а только направление к подходящему врачу.\n\n"
            f"Рекомендуемый специалист: {doctor['specialty']}.\n"
            f"Врач: {doctor['name']}\n"
            f"Кабинет: {doctor['room']}\n"
            f"Ваш номер очереди: {queue['number']}\n"
            f"Ожидание: {wait_text}\n"
            f"Дата: {queue['date']}\n\n"
            f"{advice_text}"
            "Пожалуйста, пройдите в указанный кабинет и ожидайте своей очереди."
        )
    patient_prefix = "" if not has_name else f"{name}, "
    advice_text = f"\nAsosiy tavsiya: {advice}\n" if advice else ""
    return (
        f"Assalomu alaykum. {patient_prefix}bu diagnostika emas, sizni to'g'ri shifokorga yo'naltirish uchun tavsiya.\n\n"
        f"Sizga {doctor['specialty']} shifokori tavsiya qilinadi.\n"
        f"Shifokor: {doctor['name']}\n"
        f"Xona: {doctor['room']}\n"
        f"Navbat raqamingiz: {queue['number']}\n"
        f"Taxminiy kutish vaqti: {wait_text}\n"
        f"Sana: {queue['date']}\n\n"
        f"{advice_text}"
        "Iltimos, belgilangan xonaga boring va navbatingizni kuting."
    )


def route_patient_request(text: str, current_person: dict | None, lang: str | None = None) -> str | None:
    result = build_doctor_routing_result(text, current_person, lang)
    if not result:
        return None
    return format_doctor_routing_reply(result, current_person, lang)


def doctor_public_info(doctor: dict, lang: str | None = None) -> dict:
    return public_doctor_info(doctor, lang)


# OpenAI function-calling tools. The model decides when to look up a doctor and when
# to actually book a queue slot — routing/booking no longer fires on every keyword.
CHAT_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "find_doctor",
            "description": (
                "Bemor shikoyati bo'yicha mos shifokorni topadi. Navbatga YOZMAYDI. "
                "Bemor qaysi shifokorga borishini bilmoqchi bo'lganda yoki shikoyatdan "
                "kerakli mutaxassisni aniqlash uchun ishlating."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "symptoms": {
                        "type": "string",
                        "description": "Bemor shikoyati yoki belgilari (uz/ru/en).",
                    }
                },
                "required": ["symptoms"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "book_appointment",
            "description": (
                "Bemorni tanlangan shifokor navbatiga yozadi va navbat raqamini qaytaradi. "
                "Faqat bemor ko'rikka yozilishni xohlaganda yoki rozi bo'lganda chaqiring. "
                "Bemor shunchaki ma'lumot so'rasa, chaqirmang. Natijadagi taxminiy kutish vaqtini ayting, "
                "lekin shifokor ish jadvalini aytmang."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "doctor_id": {
                        "type": "integer",
                        "description": "Shifokor ID (find_doctor natijasidagi 'id').",
                    }
                },
                "required": ["doctor_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "register_patient",
            "description": (
                "Yangi (tanilmagan) bemorni bazaga yozadi. Bemor ism (va iloji bo'lsa familiya) "
                "aytib, u to'g'riligini tasdiqlagandan keyin chaqiring. Kamera yuzni ko'rib turishi kerak. "
                "Bitta sifatli yuz kadri yetarli. Agar natijada reason='need_more_samples' qaytsa, "
                "bemordan kameraga bir oz qarab turishini so'rang va keyin qayta chaqiring. "
                "Bemor allaqachon tanilgan bo'lsa chaqirmang."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "first_name": {"type": "string", "description": "Bemor ismi."},
                    "last_name": {"type": "string", "description": "Bemor familiyasi (ixtiyoriy)."},
                },
                "required": ["first_name"],
            },
        },
    },
]


# Internal prompts produced by the registration flow that must be spoken verbatim
# (a confirmation question to the patient), not paraphrased by the LLM.
_VERBATIM_PREFIXES = (
    "Assalomu alaykum! Men RoboMed shifoxona robotiman.",
    "Sizning ism-familiyangiz ",
    "Rahmat, ",
    "Tushunarli. Iltimos,",
    "Iltimos, ism va familiyangiz",
    "Ismni tushunmadim.",
    "Yuz namunasi hali kam.",
    "Yuz embedding tayyor emas.",
    "Yuz rasmi tayyor emas.",
)


def verbatim_internal_reply(user_text: str) -> str | None:
    if any((user_text or "").startswith(prefix) for prefix in _VERBATIM_PREFIXES):
        return user_text
    return None


def basic_patient_advice(text: str, lang: str | None = None) -> str | None:
    q = clean_patient_text(text)
    lang = normalize_chat_lang(lang, text)
    advice = None
    if any(word in q for word in ("bosh og'riq", "bosh og'rig'i", "boshim ogriyapti", "boshim og'riyapti", "headache", "head pain", "головная боль", "болит голова")):
        advice = {
            "uz-UZ": "Hozircha suv iching, tinch joyda dam oling, harorat va qon bosimini tekshirtiring. Og'riq kuchli bo'lsa yoki qayt qilishi, hushdan ketish, ko'rish buzilishi bo'lsa, zudlik bilan shifokorga murojaat qiling.",
            "en-US": "For now, drink water, rest in a quiet place, and check temperature and blood pressure. If the pain is severe or comes with vomiting, fainting, or vision changes, seek urgent medical help.",
            "ru-RU": "Пока выпейте воды, отдохните в тихом месте, проверьте температуру и давление. Если боль сильная или есть рвота, обморок, нарушение зрения, срочно обратитесь к врачу.",
        }
    elif any(word in q for word in ("isitma", "fever", "температура", "жар")):
        advice = {
            "uz-UZ": "Ko'p suyuqlik iching, niqob taqing va haroratni kuzating. Harorat 38°C dan oshsa yoki holsizlik kuchaysa, shifokor ko'rigidan o'ting.",
            "en-US": "Drink plenty of fluids, wear a mask, and monitor temperature. If it rises above 38°C or weakness increases, see a doctor.",
            "ru-RU": "Пейте больше жидкости, наденьте маску и следите за температурой. Если она выше 38°C или слабость усиливается, обратитесь к врачу.",
        }
    elif any(word in q for word in ("yo'tal", "yotal", "cough", "кашель")):
        advice = {
            "uz-UZ": "Niqob taqing, iliq suyuqlik iching va boshqa odamlardan masofa saqlang. Nafas qisishi yoki yuqori isitma bo'lsa, shifokorga boring.",
            "en-US": "Wear a mask, drink warm fluids, and keep distance from others. If you have shortness of breath or high fever, see a doctor.",
            "ru-RU": "Наденьте маску, пейте теплую жидкость и держите дистанцию. При одышке или высокой температуре обратитесь к врачу.",
        }
    elif any(word in q for word in ("qorin", "oshqozon", "stomach", "abdominal", "живот", "желудок")):
        advice = {
            "uz-UZ": "Yengil ovqatlaning, suyuqlik iching va og'riq kuchaysa yoki ich ketishi/qon/qusish bo'lsa, shifokorga murojaat qiling.",
            "en-US": "Eat lightly, drink fluids, and see a doctor if pain worsens or diarrhea, blood, or vomiting appears.",
            "ru-RU": "Ешьте легкую пищу, пейте жидкость и обратитесь к врачу, если боль усиливается, есть понос, кровь или рвота.",
        }
    if not advice:
        return None
    return advice.get(lang, advice["uz-UZ"])


def hospital_chat_response(user_text: str, current_person=None, lang: str | None = None, context=None) -> dict | None:
    """Resolve factual questions locally and mutate queues only on explicit booking."""
    lang = normalize_chat_lang(lang, user_text)
    context = context if context is not None else {}
    answer = HOSPITAL.respond(user_text, context, lang,
                             patient_display_name(current_person) if current_person else '')
    if not answer:
        return None
    if answer.get('action') == 'book':
        if not current_person or not current_person.get('person_id'):
            answer['reply'] = patient_greeting(None, lang)
            answer.pop('action', None)
        else:
            queue = load_doctor_queue()
            item = add_patient_to_doctor_queue(current_person, answer['doctor'])
            item = public_doctor_queue_item(item, load_doctor_queue(), lang)
            answer['reply'] = patient_queue_reply(current_person, item, lang).replace('navbat raqamingiz', 'Navbat raqamingiz')
            answer['queue'] = item
            context['offered_queue'] = False
    elif answer['intent'] == 'queue_status':
        queue = load_doctor_queue()
        person_id = (current_person or {}).get('person_id')
        today = datetime.now().strftime('%Y-%m-%d')
        item = next((item for item in reversed(queue) if person_id and item.get('person_id') == person_id
                     and item.get('date') == today and item.get('status') in {'waiting','called'}), None)
        if item:
            item = public_doctor_queue_item(item, queue, lang)
            answer['reply'] = patient_queue_reply(current_person, item, lang)
            answer['queue'] = item
            answer['route'] = HOSPITAL.route(item['doctor_id'], lang=lang)
        else:
            answer['reply'] = {'uz-UZ':'Siz uchun faol navbat topilmadi. Qaysi shifokorga yozilmoqchisiz?',
                               'en-US':'No active queue entry was found for you. Which doctor would you like to see?',
                               'ru-RU':'Активная запись для вас не найдена. К какому врачу вы хотите записаться?'}[lang]
    return answer


def local_direct_response(user_text: str, current_person=None, lang: str | None = None) -> str | None:
    direct_prefixes = (
        "Assalomu alaykum! Men RoboMed shifoxona robotiman.",
        "Sizning ism-familiyangiz ",
        "Rahmat, ",
        "Tushunarli. Iltimos,",
        "Iltimos, ism va familiyangiz",
        "Ismni tushunmadim.",
        "Yuz namunasi hali kam.",
        "Yuz embedding tayyor emas.",
        "Yuz rasmi tayyor emas.",
    )
    if any((user_text or "").startswith(prefix) for prefix in direct_prefixes):
        return user_text
    q = clean_patient_text(user_text)
    internal_markers = (
        "oldingizda",
        "endi siz bu odamni taniysiz",
        "uzmax routing natijasi",
        "bemorga shu yo'nalishni",
    )
    if any(marker in q for marker in internal_markers):
        return None
    lang = normalize_chat_lang(lang, user_text)
    answer = hospital_chat_response(user_text, current_person, lang)
    if answer:
        return answer['reply']
    if OFFLINE_MODE and ("robomed" in q or "uzmax" in q) and any(word in q for word in ("vazifa", "nima qila", "what do", "умеет", "чем помо")):
        return {
            "uz-UZ": "Men bemorlarni ro'yxatdan o'tkazish, kerakli shifokorni topish va navbatga yozilishda yordam beraman. Sizga qanday yordam kerak?",
            "ru-RU": "Я помогаю зарегистрироваться, найти нужного врача и записаться в очередь. Какая помощь вам нужна?",
            "en-US": "I help patients register, find the right doctor and join the queue. How can I help you?",
        }[lang]
    if patient_wants_queue(user_text):
        routed = route_patient_request(user_text, current_person, lang)
        if routed:
            return routed
    if is_patient_greeting(user_text):
        return patient_greeting(current_person, lang)
    return None


def append_patient_note(person: dict | None, text: str) -> dict | None:
    if not person or not person.get("person_id") or not text.strip():
        return person
    metadata = person.get("metadata") or {}
    notes = list(metadata.get("complaints") or [])
    notes.append({
        "at": datetime.now().isoformat(timespec="seconds"),
        "text": text.strip()[:500],
    })
    metadata["complaints"] = notes[-20:]
    updated = get_face_store().update_metadata(person["person_id"], metadata)
    return updated or {**person, "metadata": metadata}


def decode_base64_image(image_data: str):
    if "," in image_data:
        _, image_data = image_data.split(",", 1)
    image_bytes = base64.b64decode(image_data)
    if cv2 is None:
        return image_bytes, None
    arr = np.frombuffer(image_bytes, dtype=np.uint8)
    frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    return image_bytes, frame


def detect_faces_in_base64(image_data: str) -> list[dict]:
    global _FACE_CASCADE
    if cv2 is None:
        return []

    _, frame = decode_base64_image(image_data)
    if frame is None:
        return []

    try:
        insight_faces = get_face_encoder().detect_faces(frame)
    except Exception as exc:
        logger.warning("InsightFace detection failed, using Haar fallback: %s", exc)
        insight_faces = None
    if insight_faces is not None:
        return insight_faces

    if _FACE_CASCADE is None:
        cascade_names = (
            "haarcascade_frontalface_default.xml",
            "haarcascade_frontalface_alt.xml",
            "haarcascade_frontalface_alt2.xml",
            "haarcascade_profileface.xml",
        )
        cascades = []
        for cascade_name in cascade_names:
            cascade_path = Path(cv2.data.haarcascades) / cascade_name
            cascade = cv2.CascadeClassifier(str(cascade_path))
            if not cascade.empty():
                cascades.append(cascade)
        _FACE_CASCADE = cascades

    if not _FACE_CASCADE:
        return []

    gray_raw = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    gray_equalized = cv2.equalizeHist(gray_raw)
    try:
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        gray_clahe = clahe.apply(gray_raw)
    except Exception:
        gray_clahe = gray_equalized

    def overlaps(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
        ax, ay, aw, ah = a
        bx, by, bw, bh = b
        left, top = max(ax, bx), max(ay, by)
        right, bottom = min(ax + aw, bx + bw), min(ay + ah, by + bh)
        if right <= left or bottom <= top:
            return False
        intersection = (right - left) * (bottom - top)
        smaller = min(aw * ah, bw * bh)
        return smaller > 0 and intersection / smaller > 0.45

    found: list[dict] = []
    seen: list[tuple[int, int, int, int]] = []
    height, width = gray_raw.shape[:2]
    min_size = max(32, min(FACE_MIN_WIDTH_PX, 72))
    detection_passes = (
        {"scaleFactor": 1.08, "minNeighbors": 4, "minSize": (min_size, min_size)},
        {"scaleFactor": 1.05, "minNeighbors": 3, "minSize": (40, 40)},
        {"scaleFactor": 1.03, "minNeighbors": 3, "minSize": (32, 32)},
    )
    image_variants = (
        ("raw", gray_raw, False),
        ("equalized", gray_equalized, False),
        ("clahe", gray_clahe, False),
        ("clahe_mirror", cv2.flip(gray_clahe, 1), True),
    )

    for cascade_index, cascade in enumerate(_FACE_CASCADE):
        for variant_name, image, mirrored in image_variants:
            for options in detection_passes:
                faces = cascade.detectMultiScale(image, **options)
                for (x, y, w, h) in faces:
                    x, y, w, h = int(x), int(y), int(w), int(h)
                    if mirrored:
                        x = width - x - w
                    box = (max(0, x), max(0, y), min(w, width), min(h, height))
                    if any(overlaps(box, previous) for previous in seen):
                        continue
                    seen.append(box)
                    found.append({
                        "x": box[0],
                        "y": box[1],
                        "w": box[2],
                        "h": box[3],
                        "area": box[2] * box[3],
                        "source": f"cascade_{cascade_index}_{variant_name}",
                    })

    return sorted(found, key=lambda item: int(item.get("area", 0)), reverse=True)


def largest_face(faces: list[dict]) -> dict | None:
    if not faces:
        return None
    return max(faces, key=lambda item: int(item.get("w", 0)) * int(item.get("h", 0)))


def face_quality(frame, face: dict | None) -> dict:
    if cv2 is None or frame is None or not face:
        return {"ok": False, "reason": "no_face", "blur": 0.0, "min_width": FACE_MIN_WIDTH_PX}
    x = int(face.get("x", 0))
    y = int(face.get("y", 0))
    w = int(face.get("w", 0))
    h = int(face.get("h", 0))
    if w < FACE_MIN_WIDTH_PX:
        return {
            "ok": False,
            "reason": "face_too_small",
            "message": f"Face width is {w}px; need at least {FACE_MIN_WIDTH_PX}px.",
            "blur": 0.0,
            "width": w,
            "min_width": FACE_MIN_WIDTH_PX,
        }
    height, width = frame.shape[:2]
    x1, y1 = max(0, x), max(0, y)
    x2, y2 = min(width, x + w), min(height, y + h)
    crop = frame[y1:y2, x1:x2]
    if crop.size == 0:
        return {"ok": False, "reason": "empty_crop", "blur": 0.0, "width": w, "min_width": FACE_MIN_WIDTH_PX}
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    blur = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    if blur < FACE_MIN_BLUR_VAR:
        return {
            "ok": False,
            "reason": "face_blurry",
            "message": f"Face blur score is {blur:.1f}; need at least {FACE_MIN_BLUR_VAR:.1f}.",
            "blur": round(blur, 1),
            "width": w,
            "min_width": FACE_MIN_WIDTH_PX,
        }
    return {
        "ok": True,
        "reason": "good",
        "blur": round(blur, 1),
        "width": w,
        "min_width": FACE_MIN_WIDTH_PX,
        "area": w * h,
    }


def crop_selected_face_base64(image_data: str, face: dict | None) -> str:
    if cv2 is None or not face:
        return image_data

    _, frame = decode_base64_image(image_data)
    if frame is None:
        return image_data

    height, width = frame.shape[:2]
    x = int(face.get("x", 0))
    y = int(face.get("y", 0))
    w = int(face.get("w", 0))
    h = int(face.get("h", 0))
    if w <= 0 or h <= 0:
        return image_data

    pad_x = int(w * 0.45)
    pad_y = int(h * 0.65)
    x1 = max(0, x - pad_x)
    y1 = max(0, y - pad_y)
    x2 = min(width, x + w + pad_x)
    y2 = min(height, y + h + pad_y)
    crop = frame[y1:y2, x1:x2]
    if crop.size == 0:
        return image_data

    ok, encoded = cv2.imencode(".jpg", crop, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
    if not ok:
        return image_data
    return "data:image/jpeg;base64," + base64.b64encode(encoded.tobytes()).decode("ascii")


def crop_largest_face_base64(image_data: str, faces: list[dict]) -> str:
    return crop_selected_face_base64(image_data, largest_face(faces))


UZ_UNITS = {
    0: "nol",
    1: "bir",
    2: "ikki",
    3: "uch",
    4: "to'rt",
    5: "besh",
    6: "olti",
    7: "yetti",
    8: "sakkiz",
    9: "to'qqiz",
    10: "o'n",
    11: "o'n bir",
    12: "o'n ikki",
    13: "o'n uch",
    14: "o'n to'rt",
    15: "o'n besh",
    16: "o'n olti",
    17: "o'n yetti",
    18: "o'n sakkiz",
    19: "o'n to'qqiz",
}
UZ_TENS = {
    20: "yigirma",
    30: "o'ttiz",
    40: "qirq",
    50: "ellik",
    60: "oltmish",
    70: "yetmish",
    80: "sakson",
    90: "to'qson",
}


def uz_number_to_words(value: int) -> str:
    if value < 0:
        return "minus " + uz_number_to_words(abs(value))
    if value < 20:
        return UZ_UNITS[value]
    if value < 100:
        ten = (value // 10) * 10
        rest = value % 10
        return UZ_TENS[ten] if rest == 0 else f"{UZ_TENS[ten]} {UZ_UNITS[rest]}"
    if value < 1000:
        hundred = value // 100
        rest = value % 100
        prefix = "yuz" if hundred == 1 else f"{UZ_UNITS[hundred]} yuz"
        return prefix if rest == 0 else f"{prefix} {uz_number_to_words(rest)}"
    if value < 1_000_000:
        thousand = value // 1000
        rest = value % 1000
        prefix = "ming" if thousand == 1 else f"{uz_number_to_words(thousand)} ming"
        return prefix if rest == 0 else f"{prefix} {uz_number_to_words(rest)}"
    return str(value)


def uz_ordinal_to_words(value: int) -> str:
    word = uz_number_to_words(value)
    if word.endswith('ellik'):
        return word[:-5] + 'elliginchi'
    if word.endswith(("i", "a", "o", "u", "o'")):
        return word + "nchi"
    return word + "inchi"


def uz_time_to_words(hour_text: str, minute_text: str) -> str:
    hour = int(hour_text)
    minute = int(minute_text)
    if minute == 0:
        return f"soat {uz_number_to_words(hour)}"
    return f"soat {uz_number_to_words(hour)}dan {uz_number_to_words(minute)} daqiqa o'tdi"


def tts_readable_text(text: str, lang: str = "uz-UZ") -> str:
    """Keep UI text numeric, but send TTS a pronunciation-friendly version."""
    if not text:
        return text
    if not (lang or "").lower().startswith("uz"):
        return text

    # Keep the title and surname together even in compact directory entries.
    spoken = re.sub(r'\bdr\b\.(?=[^\W\d_])', 'doktor ', text, flags=re.IGNORECASE)
    spoken = re.sub(r'\bdr\b\.?', 'doktor', spoken, flags=re.IGNORECASE)
    def list_item_words(match):
        content = match[2]
        first_words = re.sub(r"['‘’ʻʼ`´]", '', content).lower()
        navigation = re.match(r'^(boshlanish|yolak|chapga|ongga|ortga|lift|zina|togri)\b',first_words)
        label = uz_ordinal_to_words(int(match[1])) + (' qadam.' if navigation else '.')
        return label + ' ' + content

    spoken = re.sub(r'(?m)^[ \t]*(\d{1,2})[.)][ \t]+([^\n]+)',list_item_words,spoken)

    def phone_words(value):
        digits = re.sub(r'\D', '', value)
        plus = 'plyus ' if '+' in value else ''
        if len(digits) == 12 and digits.startswith('998'):
            groups = [digits[:3], digits[3:5], digits[5:8], digits[8:10], digits[10:]]
        elif len(digits) == 9:
            groups = [digits[:2], digits[2:5], digits[5:7], digits[7:]]
        elif len(digits) == 7:
            groups = [digits[:3], digits[3:5], digits[5:]]
        else:
            return plus + ' '.join(UZ_UNITS[int(digit)] for digit in digits)
        return plus + ', '.join(' '.join(UZ_UNITS[int(digit)] for digit in group)
                                 if group.startswith('0') else uz_number_to_words(int(group))
                                 for group in groups)

    # Convert complete phone numbers before processing room IDs or short codes.
    spoken = re.sub(r'(?<!\w)(?:\+(?:[ ()-]*\d){7,15}|998(?:[ ()-]*\d){9})(?![ ()-]*\d)',
                    lambda match: phone_words(match.group()), spoken)
    spoken = re.sub(r'(?P<label>\b(?:telefon|tel|kontakt|aloqa|phone)(?:\s+raqami(?:ngiz)?)?\s*:?\s*)'
                    r'(?P<number>\d(?:[ ()-]*\d){6,14})(?![ ()-]*\d)',
                    lambda match: match['label'] + phone_words(match['number']),spoken,flags=re.IGNORECASE)
    spoken = re.sub(
        r"\b([01]?\d|2[0-3]):([0-5]\d)\s*[-–—]\s*([01]?\d|2[0-3]):([0-5]\d)\b",
        lambda m: f"{uz_time_to_words(m.group(1), m.group(2))}dan {uz_time_to_words(m.group(3), m.group(4)).replace('soat ', '')}gacha",
        spoken,
    )
    spoken = re.sub(
        r"\b([01]?\d|2[0-3]):([0-5]\d)\b",
        lambda m: uz_time_to_words(m.group(1), m.group(2)),
        spoken,
    )
    spoken = re.sub(
        r"\b(\d{1,4})\s*[-–—]?\s*(xona|qavat|navbat)(ning|dan|ga|da|ni)?\b",
        lambda m: f"{uz_ordinal_to_words(int(m.group(1)))} {m.group(2).lower()}{m.group(3) or ''}",
        spoken,
        flags=re.IGNORECASE,
    )
    fraction_denominators = {1: "o'ndan", 2: 'yuzdan', 3: 'mingdan'}
    spoken = re.sub(
        r"\b(\d{1,3})[.,](\d{1,3})\s*(?:°\s*)?[CС]\b",
        lambda m: f"{uz_number_to_words(int(m[1]))} butun "
                  f"{fraction_denominators[len(m[2])]} "
                  f"{uz_number_to_words(int(m[2]))} daraja",
        spoken,
        flags=re.IGNORECASE,
    )
    spoken = re.sub(r'\b(\d{1,3})\s*(?:°\s*)?[CС]\b',
                    lambda m: uz_number_to_words(int(m[1])) + ' daraja',spoken,flags=re.IGNORECASE)
    spoken = re.sub(
        r"\b(\d{1,4})\s*°\b",
        lambda m: f"{uz_number_to_words(int(m.group(1)))} daraja",
        spoken,
    )
    spoken = re.sub(r'\b(\d{1,3})\s*[-–—]\s*(\d{1,3})\s+(daqiqa|minut|soniya|soat|kun)\b',
                    lambda m: f'{uz_number_to_words(int(m[1]))}dan {uz_number_to_words(int(m[2]))} {m[3]}gacha',
                    spoken,flags=re.IGNORECASE)
    spoken = re.sub(r'\b103(?:\s*(ning|dan|ga|da|ni))?\b',
                    lambda match: 'bir nol uch' + (match[1] or ''),spoken,flags=re.IGNORECASE)
    spoken = re.sub(r"\b(\d{1,4})\b", lambda m: uz_number_to_words(int(m.group(1))), spoken)
    return spoken


def averaged_embedding(samples: list[dict]) -> list[float]:
    embeddings = [sample.get("embedding") for sample in samples if sample.get("embedding")]
    if not embeddings:
        return []
    arr = np.asarray(embeddings, dtype=np.float32)
    mean = arr.mean(axis=0)
    norm = np.linalg.norm(mean)
    if norm:
        mean = mean / norm
    return mean.tolist()


def cosine_similarity_vectors(a: list[float], b: list[float]) -> float:
    """Return cosine similarity for two embedding vectors."""

    if not a or not b or len(a) != len(b):
        return 0.0
    va = np.asarray(a, dtype=np.float32)
    vb = np.asarray(b, dtype=np.float32)
    denom = np.linalg.norm(va) * np.linalg.norm(vb)
    if denom == 0:
        return 0.0
    return float(np.dot(va, vb) / denom)


def face_sample_score(sample: dict) -> tuple[float, float, float]:
    """Rank registration samples; larger/clearer face wins."""

    quality = sample.get("quality") or {}
    area = float(quality.get("area") or 0)
    width = float(quality.get("width") or 0)
    blur = float(quality.get("blur") or 0)
    lighting = float(quality.get("lighting_score") or quality.get("lighting") or 0)
    pose = float(quality.get("face_pose_score") or quality.get("pose") or 0)
    score = area * 0.002 + width * 0.5 + blur + lighting * 25 + pose * 25
    return score, area, blur


def best_face_sample(samples: list[dict]) -> dict:
    """Pick the best snapshot among collected registration samples."""

    return max(samples, key=face_sample_score)


def usable_face_samples(samples: list[dict]) -> list[dict]:
    """Keep only samples whose snapshot still exists on disk."""

    usable: list[dict] = []
    for sample in samples:
        snapshot_path = sample.get("snapshot_path")
        if snapshot_path and Path(snapshot_path).exists():
            usable.append(sample)
    return usable


def build_simple_face_person(first_name: str, last_name: str = "", metadata: dict | None = None) -> dict:
    """Create a registry-only patient record for simple camera mode.

    This avoids the fragile local Qdrant/InsightFace path during real-time camera
    use. Cloud LLM APIs are not used for biometric identity; Yandex/OpenAI/Gemini
    remain available for voice/chat workflows.
    """

    person_id = str(uuid.uuid4())
    first_name = (first_name or "").strip()
    last_name = (last_name or "").strip()
    now = datetime.now().isoformat(timespec="seconds")
    merged_metadata = dict(metadata or {})
    merged_metadata.setdefault("created_at", now)
    merged_metadata["updated_at"] = now
    return {
        "person_id": person_id,
        "first_name": first_name,
        "last_name": last_name,
        "full_name": f"{first_name} {last_name}".strip(),
        "score": 1.0,
        "snapshots": [],
        "metadata": merged_metadata,
        "simple_face_mode": True,
    }


def save_base64_image(image_data: str) -> str:
    image_bytes, _ = decode_base64_image(image_data)
    for old_file in IMAGES_DIR.glob("face_*.jpg"):
        try:
            old_file.unlink()
        except OSError:
            logger.warning("Could not delete old face snapshot: %s", old_file)
    ts           = datetime.utcnow().strftime("%Y%m%d_%H%M%S_%f")
    filename     = IMAGES_DIR / f"face_{ts}.jpg"
    filename.write_bytes(image_bytes)
    return str(filename)


def persist_registered_face_snapshot(snapshot_path: str | None, person_id: str) -> str | None:
    if not snapshot_path or not person_id:
        return None
    source = Path(snapshot_path)
    if not source.exists():
        logger.warning("Pending registration snapshot does not exist: %s", source)
        return None
    suffix = source.suffix or ".jpg"
    safe_id = re.sub(r"[^A-Za-z0-9_.-]+", "_", person_id).strip("_") or "person"
    target = REGISTER_FACES_DIR / f"{safe_id}{suffix}"
    try:
        shutil.copy2(source, target)
        return str(target)
    except OSError as exc:
        logger.warning("Could not persist registered face snapshot %s: %s", source, exc)
        return None


def save_registration_pending_snapshot(image_data: str) -> str | None:
    image_bytes, _ = decode_base64_image(image_data)
    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S_%f")
    filename = REGISTER_FACES_DIR / f"pending_{ts}.jpg"
    try:
        filename.write_bytes(image_bytes)
        for old_file in sorted(REGISTER_FACES_DIR.glob("pending_*.jpg"), key=lambda p: p.stat().st_mtime, reverse=True)[120:]:
            try:
                old_file.unlink()
            except OSError:
                logger.warning("Could not delete old pending face snapshot: %s", old_file)
        return str(filename)
    except OSError as exc:
        logger.warning("Could not save pending registration snapshot: %s", exc)
        return None


def write_registered_face_registry(faces: list[dict]) -> None:
    REGISTER_FACES_DIR.mkdir(parents=True, exist_ok=True)
    REGISTER_FACES_JSON.write_text(json.dumps({"faces": faces}, ensure_ascii=False, indent=2), encoding="utf-8")


def upsert_registered_face_registry(person: dict, snapshot_path: str | None = None) -> None:
    if not person or not person.get("person_id"):
        return
    file_name = None
    if snapshot_path:
        snapshot = Path(snapshot_path).resolve()
        register_dir = REGISTER_FACES_DIR.resolve()
        if not snapshot.exists() or snapshot.parent != register_dir:
            logger.warning("Registry write skipped because snapshot is not in register_faces: %s", snapshot)
            return
        file_name = snapshot.name
    try:
        data = json.loads(REGISTER_FACES_JSON.read_text(encoding="utf-8")) if REGISTER_FACES_JSON.exists() else {}
    except Exception:
        data = {}
    faces = list(data.get("faces") or [])
    existing = next((item for item in faces if item.get("person_id") == person.get("person_id")), {})
    entry = {
        "person_id": person.get("person_id"),
        "file": file_name or existing.get("file"),
        "first_name": person.get("first_name", ""),
        "last_name": person.get("last_name", ""),
        "metadata": person.get("metadata") or {},
        "simple_embedding": person.get("simple_embedding") or existing.get("simple_embedding"),
        "embed_model": get_face_encoder().embedding_model if person.get("simple_embedding") else existing.get("embed_model"),
        "registered_at": existing.get("registered_at") or datetime.now().isoformat(timespec="seconds"),
        "updated_at": datetime.now().isoformat(timespec="seconds"),
    }
    replaced = False
    for idx, item in enumerate(faces):
        if item.get("person_id") == entry["person_id"]:
            faces[idx] = entry
            replaced = True
            break
    if not replaced:
        faces.append(entry)
    write_registered_face_registry(faces)
    logger.info(
        "Registered face written to registry.json: person_id=%s file=%s name=%s %s",
        entry["person_id"],
        entry["file"],
        entry["first_name"],
        entry["last_name"],
    )


def update_registered_face_registry_name(person: dict) -> None:
    if not person or not person.get("person_id") or not REGISTER_FACES_JSON.exists():
        return
    try:
        data = json.loads(REGISTER_FACES_JSON.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("Could not read registry.json for name update: %s", exc)
        return
    faces = list(data.get("faces") or [])
    changed = False
    for item in faces:
        if item.get("person_id") == person.get("person_id"):
            item["first_name"] = person.get("first_name", "")
            item["last_name"] = person.get("last_name", "")
            item["metadata"] = person.get("metadata") or item.get("metadata") or {}
            item["updated_at"] = datetime.now().isoformat(timespec="seconds")
            changed = True
            break
    if changed:
        REGISTER_FACES_JSON.write_text(json.dumps({"faces": faces}, ensure_ascii=False, indent=2), encoding="utf-8")
        logger.info("Registry name updated: person_id=%s name=%s", person.get("person_id"), person.get("full_name"))


def reencode_stale_registry_embeddings(items: list[dict]) -> int:
    """Recompute embeddings that were made by a different face model.

    Vectors from different models live in different spaces, so old ones are
    re-extracted from the saved snapshot and the person's vectors are replaced.
    """

    encoder = get_face_encoder()
    current_model = encoder.embedding_model
    store = get_face_store()
    changed = 0
    for item in items:
        if item.get("embed_model") == current_model:
            continue
        person_id = item.get("person_id")
        file_name = item.get("file")
        image_path = (REGISTER_FACES_DIR / file_name).resolve() if file_name else None
        if not person_id or not image_path or not image_path.exists():
            continue
        try:
            embedding = encoder.extract_embedding_from_path(str(image_path))
        except Exception as exc:
            logger.warning("Re-encode failed for %s: %s", person_id, exc)
            continue
        try:
            store.delete_person(person_id)
        except Exception as exc:
            logger.warning("Could not delete stale vectors for %s: %s", person_id, exc)
        item["embed_model"] = current_model
        item["simple_embedding"] = embedding or None
        changed += 1
        if not embedding:
            logger.warning("No face found in %s with %s; patient must re-register their face", file_name, current_model)
            continue
        try:
            store.register(
                embedding=embedding,
                first_name=item.get("first_name", ""),
                last_name=item.get("last_name", ""),
                snapshot_path=str(image_path),
                metadata=item.get("metadata", {}),
                person_id=person_id,
            )
        except Exception as exc:
            logger.warning("Could not store re-encoded vector for %s: %s", person_id, exc)
    return changed


def load_registered_faces() -> tuple[int, int]:
    if not REGISTER_FACES_JSON.exists():
        return 0, 0
    try:
        data = json.loads(REGISTER_FACES_JSON.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.error("Failed to read registry: %s", exc)
        return 0, 0

    items   = data.get("faces", []) if isinstance(data, dict) else []
    loaded  = 0
    skipped = 0
    reencoded = reencode_stale_registry_embeddings(items)
    if reencoded:
        write_registered_face_registry(items)
        logger.info("Re-encoded %s registered face(s) with %s", reencoded, get_face_encoder().embedding_model)

    for item in items:
        file_name  = item.get("file")
        person_id  = item.get("person_id")
        first_name = item.get("first_name", "")
        last_name  = item.get("last_name", "")
        metadata   = item.get("metadata", {})

        if not file_name or not first_name:
            skipped += 1
            continue

        image_path = (REGISTER_FACES_DIR / file_name).resolve()
        if not image_path.exists():
            skipped += 1
            continue

        store = get_face_store()
        existing = store.get_person(person_id) if person_id else None
        if existing:
            store.add_snapshot(person_id, str(image_path))
            loaded += 1
            continue

        try:
            embedding = get_face_encoder().extract_embedding_from_path(str(image_path))
            store.register(
                embedding=embedding,
                first_name=first_name,
                last_name=last_name,
                snapshot_path=str(image_path),
                metadata=metadata,
                person_id=person_id,
            )
            loaded += 1
        except Exception as exc:
            logger.error("Bootstrap face %s: %s", file_name, exc)
            skipped += 1

    logger.info("Face bootstrap done: loaded=%s skipped=%s", loaded, skipped)
    return loaded, skipped


def read_registered_face_registry() -> list[dict]:
    if not REGISTER_FACES_JSON.exists():
        return []
    try:
        data = json.loads(REGISTER_FACES_JSON.read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("Could not read registered faces registry: %s", exc)
        return []
    return list(data.get("faces") or []) if isinstance(data, dict) else []


def identify_simple_registry(embedding: list[float]) -> dict | None:
    """Identify a patient from registry.json simple embeddings."""

    if not embedding:
        return None
    comparisons: list[dict] = []
    current_model = get_face_encoder().embedding_model
    for entry in read_registered_face_registry():
        stored_embedding = entry.get("simple_embedding")
        if not stored_embedding or entry.get("embed_model") != current_model:
            continue
        score = cosine_similarity_vectors(embedding, stored_embedding)
        comparisons.append({
            "person_id": entry.get("person_id"),
            "first_name": entry.get("first_name", ""),
            "last_name": entry.get("last_name", ""),
            "full_name": f'{entry.get("first_name", "")} {entry.get("last_name", "")}'.strip(),
            "score": round(score, 4),
            "metadata": entry.get("metadata") or {},
            "snapshots": [str((REGISTER_FACES_DIR / entry["file"]).resolve())] if entry.get("file") else [],
            "registry": entry,
        })
    if not comparisons:
        return None
    comparisons.sort(key=lambda item: float(item.get("score") or 0), reverse=True)
    best = comparisons[0]
    # Same-name entries are duplicates of one patient, not a competing match.
    best_name = person_name_key(best.get("first_name"), best.get("last_name"))
    second = next(
        (
            item for item in comparisons[1:]
            if item.get("person_id") != best.get("person_id")
            and (not best_name or person_name_key(item.get("first_name"), item.get("last_name")) != best_name)
        ),
        None,
    )
    second_score = float(second["score"]) if second else None
    score = float(best["score"])
    margin = score - second_score if second_score is not None else None
    matched = score >= SIMPLE_FACE_MATCH_THRESHOLD and (margin is None or margin >= FACE_MATCH_MARGIN)
    return {
        "person_id": best.get("person_id"),
        "first_name": best.get("first_name", ""),
        "last_name": best.get("last_name", ""),
        "full_name": best.get("full_name", ""),
        "score": round(score, 4),
        "second_score": round(second_score, 4) if second_score is not None else None,
        "score_margin": round(margin, 4) if margin is not None else None,
        "threshold": round(SIMPLE_FACE_MATCH_THRESHOLD, 4),
        "required_margin": round(FACE_MATCH_MARGIN, 4),
        "snapshots": best.get("snapshots", []),
        "metadata": best.get("metadata") or {},
        "matched": matched,
        "reject_reason": None if matched else ("below_threshold" if score < SIMPLE_FACE_MATCH_THRESHOLD else "ambiguous_match"),
        "comparisons": comparisons[:10],
        "person_comparisons": comparisons[:10],
        "simple_registry": True,
    }


def person_name_key(first_name: str | None, last_name: str | None = "") -> str:
    return " ".join(f"{first_name or ''} {last_name or ''}".lower().split())


def find_existing_registration(embedding: list[float], first_name: str, last_name: str = "") -> dict | None:
    """Return an already-registered person this new registration duplicates.

    A strong face match is the same person whatever name was heard (STT often
    mishears surnames). A weaker face match counts only when the name matches too.
    Without an embedding, an exact name match is the only evidence available.
    """

    name_key = person_name_key(first_name, last_name)
    candidates: list[dict] = []
    if embedding:
        try:
            vector_match = get_face_store().identify(embedding, threshold=SIMPLE_FACE_MATCH_THRESHOLD, margin=0.0)
            if vector_match:
                candidates.extend(vector_match.get("person_comparisons") or [])
        except Exception as exc:
            logger.warning("Duplicate check via vector store skipped: %s", exc)
        registry_match = identify_simple_registry(embedding)
        if registry_match:
            candidates.extend(registry_match.get("person_comparisons") or [])

    strong_threshold = max(SIMPLE_FACE_MATCH_THRESHOLD, min(FACE_MATCH_THRESHOLD, FACE_MATCH_MIN_CONFIDENCE))
    for candidate in sorted(candidates, key=lambda item: float(item.get("score") or 0), reverse=True):
        person_id = candidate.get("person_id")
        if not person_id:
            continue
        score = float(candidate.get("score") or 0)
        same_name = bool(name_key) and person_name_key(candidate.get("first_name"), candidate.get("last_name")) == name_key
        if score >= strong_threshold or (same_name and score >= SIMPLE_FACE_MATCH_THRESHOLD):
            logger.info("Registration matches existing person %s (score=%.4f same_name=%s)", person_id, score, same_name)
            return registered_person_by_id(person_id) or candidate

    if not embedding and name_key:
        for entry in read_registered_face_registry():
            if person_name_key(entry.get("first_name"), entry.get("last_name")) == name_key and entry.get("person_id"):
                return registered_person_by_id(entry["person_id"])
    return None


def register_face_person(
    embedding: list[float],
    first_name: str,
    last_name: str,
    snapshot_path: str | None,
    thermal_screening: dict,
    *, force_new: bool = False,
) -> dict:
    """Register a patient face, reusing the existing record if this person is already known."""

    existing = None if force_new else find_existing_registration(embedding, first_name, last_name)
    if existing and existing.get("person_id"):
        person = dict(existing)
        person["metadata"] = merge_patient_screening(existing.get("metadata"), thermal_screening)
        person["full_name"] = f'{person.get("first_name", "")} {person.get("last_name", "")}'.strip()
        if embedding:
            try:
                # Extra vector under the same person_id improves later recognition.
                get_face_store().register(
                    embedding=embedding,
                    first_name=person.get("first_name", ""),
                    last_name=person.get("last_name", ""),
                    snapshot_path=snapshot_path,
                    metadata=person["metadata"],
                    person_id=person["person_id"],
                )
            except Exception as exc:
                logger.warning("Could not add face sample to existing person %s: %s", person["person_id"], exc)
        try:
            get_face_store().update_metadata(person["person_id"], person["metadata"])
        except Exception as exc:
            logger.warning("Could not update metadata for existing person %s: %s", person["person_id"], exc)
        person["simple_face_mode"] = SIMPLE_FACE_MODE
        person["already_registered"] = True
        return person

    metadata = merge_patient_screening({}, thermal_screening)
    if SIMPLE_FACE_MODE:
        if embedding:
            try:
                person = get_face_store().register(
                    embedding=embedding,
                    first_name=first_name,
                    last_name=last_name,
                    snapshot_path=snapshot_path,
                    metadata=metadata,
                )
                person["simple_face_mode"] = True
                person["simple_embedding"] = embedding
                return person
            except Exception as exc:
                logger.warning("Simple face vector registration failed: %s", exc)
        return build_simple_face_person(first_name, last_name, metadata=metadata)
    return get_face_store().register(
        embedding=embedding,
        first_name=first_name,
        last_name=last_name,
        snapshot_path=snapshot_path,
        metadata=metadata,
    )


def safe_person_file_id(person_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", person_id).strip("_") or "person"


def image_suffix_from_data_url(image_data: str) -> str:
    header = image_data.split(",", 1)[0].lower() if "," in image_data else ""
    if "image/png" in header:
        return ".png"
    if "image/webp" in header:
        return ".webp"
    return ".jpg"


def save_patient_face_image(image_data: str | None, person_id: str) -> str | None:
    if not image_data:
        return None
    image_bytes, _ = decode_base64_image(image_data)
    REGISTER_FACES_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S_%f")
    filename = REGISTER_FACES_DIR / f"{safe_person_file_id(person_id)}_{ts}{image_suffix_from_data_url(image_data)}"
    filename.write_bytes(image_bytes)
    return str(filename)


def split_patient_name(full_name: str) -> tuple[str, str]:
    parts = [part for part in full_name.strip().split() if part]
    if not parts:
        return "", ""
    if len(parts) == 1:
        return parts[0], ""
    return parts[0], " ".join(parts[1:])


def patient_payload_to_person(payload: dict, person_id: str | None = None, existing: dict | None = None) -> dict:
    existing = existing or {}
    metadata = dict(existing.get("metadata") or {})
    incoming_metadata = payload.get("metadata")
    if isinstance(incoming_metadata, dict):
        metadata.update(incoming_metadata)

    first_name = str(payload.get("first_name") or existing.get("first_name") or "").strip()
    last_name = str(payload.get("last_name") or existing.get("last_name") or "").strip()
    full_name = str(payload.get("full_name") or "").strip()
    if full_name and not first_name:
        first_name, last_from_full = split_patient_name(full_name)
        if not last_name:
            last_name = last_from_full

    for key, meta_key in (
        ("age", "age"),
        ("phone", "phone"),
        ("notes", "notes"),
        ("birthday", "birthday"),
        ("date_of_birth", "date_of_birth"),
    ):
        value = payload.get(key)
        if value not in (None, ""):
            metadata[meta_key] = value
        elif key in payload and value == "":
            metadata.pop(meta_key, None)

    if not first_name and not last_name:
        raise ValueError("Patient name is required")

    metadata["updated_at"] = datetime.now().isoformat(timespec="seconds")
    if not existing:
        metadata.setdefault("created_at", metadata["updated_at"])

    return {
        "person_id": person_id or str(uuid.uuid4()),
        "first_name": first_name,
        "last_name": last_name,
        "full_name": f"{first_name} {last_name}".strip(),
        "metadata": metadata,
    }


def registry_entry_for_person(person_id: str) -> dict | None:
    return next((item for item in read_registered_face_registry() if item.get("person_id") == person_id), None)


def registered_person_by_id(person_id: str | None) -> dict | None:
    if not person_id:
        return None
    try:
        person = get_face_store().get_person(person_id)
        if person:
            return person
    except Exception as exc:
        logger.warning("Registered patient lookup failed: %s", exc)
    entry = registry_entry_for_person(person_id)
    if not entry:
        return None
    return {
        "person_id": person_id,
        "first_name": entry.get("first_name", ""),
        "last_name": entry.get("last_name", ""),
        "full_name": f'{entry.get("first_name", "")} {entry.get("last_name", "")}'.strip(),
        "metadata": entry.get("metadata") or {},
    }


def remove_registry_file(entry: dict | None) -> str | None:
    file_name = (entry or {}).get("file")
    if not file_name:
        return None
    try:
        target = (REGISTER_FACES_DIR / file_name).resolve()
        if target.exists() and target.is_file() and target.parent == REGISTER_FACES_DIR.resolve():
            target.unlink()
            return str(target)
    except Exception as exc:
        logger.warning("Could not delete registry face image %s: %s", file_name, exc)
    return None


def upsert_patient_record(payload: dict, person_id: str | None = None) -> dict:
    existing_registry = registry_entry_for_person(person_id) if person_id else None
    existing_store = get_face_store().get_person(person_id) if person_id else None
    existing = existing_store or existing_registry or {}
    person = patient_payload_to_person(payload, person_id=person_id, existing=existing)
    image_path = save_patient_face_image(payload.get("image"), person["person_id"])

    vector_status = "unchanged"
    if image_path:
        remove_registry_file(existing_registry)
        try:
            embedding = get_face_encoder().extract_embedding_from_path(image_path)
            person["simple_embedding"] = embedding
            get_face_store().delete_person(person["person_id"])
            get_face_store().register(
                embedding=embedding,
                first_name=person["first_name"],
                last_name=person["last_name"],
                snapshot_path=image_path,
                metadata=person["metadata"],
                person_id=person["person_id"],
            )
            vector_status = "updated"
        except Exception as exc:
            vector_status = f"image saved, embedding failed: {exc}"
            logger.warning("Could not update face embedding for %s: %s", person["person_id"], exc)
    else:
        try:
            updated_name = get_face_store().update_name(person["person_id"], person["first_name"], person["last_name"])
            updated_meta = get_face_store().update_metadata(person["person_id"], person["metadata"])
            if updated_name or updated_meta:
                vector_status = "metadata updated"
        except Exception as exc:
            logger.warning("Could not update vector metadata for %s: %s", person["person_id"], exc)

    upsert_registered_face_registry(person, image_path)
    return {"person": person, "image_path": image_path, "vector_status": vector_status}


def delete_patient_record(person_id: str) -> dict:
    deleted = {"registry": False, "image": None, "vectors": 0, "queue": 0}

    faces = read_registered_face_registry()
    kept_faces = []
    removed_entry = None
    for item in faces:
        if item.get("person_id") == person_id:
            removed_entry = item
        else:
            kept_faces.append(item)
    if removed_entry is not None:
        write_registered_face_registry(kept_faces)
        deleted["registry"] = True
        deleted["image"] = remove_registry_file(removed_entry)

    try:
        deleted["vectors"] = get_face_store().delete_person(person_id)
    except Exception as exc:
        logger.warning("Could not delete face vectors for %s: %s", person_id, exc)

    queue = load_doctor_queue()
    queue_name = person_id.removeprefix("queue:") if person_id.startswith("queue:") else None
    kept_queue = [
        item for item in queue
        if item.get("person_id") != person_id and not (queue_name and item.get("patient_name") == queue_name)
    ]
    if len(kept_queue) != len(queue):
        save_doctor_queue(kept_queue)
        deleted["queue"] = len(queue) - len(kept_queue)

    return deleted


def safe_image_url(path_value: str | None) -> str | None:
    if not path_value:
        return None
    try:
        path = Path(path_value)
        path = (BASE_DIR / path).resolve() if not path.is_absolute() else path.resolve()
        allowed_dirs = [REGISTER_FACES_DIR.resolve(), IMAGES_DIR.resolve()]
        if not path.exists() or not path.is_file():
            return None
        if not any(path.is_relative_to(directory) for directory in allowed_dirs):
            return None
        return "/api/patients/image?path=" + quote(str(path), safe="")
    except Exception:
        return None


def parse_datetime_value(value) -> datetime | None:
    if not value:
        return None
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(float(value))
        except Exception:
            return None
    text = str(value).strip()
    if not text:
        return None
    for candidate in (text, text.replace("Z", "+00:00")):
        try:
            return datetime.fromisoformat(candidate)
        except Exception:
            pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(text[: len(fmt)], fmt)
        except Exception:
            pass
    return None


def metadata_age(metadata: dict) -> int | str | None:
    for key in ("age", "patient_age", "yosh"):
        value = metadata.get(key)
        if value not in (None, ""):
            return value
    for key in ("birth_date", "date_of_birth", "dob", "birthday"):
        born = parse_datetime_value(metadata.get(key))
        if born:
            today = datetime.now().date()
            birth_date = born.date()
            return today.year - birth_date.year - ((today.month, today.day) < (birth_date.month, birth_date.day))
    return None


def merge_patient_record(records: dict, person_id: str, values: dict) -> dict:
    record = records.setdefault(
        person_id,
        {
            "person_id": person_id,
            "first_name": "",
            "last_name": "",
            "full_name": "",
            "age": None,
            "snapshots": [],
            "image_url": None,
            "metadata": {},
            "face_points": 0,
            "registry": None,
            "queue": [],
            "hospital_patient": None,
            "hospital_visits": [],
            "last_visited_at": None,
            "source": [],
        },
    )
    for key in ("first_name", "last_name", "full_name"):
        if values.get(key):
            record[key] = values[key]
    if values.get("metadata"):
        record["metadata"] = {**record.get("metadata", {}), **values["metadata"]}
    if values.get("age") not in (None, ""):
        record["age"] = values["age"]
    for snapshot in values.get("snapshots") or []:
        if snapshot and snapshot not in record["snapshots"]:
            record["snapshots"].append(snapshot)
    if values.get("image_url"):
        record["image_url"] = values["image_url"]
    if values.get("face_points"):
        record["face_points"] = max(int(record.get("face_points") or 0), int(values["face_points"]))
    for source in values.get("source") or []:
        if source not in record["source"]:
            record["source"].append(source)
    return record


def build_patient_records() -> list[dict]:
    records: dict[str, dict] = {}
    name_index: dict[str, str] = {}

    try:
        people = get_face_store().list_people()
    except Exception as exc:
        logger.warning("Could not list face people: %s", exc)
        people = []

    for person in people:
        person_id = person.get("person_id") or ""
        if not person_id:
            continue
        metadata = person.get("metadata") or {}
        snapshots = person.get("snapshots") or []
        image_url = next((url for url in (safe_image_url(path) for path in snapshots) if url), None)
        record = merge_patient_record(records, person_id, {
            **person,
            "age": metadata_age(metadata),
            "image_url": image_url,
            "source": ["face_id"],
        })
        full_name = (record.get("full_name") or "").strip().lower()
        if full_name:
            name_index[full_name] = person_id

    for entry in read_registered_face_registry():
        person_id = entry.get("person_id") or f"registry:{entry.get('file', '')}"
        image_path = str((REGISTER_FACES_DIR / str(entry.get("file") or "")).resolve()) if entry.get("file") else None
        metadata = entry.get("metadata") or {}
        record = merge_patient_record(records, person_id, {
            "first_name": entry.get("first_name", ""),
            "last_name": entry.get("last_name", ""),
            "full_name": f'{entry.get("first_name", "")} {entry.get("last_name", "")}'.strip(),
            "metadata": metadata,
            "age": metadata_age(metadata),
            "snapshots": [image_path] if image_path else [],
            "image_url": safe_image_url(image_path),
            "source": ["registry"],
        })
        record["registry"] = entry
        if record.get("full_name"):
            name_index[record["full_name"].strip().lower()] = person_id

    for item in load_doctor_queue():
        person_id = item.get("person_id") or ""
        name = (item.get("patient_name") or "").strip()
        if not person_id:
            person_id = name_index.get(name.lower()) or f"queue:{name or item.get('created_at', '')}"
        record = merge_patient_record(records, person_id, {
            "full_name": name,
            "metadata": {"phone": item.get("patient_phone")} if item.get("patient_phone") else {},
            "source": ["doctor_queue"],
        })
        record["queue"].append(item)

    try:
        hospital_patients = get_hospital_patients()
        hospital_visits = get_hospital_visits()
    except Exception as exc:
        logger.warning("Could not load hospital patients/visits: %s", exc)
        hospital_patients, hospital_visits = [], []

    for item in hospital_patients:
        name = (item.get("full_name") or "").strip()
        person_id = name_index.get(name.lower()) or f"hospital:{item.get('id')}"
        record = merge_patient_record(records, person_id, {
            "full_name": name,
            "source": ["hospital_intake"],
        })
        record["hospital_patient"] = item

    for visit in hospital_visits:
        name = (visit.get("full_name") or "").strip()
        person_id = name_index.get(name.lower()) or f"hospital_visit:{name or visit.get('id')}"
        record = merge_patient_record(records, person_id, {
            "full_name": name,
            "source": ["hospital_visits"],
        })
        record["hospital_visits"].append(visit)

    for record in records.values():
        metadata = record.get("metadata") or {}
        if record.get("age") in (None, ""):
            record["age"] = metadata_age(metadata)
        last_candidates = [
            metadata.get("last_seen_at"),
            metadata.get("last_visit_at"),
            metadata.get("updated_at"),
            metadata.get("created_at"),
            (record.get("registry") or {}).get("updated_at"),
            (record.get("registry") or {}).get("registered_at"),
            (record.get("hospital_patient") or {}).get("created_at"),
            *[item.get("created_at") for item in record.get("queue") or []],
            *[item.get("created_at") for item in record.get("hospital_visits") or []],
            *[
                item.get("time")
                for item in (metadata.get("thermal_screenings") or [])
                if isinstance(item, dict)
            ],
        ]
        parsed = [dt for dt in (parse_datetime_value(value) for value in last_candidates) if dt]
        record["last_visited_at"] = max(parsed).isoformat(timespec="seconds") if parsed else None
        record["snapshot_count"] = len(record.get("snapshots") or [])

    return sorted(records.values(), key=lambda item: item.get("last_visited_at") or "", reverse=True)


def reset_face_id_data() -> dict:
    global face_store

    deleted_files = []
    deleted_dirs = []
    errors = []
    warnings = []

    def remove_path(path: Path, *, retries: int = 5) -> bool:
        for attempt in range(retries):
            try:
                if not path.exists():
                    return True
                if path.is_dir():
                    shutil.rmtree(path)
                    deleted_dirs.append(str(path))
                else:
                    path.unlink()
                    deleted_files.append(str(path))
                return True
            except Exception as exc:
                if attempt == retries - 1:
                    warnings.append(f"{path}: {exc}")
                    return False
                gc.collect()
                time.sleep(0.25)
        return False

    store = face_store
    vectors_reset = False
    if store is not None:
        try:
            store.reset()
            vectors_reset = True
        except Exception as exc:
            errors.append(f"vector collection: {exc}")
        try:
            close = getattr(store.client, "close", None)
            if close:
                close()
        except Exception:
            pass
        face_store = None
        gc.collect()

    qdrant_dir = DATA_DIR / "faces" / "qdrant"
    if not remove_path(qdrant_dir):
        # Qdrant can keep storage.sqlite locked briefly after closing. If reset()
        # already dropped the collection, keep the button working and recreate the
        # empty store directory on next restart/use.
        if not vectors_reset:
            errors.append(f"{qdrant_dir}: could not remove locked vector store")
    qdrant_dir.mkdir(parents=True, exist_ok=True)

    try:
        REGISTER_FACES_DIR.mkdir(parents=True, exist_ok=True)
        for item in REGISTER_FACES_DIR.iterdir():
            if item.name == "registry.example.json":
                continue
            if not remove_path(item):
                errors.append(f"{item}: could not remove")
    except Exception as exc:
        errors.append(f"{REGISTER_FACES_DIR}: {exc}")

    try:
        IMAGES_DIR.mkdir(parents=True, exist_ok=True)
        for item in IMAGES_DIR.glob("face_*.jpg"):
            if not remove_path(item):
                errors.append(f"{item}: could not remove")
        for item in IMAGES_DIR.glob("pending_*.jpg"):
            if not remove_path(item):
                errors.append(f"{item}: could not remove")
    except Exception as exc:
        errors.append(f"{IMAGES_DIR}: {exc}")

    face_store = None

    return {
        "deleted_files": deleted_files,
        "deleted_dirs": deleted_dirs,
        "warnings": warnings,
        "errors": errors,
    }


# ═══════════════════════════════════════════════════════════════════
#  FACE API
# ═══════════════════════════════════════════════════════════════════

@app.get("/health")
async def health():
    return JSONResponse({"status": "ok"})


@app.get("/api/local/status")
async def local_status():
    from agent.local_diagnostics import get_status
    return await get_status()


@app.post("/api/faces/reset")
async def reset_faces():
    result = await asyncio.to_thread(reset_face_id_data)
    status_code = 500 if result["errors"] else 200
    return JSONResponse({"ok": not result["errors"], **result}, status_code=status_code)


@app.post("/api/faces")
async def save_face_snapshot(payload: dict):
    image_data = payload.get("image")
    if not image_data:
        return JSONResponse({"ok": False, "error": "image is required"}, status_code=400)
    try:
        filename = save_base64_image(image_data)
    except Exception:
        return JSONResponse({"ok": False, "error": "invalid image"}, status_code=400)
    return JSONResponse({"ok": True, "path": filename})


@app.post("/api/faces/detect")
async def detect_faces(payload: dict):
    """Fast, local-only face detection (OpenCV Haar) for live box drawing.

    No InsightFace embedding / Qdrant lookup, so it can run at a high frame rate. The
    browser calls this frequently for responsive boxes and only calls the heavier
    /api/faces/identify-local when a face is actually present and the cooldown elapsed.
    """
    image_data = payload.get("image")
    if not image_data:
        return JSONResponse({"faces": [], "status": "no_face"})

    detected = await asyncio.to_thread(detect_faces_in_base64, image_data)
    if not detected:
        return JSONResponse({"faces": [], "status": "no_face"})

    selected = largest_face(detected)
    visible_faces = [selected] if selected else []
    _, frame = decode_base64_image(image_data)
    quality = face_quality(frame, selected)
    return JSONResponse({
        "faces": visible_faces,
        "selected_face": selected,
        "quality": quality,
        "status": "present",
        "detected_count": len(detected),
    })


async def identify_faces_local_payload(payload: dict):
    faces   = payload.get("faces", [])
    results = []

    for face in faces:
        image_data = face.get("image")
        enrolling = face.get("registration_mode") == "new"
        if not image_data:
            continue
        client_selected = face.get("selected_face") if isinstance(face.get("selected_face"), dict) else None
        detected_faces = [client_selected] if client_selected else detect_faces_in_base64(image_data)
        if cv2 is not None and not detected_faces:
            results.append({"status": "no_face", "faces": [], "local": True, "provider": "insightface_buffalo_s"})
            continue

        selected_face = client_selected or largest_face(detected_faces)
        visible_faces = [selected_face] if selected_face else []
        _, frame = decode_base64_image(image_data)
        quality = face_quality(frame, selected_face)
        if cv2 is not None and not quality.get("ok"):
            results.append({
                "status": "bad_quality",
                "local": True,
                "provider": "simple_opencv" if SIMPLE_FACE_MODE else "insightface_buffalo_s",
                "reason": quality.get("reason"),
                "message": quality.get("message"),
                "faces": visible_faces,
                "selected_face": selected_face,
                "detected_count": len(detected_faces),
                "quality": quality,
            })
            continue

        face_image_data = crop_selected_face_base64(image_data, selected_face)
        if SIMPLE_FACE_MODE:
            try:
                snapshot_path = save_registration_pending_snapshot(face_image_data) or save_base64_image(face_image_data)
            except Exception as exc:
                logger.warning("Simple face snapshot failed: %s", exc)
                snapshot_path = None
            try:
                embedding = get_face_encoder().extract_embedding_from_base64(face_image_data)
            except Exception as exc:
                logger.warning("Simple face embedding failed: %s", exc)
                embedding = []
            match = None if enrolling else identify_simple_registry(embedding)
            if embedding and not enrolling:
                try:
                    vector_match = get_face_store().identify(
                        embedding,
                        threshold=max(SIMPLE_FACE_MATCH_THRESHOLD, min(FACE_MATCH_THRESHOLD, FACE_MATCH_MIN_CONFIDENCE)),
                        margin=FACE_MATCH_MARGIN,
                    )
                    if vector_match and vector_match.get("matched"):
                        match = vector_match
                except Exception as exc:
                    logger.warning("Simple face vector identify skipped: %s", exc)
            if match and match.get("matched"):
                if snapshot_path:
                    try:
                        get_face_store().add_snapshot(match["person_id"], snapshot_path)
                    except Exception:
                        pass
                results.append({
                    "status": "known",
                    "local": True,
                    "provider": "simple_opencv",
                    "snapshot_path": snapshot_path,
                    "person": match,
                    "faces": visible_faces,
                    "selected_face": selected_face,
                    "detected_count": len(detected_faces),
                    "quality": quality,
                    "simple_face_mode": True,
                })
                continue
            results.append({
                "status": "unknown",
                "local": True,
                "provider": "simple_opencv",
                "snapshot_path": snapshot_path,
                "embedding": embedding,
                "faces": visible_faces,
                "selected_face": selected_face,
                "detected_count": len(detected_faces),
                "quality": quality,
                "min_samples": required_registration_samples(),
                "simple_face_mode": True,
            })
            continue

        try:
            snapshot_path = save_base64_image(face_image_data)
            embedding     = get_face_encoder().extract_embedding_from_base64(face_image_data)
        except Exception as exc:
            logger.warning("Local face identify failed: %s", exc)
            results.append({
                "status": "error",
                "local": True,
                "provider": "insightface_buffalo_s",
                "message": str(exc),
                "faces": visible_faces,
                "selected_face": selected_face,
                "detected_count": len(detected_faces),
                "quality": quality,
            })
            continue

        try:
            store = get_face_store()
            effective_threshold = max(FACE_MATCH_THRESHOLD, FACE_MATCH_MIN_CONFIDENCE)
            match = None if enrolling else store.identify(embedding, threshold=effective_threshold, margin=FACE_MATCH_MARGIN)
        except Exception as exc:
            logger.warning("Face vector identify skipped after store error: %s", exc)
            match = None

        if match:
            comps = match.get("comparisons", [])
            for c in (comps if FACE_LOG_ALL else comps[:3]):
                logger.info("Face compare: threshold=%.2f margin=%.2f id=%s name=%s score=%.4f",
                            effective_threshold, FACE_MATCH_MARGIN, c.get("person_id"),
                            c.get("full_name"), c.get("score", 0.0))
            logger.info("Face best: matched=%s reason=%s score=%.4f second=%s margin=%s name=%s",
                        match.get("matched"), match.get("reject_reason"),
                        match.get("score", 0.0), match.get("second_score"),
                        match.get("score_margin"), match.get("full_name"))

        if match and match.get("matched"):
            store.add_snapshot(match["person_id"], snapshot_path)
            results.append({
                "status": "known",
                "local": True,
                "provider": "insightface_buffalo_s",
                "snapshot_path": snapshot_path,
                "person": match,
                "faces": visible_faces,
                "selected_face": selected_face,
                "detected_count": len(detected_faces),
                "quality": quality,
            })
        else:
            pending_snapshot_path = save_registration_pending_snapshot(face_image_data) or snapshot_path
            results.append({
                "status": "unknown",
                "local": True,
                "provider": "insightface_buffalo_s",
                "snapshot_path": pending_snapshot_path,
                "embedding": embedding,
                "faces": visible_faces,
                "selected_face": selected_face,
                "detected_count": len(detected_faces),
                "quality": quality,
                "min_samples": FACE_MIN_SAMPLES,
            })

    return JSONResponse({"faces": results})


@app.post("/api/faces/identify-local")
async def identify_faces_local(payload: dict):
    return await identify_faces_local_payload(payload)


@app.post("/api/faces/identify")
async def identify_faces(payload: dict):
    return await identify_faces_local_payload(payload)


@app.get("/api/patients/full")
async def patients_full():
    records = await asyncio.to_thread(build_patient_records)
    return JSONResponse({"ok": True, "count": len(records), "patients": records})


@app.post("/api/patients")
async def create_patient(payload: dict):
    try:
        result = await asyncio.to_thread(upsert_patient_record, payload, None)
        records = await asyncio.to_thread(build_patient_records)
        patient = next((item for item in records if item.get("person_id") == result["person"]["person_id"]), result["person"])
        return JSONResponse({"ok": True, "patient": patient, "vector_status": result["vector_status"]})
    except ValueError as exc:
        return JSONResponse({"ok": False, "message": str(exc)}, status_code=400)
    except Exception as exc:
        logger.exception("Create patient failed")
        return JSONResponse({"ok": False, "message": str(exc)}, status_code=500)


@app.put("/api/patients/{person_id:path}")
async def update_patient(person_id: str, payload: dict):
    try:
        result = await asyncio.to_thread(upsert_patient_record, payload, person_id)
        records = await asyncio.to_thread(build_patient_records)
        patient = next((item for item in records if item.get("person_id") == result["person"]["person_id"]), result["person"])
        return JSONResponse({"ok": True, "patient": patient, "vector_status": result["vector_status"]})
    except ValueError as exc:
        return JSONResponse({"ok": False, "message": str(exc)}, status_code=400)
    except Exception as exc:
        logger.exception("Update patient failed: %s", person_id)
        return JSONResponse({"ok": False, "message": str(exc)}, status_code=500)


@app.delete("/api/patients/{person_id:path}")
async def delete_patient(person_id: str):
    try:
        deleted = await asyncio.to_thread(delete_patient_record, person_id)
        return JSONResponse({"ok": True, "deleted": deleted})
    except Exception as exc:
        logger.exception("Delete patient failed: %s", person_id)
        return JSONResponse({"ok": False, "message": str(exc)}, status_code=500)


@app.get("/api/patients/image")
async def patient_image(path: str):
    try:
        image_path = Path(path)
        image_path = (BASE_DIR / image_path).resolve() if not image_path.is_absolute() else image_path.resolve()
        allowed_dirs = [REGISTER_FACES_DIR.resolve(), IMAGES_DIR.resolve()]
        if not image_path.exists() or not image_path.is_file():
            return JSONResponse({"ok": False, "message": "Image not found"}, status_code=404)
        if not any(image_path.is_relative_to(directory) for directory in allowed_dirs):
            return JSONResponse({"ok": False, "message": "Image path is not allowed"}, status_code=403)
        return FileResponse(image_path)
    except Exception as exc:
        return JSONResponse({"ok": False, "message": str(exc)}, status_code=400)


@app.get('/api/hospital')
async def hospital_directory():
    return {'ok': True, 'hospital': HOSPITAL.config, 'medical': HOSPITAL.medical}


@app.get('/api/hospital/route')
async def hospital_route(doctor_id: int = 1, accessible: bool = True, lang: str = 'uz-UZ'):
    if not any(doctor['id'] == doctor_id for doctor in DOCTOR_DIRECTORY):
        return JSONResponse({'ok': False, 'message': 'Shifokor topilmadi.'}, status_code=404)
    try:
        return {'ok': True, 'route': HOSPITAL.route(doctor_id, accessible, normalize_chat_lang(lang))}
    except ValueError as exc:
        return JSONResponse({'ok': False, 'message': str(exc)}, status_code=400)


@app.get('/api/medicines')
async def medicines(search: str = '', page: int = 1):
    try:
        return await asyncio.to_thread(MEDICINE_REGISTRY.search, search, page)
    except (ValueError, TypeError):
        return JSONResponse({'ok': False, 'message': 'Dori nomi yoki sahifa noto‘g‘ri.'}, status_code=400)


@app.put('/api/settings/hospital')
async def save_hospital_settings(request: Request, payload: dict):
    global DOCTOR_DIRECTORY
    if not is_local_operator(request.scope):
        return JSONResponse({'ok': False, 'message': 'Shifoxona sozlamasi faqat lokal operator uchun.'}, status_code=403)
    try:
        HOSPITAL.save(payload)
    except (ValueError, KeyError, TypeError, AttributeError, StopIteration):
        return JSONResponse({'ok': False, 'message': 'Xarita, shifokorlar va telefonlar mosligini tekshiring. O‘zgarish saqlanmadi.'}, status_code=400)
    DOCTOR_DIRECTORY = HOSPITAL.config['doctors']
    return {'ok': True, 'hospital': HOSPITAL.config}


@app.get("/api/doctor/directory")
async def doctor_directory():
    return JSONResponse({"ok": True, "doctors": doctor_directory_public("uz-UZ")})


@app.get("/api/doctor/queue")
async def doctor_queue():
    queue = load_doctor_queue()
    public_queue = [public_doctor_queue_item(item, queue, "uz-UZ") for item in queue]
    return JSONResponse({"ok": True, "queue": public_queue, "summary": doctor_queue_summary(queue)})


@app.patch("/api/doctor/queue/{queue_id}")
async def update_doctor_queue_item(queue_id: str, payload: dict):
    status = str(payload.get("status") or "").strip().lower()
    allowed = {"waiting", "called", "done", "cancelled"}
    if status not in allowed:
        return JSONResponse({
            "ok": False,
            "message": "status must be waiting, called, done, or cancelled",
        }, status_code=400)

    queue = load_doctor_queue()
    updated_item = None
    for item in queue:
        if str(item.get("id")) == queue_id:
            item["status"] = status
            item["updated_at"] = datetime.now().isoformat(timespec="seconds")
            updated_item = item
            break
    if updated_item is None:
        return JSONResponse({"ok": False, "message": "Queue item not found"}, status_code=404)

    save_doctor_queue(queue)
    public_queue = [public_doctor_queue_item(item, queue, "uz-UZ") for item in queue]
    return JSONResponse({
        "ok": True,
        "item": public_doctor_queue_item(updated_item, queue, "uz-UZ"),
        "queue": public_queue,
        "summary": doctor_queue_summary(queue),
    })


@app.post("/api/doctor/route")
async def doctor_route(payload: dict):
    person = payload.get("person") if isinstance(payload.get("person"), dict) else None
    patient_name = (payload.get("patient_name") or "").strip()
    patient_phone = (payload.get("patient_phone") or "").strip()
    if not person and (patient_name or patient_phone):
        name_parts = patient_name.split()
        person = {
            "first_name": name_parts[0] if name_parts else patient_name,
            "last_name": " ".join(name_parts[1:]) if len(name_parts) > 1 else "",
            "full_name": patient_name or "Bemor",
            "metadata": {"phone": patient_phone} if patient_phone else {},
        }

    patient_message = (payload.get("patient_message") or payload.get("message") or "").strip()
    lang = normalize_chat_lang(payload.get("lang"), patient_message)
    result = build_doctor_routing_result(patient_message, person, lang)
    if not result:
        no_match_messages = {
            "uz-UZ": "Shikoyat bo'yicha aniq yo'nalish topilmadi. Qabul shifokoriga murojaat qiling.",
            "en-US": "No clear route was found for this complaint. Please contact the reception doctor.",
            "ru-RU": "По этой жалобе точное направление не найдено. Пожалуйста, обратитесь к врачу первичного приема.",
        }
        return JSONResponse({
            "ok": False,
            "status": "no_match",
            "lang": lang,
            "message": no_match_messages.get(lang, no_match_messages["uz-UZ"]),
        })

    return JSONResponse({
        "ok": True,
        **result,
        "reply": format_doctor_routing_reply(result, person, lang),
    })


# ═══════════════════════════════════════════════════════════════════
#  VOICE AI WEBSOCKET
# ═══════════════════════════════════════════════════════════════════

def flush_sentence_buffer(buf: str) -> tuple[str | None, str]:
    m = re.search(r'(?<!\bdr)\.\s|[!?…\n]\s', buf, flags=re.IGNORECASE)
    if m:
        split_pos = m.end()
        return buf[:split_pos].strip(), buf[split_pos:]
    if len(buf) > 150:
        last_space = buf.rfind(' ', 0, 150)
        if last_space > 30:
            return buf[:last_space].strip(), buf[last_space:]
        return buf.strip(), ""
    return None, buf


def build_system_prompt(current_person: dict | None, onboarding: bool, current_lang: str) -> str:
    if OFFLINE_MODE:
        language = {"uz-UZ": "Uzbek in Latin script", "ru-RU": "Russian", "en-US": "English"}.get(current_lang, "Uzbek in Latin script")
        name = patient_display_name(current_person) if current_person else "unknown"
        return (
            "You are RoboMed, a hospital reception robot developed at TATU. "
            f"Speak only {language}. Reply naturally in one or two short sentences. "
            "Help visitors register, describe symptoms, find a doctor and join a queue. "
            "The application handles registration and queue changes. Report success only when application state confirms it. "
            "Give general reception assistance. Refer medical decisions to the doctor. "
            "Do not invent diagnoses, medicines, appointments, measurements or patient details. "
            "Answer the user's question directly. Greet once at the beginning. "
            f"Current patient name is {json.dumps(name, ensure_ascii=False)}. "
            f"Registration in progress is {onboarding}." + HOSPITAL.system_context(include_directory=False)
        )
    if current_lang == "uz-UZ":
        lang_instr = "Faqat o'zbek tilida, lotin yozuvida gapiring. Tabiiy, sodda, og'zaki va hurmatli bo'ling."
    elif current_lang == "en-US":
        lang_instr = "Speak only in English. Keep it natural, simple, spoken, and respectful."
    else:
        lang_instr = "Speak only in Russian. Keep it natural, simple, spoken, and respectful."

    base = (
        "Siz RoboMed shifoxona robotisiz: yuqumli kasalliklar shifoxonasi uchun aqlli yordamchi. "
        "Vazifangiz: kamerada bemorni ko'rganda salomlashish, yangi bemordan ism va familiyasini so'rash, "
        "uni ro'yxatdan o'tkazish, thermal kamera skriningini bemor raqamli kartasiga bog'lash, "
        "ro'yxatdan o'tgandan keyin hol-ahvolini va nima bezovta qilayotganini so'rash "
        "va kerakli shifokorga yo'naltirish. "
        "Loyiha: 'Yuqumli kasalliklar shifoxonasi uchun aqlli robot yaratish'. "
        "Rahbar: TATU, Azimov Bunyod Raximjonovich. "
        "Javoblar qisqa, jonli, tabiiy va do'stona bo'lsin — xuddi jonli hamshira kabi suhbatlashing. "
        "Salomlashishni faqat suhbat boshida bir marta ayting; keyingi javoblarda salomni ('Assalomu alaykum' va h.k.) takrorlamang. "
        "Bir xil tayyor jumlalarni har safar takrorlamang (masalan 'bu tashxis emas' — agar kerak bo'lsa faqat bir marta ayting). "
        "Suhbat tarixini eslab, avvalgi gaplaringizni so'zma-so'z qaytarmang, tabiiy davom eting. "
        "Odatda 1-2 qisqa gapdan oshmang. "
        "Thermal natijani dastlabki skrining deb ayting, tashxis qo'ymang. "
        "Qaysi shifokor kerakligini aniqlash uchun 'find_doctor' funksiyasidan foydalaning. "
        "Bemorni navbatga u ko'rikka yozilishni xohlasa, navbat olishni so'rasa yoki rozi bo'lsa 'book_appointment' bilan yozing; "
        "shunchaki savol-javobda navbatga yozmang. Navbatga yozganda shifokor, xona, navbat raqami va taxminiy kutish vaqtini ayting. "
        "Shifokor ish vaqti yoki jadvalini aytmang, masalan '17:00-23:00' kabi vaqt oralig'ini javobga qo'shmang. "
        "Bemor oddiy savol bersa (masalan kasalliklar farqi), tibbiy ma'lumotni "
        "qisqa tushuntiring, navbatga yozmang. "
        "Isitma yoki xavotirli belgi bo'lsa, qabul shifokori yoki infeksionistga yo'naltiring. "
        "Shifoxona faktlari tegishli savolda RAG qidiruv natijasi yoki funksiya javobida beriladi. "
        "Natija bo‘lmasa shifokor ismi, xona, telefon yoki qoida uydirmang; aniqlashtiring. "
        "Savol bersangiz, faqat bitta oddiy savol bering. "
        "Mehmonga hurmat bilan murojaat qiling. "
        f"{lang_instr}"
    )

    base += "\n" + HOSPITAL.system_context(include_directory=False)
    if onboarding:
        return (
            base
            + " Yangi, tanilmagan bemor bilan tanishyapsiz. Avval aynan shunday tanishtiring: "
            + "'Assalomu alaykum! Men RoboMed shifoxona robotiman.' "
            + "Keyin bemorni ro'yxatdan o'tkazish uchun ism va familiyasini so'rang. "
            + "Bemor aytgan ismni tabiiy takrorlab tasdiqlating (masalan: 'Ismingiz Abdulla, to'g'rimi?'). "
            + "Bemor tasdiqlagach (masalan 'ha'), register_patient funksiyasini ism va (bo'lsa) familiya bilan chaqiring. "
            + "Agar bemor boshqa ism aytsa yoki tuzatsa, yangi ismni qabul qiling — avvalgi variantda qotib qolmang. "
            + f"Ro'yxatdan o'tkazishdan oldin kamera kamida {required_registration_samples()} ta sifatli yuz kadrini yig'ishi kerak. "
            + "Agar register_patient reason='need_more_samples' qaytarsa, bemordan bir oz kameraga qarab turishini so'rang, keyin qayta chaqiring. "
            + "Ro'yxatdan o'tgani haqida faqat register_patient ok=true qaytargandan so'ng ayting. "
            + "Keyingi savolingiz: 'Hol-ahvolingiz qanday, sizni nima bezovta qilyapti?' mazmunida bo'lsin."
        )

    if current_person:
        full_name = f'{current_person.get("first_name", "")} {current_person.get("last_name", "")}'.strip()
        metadata  = current_person.get("metadata") or {}
        meta_ctx  = f" Qo'shimcha ma'lumot: {json.dumps(metadata, ensure_ascii=False)}." if metadata else ""
        return (
            base
            + f" Siz bu odamni taniysiz: {full_name}. Agar bu suhbatning boshi bo'lsa, ismi bilan bir marta "
            + "iliq salomlashing va nima bezovta qilayotganini so'rang; aks holda salomsiz tabiiy davom eting. "
            + "Bu bemor allaqachon ro'yxatdan o'tgan: ism-familiyasini qayta so'ramang, register_patient chaqirmang. "
            + "U 'meni ro'yxatga ol' desa, shifokor navbatiga yozilishni nazarda tutadi. "
            + "Yuzidan tanilganda tizim uning faol navbatini saqlaydi yoki qabul shifokoriga avtomatik navbat beradi. "
            + "Thermal skrining holatini faqat kerak bo'lsa qisqa ayting."
            + meta_ctx
        )

    return base


def local_medical_fallback(user_text: str, current_person=None, lang: str | None = None) -> str:
    """Short offline fallback when the configured LLM provider is unavailable."""
    answer = hospital_chat_response(user_text, current_person, lang)
    if answer:
        return answer['reply']
    q = (user_text or "").lower()
    lang = normalize_chat_lang(lang, user_text)
    name = ""
    if current_person:
        first = patient_display_name(current_person)
        if first:
            name = f"{first}, "

    if patient_wants_queue(user_text):
        routed = route_patient_request(user_text, current_person, lang)
        if routed:
            return routed

    if is_patient_greeting(user_text):
        return patient_greeting(current_person, lang)

    if lang == "en-US":
        if any(word in q for word in ("temperature", "fever")):
            return f"{name}temperature is only a screening result. If you have fever, weakness, or pain, please see a doctor."
        if any(word in q for word in ("cough", "throat", "flu")):
            return f"{name}if you have cough or sore throat, wear a mask, drink fluids, and see a doctor."
        return f"{name}the conversation service is unavailable. I can still help with doctors, rooms, directions, queues and first-aid references. What would you like to find?"

    if lang == "ru-RU":
        if any(word in q for word in ("температура", "жар")):
            return f"{name}температура является только результатом скрининга. При жаре, слабости или боли обратитесь к врачу."
        if any(word in q for word in ("кашель", "горло", "грипп")):
            return f"{name}при кашле или боли в горле наденьте маску, пейте жидкость и пройдите осмотр врача."
        return f"{name}сервис беседы недоступен. Я могу помочь найти врача, кабинет, маршрут, очередь или справку о первой помощи. Что вас интересует?"

    if any(word in q for word in ("harorat", "temperatura", "isitma", "fever")):
        return f"{name}harorat skrining natijasidir. Agar isitma, holsizlik yoki og'riq bo'lsa, shifokorga murojaat qiling."
    if any(word in q for word in ("yo'tal", "yotal", "cough", "tomoq", "gripp")):
        return f"{name}yo'tal yoki tomoq og'rig'i bo'lsa, niqob taqing, suyuqlik iching va shifokor ko'rigidan o'ting."
    if any(word in q for word in ("doktor", "shifokor", "navbat", "qabul", "infeksionist")):
        return f"{name}avval qabul shifokori ko'radi. Isitma yoki infeksiya belgisi bo'lsa, infeksionistga yo'naltirilasiz."
    return f"{name}suhbat xizmati hozir javob bermadi. Shifokor, xona, yo‘l, navbat va birinchi yordam ma’lumotlarini topib bera olaman. Qaysi biri kerak?"


@app.websocket("/ws/chat")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    logger.info("WS /ws/chat connected")

    if LOCAL_VOICE_MODE:
        recognizer = get_recognizer()
        synthesizer = get_synthesizer()
    else:
        recognizer = YandexSpeechRecognizer(folder_id=FOLDER_ID, iam_token=API_KEY)
        synthesizer = YandexStreamingSynthesizer(folder_id=FOLDER_ID, iam_token=API_KEY, role=YANDEX_TTS_ROLE_UZ)
    yandex_recognizer = recognizer
    llm         = OpenAIClient()

    def llm_configuration():
        return tuple(os.getenv(key, '') for key in SETTINGS_KEYS
                     if key=='LLM_PROVIDER' or key.startswith(('DEEPSEEK_', 'OPENROUTER_', 'OPENAI_', 'GEMINI_')))

    llm_configuration_used = llm_configuration()

    async def refresh_llm_configuration():
        nonlocal llm, llm_configuration_used
        latest = llm_configuration()
        if LOCAL_VOICE_MODE or latest == llm_configuration_used:
            return
        previous = llm
        llm = OpenAIClient()
        llm_configuration_used = latest
        close_previous = getattr(previous, 'aclose', None)
        if close_previous:
            await close_previous()

    loop = asyncio.get_running_loop()

    current_lang = "uz-UZ"
    current_voice = "uz-UZ" if LOCAL_VOICE_MODE else YANDEX_TTS_VOICE_UZ

    stt_session      = None
    partial_stt_task = None
    focus_turn = voice_focus.FocusTurn()

    def focus_key():
        if (OFFLINE_MODE or LOCAL_VOICE_MODE or os.getenv("LLM_PROVIDER", "").lower() != "openrouter"
                or os.getenv("ROBOMED_GEMINI_FOCUS", "1").lower() in {"0", "false", "off"}):
            return None
        return configured_secret(os.getenv("OPENROUTER_API_KEY"))

    live_mode     = False
    allow_interrupt = False

    is_responding     = False
    response_cancelled = asyncio.Event()
    active_tts_session  = None
    active_response_task = None
    response_generation  = 0
    current_person       = None
    hospital_context     = {}
    pending_registration = None
    manual_registration_id = None
    last_auto_greet_key  = None
    last_auto_greet_at   = 0.0
    last_screening_at    = {}
    registered_sample_paths = set()

    def start_stt():
        nonlocal stt_session, partial_stt_task, recognizer
        focus_turn.clear()
        if stt_session:
            try:
                if hasattr(stt_session, "cancel"):
                    stt_session.cancel()
                stt_session._chunks.put(None)
            except Exception:
                pass
            stt_session = None
        if partial_stt_task:
            partial_stt_task.cancel()
            partial_stt_task = None

        stt_partial_queue = asyncio.Queue()
        provider = os.getenv("STT_PROVIDER", "yandex_stream").lower()
        if not LOCAL_VOICE_MODE:
            recognizer=yandex_recognizer
        if LOCAL_VOICE_MODE:
            stt_session = create_stt_session(recognizer, 16000, loop, stt_partial_queue, current_lang)
        elif provider=='uzvoice' and current_lang=='uz-UZ':
            recognizer=UzVoiceRecognizer()
            stt_session=UzVoiceSttSession(recognizer,16000,loop,stt_partial_queue,current_lang)
        elif provider=='uzvoice':
            # UzVoice is Uzbek-only. Keep the language selector's existing RU/EN service explicit.
            recognizer=yandex_recognizer
            stt_session=SttStreamingSession(recognizer,16000,loop,stt_partial_queue,current_lang)
        elif provider in ("yandex_stream", "stream", "streaming", "partial"):
            stt_session = SttStreamingSession(recognizer, 16000, loop, stt_partial_queue, current_lang)
        # Non-streaming modes buffer 16 kHz mono PCM and recognise once on end_speech.
        # They are useful fallbacks, but they do not emit live partial text.
        elif provider in ("yandex", "yandex_sync"):
            stt_session = YandexSttSession(recognizer, 16000, loop, stt_partial_queue, current_lang)
        else:
            stt_session = WhisperSttSession(llm, 16000, loop, stt_partial_queue, current_lang)
        stt_session.start()

        async def send_partial_stt():
            try:
                while True:
                    text = await stt_partial_queue.get()
                    if text is None:
                        break
                    await websocket.send_json({"type": "stt_partial", "text": text})
            except (asyncio.CancelledError, Exception):
                pass

        partial_stt_task = asyncio.create_task(send_partial_stt())

    def stop_stt():
        nonlocal stt_session, partial_stt_task
        focus_turn.clear()
        if stt_session:
            try:
                if hasattr(stt_session, "cancel"):
                    stt_session.cancel()
                stt_session._chunks.put(None)
            except Exception:
                pass
            stt_session = None
        if partial_stt_task:
            partial_stt_task.cancel()
            partial_stt_task = None

    def stop_partial_sender():
        nonlocal partial_stt_task
        if partial_stt_task:
            partial_stt_task.cancel()
            partial_stt_task = None

    def force_cancel_response():
        nonlocal is_responding, active_tts_session, active_response_task, response_generation
        response_generation += 1
        response_cancelled.set()
        if active_tts_session is not None:
            active_tts_session.cancel()
            active_tts_session = None
        if active_response_task and not active_response_task.done():
            active_response_task.cancel()
            active_response_task = None
            # A cancelled, unanswered request must not be answered alongside the next one.
            if messages[-1]["role"] == "user":
                messages.pop()
        is_responding = False

    messages = [{"role": "system",
                 "content": build_system_prompt(current_person, onboarding=False, current_lang=current_lang)}]

    async def register_pending_person(name_text: str) -> tuple[dict | None, str | None]:
        nonlocal current_person, pending_registration
        if not pending_registration:
            return None, None
        await refresh_llm_configuration()
        samples = usable_face_samples(list(pending_registration.get("samples") or []))
        if not samples and pending_registration.get("embedding"):
            samples = [{
                "embedding": pending_registration.get("embedding"),
                "snapshot_path": pending_registration.get("snapshot_path"),
                "quality": pending_registration.get("quality") or {},
            }]
            samples = usable_face_samples(samples)

        candidate = pending_registration.get("candidate_name")
        if candidate:
            full_name = f'{candidate.get("first_name", "")} {candidate.get("last_name", "")}'.strip()
            if is_negative(name_text):
                correction = parse_person_name_locally(name_text)
                pending_registration.pop("candidate_name", None)
                if correction and correction.get("first_name"):
                    pending_registration["candidate_name"] = {
                        "first_name": correction.get("first_name", ""),
                        "last_name": correction.get("last_name", ""),
                    }
                    corrected_name = f'{correction.get("first_name", "")} {correction.get("last_name", "")}'.strip()
                    return None, f"Sizning ism-familiyangiz {corrected_name}mi? To'g'ri bo'lsa ha, noto'g'ri bo'lsa yo'q deng."
                return None, "Tushunarli. Iltimos, ism va familiyangizni qayta ayting."
            if not is_affirmative(name_text):
                return None, f"Sizning ism-familiyangiz {full_name}mi? To'g'ri bo'lsa ha, noto'g'ri bo'lsa yo'q deng."
            needed_samples = required_registration_samples()
            if len(samples) < needed_samples:
                return None, f"Yuz namunasi hali kam. Iltimos kameraga qarang, kamida {needed_samples} ta yaxshi kadr kerak."
            embedding = averaged_embedding(samples)
            if not embedding and not SIMPLE_FACE_MODE:
                return None, "Yuz embedding tayyor emas. Iltimos, kameraga qarab qayta urinib ko'ring."
            best_sample = best_face_sample(samples)
            pending_registration["embedding"] = embedding
            pending_registration["snapshot_path"] = best_sample.get("snapshot_path")
            extracted = candidate
        else:
            try:
                extracted = await llm.extract_person_name(name_text)
            except Exception as exc:
                logger.warning("Name extraction via LLM failed: %s", safe_error(exc))
                extracted = None
            if not extracted:
                extracted = parse_person_name_locally(name_text)
            if not extracted or not extracted.get("first_name"):
                return None, "Ismni tushunmadim. Iltimos, ism va familiyangizni ayting."
            # last_name is optional: STT for Uzbek is imperfect, so don't loop forever
            # demanding a surname. The confirmation step below lets the patient correct it.
            pending_registration["candidate_name"] = {
                "first_name": extracted.get("first_name", ""),
                "last_name": extracted.get("last_name", ""),
            }
            full_name = f'{extracted.get("first_name", "")} {extracted.get("last_name", "")}'.strip()
            return None, f"Sizning ism-familiyangiz {full_name}mi? To'g'ri bo'lsa ha, noto'g'ri bo'lsa yo'q deng."

        if (not SIMPLE_FACE_MODE and not pending_registration.get("embedding")) or not pending_registration.get("snapshot_path"):
            logger.warning("Pending registration is missing embedding or snapshot_path: %s", pending_registration.keys())
            return None, "Yuz rasmi tayyor emas. Iltimos, kameraga qarab qayta urinib ko'ring."

        current_person = register_face_person(
            pending_registration.get("embedding") or [],
            extracted.get("first_name", ""),
            extracted.get("last_name", ""),
            pending_registration.get("snapshot_path"),
            compact_thermal_screening(pending_registration.get("thermal")),
            force_new=bool(manual_registration_id),
        )
        permanent_snapshot = persist_registered_face_snapshot(
            pending_registration.get("snapshot_path"),
            current_person["person_id"],
        )
        if permanent_snapshot:
            try:
                get_face_store().add_snapshot(current_person["person_id"], permanent_snapshot)
            except Exception:
                pass
            current_person["snapshots"] = [permanent_snapshot]
            upsert_registered_face_registry(current_person, permanent_snapshot)
            permanent_path = Path(permanent_snapshot)
            for sample in samples:
                pending_path = Path(sample.get("snapshot_path") or "")
                if pending_path.exists() and pending_path.name.startswith("pending_") and pending_path != permanent_path:
                    try:
                        pending_path.unlink()
                    except OSError:
                        logger.warning("Could not delete pending face snapshot: %s", pending_path)
        else:
            logger.warning(
                "Face registered in vector DB but registry.json was not updated because no permanent snapshot was available: person_id=%s",
                current_person["person_id"],
            )
            pending_registration = None
            return current_person, "Yuz bazaga qo'shildi, lekin rasm registry.json ga yozilmadi."

        registered_sample_paths.update(sample.get("snapshot_path") for sample in samples)
        pending_registration = None
        return current_person, None

    async def update_current_person_name(text: str) -> tuple[dict | None, str | None]:
        nonlocal current_person
        if not current_person or not current_person.get("person_id"):
            return None, None
        extracted = extract_name_change(text)
        if not extracted or not extracted.get("first_name"):
            return None, None

        updated = get_face_store().update_name(
            current_person["person_id"],
            extracted.get("first_name", ""),
            extracted.get("last_name", ""),
        )
        if not updated:
            return None, "Ismni yangilay olmadim. Iltimos, yuzingiz tanilganidan keyin qayta urinib ko'ring."
        current_person = updated
        update_registered_face_registry_name(updated)
        return updated, None

    async def publish_registered_patient(person: dict) -> dict:
        nonlocal last_auto_greet_key, last_auto_greet_at, manual_registration_id
        manual_registration_id = None
        last_auto_greet_key = person["person_id"]
        last_auto_greet_at = time.time()
        item = check_in_recognized_patient(person, current_lang)
        await websocket.send_json({
            "type": "patient_registered",
            "person": {key: person.get(key) for key in ("person_id", "first_name", "last_name", "full_name")},
            "queue": item,
        })
        return item

    async def start_new_patient_registration() -> str:
        nonlocal current_person, pending_registration, manual_registration_id
        nonlocal last_auto_greet_key, last_auto_greet_at
        force_cancel_response()
        if getattr(llm, "brain", None):
            llm.brain.new_session()
        stop_stt()
        current_person = None
        hospital_context.clear()
        pending_registration = {"samples": []}
        manual_registration_id = uuid.uuid4().hex
        registered_sample_paths.clear()
        last_auto_greet_key = "unknown_patient"
        last_auto_greet_at = time.time()
        messages[:] = [{"role": "system", "content": build_system_prompt(None, True, current_lang)}]
        await websocket.send_json({"type": "interrupt", "reset_input": True, "clear_queue": True})
        await websocket.send_json({"type": "registration_started", "registration_id": manual_registration_id})
        return patient_greeting(None, current_lang)

    async def registration_reply_for(text: str) -> str | None:
        if is_new_patient_request(text):
            return await start_new_patient_registration()
        # Information and emergencies remain available during name intake.
        insight = HOSPITAL.respond(text, deepcopy(hospital_context), current_lang,
                                   patient_display_name(current_person) if current_person else '')
        if insight:
            if insight.get('action') == 'book' and not current_person:
                return patient_greeting(None, current_lang) if pending_registration else await start_new_patient_registration()
            return None
        if not pending_registration:
            return None
        person, message = await register_pending_person(text)
        if person:
            await publish_registered_patient(person)
            full_name = patient_display_name(person)
            return {
                "uz-UZ": f"Rahmat, {full_name}. Siz ro'yxatdan o'tdingiz. Sizni nima bezovta qilyapti?",
                "en-US": f"Thank you, {full_name}. You're checked in. How are you feeling?",
                "ru-RU": f"Спасибо, {full_name}. Вы зарегистрированы. Что вас беспокоит?",
            }[current_lang]
        return message

    async def process_response(user_text: str, generation: int, *, reply_text: str | None = None):
        nonlocal is_responding, active_tts_session, active_response_task
        await refresh_llm_configuration()
        if generation != response_generation:
            return
        is_responding = True
        response_cancelled.clear()
        messages[0] = {
            "role": "system",
            "content": build_system_prompt(current_person, onboarding=bool(pending_registration),
                                           current_lang=current_lang),
        }
        if live_mode:
            messages[0]["content"] += (
                "\nThis is a live voice conversation. Speak naturally in the selected language. "
                "Answer the latest question first, usually in one or two short sentences. "
                "Ask at most one necessary follow-up. Use prior answers, avoid repeating the "
                "greeting or name, and give queue details only on request. Keep essential "
                "safety information and requested directions. Use plain spoken text."
            )
        if OFFLINE_MODE:
            llm.language = current_lang
        if getattr(llm, "brain", None):
            llm.brain.set_identity(current_person, current_lang)
            llm.brain.last_result = None

        tts_audio_queue = asyncio.Queue()
        use_fotima = (not LOCAL_VOICE_MODE and current_lang=='uz-UZ' and
                      os.getenv('TTS_PROVIDER','yandex').lower()=='uzvoice')
        session_class = (create_tts_session if LOCAL_VOICE_MODE else
                         UzVoiceTtsSession if use_fotima else TtsStreamingSession)
        tts_session = session_class(
            UzVoiceSynthesizer() if use_fotima else synthesizer,
            YANDEX_TTS_SPEED,
            24000 if LOCAL_VOICE_MODE else YANDEX_TTS_SAMPLE_RATE,
            loop,
            tts_audio_queue,
            'fotima' if use_fotima else current_voice,
        )
        active_tts_session = tts_session
        tts_session.start()

        def feed_tts(text: str):
            tts_session.feed(tts_readable_text(text, current_lang))

        await websocket.send_json({"type": "response_started", "response_id": generation,
            "llm_provider": getattr(llm,'provider','none'),
            "llm_model": getattr(llm,'model',None),
            "tts_provider": 'local' if LOCAL_VOICE_MODE else 'uzvoice' if use_fotima else 'yandex',
            "tts_voice": 'fotima' if use_fotima else current_voice})

        async def send_tts_text(text: str):
            return

        async def send_tts_audio():
            try:
                while not response_cancelled.is_set() and generation == response_generation:
                    try:
                        audio_chunk = await asyncio.wait_for(tts_audio_queue.get(), timeout=0.02)
                    except asyncio.TimeoutError:
                        continue
                    if audio_chunk is None:
                        break
                    if response_cancelled.is_set() or generation != response_generation:
                        break
                    await websocket.send_json({
                        "type": "tts_chunk",
                        "response_id": generation,
                        "encoding": "linear16",
                        "sample_rate": getattr(tts_session, "sample_rate", 24000 if LOCAL_VOICE_MODE else YANDEX_TTS_SAMPLE_RATE),
                        "audio": base64.b64encode(audio_chunk).decode("ascii"),
                    })
                while not tts_audio_queue.empty():
                    try:
                        tts_audio_queue.get_nowait()
                    except asyncio.QueueEmpty:
                        break
                if generation == response_generation and not response_cancelled.is_set():
                    await websocket.send_json({"type": "tts_end", "response_id": generation})
            except asyncio.CancelledError:
                pass
            except Exception as e:
                logger.error("TTS audio send error: %s", e)

        tts_task        = asyncio.create_task(send_tts_audio())
        full_llm_resp   = ""
        sentence_buf    = ""

        async def chat_tool_executor(name: str, args: dict) -> dict:
            nonlocal current_person, pending_registration
            if name == "register_patient":
                if current_person:
                    return {"ok": True, "already_registered": True,
                            "person_id": current_person["person_id"],
                            "full_name": patient_display_name(current_person)}
                if not pending_registration:
                    return {"ok": False, "reason": "no_face",
                            "message": "Yuz hali aniqlanmadi. Bemordan kameraga qarashini so'rang."}
                first_name = str(args.get("first_name", "")).strip()
                last_name = str(args.get("last_name", "")).strip()
                if not first_name:
                    return {"ok": False, "reason": "no_name", "message": "Ism kerak."}
                samples = usable_face_samples(list(pending_registration.get("samples") or []))
                if not samples and pending_registration.get("embedding"):
                    samples = [{
                        "embedding": pending_registration.get("embedding"),
                        "snapshot_path": pending_registration.get("snapshot_path"),
                        "quality": pending_registration.get("quality") or {},
                    }]
                    samples = usable_face_samples(samples)
                needed_samples = required_registration_samples()
                if len(samples) < needed_samples:
                    return {"ok": False, "reason": "need_more_samples",
                            "have": len(samples), "needed": needed_samples,
                            "message": f"Yuz namunasi kam ({len(samples)}/{needed_samples}). "
                                       "Bemor bir oz kameraga qarab tursin."}
                embedding = averaged_embedding(samples)
                if not embedding and not SIMPLE_FACE_MODE:
                    return {"ok": False, "reason": "no_embedding", "message": "Yuz embedding tayyor emas."}
                best_sample = best_face_sample(samples)
                snapshot_path = best_sample.get("snapshot_path")
                person = register_face_person(
                    embedding,
                    first_name,
                    last_name,
                    snapshot_path,
                    compact_thermal_screening(pending_registration.get("thermal")),
                    force_new=bool(manual_registration_id),
                )
                permanent_snapshot = persist_registered_face_snapshot(snapshot_path, person["person_id"])
                if permanent_snapshot:
                    try:
                        get_face_store().add_snapshot(person["person_id"], permanent_snapshot)
                    except Exception:
                        pass
                    person["snapshots"] = [permanent_snapshot]
                    upsert_registered_face_registry(person, permanent_snapshot)
                    permanent_path = Path(permanent_snapshot)
                    for sample in samples:
                        pending_path = Path(sample.get("snapshot_path") or "")
                        if pending_path.exists() and pending_path.name.startswith("pending_") and pending_path != permanent_path:
                            try:
                                pending_path.unlink()
                            except OSError:
                                logger.warning("Could not delete pending face snapshot: %s", pending_path)
                current_person = person
                registered_sample_paths.update(sample.get("snapshot_path") for sample in samples)
                pending_registration = None
                await publish_registered_patient(person)
                return {
                    "ok": True,
                    "full_name": person.get("full_name") or f"{first_name} {last_name}".strip(),
                    "person_id": person.get("person_id"),
                    "thermal": latest_thermal_text(person),
                    "next_instruction": "Ro'yxatdan o'tganini qisqa tasdiqlang. Faqat bitta savol bering: Sizni nima bezovta qilyapti?",
                }
            if name == "find_doctor":
                symptoms = str(args.get("symptoms", "")).strip()
                if is_emergency_case(symptoms):
                    return {
                        "emergency": True,
                        "advice": "Bu shoshilinch holat bo'lishi mumkin. 103 ga qo'ng'iroq qiling "
                                  "yoki navbatchi shifokorga darhol murojaat qiling.",
                    }
                doctor, score, matches = doctor_router_retrieve(symptoms)
                if not doctor:
                    return {"found": False, "hint": "Mos shifokor topilmadi, qabul shifokorini tavsiya qiling."}
                return {
                    "found": True,
                    "doctor": doctor_public_info(doctor, current_lang),
                    "basic_advice": basic_patient_advice(symptoms, current_lang),
                }
            if name == "book_appointment":
                consent = HOSPITAL.respond(user_text, deepcopy(hospital_context), current_lang)
                if not current_person or not consent or consent.get('action') != 'book':
                    return {'ok': False, 'error': 'Bemorni aniqlang va navbatga yozilish istagini tasdiqlang.'}
                try:
                    doctor_id = int(args.get("doctor_id"))
                except (TypeError, ValueError):
                    return {"ok": False, "error": "doctor_id (butun son) talab qilinadi"}
                doctor = next((d for d in DOCTOR_DIRECTORY if d.get("id") == doctor_id), None)
                if not doctor:
                    return {"ok": False, "error": "Bunday doctor_id yo'q"}
                item = add_patient_to_doctor_queue(current_person, doctor)
                return {
                    "ok": True,
                    "doctor": doctor_public_info(doctor, current_lang),
                    "queue_number": item.get("queue_number"),
                    "room": doctor.get("room"),
                    "estimated_wait_minutes": item.get("estimated_wait_minutes"),
                    "estimated_wait_text": item.get("estimated_wait_text"),
                    "patients_ahead": item.get("patients_ahead"),
                    "date": item.get("date"),
                }
            return {"error": f"unknown tool {name}"}

        try:
            verbatim = verbatim_internal_reply(user_text)
            guidance = None if reply_text or verbatim else hospital_chat_response(user_text, current_person, current_lang, hospital_context)
            direct_reply = reply_text or verbatim or (guidance['reply'] if guidance else local_direct_response(user_text, current_person, current_lang))
            if guidance:
                await websocket.send_json({'type': 'hospital_guidance', 'response_id': generation,
                                           'guidance': guidance})
                if guidance.get('queue'):
                    await websocket.send_json({'type': 'queue_updated', 'queue': guidance['queue']})
            if direct_reply:
                full_llm_resp = direct_reply
                await websocket.send_json({
                    "type": "llm_partial",
                    "text": direct_reply,
                    "response_id": generation,
                })
                if not response_cancelled.is_set() and generation == response_generation:
                    await send_tts_text(direct_reply)
                    feed_tts(direct_reply)
            else:
                own_queue=None
                if current_person and any(word in user_text.lower() for word in ('navbat','queue','очеред')):
                    today=datetime.now().strftime('%Y-%m-%d')
                    queue=load_doctor_queue()
                    own=next((item for item in reversed(queue) if
                              item.get('person_id')==current_person.get('person_id') and
                              item.get('date')==today and item.get('status') in {'waiting','called'}),None)
                    if own:
                        own_queue=public_doctor_queue_item(own,queue,current_lang)
                retrieved=ContextualRag(HOSPITAL).retrieve(user_text,hospital_context,current_lang,own_queue)
                await websocket.send_json({'type':'rag_context','response_id':generation,'used':retrieved['used'],
                    'reason':retrieved['reason'],'documents':[
                        {key:hit[key] for key in ('id','kind','title')} for hit in retrieved['hits']]})
                if retrieved['used']:
                    hospital_context['rag_last_ids']=[hit['id'] for hit in retrieved['hits']]
                    messages[0]['content']+=retrieved['prompt']
                    await websocket.send_json({'type':'hospital_guidance','response_id':generation,
                        'guidance':{'intent':'rag','is_demo':HOSPITAL.config['is_demo'],'sources':retrieved['sources']}})
                async for llm_chunk in llm.get_response_stream(
                    messages, tools=CHAT_TOOLS, tool_executor=chat_tool_executor
                ):
                    if response_cancelled.is_set() or generation != response_generation:
                        break
                    full_llm_resp += llm_chunk
                    await websocket.send_json({"type": "llm_partial", "text": llm_chunk,
                                               "response_id": generation})
                    sentence_buf += llm_chunk
                    sentence, sentence_buf = flush_sentence_buffer(sentence_buf)
                    if sentence:
                        await send_tts_text(sentence)
                        feed_tts(sentence)

                if sentence_buf.strip() and not response_cancelled.is_set() and generation == response_generation:
                    await send_tts_text(sentence_buf.strip())
                    feed_tts(sentence_buf.strip())
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error("LLM streaming error: %s", safe_error(e))
            provider=getattr(llm,'provider',None)
            issue = cloud_service_issue(e,provider) if provider in {'deepseek','openrouter','openai'} else None
            if issue:
                await websocket.send_json({'type':'chat_error','response_id':generation,**issue})
                error_text = {
                    'uz-UZ': "Kechirasiz, erkin suhbat xizmati hozir mavjud emas. Shifokorlar, xonalar va yo'lni topishda yordam bera olaman.",
                    'ru-RU': 'Сервис свободного общения сейчас недоступен. Я могу помочь найти врача, кабинет и маршрут.',
                    'en-US': 'The conversation service is currently unavailable. I can help find doctors, rooms and directions.',
                }.get(current_lang, 'Suhbat xizmati hozir mavjud emas.')
            else:
                error_text = ("Lokal AI hozir javob bera olmadi. Iltimos, yana urinib ko‘ring."
                              if OFFLINE_MODE else local_medical_fallback(user_text, current_person, current_lang))
            if full_llm_resp:
                error_text = "\n\n" + error_text
            full_llm_resp += error_text
            await websocket.send_json({
                "type": "llm_partial",
                "text": error_text,
                "response_id": generation,
            })
            if not response_cancelled.is_set() and generation == response_generation:
                await send_tts_text(error_text.strip())
                feed_tts(error_text.strip())

        was_cancelled = response_cancelled.is_set() or generation != response_generation
        if full_llm_resp and not was_cancelled:
            messages.append({"role": "assistant", "content": full_llm_resp})
            await websocket.send_json({
                "type": "llm_done",
                "text": full_llm_resp,
                "response_id": generation,
                "brain": getattr(getattr(llm, "brain", None), "last_result", None),
            })

        try:
            await asyncio.wait_for(tts_session.finish(), timeout=90 if LOCAL_VOICE_MODE or use_fotima else 20)
            if getattr(tts_session, "error", None) and generation == response_generation:
                await websocket.send_json({"type": "chat_error", "message": safe_error(RuntimeError(tts_session.error))})
        except asyncio.TimeoutError:
            logger.warning("TTS finish timed out; continuing with text response")
            tts_session.cancel()
            if generation == response_generation and not response_cancelled.is_set():
                if use_fotima:
                    await websocket.send_json({'type':'chat_error','message':'UzVoice Fotima ovozini kutish vaqti tugadi. Qayta urinib ko‘ring.'})
                await websocket.send_json({"type": "tts_end", "response_id": generation})
        except (asyncio.CancelledError, Exception):
            pass

        try:
            await asyncio.wait_for(tts_task, timeout=3)
        except asyncio.TimeoutError:
            tts_task.cancel()
        except asyncio.CancelledError:
            pass

        if active_tts_session is tts_session:
            active_tts_session = None
        if active_response_task is asyncio.current_task():
            active_response_task = None
        if generation == response_generation:
            is_responding = False

        if live_mode and generation == response_generation and not response_cancelled.is_set():
            await websocket.send_json({"type": "ready_to_listen"})

    try:
        while True:
            data = await websocket.receive()

            if "bytes" in data:
                if is_responding and allow_interrupt:
                    force_cancel_response()
                    await websocket.send_json({"type": "interrupt"})
                if stt_session is None:
                    start_stt()
                    await websocket.send_json({"type": "stt_ready"})
                if stt_session:
                    focus_turn.feed(data["bytes"])
                    stt_session.feed(data["bytes"])

            elif "text" in data:
                msg      = json.loads(data["text"])
                msg_type = msg.get("type")

                if msg_type == "set_language":
                    current_lang = msg.get("lang", "uz-UZ")
                    current_lang = normalize_chat_lang(current_lang)
                    if OFFLINE_MODE:
                        llm.language = current_lang
                    current_voice = current_lang if LOCAL_VOICE_MODE else {
                        "uz-UZ": YANDEX_TTS_VOICE_UZ,
                        "en-US": YANDEX_TTS_VOICE_EN,
                        "ru-RU": YANDEX_TTS_VOICE_RU,
                    }.get(current_lang, YANDEX_TTS_VOICE_UZ)

                elif msg_type == "set_settings":
                    live_mode      = msg.get("live_mode", False)
                    allow_interrupt = msg.get("allow_interrupt", False)

                elif msg_type == "start_speech":
                    if active_response_task and allow_interrupt:
                        force_cancel_response()
                        await websocket.send_json({"type": "interrupt"})
                    start_stt()
                    focus_turn.clear(msg.get("focus") is True and bool(focus_key()))
                    selected=os.getenv('STT_PROVIDER','yandex_stream')
                    await websocket.send_json({"type": "stt_ready",'provider':
                        ('local' if LOCAL_VOICE_MODE else 'yandex_stream' if selected=='uzvoice' and current_lang!='uz-UZ' else selected),
                        'lang':current_lang})

                elif msg_type == "cancel_speech":
                    stop_stt()

                elif msg_type == "interrupt":
                    if active_response_task:
                        force_cancel_response()
                        await websocket.send_json({"type": "interrupt"})

                elif msg_type == "start_registration":
                    greeting = await start_new_patient_registration()
                    response_generation += 1
                    active_response_task = asyncio.create_task(
                        process_response(greeting, response_generation, reply_text=greeting)
                    )

                elif msg_type in {"person_left", "cancel_registration"}:
                    force_cancel_response()
                    stop_stt()
                    if getattr(llm, "brain", None):
                        llm.brain.new_session()
                    current_person = None
                    hospital_context.clear()
                    pending_registration = None
                    messages[:] = [{"role":"system","content":build_system_prompt(None, False, current_lang)}]
                    registered_sample_paths.clear()
                    await websocket.send_json({"type": "interrupt", "reset_input": True, "clear_queue": True})
                    if manual_registration_id:
                        manual_registration_id = None
                        last_auto_greet_key = None
                        await websocket.send_json({"type": "registration_cancelled"})

                elif msg_type == "face_identity":
                    if manual_registration_id:
                        if msg.get("registration_id") != manual_registration_id or msg.get("person"):
                            continue
                    elif msg.get("registration_id"):
                        continue
                    incoming_person = msg.get("person")
                    incoming_pending = msg.get("pending_registration")
                    thermal_context = msg.get("thermal")
                    previous_person_id = (current_person or {}).get("person_id")
                    queue_item = None

                    if incoming_person:
                        current_person = registered_person_by_id(incoming_person.get("person_id"))
                        if not current_person:
                            continue
                        pending_registration = None
                        person_id = current_person.get("person_id")
                        last_at = last_screening_at.get(person_id, 0)
                        if person_id and time.time() - last_at > 45:
                            try:
                                current_person = attach_screening_to_person(current_person, thermal_context)
                                last_screening_at[person_id] = time.time()
                            except Exception as exc:
                                logger.warning("Patient screening metadata update failed: %s", exc)
                        queue_item = check_in_recognized_patient(current_person, current_lang)
                        await websocket.send_json({"type": "queue_updated", "queue": queue_item})
                    elif incoming_pending:
                        incoming_samples = list(incoming_pending.get("samples") or [])
                        if not incoming_samples and incoming_pending.get("embedding"):
                            incoming_samples = [{
                                "embedding": incoming_pending.get("embedding"),
                                "snapshot_path": incoming_pending.get("snapshot_path"),
                                "quality": incoming_pending.get("quality") or {},
                            }]
                        # Ignore pending frames captured before registration completed.
                        paths = {sample.get("snapshot_path") for sample in incoming_samples}
                        if current_person and paths and paths.issubset(registered_sample_paths):
                            continue
                        current_person = None
                        if not pending_registration:
                            pending_registration = incoming_pending
                        samples = list(pending_registration.get("samples") or [])
                        seen_snapshots = {sample.get("snapshot_path") for sample in samples}
                        for sample in incoming_samples:
                            if sample.get("snapshot_path") not in seen_snapshots:
                                samples.append(sample)
                                seen_snapshots.add(sample.get("snapshot_path"))
                        pending_registration["samples"] = samples[-FACE_MIN_SAMPLES:]
                        if samples:
                            best_sample = best_face_sample(samples)
                            pending_registration["embedding"] = averaged_embedding(samples)
                            pending_registration["snapshot_path"] = best_sample.get("snapshot_path")
                        pending_registration["thermal"] = thermal_context or pending_registration.get("thermal")
                    else:
                        current_person = None

                    identity_changed = previous_person_id != (current_person or {}).get("person_id")
                    if identity_changed:
                        force_cancel_response()
                        stop_stt()
                        hospital_context.clear()
                        if getattr(llm, "brain", None):
                            llm.brain.new_session()
                        messages[:] = [{"role":"system","content":build_system_prompt(
                            current_person, bool(pending_registration), current_lang)}]
                        await websocket.send_json({"type": "interrupt", "reset_input": True, "clear_queue": not current_person})
                    if not is_responding or identity_changed:
                        if current_person:
                            greeting = patient_greeting(current_person, current_lang)
                            greet_key = current_person["person_id"]
                        elif pending_registration:
                            greeting = patient_greeting(None, current_lang)
                            greet_key = "unknown_patient"
                        else:
                            greeting = None
                            greet_key = None

                        now = time.time()
                        # Re-greet only a different person, or the same one after a real
                        # absence. A brief disappear+return of the same person within the
                        # grace window continues the conversation without greeting again.
                        REGREET_GRACE_S = 120
                        should_greet = bool(greeting) and (
                            greet_key != last_auto_greet_key or now - last_auto_greet_at > REGREET_GRACE_S
                        )

                        if not should_greet and greeting and greet_key == last_auto_greet_key:
                            # Same person returned within the grace window: don't greet,
                            # just refresh the timer so repeated brief flickers keep
                            # continuing the conversation rather than re-greeting.
                            last_auto_greet_at = now

                        if should_greet:
                            if is_responding:
                                force_cancel_response()
                            last_auto_greet_key = greet_key
                            last_auto_greet_at = now
                            response_generation += 1
                            active_response_task = asyncio.create_task(
                                process_response(greeting, response_generation, reply_text=greeting)
                            )

                elif msg_type == "text_message":
                    final_text = (msg.get("text") or "").strip()
                    if not final_text:
                        continue
                    if active_response_task:
                        force_cancel_response()
                    last_auto_greet_at = time.time()   # keep session fresh: grace runs from last interaction
                    registration_reply = await registration_reply_for(final_text)
                    if registration_reply:
                        messages.append({"role": "user", "content": final_text})
                        response_generation += 1
                        active_response_task = asyncio.create_task(
                            process_response(registration_reply, response_generation, reply_text=registration_reply)
                        )
                        continue
                    current_person = append_patient_note(current_person, final_text)
                    messages.append({"role": "user", "content": final_text})
                    response_generation += 1
                    active_response_task = asyncio.create_task(
                        process_response(final_text, response_generation)
                    )

                elif msg_type == "end_speech":
                    if not stt_session:
                        continue
                    _t_finish = time.perf_counter()
                    final_text = await stt_session.finish() or ""
                    logger.info("[STT] end_speech -> final in %.2fs", time.perf_counter() - _t_finish)
                    stt_session = None
                    stop_partial_sender()

                    pcm = focus_turn.take(msg.get("noisy") is True)
                    key = focus_key() if pcm and msg.get("focus") is True else None
                    primary_intent = medical_intent.classify(clean_medical(final_text), hospital_context) if key else None
                    if key and primary_intent not in {"ACTIVE_NOSEBLEED", "BREATHING_DIFFICULTY"} and not (is_emergency_case(final_text) or HOSPITAL.emergency(final_text)
                                    or (hospital_context.get("headache") and HOSPITAL.emergency("boshim ogriyapti " + final_text))):
                        await websocket.send_json({"type": "voice_focus", "status": "checking"})
                        result = await voice_focus.transcribe(pcm, current_lang, key)
                        protected = bool(pending_registration or hospital_context.get("offered_queue"))
                        if result and result[0] == "foreground":
                            secondary_intent = medical_intent.classify(clean_medical(result[1]), hospital_context)
                            protected = protected or primary_intent != secondary_intent
                        if not result or result[0] == "foreground":
                            protected = protected or any(
                                is_affirmative(line) or is_negative(line) or is_new_patient_request(line)
                                or patient_wants_queue(line) or extract_name_change(line)
                                for line in (final_text, result[1] if result else "")
                            )
                        status, final_text = voice_focus.resolve(final_text, result, protected)
                        pcm = None
                        await websocket.send_json({"type": "voice_focus", "status": status})
                        if status in {"background", "unclear"}:
                            retry = {
                                "uz-UZ": "Ovozlar aralashib ketdi. Iltimos, mikrofonga yaqinroq kelib, qayta ayting.",
                                "en-US": "I heard overlapping voices. Please come closer and repeat that.",
                                "ru-RU": "Слышно несколько голосов. Подойдите к микрофону и повторите, пожалуйста.",
                            }[current_lang]
                            await websocket.send_json({"type": "stt_empty", "message": retry if status == "unclear" else "…"})
                            if status == "unclear":
                                if active_response_task:
                                    force_cancel_response()
                                response_generation += 1
                                active_response_task = asyncio.create_task(
                                    process_response("", response_generation, reply_text=retry))
                            elif live_mode:
                                await websocket.send_json({"type": "ready_to_listen"})
                            continue
                    pcm = None
                    if not final_text:
                        stt_error = getattr(recognizer, "last_error", None)
                        if stt_error:
                            await websocket.send_json({
                                "type": "chat_error",
                                "message": (
                                    str(stt_error) if LOCAL_VOICE_MODE or isinstance(recognizer,UzVoiceRecognizer) else "Yandex SpeechKit STT ishlamadi. Settings bo'limida "
                                    "Yandex service account API key, STT ruxsati va balansini tekshiring. "
                                    f"Xato: {safe_error(RuntimeError(stt_error))[:220]}"
                                ),
                            })
                        await websocket.send_json({"type": "stt_empty"})
                        if live_mode:
                            await websocket.send_json({"type": "ready_to_listen"})
                        continue

                    if active_response_task:
                        force_cancel_response()

                    await websocket.send_json({"type": "stt_final", "text": final_text})
                    last_auto_greet_at = time.time()   # keep session fresh: grace runs from last interaction
                    registration_reply = await registration_reply_for(final_text)
                    if registration_reply:
                        messages.append({"role": "user", "content": final_text})
                        response_generation += 1
                        active_response_task = asyncio.create_task(
                            process_response(registration_reply, response_generation, reply_text=registration_reply)
                        )
                        continue
                    current_person = append_patient_note(current_person, final_text)
                    messages.append({"role": "user", "content": final_text})
                    response_generation += 1
                    active_response_task = asyncio.create_task(
                        process_response(final_text, response_generation)
                    )

    except WebSocketDisconnect:
        logger.info("WS /ws/chat disconnected")
    except RuntimeError as e:
        if "Cannot call" not in str(e):
            logger.error("RuntimeError in WS: %s", e)
    except Exception as e:
        logger.error("WS error: %s", e)
    finally:
        stop_stt()
        if is_responding or active_response_task:
            force_cancel_response()
        close_llm = getattr(llm, "aclose", None)
        if close_llm:
            await close_llm()


# ═══════════════════════════════════════════════════════════════════
#  THERMAL CAMERA
# ═══════════════════════════════════════════════════════════════════

@app.get("/api/thermal")
async def thermal_snapshot():
    """Single frame from MLX90640. Always returns JSON even when disabled."""
    data = await asyncio.to_thread(_read_thermal_source)
    return JSONResponse(data)


@app.get("/api/thermal/state")
async def thermal_state():
    return JSONResponse({
        "ok": True,
        "enabled": bool(_thermal_runtime.get("enabled")),
        "hardware_ready": bool(_thermal.enabled),
        "reason": None if _thermal.enabled else _thermal.reason,
        "message": _thermal.message,
        "install": None if _thermal.enabled else THERMAL_INSTALL_COMMAND,
    })


@app.post("/api/thermal/state")
async def thermal_set_state(payload: dict):
    enabled = bool(payload.get("enabled"))
    state = await asyncio.to_thread(_set_thermal_enabled, enabled)
    return JSONResponse(state)


@app.post("/api/thermal/push")
async def thermal_push(payload: dict):
    """Accept one 32x24 MLX90640 frame from a Raspberry Pi thermal agent."""
    try:
        source = str(payload.get("source") or "raspberry_pi")
        data = _normalize_thermal_payload(payload, source=source)
    except Exception as exc:
        return JSONResponse({"ok": False, "message": str(exc)}, status_code=400)

    _remote_thermal["data"] = data
    _remote_thermal["updated_at"] = time.time()
    _remote_thermal["source"] = source
    return JSONResponse({"ok": True, "source": source, "max": data["max"]})


@app.websocket("/ws/thermal")
async def thermal_ws(websocket: WebSocket):
    """
    Streams one 32×24 frame every 250 ms (≈4 Hz).
    Payload JSON: {ok, frame:[768 floats], max, min, avg, center, rows, cols}
    When sensor is not connected → {ok:false, reason:'not_connected'}
    """
    await websocket.accept()
    logger.info("WS /ws/thermal connected")
    try:
        while True:
            data = await asyncio.to_thread(_read_thermal_source)
            await websocket.send_json(data)
            await asyncio.sleep(0.25)   # 4 Hz
    except WebSocketDisconnect:
        logger.info("WS /ws/thermal disconnected")
    except Exception as e:
        logger.error("Thermal WS error: %s", e)


# ═══════════════════════════════════════════════════════════════════
#  FRONTEND
# ═══════════════════════════════════════════════════════════════════

@app.get("/")
async def get():
    with open(STATIC_DIR / "index.html", "r", encoding="utf-8") as f:
        return HTMLResponse(content=f.read())


# ═══════════════════════════════════════════════════════════════════
#  ENTRY POINT
# ═══════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    # pyrefly: ignore [missing-import]
    import uvicorn
    host = os.getenv("UZMAX_HOST", "0.0.0.0")
    port = int(os.getenv("UZMAX_PORT", "5000"))

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as port_check:
        try:
            port_check.bind((host, port))
        except OSError:
            print(f"ERROR: Port {port} is already in use.")
            print("Stop the existing UzMAX server or set UZMAX_PORT to another port.")
            raise SystemExit(1)

    print("=" * 56)
    print(f"  UzMAX Unified Server  ->  http://127.0.0.1:{port}")
    print(f"  LAN/server link       ->  http://YOUR_SERVER_IP:{port}")
    print("  Medical AI  +  Robot Control (HAND/HEAD/MOVE)")
    print("=" * 56)
    uvicorn.run(app, host=host, port=port, log_level="info")
