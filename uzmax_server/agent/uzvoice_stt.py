"""UzVoice Lab realtime STT. Credentials stay on the RoboMed server."""
import asyncio
import contextlib
import ipaddress
import inspect
import json
import os
import queue
from urllib.parse import urlsplit

import requests
from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus, ConnectionClosed

DEFAULT_REALTIME = 'https://xabarnavis.uz/uzvoicelab/api/v1/realtime'


def normalize_transcript(text):
    # The service uses extended Latin spelling; RoboMed routes standard Uzbek Latin.
    return text.translate(str.maketrans({'ş':'sh','Ş':'Sh','ç':'ch','Ç':'Ch',
                                         'ğ':"g'",'Ğ':"G'",'ö':"o'",'Ö':"O'"})).strip()


def checked_url(value, websocket=False):
    parsed=urlsplit(value)
    secure='wss' if websocket else 'https'
    insecure='ws' if websocket else 'http'
    try:
        local=ipaddress.ip_address(parsed.hostname or '').is_loopback
    except ValueError:
        local=parsed.hostname=='localhost'
    if (parsed.scheme!=secure and not (local and parsed.scheme==insecure)) or not parsed.hostname or \
            parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError('UzVoice URL xavfsiz HTTPS/WSS manzil bo‘lsin; kalitni URLga qo‘shmang.')
    return value.rstrip('/')


class UzVoiceRecognizer:
    SUPPORTED_RATES={16000}
    MAX_SECONDS=25

    def __init__(self,api_key=None,realtime_url=None,websocket_url=None,timeout=None):
        self.api_key=api_key if api_key is not None else os.getenv('UZVOICE_API_KEY','')
        self.realtime_url=checked_url(realtime_url or os.getenv('UZVOICE_REALTIME_URL') or DEFAULT_REALTIME)
        self.websocket_url=checked_url(websocket_url or os.getenv('UZVOICE_WEBSOCKET_URL') or
                                       self.realtime_url.replace('https://','wss://',1).replace('http://','ws://',1),True)
        self.timeout=max(1,min(30,float(timeout or os.getenv('UZVOICE_STT_TIMEOUT','12'))))
        self.last_error=None

    def error(self,message):
        message=str(message)
        if self.api_key:
            message=message.replace(self.api_key,'[redacted]')
        self.last_error='UzVoice STT: '+message[:220]

    def recognize_short(self,pcm,sample_rate=16000,lang='uz-UZ'):
        if sample_rate!=16000 or lang!='uz-UZ' or len(pcm)>16000*2*self.MAX_SECONDS:
            self.error('16 kHz mono PCM16, o‘zbekcha audio va 25 soniyagacha gap kerak.')
            return ''
        from .speech_to_text import pcm16_to_wav
        try:
            response=requests.post(self.realtime_url+'/stt',
                headers={'Authorization':'Bearer '+self.api_key,'Content-Type':'audio/wav'},
                data=pcm16_to_wav(pcm,16000),timeout=(3,self.timeout),allow_redirects=False)
            if response.status_code!=200:
                self.error(f'HTTP {response.status_code}; kalit, realtime ruxsati va xizmat holatini tekshiring.')
                return ''
            payload=response.json()
            if not isinstance(payload.get('text'),str):
                self.error('HTTP STT javobida text topilmadi.')
                return ''
            self.last_error=None
            return normalize_transcript(payload['text'])
        except (requests.RequestException,ValueError):
            self.error('HTTP STT bilan bog‘lanib bo‘lmadi yoki javob noto‘g‘ri.')
            return ''


