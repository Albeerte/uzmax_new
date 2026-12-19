"""UzVoice realtime contract exercised against a local WebSocket fixture."""
import asyncio
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'uzmax_server'))
from agent.uzvoice_stt import UzVoiceRecognizer, UzVoiceSttSession
from websockets.asyncio.server import serve


class UzVoiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_service_spelling_is_normalized_to_uzbek_latin_for_chat_routing(self):
        from agent.uzvoice_stt import normalize_transcript
        self.assertEqual(normalize_transcript('Şifokorga yo‘l, öng tomonga. Şahzod.'),
                         "Shifokorga yo‘l, o'ng tomonga. Shahzod.")

    async def test_partial_before_commit_and_final_replaces_partial(self):
        received={}
        async def handler(ws):
            received['auth']=ws.request.headers['Authorization']
            await ws.send(json.dumps({'type':'ready','input_rate':16000,'encoding':'pcm_s16le','channels':1,'max_turn_seconds':25}))
            received['config']=json.loads(await ws.recv())
            await ws.send('{"type":"configured"}')
            received['audio']=await ws.recv()
            await ws.send('{"type":"stt.partial","text":"doktor"}')
            while True:
                message=await ws.recv()
                if isinstance(message,str):
                    received['commit']=json.loads(message)
                    break
            await ws.send('{"type":"stt.final","text":"Doktor kerak."}')
        async with serve(handler,'127.0.0.1',0) as server:
            port=server.sockets[0].getsockname()[1]
            rec=UzVoiceRecognizer(api_key='test-private-key',websocket_url=f'ws://127.0.0.1:{port}/realtime')
            partials=asyncio.Queue()
            session=UzVoiceSttSession(rec,16000,asyncio.get_running_loop(),partials,'uz-UZ')
            session.start(); session.feed(b'\1\0'*320)
            self.assertEqual(await asyncio.wait_for(partials.get(),2),'doktor')
            self.assertEqual(await session.finish(),'Doktor kerak.')
        self.assertEqual(received['auth'],'Bearer test-private-key')
        self.assertEqual(received['audio'],b'\1\0'*320)
        self.assertEqual(received['commit'],{'type':'commit'})
        self.assertEqual(received['config'],{'type':'configure','partial':True,'echo':False,'auto_end_ms':0,'anticipate':True})

    async def test_no_audio_does_not_connect_and_cancel_suppresses_stale_partial(self):
        rec=UzVoiceRecognizer(api_key='test-key',websocket_url='ws://127.0.0.1:1/realtime')
        session=UzVoiceSttSession(rec,16000,asyncio.get_running_loop(),asyncio.Queue(),'uz-UZ')
        session.start()
        self.assertIsNone(session._task)
        self.assertEqual(await session.finish(),'')
        connected=asyncio.Event()
        async def handler(ws):
            try:
                await ws.send('{"type":"ready","input_rate":16000,"encoding":"pcm_s16le","channels":1}')
                await ws.recv(); await ws.send('{"type":"configured"}')
                await ws.recv(); connected.set()
                await asyncio.sleep(.05)
                await ws.send('{"type":"stt.partial","text":"stale"}')
            except Exception:
                pass
        async with serve(handler,'127.0.0.1',0) as server:
            port=server.sockets[0].getsockname()[1]
            rec=UzVoiceRecognizer(api_key='test-key',websocket_url=f'ws://127.0.0.1:{port}/realtime')
            output=asyncio.Queue()
            session=UzVoiceSttSession(rec,16000,asyncio.get_running_loop(),output,'uz-UZ')
            session.feed(b'\1\0'*320)
            await asyncio.wait_for(connected.wait(),2)
            session.cancel()
            self.assertEqual(await session.finish(),'')
            self.assertTrue(output.empty())

    async def test_auth_failure_has_no_rest_retry_and_redacts_secret(self):
        async def handler(ws):
            await ws.send('{"type":"error","error":"invalid test-sensitive-key"}')
        async with serve(handler,'127.0.0.1',0) as server:
            port=server.sockets[0].getsockname()[1]
            rec=UzVoiceRecognizer(api_key='test-sensitive-key',websocket_url=f'ws://127.0.0.1:{port}/realtime')
            session=UzVoiceSttSession(rec,16000,asyncio.get_running_loop(),asyncio.Queue(),'uz-UZ')
            session.feed(b'\1\0'*320)
            self.assertEqual(await session.finish(),'')
            self.assertNotIn('test-sensitive-key',rec.last_error)
            self.assertIn('UzVoice',rec.last_error)

    async def test_oversized_turn_is_rejected_instead_of_silently_truncated(self):
        rec=UzVoiceRecognizer(api_key='test-key',websocket_url='ws://127.0.0.1:1/realtime')
        session=UzVoiceSttSession(rec,16000,asyncio.get_running_loop(),asyncio.Queue(),'uz-UZ')
        session.feed(b'\1\0'*(16000*26))
        self.assertEqual(await session.finish(),'')
        self.assertIn('25',rec.last_error)

    async def test_provider_urls_never_put_credentials_in_query(self):
        with self.assertRaises(ValueError):
            UzVoiceRecognizer(api_key='test',websocket_url='ws://example.com/realtime')
        with self.assertRaises(ValueError):
            UzVoiceRecognizer(api_key='test',websocket_url='wss://example.com/realtime?api_key=test')

    async def test_http_final_retry_sends_wav_to_realtime_stt_only(self):
        response=MagicMock(status_code=200)
        response.json.return_value={'text':'Şifokor kerak.'}
        rec=UzVoiceRecognizer(api_key='private-test',realtime_url='https://example.com/realtime')
        pcm=b'\1\0'*8000
        with patch('agent.uzvoice_stt.requests.post',return_value=response) as post:
            self.assertEqual(rec.recognize_short(pcm),'Shifokor kerak.')
        self.assertEqual(post.call_args.args,('https://example.com/realtime/stt',))
        self.assertEqual(post.call_args.kwargs['headers'],{'Authorization':'Bearer private-test','Content-Type':'audio/wav'})
        self.assertTrue(post.call_args.kwargs['data'].startswith(b'RIFF'))
        self.assertFalse(post.call_args.kwargs['allow_redirects'])
