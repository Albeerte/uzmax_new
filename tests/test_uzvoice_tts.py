"""Fotima streaming contract, including sample rate and interruption."""
import asyncio
import importlib.util
import json
from pathlib import Path
import sys
import unittest

from websockets.asyncio.server import serve

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'uzmax_server'))


class UzVoiceTtsTests(unittest.IsolatedAsyncioTestCase):
    def classes(self):
        self.assertIsNotNone(importlib.util.find_spec('agent.uzvoice_tts'),
                             'Fotima TTS adapter is missing')
        from agent.uzvoice_tts import UzVoiceSynthesizer, UzVoiceTtsSession
        return UzVoiceSynthesizer, UzVoiceTtsSession

    async def test_audio_streams_before_finish_at_native_rate_and_sentences_stay_ordered(self):
        Synth, Session = self.classes()
        received = []
        async def handler(ws):
            self.assertEqual(ws.request.headers['Authorization'], 'Bearer private-test')
            await ws.send(json.dumps({'type':'ready','tts':'fotima','output_rate':22050,
                                      'encoding':'pcm_s16le','channels':1}))
            for i in (1, 2):
                received.append(json.loads(await ws.recv()))
                await ws.send(json.dumps({'type':'tts.start','id':i,'sample_rate':22050}))
                await ws.send(bytes([i, 0]) * 320)
                await ws.send(json.dumps({'type':'tts.end','id':i,'bytes':640}))
            await ws.wait_closed()
        async with serve(handler, '127.0.0.1', 0) as server:
            port = server.sockets[0].getsockname()[1]
            synth = Synth(api_key='private-test', websocket_url=f'ws://127.0.0.1:{port}/realtime')
            audio = asyncio.Queue()
            session = Session(synth, 1.0, 48000, asyncio.get_running_loop(), audio, 'fotima')
            session.start()
            session.feed('Assalomu alaykum.')
            self.assertEqual(await asyncio.wait_for(audio.get(), 2), b'\1\0' * 320)
            session.feed('Qanday yordam beray?')
            await asyncio.wait_for(session.finish(), 2)
            self.assertEqual(audio.get_nowait(), b'\2\0' * 320)
            self.assertIsNone(audio.get_nowait())
            self.assertTrue(audio.empty())
            self.assertEqual(session.sample_rate, 22050)
            self.assertIsNone(session.error)
        self.assertEqual(received, [{'type':'tts','text':'Assalomu alaykum.'},
                                    {'type':'tts','text':'Qanday yordam beray?'}])

    async def test_long_reply_is_split_at_service_limit_without_losing_words(self):
        Synth, Session = self.classes()
        received = []
        async def handler(ws):
            await ws.send('{"type":"ready","tts":"fotima","output_rate":22050,"encoding":"pcm_s16le","channels":1}')
            async for message in ws:
                received.append(json.loads(message)['text'])
                await ws.send('{"type":"tts.start","id":1,"sample_rate":22050}')
                await ws.send(b'\1\0')
                await ws.send('{"type":"tts.end","id":1,"bytes":2}')
        async with serve(handler, '127.0.0.1', 0) as server:
            port=server.sockets[0].getsockname()[1]
            synth=Synth(api_key='test', websocket_url=f'ws://127.0.0.1:{port}/realtime')
            session=Session(synth, 1, 48000, asyncio.get_running_loop(), asyncio.Queue())
            text=('Xush kelibsiz. ' * 400).strip()
            session.feed(text)
            await asyncio.wait_for(session.finish(), 2)
        self.assertGreater(len(received), 1)
        self.assertTrue(all(len(part)<=4000 for part in received))
        self.assertEqual(' '.join(received), text)

    async def test_cancellation_closes_connection_and_discards_buffered_audio(self):
        Synth, Session = self.classes()
        closed=asyncio.Event()
        async def handler(ws):
            await ws.send('{"type":"ready","tts":"fotima","output_rate":22050,"encoding":"pcm_s16le","channels":1}')
            await ws.recv()
            await ws.send('{"type":"tts.start","id":1,"sample_rate":22050}')
            await ws.send(b'\1\0' * 320)
            await ws.wait_closed()
            closed.set()
        async with serve(handler, '127.0.0.1', 0) as server:
            port=server.sockets[0].getsockname()[1]
            synth=Synth(api_key='test', websocket_url=f'ws://127.0.0.1:{port}/realtime')
            audio=asyncio.Queue()
            session=Session(synth, 1, 48000, asyncio.get_running_loop(), audio)
            session.feed('Salom')
            await asyncio.wait_for(audio.get(), 2)
            audio.put_nowait(b'old buffered audio')
            session.cancel()
            await asyncio.wait_for(session.finish(), 2)
            await asyncio.wait_for(closed.wait(), 2)
            self.assertIsNone(audio.get_nowait())
            self.assertTrue(audio.empty())
            session.feed('late text')
            self.assertTrue(audio.empty())

    async def test_no_text_opens_no_connection(self):
        Synth, Session = self.classes()
        synth=Synth(api_key='test', websocket_url='ws://127.0.0.1:1/realtime')
        audio=asyncio.Queue()
        session=Session(synth, 1, 48000, asyncio.get_running_loop(), audio)
        session.start(); session.feed('  ')
        await session.finish()
        self.assertIsNone(session._task)
        self.assertIsNone(session.error)
        self.assertIsNone(audio.get_nowait())
        self.assertTrue(audio.empty())

    async def test_parent_cancellation_propagates_after_closing_provider(self):
        Synth, Session = self.classes()
        async def handler(ws):
            await ws.send('{"type":"ready","tts":"fotima","output_rate":22050,"encoding":"pcm_s16le","channels":1}')
            await ws.recv()
            await ws.send('{"type":"tts.start","id":1,"sample_rate":22050}')
            await ws.send(b'\1\0')
            await ws.wait_closed()
        async with serve(handler, '127.0.0.1', 0) as server:
            port=server.sockets[0].getsockname()[1]
            synth=Synth(api_key='test', websocket_url=f'ws://127.0.0.1:{port}/realtime')
            audio=asyncio.Queue()
            session=Session(synth, 1, 48000, asyncio.get_running_loop(), audio)
            session.feed('Salom')
            task=asyncio.create_task(session.finish())
            await asyncio.wait_for(audio.get(), 2)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task

    async def test_auth_failure_is_visible_redacts_key_and_ends_audio(self):
        Synth, Session = self.classes()
        async def handler(ws):
            await ws.send('{"type":"error","error":"invalid private-sensitive-key"}')
        async with serve(handler, '127.0.0.1', 0) as server:
            port=server.sockets[0].getsockname()[1]
            synth=Synth(api_key='private-sensitive-key', websocket_url=f'ws://127.0.0.1:{port}/realtime')
            audio=asyncio.Queue()
            session=Session(synth, 1, 48000, asyncio.get_running_loop(), audio)
            session.feed('Salom')
            await asyncio.wait_for(session.finish(), 2)
        self.assertIn('UzVoice Fotima', session.error)
        self.assertNotIn('private-sensitive-key', session.error)
        self.assertIsNone(audio.get_nowait())
        self.assertTrue(audio.empty())

    async def test_unexpected_sample_rate_never_plays_at_wrong_speed(self):
        Synth, Session = self.classes()
        async def handler(ws):
            await ws.send('{"type":"ready","tts":"fotima","output_rate":24000,"encoding":"pcm_s16le","channels":1}')
            await ws.wait_closed()
        async with serve(handler, '127.0.0.1', 0) as server:
            port=server.sockets[0].getsockname()[1]
            synth=Synth(api_key='test', websocket_url=f'ws://127.0.0.1:{port}/realtime')
            audio=asyncio.Queue()
            session=Session(synth, 1, 48000, asyncio.get_running_loop(), audio)
            session.feed('Salom')
            await asyncio.wait_for(session.finish(), 2)
        self.assertIn('22050', session.error)
        self.assertIsNone(audio.get_nowait())
        self.assertTrue(audio.empty())
