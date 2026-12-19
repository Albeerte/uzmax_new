"""UzVoiceLab Fotima nurse voice; native PCM streaming with cancellation."""
import asyncio
import inspect
import json
import os

from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, InvalidStatus

from .uzvoice_stt import checked_url, DEFAULT_REALTIME


class UzVoiceSynthesizer:
    voice = 'fotima'
    sample_rate = 22050

    def __init__(self, api_key=None, websocket_url=None, timeout=None):
        self.api_key = api_key if api_key is not None else os.getenv('UZVOICE_API_KEY', '')
        realtime = os.getenv('UZVOICE_REALTIME_URL') or DEFAULT_REALTIME
        self.websocket_url = checked_url(websocket_url or os.getenv('UZVOICE_WEBSOCKET_URL') or
            realtime.replace('https://', 'wss://', 1).replace('http://', 'ws://', 1), True)
        self.timeout = max(1, min(60, float(timeout or os.getenv('UZVOICE_TTS_TIMEOUT', '30'))))
        self.last_error = None

    def error(self, message):
        message = str(message)
        if self.api_key:
            message = message.replace(self.api_key, '[redacted]')
        self.last_error = 'UzVoice Fotima TTS: ' + message[:220]


class UzVoiceTtsSession:
    sample_rate = 22050
    provider = 'uzvoice'
    voice = 'fotima'

    def __init__(self, synthesizer, speed, sample_rate, loop, audio_queue, voice=None):
        # Fotima's service owns voice, pace and output rate; Yandex settings don't apply.
        self.synth = synthesizer
        self._loop = loop
        self._audio = audio_queue
        self._texts = asyncio.Queue()
        self._task = None
        self._finished = False
        self._cancelled = False
        self._ended = False

    @property
    def error(self):
        return self.synth.last_error

    def start(self):
        self.synth.last_error = None

    def feed(self, text):
        if self._finished or self._cancelled or not text or not text.strip():
            return
        remaining = text.strip()
        while len(remaining) > 4000:
            cut = remaining.rfind(' ', 0, 4001)
            cut = cut if cut > 0 else 4000
            self._texts.put_nowait(remaining[:cut])
            remaining = remaining[cut:].lstrip()
        if remaining:
            self._texts.put_nowait(remaining)
        if self._task is None:
            self._task = self._loop.create_task(self._run())

    def _end_audio(self):
        if not self._ended:
            self._ended = True
            self._audio.put_nowait(None)

    async def _json(self, ws):
        packet = json.loads(await asyncio.wait_for(ws.recv(), self.synth.timeout))
        if not isinstance(packet, dict):
            raise ValueError('JSON obyekt kutilgan edi.')
        if packet.get('type') == 'error':
            self.synth.error(packet.get('error') or 'Ovoz xizmati xato qaytardi.')
            raise ValueError('Ovoz xizmati xato qaytardi.')
        return packet

    async def _run(self):
        try:
            if not self.synth.api_key.strip():
                raise ValueError('UZVOICE_API_KEY sozlanmagan.')
            options = dict(additional_headers={'Authorization':'Bearer ' + self.synth.api_key},
                           open_timeout=min(10, self.synth.timeout), close_timeout=1,
                           max_size=8_000_000)
            if 'proxy' in inspect.signature(connect).parameters:
                options['proxy'] = None
            async with connect(self.synth.websocket_url, **options) as ws:
                ready = await self._json(ws)
                if (ready.get('type') != 'ready' or ready.get('tts') != 'fotima' or
                    ready.get('output_rate') != self.sample_rate or
                    ready.get('encoding') != 'pcm_s16le' or ready.get('channels') != 1):
                    raise ValueError('Fotima mono PCM16 / 22050 Hz formati tasdiqlanmadi.')
                while not self._cancelled:
                    text = await self._texts.get()
                    if text is None:
                        break
                    await ws.send(json.dumps({'type':'tts', 'text':text}, ensure_ascii=False))
                    start = await self._json(ws)
                    if start.get('type') != 'tts.start' or start.get('sample_rate') != self.sample_rate:
                        raise ValueError('TTS boshlanishi yoki audio chastotasi noto‘g‘ri.')
                    size = 0
                    while not self._cancelled:
                        packet = await asyncio.wait_for(ws.recv(), self.synth.timeout)
                        if isinstance(packet, bytes):
                            if len(packet) % 2:
                                raise ValueError('PCM16 ovoz paketi noto‘g‘ri.')
                            size += len(packet)
                            if packet:
                                self._audio.put_nowait(packet)
                            continue
                        end = json.loads(packet)
                        if not isinstance(end, dict):
                            raise ValueError('TTS javobi noto‘g‘ri.')
                        if end.get('type') == 'error':
                            self.synth.error(end.get('error') or 'Sintez xatosi.')
                            return
                        if (end.get('type') != 'tts.end' or end.get('id') != start.get('id') or
                            end.get('bytes') != size or not size):
                            raise ValueError('TTS yakuni yoki ovoz hajmi noto‘g‘ri.')
                        break
        except asyncio.CancelledError:
            raise
        except InvalidStatus as exc:
            self.synth.error(f'WebSocket HTTP {exc.response.status_code}; realtime ruxsatini tekshiring.')
        except (ConnectionClosed, OSError, asyncio.TimeoutError):
            self.synth.error('Ovoz ulanishi uzildi yoki vaqt tugadi. Qayta urinib ko‘ring.')
        except (ValueError, TypeError) as exc:
            if not self.error:
                self.synth.error(exc)
        finally:
            self._end_audio()

    async def finish(self):
        if not self._finished:
            self._finished = True
            self._texts.put_nowait(None)
        if self._task:
            try:
                await self._task
            except asyncio.CancelledError:
                if not self._cancelled:
                    raise
        self._end_audio()

    def cancel(self):
        self._cancelled = True
        if self._task and not self._task.done():
            self._task.cancel()
        while not self._audio.empty():
            self._audio.get_nowait()
        self._ended = False
        self._end_audio()
