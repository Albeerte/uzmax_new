"""Offline PCM speech sessions compatible with the robot's existing WebSocket."""
import asyncio
import io
import json
import logging
import math
import os
from pathlib import Path
import queue
import shutil
import subprocess
import threading
import wave

import httpx
import numpy as np
from scipy.signal import resample_poly

from .local_config import loopback_url, model_root


logger = logging.getLogger("uzmax.local_voice")
SAMPLE_RATE = 24000
LANGUAGES = {"uz-UZ": "uz", "ru-RU": "ru", "en-US": "en"}


def pcm_to_wav(pcm: bytes, sample_rate: int) -> bytes:
    output = io.BytesIO()
    with wave.open(output, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(sample_rate)
        audio.writeframes(pcm)
    return output.getvalue()


class LocalRecognizer:
    def __init__(self):
        self.url = loopback_url(os.getenv("LOCAL_STT_URL", "http://127.0.0.1:8091/inference"))
        self.uz_url = loopback_url(os.environ["LOCAL_UZ_STT_URL"]) if os.getenv("LOCAL_UZ_STT_URL") else None
        self.last_error = None
        self.backend = os.getenv("LOCAL_STT_BACKEND", "whisper_cpp")
        self._hailo = None
        self._hailo_failed = False
        self._hailo_init_lock = asyncio.Lock()

    async def transcribe(self, pcm: bytes, sample_rate: int, language: str) -> str:
        self.last_error = None
        language = LANGUAGES.get(language, "uz")
        if self.backend == "hailo_auto" and not self._hailo_failed and not (language == "uz" and self.uz_url):
            try:
                from .local_hailo import HailoRecognizer
                async with self._hailo_init_lock:
                    if self._hailo_failed:
                        raise RuntimeError("Hailo initialization failed earlier")
                    if self._hailo is None:
                        self._hailo = await asyncio.to_thread(HailoRecognizer)
                return await asyncio.to_thread(self._hailo.transcribe, pcm, sample_rate, language)
            except Exception as exc:
                self._hailo_failed = True
                logger.warning("Hailo STT unavailable, using local whisper.cpp: %s", exc)
        timeout = float(os.getenv("LOCAL_STT_TIMEOUT", "120"))
        try:
            async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
                response = await client.post(self.uz_url if language == "uz" and self.uz_url else self.url,
                    files={"file": ("speech.wav", pcm_to_wav(pcm, sample_rate), "audio/wav")},
                    data={"language": language, "response_format": "json", "temperature": "0.0",
                          "translate": "false", "no_timestamps": "true"})
                response.raise_for_status()
                payload = response.json()
                text = str(payload.get("text", "")).strip()
                if any(artifact in text.lower() for artifact in ("amara.org", "subscribe to", "редактор субтитров")):
                    return ""
                return text
        except (httpx.HTTPError, ValueError) as exc:
            self.last_error = f"Lokal STT javob bermadi. whisper-server holatini tekshiring. {type(exc).__name__}"
            logger.warning("Local STT failed: %s", type(exc).__name__)
            return ""

    def close(self):
        if self._hailo is not None:
            self._hailo.close()


class LocalSttSession:
    """Buffer a bounded utterance while the browser performs VAD and echo control."""
    def __init__(self, recognizer, sample_rate, loop, partial_queue, language_code="uz-UZ"):
        self.recognizer = recognizer
        self.sample_rate = int(sample_rate)
        self.language = language_code
        self.buffer = bytearray()
        self._chunks = queue.Queue()
        self.cancelled = False
        self.partial_queue = partial_queue

    def start(self):
        pass

    def cancel(self):
        self.cancelled = True
        self.buffer.clear()

    def feed(self, pcm):
        limit = self.sample_rate * 2 * 28
        if not self.cancelled:
            self.buffer.extend(pcm[:max(0, limit - len(self.buffer))])

    async def finish(self):
        try:
            if self.cancelled or self._chunks.qsize() or len(self.buffer) < self.sample_rate * 2 * 0.25:
                return ""
            raw = bytes(self.buffer[:len(self.buffer) // 2 * 2])
            samples = np.frombuffer(raw, dtype="<i2").astype(np.float32)
            rms = float(np.sqrt(np.mean(samples * samples)))
            if rms < float(os.getenv("STT_NOISE_RMS", "120")):
                return ""
            return await self.recognizer.transcribe(raw, self.sample_rate, self.language)
        finally:
            self.buffer.clear()
            await self.partial_queue.put(None)


class LocalSynthesizer:
    """Cache CPU ONNX voices and serialize model access across conversations."""
    def __init__(self):
        self.root = model_root()
        self.lock = threading.Lock()
        self.voices = {}
        self.uz_session = None

    def _uzbek(self, text, speed):
        folder = self.root / "tts/uz"
        frontend = folder / "uz-frontend.mjs"
        binary = shutil.which(os.getenv("UZMAX_NODE", "node"))
        if not binary or not frontend.is_file():
            raise RuntimeError("Uzbek TTS uchun Node.js va lokal Ovoz modeli kerak. prepare.py ni ishga tushiring.")
        if self.uz_session is None:
            import onnxruntime as ort
            options = ort.SessionOptions()
            options.intra_op_num_threads = int(os.getenv("LOCAL_TTS_THREADS", "2"))
            options.inter_op_num_threads = 1
            self.uz_session = ort.InferenceSession(str(folder / "ovoz-tts-v1.onnx"), options,
                                                   providers=["CPUExecutionProvider"])
        result = subprocess.run([binary, str(Path(__file__).with_name("ovoz_frontend.mjs")), str(frontend)],
            input=json.dumps({"text": text}, ensure_ascii=False), text=True, encoding="utf-8",
            capture_output=True, timeout=15, check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        audio = []
        for sentence in json.loads(result.stdout):
            inputs = {"tokens": np.asarray([sentence["ids"]], dtype=np.int64),
                      "stress": np.asarray([sentence["stress"]], dtype=np.int64),
                      "voice": np.asarray([0], dtype=np.int64), "speed": np.asarray([speed], dtype=np.float32),
                      "pitch_shift": np.asarray([0], dtype=np.float32), "pitch_range": np.asarray([1], dtype=np.float32)}
            samples = self.uz_session.run(["audio"], inputs)[0].reshape(-1)
            audio.append((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
        return b"".join(audio)

    def _piper(self, text, language, speed):
        from piper_tts import PiperVoice, SynthesisConfig
        if language not in self.voices:
            file = {"ru-RU": "ru_RU-irina-medium.onnx", "en-US": "en_US-lessac-medium.onnx"}[language]
            self.voices[language] = PiperVoice.load(str(self.root / "tts" / language[:2] / file))
        voice = self.voices[language]
        samples = []
        for chunk in voice.synthesize(text, syn_config=SynthesisConfig(length_scale=1 / speed)):
            pcm = np.frombuffer(chunk.audio_int16_bytes, dtype="<i2").astype(np.float32)
            if chunk.sample_rate != SAMPLE_RATE:
                divisor = math.gcd(chunk.sample_rate, SAMPLE_RATE)
                pcm = resample_poly(pcm, SAMPLE_RATE // divisor, chunk.sample_rate // divisor)
            samples.append(np.clip(pcm, -32768, 32767).astype("<i2").tobytes())
        return b"".join(samples)

    def synthesize(self, text: str, language: str, speed=1.0) -> bytes:
        text = text.strip()
        if not text:
            return b""
        speed = min(1.5, max(0.6, float(speed)))
        language = language if language in LANGUAGES else "uz-UZ"
        with self.lock:
            if language == "uz-UZ":
                return self._uzbek(text, speed)
            return self._piper(text, language, speed)


class LocalTtsSession:
    """Synthesize ordered sentences, with prompt cancellation and one end marker."""
    def __init__(self, synthesizer, speed, sample_rate, loop, audio_queue, voice=None):
        self.synthesizer = synthesizer
        self.speed = speed
        self.audio_queue = audio_queue
        self.language = voice or "uz-UZ"
        self.text_queue = asyncio.Queue()
        self.task = None
        self.error = None
        self.cancelled = False
        self.ended = False

    def start(self):
        self.task = asyncio.create_task(self._run())

    def feed(self, text):
        if text.strip() and not self.cancelled:
            self.text_queue.put_nowait(text)

    def _end(self):
        if not self.ended:
            self.ended = True
            self.audio_queue.put_nowait(None)

    async def _run(self):
        try:
            while not self.cancelled:
                text = await self.text_queue.get()
                if text is None:
                    break
                pcm = await asyncio.to_thread(self.synthesizer.synthesize, text, self.language, self.speed)
                for position in range(0, len(pcm), SAMPLE_RATE // 5 * 2):
                    if self.cancelled:
                        break
                    await self.audio_queue.put(pcm[position:position + SAMPLE_RATE // 5 * 2])
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self.error = f"Lokal TTS ovoz yarata olmadi. Model fayllarini tekshiring. {type(exc).__name__}"
            logger.exception("Local TTS failed")
        finally:
            self._end()

    async def finish(self):
        self.text_queue.put_nowait(None)
        if self.task:
            await self.task
        else:
            self._end()

    def cancel(self):
        self.cancelled = True
        if self.task and not self.task.done():
            self.task.cancel()
        self._end()


_synthesizer = None
_recognizer = None


def get_synthesizer():
    global _synthesizer
    if _synthesizer is None:
        _synthesizer = LocalSynthesizer()
    return _synthesizer


def get_recognizer():
    global _recognizer
    if _recognizer is None:
        _recognizer = LocalRecognizer()
    return _recognizer


def create_stt_session(recognizer, sample_rate, loop, partial_queue, language_code="uz-UZ"):
    from .fotima_voice import fotima_enabled, FotimaSttSession, get_fotima
    if fotima_enabled() and language_code == "uz-UZ":
        return FotimaSttSession(get_fotima(), recognizer, sample_rate, loop, partial_queue, language_code)
    return LocalSttSession(recognizer, sample_rate, loop, partial_queue, language_code)


def create_tts_session(synthesizer, speed, sample_rate, loop, audio_queue, voice=None):
    from .fotima_voice import fotima_enabled, FotimaTtsSession, get_fotima
    if fotima_enabled() and (voice or "uz-UZ") == "uz-UZ":
        return FotimaTtsSession(get_fotima(), speed, sample_rate, loop, audio_queue, voice)
    return LocalTtsSession(synthesizer, speed, sample_rate, loop, audio_queue, voice)
