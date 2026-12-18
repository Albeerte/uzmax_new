"""Read-only readiness checks for the robot's offline voice pipeline."""
import asyncio
import importlib.util
import os
import shutil

import httpx

from .local_config import loopback_url, model_root, offline_enabled


async def get_status():
    async def probe(url):
        try:
            async with httpx.AsyncClient(timeout=2, trust_env=False) as client:
                response = await client.get(loopback_url(url))
                return response.status_code == 200
        except (httpx.HTTPError, ValueError):
            return False
    root = model_root()
    uz_stt_url = os.getenv("LOCAL_UZ_STT_URL")
    llm, stt = await asyncio.gather(
        probe(os.getenv("LOCAL_LLM_URL", "http://127.0.0.1:8090/v1").removesuffix("/v1") + "/health"),
        probe(os.getenv("LOCAL_STT_URL", "http://127.0.0.1:8091/inference").removesuffix("/inference") + "/"))
    uz_stt = await probe(uz_stt_url.removesuffix("/inference") + "/") if uz_stt_url else stt
    voices = {
        "uz": all((root / "tts/uz" / f).is_file() for f in ["ovoz-tts-v1.onnx", "uz-frontend.mjs"]) and bool(shutil.which(os.getenv("UZMAX_NODE", "node"))),
        "ru": (root / "tts/ru/ru_RU-irina-medium.onnx").is_file(),
        "en": (root / "tts/en/en_US-lessac-medium.onnx").is_file(),
    }
    dependencies = {name: importlib.util.find_spec(name) is not None for name in ["onnxruntime", "piper_tts"]}
    face = root / "face/models/buffalo_s"
    face_ready = all((face / f).is_file() for f in ["det_500m.onnx", "w600k_mbf.onnx"])
    return {"offline": offline_enabled(), "profile": os.getenv("UZMAX_PROFILE", "custom"),
            "ready": llm and stt and uz_stt and all(voices.values()) and all(dependencies.values()),
            "llm": llm, "stt": stt, "uz_stt": uz_stt, "voices": voices, "dependencies": dependencies,
            "face_models": face_ready, "hailo_requested": os.getenv("LOCAL_STT_BACKEND") == "hailo_auto",
            "hailo_resources": (root / "hailo/config.json").is_file()}
