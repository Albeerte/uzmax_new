"""Live SpeechKit partials, final refinements and interrupted-turn cleanup."""
import asyncio
import os
from pathlib import Path
import queue
import sys
import threading
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "uzmax_server"))
from agent.speech_to_text import SttStreamingSession, YandexSpeechRecognizer
from yandex.cloud.ai.stt.v3 import stt_pb2 as pb


class StreamingContractTests(unittest.TestCase):
    def recognizer(self):
        with patch.object(YandexSpeechRecognizer, "_create_stub", return_value=None), \
                patch.object(YandexSpeechRecognizer, "_create_streaming_stub", return_value=MagicMock()):
            return YandexSpeechRecognizer("old-folder", "test-key")

    def test_requests_select_uzbek_and_end_utterance_without_service_account_folder(self):
        recognizer = self.recognizer()
        chunks = queue.Queue()
        chunks.put(b"\x01\x00" * 1600)
        chunks.put(None)
        requests = list(recognizer._generate_v3_requests(16000, chunks, "uz-UZ", threading.Event()))
        options = requests[0].session_options
        self.assertEqual(options.recognition_model.language_restriction.language_code, ["uz-UZ"])
        self.assertEqual(options.recognition_model.audio_format.raw_audio.sample_rate_hertz, 16000)
        self.assertEqual(options.recognition_model.audio_processing_type, pb.RecognitionModelOptions.REAL_TIME)
        self.assertEqual(requests[1].chunk.data, b"\x01\x00" * 1600)
        self.assertTrue(requests[-1].HasField("eou"))
        self.assertNotIn("folder", str(options))

    def test_live_text_merges_final_segments_and_refinements_without_duplicates(self):
        recognizer = self.recognizer()
        def update(text):
            return pb.AlternativeUpdate(alternatives=[pb.Alternative(text=text), pb.Alternative(text="ignore second alternative")])
        events = [
            pb.StreamingResponse(partial=update("salom")),
            pb.StreamingResponse(final=update("salom")),
            pb.StreamingResponse(final_refinement=pb.FinalRefinement(final_index=0, normalized_text=update("Salom."))),
            pb.StreamingResponse(partial=update("doktor kerak")),
            pb.StreamingResponse(final=update("doktor kerak")),
            pb.StreamingResponse(final_refinement=pb.FinalRefinement(final_index=1, normalized_text=update("Doktor kerak."))),
        ]
        recognizer.streaming_stub.RecognizeStreaming.return_value = iter(events)
        partials = []
        text = recognizer.recognize_streaming(16000, queue.Queue(), partials.append, "uz-UZ")
        self.assertEqual(text, "Salom. Doktor kerak.")
        self.assertEqual(partials[0], "salom")
        self.assertIn("Salom. doktor kerak", partials)
        self.assertEqual(partials[-1], text)
        self.assertGreater(recognizer.streaming_stub.RecognizeStreaming.call_args.kwargs["timeout"], 0)


class StreamingSessionTests(unittest.IsolatedAsyncioTestCase):
    async def test_partial_arrives_while_audio_stream_is_still_open(self):
        class Recognizer:
            SUPPORTED_RATES = {16000}
            last_error = None
            def recognize_streaming(self, rate, chunks, on_partial, lang, cancel_event=None, on_call=None):
                chunks.get()
                on_partial("Assalomu")
                while chunks.get() is not None:
                    pass
                return "Assalomu alaykum"
        output = asyncio.Queue()
        session = SttStreamingSession(Recognizer(), 16000, asyncio.get_running_loop(), output, "uz-UZ")
        session.start()
        session.feed(b"\1\0" * 1600)
        self.assertEqual(await asyncio.wait_for(output.get(), 1), "Assalomu")
        self.assertFalse(session._task.done())
        self.assertEqual(await session.finish(), "Assalomu alaykum")

    async def test_no_audio_never_opens_paid_stream(self):
        recognizer = MagicMock(SUPPORTED_RATES={16000})
        session = SttStreamingSession(recognizer, 16000, asyncio.get_running_loop(), asyncio.Queue(), "uz-UZ")
        session.start()
        self.assertEqual(await session.finish(), "")
        recognizer.recognize_streaming.assert_not_called()

    async def test_cancel_releases_rpc_and_suppresses_stale_partial(self):
        started, released = threading.Event(), threading.Event()
        call = MagicMock()
        call.cancel.side_effect = released.set
        class Recognizer:
            SUPPORTED_RATES = {16000}
            last_error = None
            def recognize_streaming(self, rate, chunks, on_partial, lang, cancel_event=None, on_call=None):
                on_call(call)
                started.set()
                released.wait(1)
                on_partial("old turn")
                return ""
        output = asyncio.Queue()
        session = SttStreamingSession(Recognizer(), 16000, asyncio.get_running_loop(), output, "uz-UZ")
        session.start()
        session.feed(b"\1\0" * 1600)
        self.assertTrue(await asyncio.to_thread(started.wait, 1))
        session.cancel()
        await asyncio.wait_for(session._task, 1)
        call.cancel.assert_called_once()
        self.assertTrue(output.empty())

    async def test_stream_failure_falls_back_to_short_recognition_for_final_only(self):
        recognizer = MagicMock(SUPPORTED_RATES={16000}, last_error="stream unavailable")
        recognizer.recognize_streaming.return_value = ""
        recognizer.recognize_short.return_value = "Doktor kerak"
        session = SttStreamingSession(recognizer, 16000, asyncio.get_running_loop(), asyncio.Queue(), "uz-UZ")
        session.start()
        pcm = b"\1\0" * 8000
        session.feed(pcm)
        self.assertEqual(await session.finish(), "Doktor kerak")
        recognizer.recognize_short.assert_called_once_with(pcm, 16000, "uz-UZ")


if __name__ == "__main__":
    unittest.main()
