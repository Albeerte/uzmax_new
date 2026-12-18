"""Warm Fotima Unix-socket speech sessions for RoboMed on Jetson."""
import asyncio
import base64
from contextlib import asynccontextmanager
import json
import logging
import os
from pathlib import Path
import queue
import re
import uuid

import numpy as np


logger = logging.getLogger("uzmax.fotima")


def fotima_enabled():
    return os.getenv("UZMAX_VOICE_BACKEND", "").lower() == "fotima"


def socket_path():
    default = Path.home() / "fotima-orin/.fotima.sock"
    return Path(os.getenv("FOTIMA_SOCKET", str(default))).expanduser().resolve()


def standard_uzbek(text):
    return text.translate(str.maketrans({"ş": "sh", "Ş": "Sh", "ç": "ch", "Ç": "Ch",
                                       "ö": "o'", "Ö": "O'", "ğ": "g'", "Ğ": "G'"}))


class FotimaConnection:
    def __init__(self, reader, writer, timeout):
        self.reader, self.writer, self.timeout = reader, writer, timeout

    async def send(self, kind, identity, **fields):
        self.writer.write((json.dumps({"type": kind, "id": identity, **fields}, ensure_ascii=False) + "\n").encode())
        await asyncio.wait_for(self.writer.drain(), self.timeout)

    async def receive(self):
        line = await asyncio.wait_for(self.reader.readline(), self.timeout)
        if not line:
            raise ConnectionError("Fotima xizmati ulanishni uzdi")
        event = json.loads(line)
        if not isinstance(event, dict):
            raise ValueError("Fotima JSON javobi noto'g'ri")
        if event.get("type") == "error":
            raise RuntimeError(str(event.get("error", "Fotima xatosi"))[:300])
        return event


class FotimaClient:
    def __init__(self, path=None, timeout=None):
        self.path = Path(path) if path else socket_path()
        self.timeout = timeout or float(os.getenv("FOTIMA_TIMEOUT", "30"))
        self.lock = asyncio.Lock()
        self.ready = None

    @asynccontextmanager
    async def connection(self):
        # The native service accepts one stream at a time. Closing each completed
        # transaction resets recognition and avoids its five-minute idle timeout.
        async with self.lock:
            reader, writer = await asyncio.wait_for(
                asyncio.open_unix_connection(str(self.path), limit=8 * 1024 * 1024), self.timeout)
            try:
                connection = FotimaConnection(reader, writer, self.timeout)
                ready = await connection.receive()
                if ready.get("type") != "ready" or ready.get("input_sample_rate") != 16000:
                    raise ValueError("Fotima 16 kHz kirish bilan tayyor emas")
                if not isinstance(ready.get("sample_rate"), int) or not 8000 <= ready["sample_rate"] <= 96000:
                    raise ValueError("Fotima ovoz chastotasi noto'g'ri")
                self.ready = ready
                yield connection
            finally:
                writer.close()
                try:
                    await writer.wait_closed()
                except (OSError, ConnectionError):
                    pass

    async def status(self):
        if self.lock.locked():
            return {"ready": self.ready is not None, "busy": True, "runtime": self.ready}
        try:
            async with self.connection():
                return {"ready": True, "busy": False, "runtime": self.ready}
        except (OSError, ValueError, RuntimeError, asyncio.TimeoutError) as exc:
            return {"ready": False, "busy": False, "error": str(exc)[:300]}