class UzVoiceSttSession:
    """A cancellable, lazy connection per utterance; final text replaces preview."""
    def __init__(self,recognizer,sample_rate,loop,partial_queue,language_code='uz-UZ'):
        if sample_rate!=16000 or language_code!='uz-UZ':
            raise ValueError('UzVoice realtime STT hozir 16 kHz o‘zbekcha audio uchun.')
        self.rec=recognizer
        self._loop=loop
        self._partial_queue=partial_queue
        self._audio=asyncio.Queue()
        self._chunks=queue.Queue()  # Existing server cancellation compatibility.
        self._buf=bytearray()
        self._task=None
        self._cancelled=False
        self._finished=False
        self._retryable=False
        self._received_final=False

    def start(self):
        self.rec.last_error=None

    def feed(self,pcm_bytes):
        if self._cancelled or self._finished or not pcm_bytes:
            return
        if len(pcm_bytes)%2:
            self.rec.error('PCM16 paketi juft baytli bo‘lishi kerak.')
            self.cancel()
            return
        if len(self._buf)+len(pcm_bytes)>16000*2*self.rec.MAX_SECONDS:
            self.rec.error('Bir gap 25 soniyadan oshdi. Gapni qisqaroq bo‘lib ayting.')
            self.cancel()
            return
        self._buf.extend(pcm_bytes)
        self._audio.put_nowait(bytes(pcm_bytes))
        if self._task is None:
            self._task=self._loop.create_task(self._run())

    def cancel(self):
        self._cancelled=True
        if self._task and not self._task.done():
            self._task.cancel()

    async def _packet(self,ws):
        raw=await asyncio.wait_for(ws.recv(),self.rec.timeout+25)
        if not isinstance(raw,str):
            raise ValueError('STT javobi JSON bo‘lishi kerak.')
        packet=json.loads(raw)
        if not isinstance(packet,dict):
            raise ValueError('STT javobi JSON obyekt bo‘lishi kerak.')
        if packet.get('type')=='error':
            self.rec.error(packet.get('error','Xizmat xatosi.'))
        return packet

    async def _run(self):
        if not self.rec.api_key:
            self.rec.error('UZVOICE_API_KEY kiritilmagan.')
            return ''
        try:
            proxy_options={'proxy':None} if 'proxy' in inspect.signature(connect).parameters else {}
            async with connect(self.rec.websocket_url,
                additional_headers={'Authorization':'Bearer '+self.rec.api_key},
                open_timeout=min(8,self.rec.timeout),close_timeout=1,ping_interval=20,
                max_size=1024*1024,**proxy_options) as ws:
                ready=await self._packet(ws)
                if ready.get('type')=='error': return ''
                if ready.get('type')!='ready' or ready.get('input_rate')!=16000 or \
                        ready.get('encoding')!='pcm_s16le' or ready.get('channels')!=1:
                    self.rec.error('Realtime audio formati mos kelmadi.')
                    return ''
                await ws.send(json.dumps({'type':'configure','partial':True,'echo':False,'auto_end_ms':0,'anticipate':True}))
                configured=await self._packet(ws)
                if configured.get('type')!='configured':
                    if not self.rec.last_error: self.rec.error('Realtime sozlama tasdiqlanmadi.')
                    return ''
                async def send_audio():
                    while not self._cancelled:
                        chunk=await self._audio.get()
                        if chunk is None:
                            await ws.send('{"type":"commit"}')
                            return
                        for offset in range(0,len(chunk),640):
                            await ws.send(chunk[offset:offset+640])
                sender=asyncio.create_task(send_audio())
                last_partial=''
                try:
                    while not self._cancelled:
                        packet=await self._packet(ws)
                        kind=packet.get('type')
                        if kind=='error': return ''
                        text=packet.get('text')
                        if kind=='stt.partial' and isinstance(text,str) and text.strip() and text!=last_partial:
                            self._partial_queue.put_nowait(normalize_transcript(text))
                            last_partial=text
                        if kind=='stt.final' and isinstance(text,str):
                            self._received_final=True
                            self.rec.last_error=None
                            return normalize_transcript(text)
                finally:
                    sender.cancel()
                    with contextlib.suppress(asyncio.CancelledError): await sender
        except asyncio.CancelledError:
            raise
        except InvalidStatus as exc:
            status=exc.response.status_code
            self._retryable=status>=500
            self.rec.error(f'WebSocket HTTP {status}; realtime ruxsati va xizmat holatini tekshiring.')
        except (ConnectionClosed,OSError,asyncio.TimeoutError):
            self._retryable=True
            self.rec.error('Realtime ulanish uzildi yoki vaqt tugadi.')
        except (ValueError,TypeError):
            self.rec.error('Realtime javob formati noto‘g‘ri.')
        return ''

    async def finish(self):
        if self._cancelled:
            if self._task:
                with contextlib.suppress(asyncio.CancelledError): await self._task
            return ''
        if self._task is None: return ''
        if not self._finished:
            self._finished=True
            self._audio.put_nowait(None)
        try:
            final=await asyncio.wait_for(asyncio.shield(self._task),self.rec.timeout)
        except asyncio.TimeoutError:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError): await self._task
            self._retryable=True
            self.rec.error('Yakuniy STT javobi belgilangan vaqtda kelmadi.')
            final=''
        if not self._cancelled and not self._received_final and self._retryable and len(self._buf)>=9600:
            # Retry only with the same provider; never expose audio to another service silently.
            final=await asyncio.to_thread(self.rec.recognize_short,bytes(self._buf),16000,'uz-UZ')
        return '' if self._cancelled else final
