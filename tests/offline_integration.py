"""Run with prepared local engines on 8090/8091. External TCP is rejected."""
import base64
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "uzmax_server"))
temporary = tempfile.TemporaryDirectory()
os.environ.update(UZMAX_OFFLINE="1", UZMAX_DATA_DIR=temporary.name,
    UZMAX_MODELS_DIR=str(ROOT / "models/offline"),
    FACE_EMBED_ROOT=str(ROOT / "models/offline/face"), LOCAL_STT_BACKEND="whisper_cpp",
    LOCAL_UZ_STT_URL="http://127.0.0.1:8094/inference", LOCAL_LLM_FAMILY="alloma",
    DEEPSEEK_API_KEY="unusable-test-cloud-key", HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")


def network_guard(event, arguments):
    if event == "socket.connect":
        address = arguments[1]
        if isinstance(address, tuple) and address[0] not in {"127.0.0.1", "::1"}:
            raise RuntimeError("External network access attempted during offline test")


sys.addaudithook(network_guard)
from fastapi.testclient import TestClient
import main as server


class OfflineIntegration(unittest.TestCase):
    def test_local_chat_audio_and_interruption(self):
        with TestClient(server.app) as client:
            status = client.get("/api/local/status").json()
            self.assertTrue(status["ready"], status)
            self.assertEqual(client.get("/api/yandex/speech-test").status_code, 409)
            with client.websocket_connect("/ws/chat") as ws:
                ws.send_json({"type": "set_settings", "live_mode": True, "allow_interrupt": True})
                ws.send_json({"type": "text_message", "text": "Siz menga qanday yordam bera olasiz?"})
                audio = bytearray()
                completed = False
                for _ in range(2000):
                    event = ws.receive_json()
                    self.assertNotEqual(event["type"], "chat_error", event)
                    if event["type"] == "tts_chunk":
                        audio.extend(base64.b64decode(event["audio"]))
                        self.assertEqual(event["sample_rate"], 24000)
                    if event["type"] == "llm_done":
                        self.assertTrue(event["text"].strip())
                        self.assertNotIn("APST", event["text"])
                        completed = True
                    if event["type"] == "ready_to_listen":
                        break
                self.assertTrue(completed)
                self.assertGreater(len(audio), 4800)
                ws.send_json({"type": "text_message", "text": "Salom"})
                while ws.receive_json()["type"] != "response_started":
                    pass
                ws.send_json({"type": "interrupt"})
                for _ in range(500):
                    if ws.receive_json()["type"] == "interrupt":
                        break
                else:
                    self.fail("Interruption was not acknowledged")
                ws.send_json({"type": "text_message", "text": "Salom"})
                for _ in range(1000):
                    event = ws.receive_json()
                    self.assertNotEqual(event["type"], "chat_error", event)
                    if event["type"] == "ready_to_listen":
                        break
                else:
                    self.fail("Conversation did not recover after interruption")
        self.assertNotIn("agent.speech_to_text", sys.modules)
        self.assertNotIn("agent.text_to_speech", sys.modules)


if __name__ == "__main__":
    try:
        unittest.main()
    finally:
        store = getattr(server, "face_store", None)
        if store:
            store.client.close()
        temporary.cleanup()
