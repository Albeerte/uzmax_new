"""Keep the normal RoboMed LLM entry point wired to the separate local brain."""
import asyncio
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "uzmax_server"))
from agent.brain import BrainClient


class BrainBridgeTests(unittest.IsolatedAsyncioTestCase):
    async def test_identity_changes_start_new_sessions(self):
        client = BrainClient("http://127.0.0.1:8095")
        try:
            original = client.session_id
            client.set_identity({"person_id": "a", "full_name": "Jamshid"}, "uz-UZ")
            self.assertNotEqual(client.session_id, original)
            stable = client.session_id
            client.set_identity({"person_id": "a", "full_name": "Jamshid"}, "ru-RU")
            self.assertEqual(client.session_id, stable)
            self.assertEqual(client.language, "ru")
            client.set_identity(None, "uz-UZ")
            self.assertNotEqual(client.session_id, stable)
        finally:
            await client.close()

    async def test_source_labels_and_structured_decision_are_preserved(self):
        client = BrainClient("http://127.0.0.1:8095")
        await client.http.aclose()
        requests = []

        def handle(request):
            import json
            requests.append(json.loads(request.content))
            return httpx.Response(200, json={"answer": "4096 token.", "source_labels": ["Manual, sahifa 2"],
                                            "decision": {"tool": "robot_stop", "status": "proposed"}})

        client.http = httpx.AsyncClient(base_url="http://127.0.0.1:8095", transport=httpx.MockTransport(handle))
        try:
            parts = [part async for part in client.stream([{"role": "user", "content": "Kontekst nechta token?"}])]
            self.assertIn("Manual, sahifa 2", parts[0])
            self.assertEqual(client.last_result["decision"]["status"], "proposed")
            self.assertEqual(requests[0]["message"], "Kontekst nechta token?")
        finally:
            await client.close()

    async def test_normal_llm_entry_calls_local_brain(self):
        with patch.dict(os.environ, {"UZMAX_OFFLINE": "1", "ROBOT_BRAIN_URL": "http://127.0.0.1:8095"}):
            from agent.llm import OpenAIClient
            client = OpenAIClient()
            async def brain_stream(messages):
                yield "Grounded answer"
            client.brain.stream = brain_stream
            try:
                result = [part async for part in client.get_response_stream([{"role": "user", "content": "Question"}])]
                self.assertEqual(result, ["Grounded answer"])
            finally:
                await client.aclose()


if __name__ == "__main__":
    unittest.main()
