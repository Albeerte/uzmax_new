import asyncio
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import AsyncMock, patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "uzmax_server"))
from agent.local_config import loopback_url
from agent.local_voice import LocalSttSession, LocalTtsSession, LocalRecognizer
from agent.local_text import AllomaDecoder, encode_alloma


class LocalVoiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_alloma_apostrophes_survive_every_stream_split(self):
        text = "Siz roAPSTyxatdan oAPSTtdingiz."
        for split in range(len(text) + 1):
            decoder = AllomaDecoder()
            result = decoder.feed(text[:split]) + decoder.feed(text[split:]) + decoder.finish()
            self.assertEqual(result, "Siz ro'yxatdan o'tdingiz.")
        self.assertEqual(encode_alloma("O‘zbekiston o'zbekcha"), "OAPSTzbekiston oAPSTzbekcha")
    async def test_silence_and_short_audio_never_reach_recognizer(self):
        recognizer = AsyncMock()
        for audio in [b"", b"\0" * 100, b"\0" * 32000]:
            session = LocalSttSession(recognizer, 16000, asyncio.get_running_loop(), asyncio.Queue())
            session.feed(audio)
            self.assertEqual(await session.finish(), "")
        recognizer.transcribe.assert_not_called()

    async def test_stt_bounds_input_and_keeps_language(self):
        recognizer = AsyncMock()
        recognizer.transcribe.return_value = "Salom"
        session = LocalSttSession(recognizer, 16000, asyncio.get_running_loop(), asyncio.Queue(), "uz-UZ")
        session.feed(np.full(16000 * 35, 800, dtype="<i2").tobytes())
        self.assertEqual(len(session.buffer), 16000 * 2 * 28)
        self.assertEqual(await session.finish(), "Salom")
        self.assertEqual(recognizer.transcribe.call_args.args[2], "uz-UZ")

    async def test_tts_sentences_are_ordered_and_end_once(self):
        class Synth:
            def synthesize(self, text, language, speed):
                return text.encode()
        audio = asyncio.Queue()
        session = LocalTtsSession(Synth(), 1, 24000, asyncio.get_running_loop(), audio, "uz-UZ")
        session.start()
        session.feed("bir")
        session.feed("ikki")
        await session.finish()
        self.assertEqual([audio.get_nowait() for _ in range(audio.qsize())], [b"bir", b"ikki", None])

    async def test_tts_failure_ends_and_reports_error(self):
        class Broken:
            def synthesize(self, *args):
                raise RuntimeError("missing model")
        audio = asyncio.Queue()
        session = LocalTtsSession(Broken(), 1, 24000, asyncio.get_running_loop(), audio, "uz-UZ")
        session.start()
        session.feed("salom")
        await session.finish()
        self.assertIsNotNone(session.error)
        self.assertIsNone(audio.get_nowait())
        self.assertTrue(audio.empty())

    async def test_cancelled_tts_drops_queued_sentences(self):
        audio = asyncio.Queue()
        session = LocalTtsSession(None, 1, 24000, asyncio.get_running_loop(), audio, "uz-UZ")
        session.start()
        session.feed("cancel me")
        session.cancel()
        await asyncio.sleep(0)
        self.assertIsNone(audio.get_nowait())
        self.assertTrue(audio.empty())

    async def test_offline_endpoints_reject_cloud_urls(self):
        for value in ["https://api.deepseek.com/v1", "http://example.com", "http://127.0.0.1.evil.com", "http://user@localhost"]:
            with self.assertRaises(ValueError):
                loopback_url(value)
        self.assertEqual(loopback_url("http://127.0.0.1:8090/v1"), "http://127.0.0.1:8090/v1")

    async def test_local_llm_ignores_existing_cloud_keys(self):
        with patch.dict(os.environ, {"UZMAX_OFFLINE": "1", "DEEPSEEK_API_KEY": "test-cloud-key"}):
            from agent.llm import OpenAIClient
            llm = OpenAIClient()
            self.assertEqual(llm.provider, "local")
            self.assertFalse(llm.yandex_available)
            self.assertIsNone(llm.gemini_client)
            self.assertIsNone(llm.transcription_client)
            self.assertEqual(llm.client.base_url.host, "127.0.0.1")
            await llm.aclose()


if __name__ == "__main__":
    unittest.main()