class FotimaSttSession:
    def __init__(self, client, recognizer, sample_rate, loop, partial_queue, language_code="uz-UZ"):
        if sample_rate != 16000 or language_code != "uz-UZ":
            raise ValueError("Fotima STT uchun 16 kHz o'zbekcha nutq kerak")
        self.client, self.recognizer = client, recognizer
        self.partial_queue = partial_queue
        self.audio_queue = asyncio.Queue()
        self._chunks = queue.Queue()
        self.task = None
        self.cancelled = False
        self.bytes_received = 0
        self.energy = 0.
        self.pending_byte = b""
        self.finals = []
        self.identity = uuid.uuid4().hex
        self.error = None

    def start(self):
        self.recognizer.last_error = None
        self.task = asyncio.create_task(self._run())

    def feed(self, pcm):
        if self.cancelled or self._chunks.qsize():
            return
        room = 16000 * 2 * 28 - self.bytes_received
        raw = self.pending_byte + pcm[:max(0, room)]
        self.bytes_received += min(len(pcm), max(0, room))
        self.pending_byte = raw[len(raw) // 2 * 2:]
        raw = raw[:len(raw) // 2 * 2]
        if raw:
            samples = np.frombuffer(raw, dtype="<i2").astype(np.float64)
            self.energy += float(samples @ samples)
            self.audio_queue.put_nowait(raw)

    async def _event(self, event):
        if event.get("type") == "final" and event.get("text"):
            self.finals.append(standard_uzbek(event["text"]).strip())
        if event.get("type") in {"partial", "final"}:
            current = standard_uzbek(event.get("text", "")).strip() if event["type"] == "partial" else ""
            text = " ".join(filter(None, [*self.finals, current]))
            if text:
                await self.partial_queue.put(text)

    async def _run(self):
        try:
            first = await self.audio_queue.get()
            if first is None:
                return ""
            async with self.client.connection() as connection:
                pcm = first
                while pcm is not None:
                    for position in range(0, len(pcm), 640):
                        await connection.send("audio", self.identity,
                            pcm=base64.b64encode(pcm[position:position + 640]).decode("ascii"))
                    # A stats reply is a barrier after this batch of optional
                    # partial/final events, so neither socket buffer can fill up.
                    await connection.send("stats", self.identity)
                    while True:
                        event = await connection.receive()
                        if event.get("type") == "stats" and event.get("id") == self.identity:
                            break
                        await self._event(event)
                    pcm = await self.audio_queue.get()
                await connection.send("flush", self.identity)
                event = await connection.receive()
                if event.get("type") != "final" or event.get("id") != self.identity:
                    raise ValueError("Fotima yakuniy transkriptni qaytarmadi")
                await self._event(event)
            return " ".join(self.finals).strip()
        except asyncio.CancelledError:
            return ""
        except (OSError, ValueError, RuntimeError, asyncio.TimeoutError) as exc:
            self.error = f"Fotima STT ishlamadi. {str(exc)[:250]}"
            self.recognizer.last_error = self.error
            logger.warning("%s", self.error)
            return ""
        finally:
            await self.partial_queue.put(None)

    async def finish(self):
        rms = np.sqrt(self.energy / max(1, self.bytes_received // 2))
        if self._chunks.qsize() or self.bytes_received < 8000 or rms < float(os.getenv("STT_NOISE_RMS", "120")):
            self.cancel()
        else:
            self.audio_queue.put_nowait(None)
        return await self.task if self.task else ""

    def cancel(self):
        self.cancelled = True
        if self.task and not self.task.done():
            self.task.cancel()


class FotimaTtsSession:
    def __init__(self, client, speed, sample_rate, loop, audio_queue, voice=None):
        self.client, self.audio_queue = client, audio_queue
        self.text_queue = asyncio.Queue()
        self.sample_rate = 22050
        self.task = None
        self.error = None
        self.cancelled = False
        self.ended = False

    def start(self):
        self.task = asyncio.create_task(self._run())

    def feed(self, text):
        if text.strip() and not self.cancelled:
            self.text_queue.put_nowait(text.strip())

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
                # Fotima accepts at most 1000 characters per command.
                pieces = re.findall(r".{1,900}(?:\s+|$)|.{1,900}", text, flags=re.DOTALL)
                for piece in pieces:
                    async with self.client.connection() as connection:
                        self.sample_rate = self.client.ready["sample_rate"]
                        identity = uuid.uuid4().hex
                        await connection.send("tts", identity, text=piece.strip())
                        while True:
                            event = await connection.receive()
                            if event.get("id") != identity:
                                raise ValueError("Fotima TTS javob identifikatori noto'g'ri")
                            if event.get("type") == "tts_done":
                                break
                            if event.get("type") != "pcm" or event.get("channels") != 1:
                                raise ValueError("Fotima mono PCM qaytarmadi")
                            if event.get("sample_rate") != self.sample_rate:
                                raise ValueError("Fotima ovoz chastotasi oqimda o'zgardi")
                            pcm = base64.b64decode(event["pcm"], validate=True)
                            if len(pcm) % 2:
                                raise ValueError("Fotima PCM16 qismi to'liq emas")
                            if pcm:
                                await self.audio_queue.put(pcm)
        except asyncio.CancelledError:
            pass
        except (OSError, ValueError, RuntimeError, asyncio.TimeoutError) as exc:
            self.error = f"Fotima TTS ishlamadi. {str(exc)[:250]}"
            logger.warning("%s", self.error)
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


_client = None


def get_fotima():
    global _client
    if _client is None:
        _client = FotimaClient()
    return _client
