import sys
from pathlib import Path
import unittest

from fastapi import FastAPI, WebSocket
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "uzmax_server"))
from public_access import PublicAccess, PUBLIC_ORIGIN_HOST


class PublicAccessTests(unittest.TestCase):
    def setUp(self):
        app = FastAPI()

        @app.get("/")
        @app.get("/health")
        @app.get("/api/settings")
        @app.get("/api/patients/full")
        async def index():
            return {"ok": True}

        @app.post("/api/faces/reset")
        @app.post("/api/faces/detect")
        @app.post("/api/move/command")
        async def action():
            return {"ok": True}

        @app.get("/api/doctor/queue")
        async def queue():
            item = {
                "id": "queue-1", "queue_number": 4, "estimated_wait_minutes": 20,
                "patient_name": "Private Person", "person_id": "private-id",
                "patient_phone": "private-phone", "patient_message": "private-complaint",
                "metadata": {"secret": "not-public"},
            }
            return {"ok": True, "queue": [item], "summary": {
                "total_today": 1, "total_waiting": 1,
                "by_doctor": [{"doctor_id": 1, "waiting": 1, "next_patient": item}],
            }}

        @app.websocket("/ws/chat")
        async def chat(ws: WebSocket):
            await ws.accept()
            await ws.send_json({"ok": True})
            await ws.close()

        self.app = PublicAccess(app)
        self.client = TestClient(self.app)
        self.addCleanup(self.client.close)

    def test_public_ui_and_detection_need_no_password(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/health").status_code, 200)
        self.assertEqual(self.client.post("/api/faces/detect").status_code, 200)

    def test_private_operations_are_closed_to_visitors(self):
        for path in ["/api/settings", "/api/patients/full", "/patients", "/visits", "/docs", "/.env"]:
            self.assertEqual(self.client.get(path).status_code, 403, path)
        for path in ["/api/faces/reset", "/api/move/command", "/api/firmware/upload"]:
            self.assertEqual(self.client.post(path).status_code, 403, path)

    def test_anonymous_queue_preserves_estimates_not_identity(self):
        response = self.client.get("/api/doctor/queue")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["queue"][0]["estimated_wait_minutes"], 20)
        self.assertNotIn("private", response.text.lower())
        self.assertNotIn("patient_name", response.text)
        self.assertNotIn("metadata", response.text)

    def test_local_operator_keeps_existing_access(self):
        with TestClient(self.app, client=("127.0.0.1", 12345)) as client:
            self.assertEqual(client.get("/api/settings").status_code, 200)
            self.assertEqual(client.post("/api/faces/reset").status_code, 200)

    def test_forwarded_loopback_is_not_an_operator(self):
        with TestClient(self.app, client=("127.0.0.1", 12345)) as client:
            for headers in [
                {"Host": PUBLIC_ORIGIN_HOST},
                {"X-Forwarded-For": "127.0.0.1"},
                {"CF-Connecting-IP": "8.8.8.8"},
            ]:
                self.assertEqual(client.get("/api/settings", headers=headers).status_code, 403)

    def test_remote_headers_cannot_grant_local_access(self):
        self.assertEqual(self.client.get("/api/settings", headers={"Host": "localhost"}).status_code, 403)

    def test_foreign_web_page_cannot_read_local_settings(self):
        with TestClient(self.app, client=("127.0.0.1", 12345)) as client:
            for origin in ["https://example.com", "null", "http://127.0.0.1:9999"]:
                self.assertEqual(client.get("/api/settings", headers={"Origin": origin}).status_code, 403)
            self.assertEqual(client.get("/api/settings", headers={"Origin": "http://127.0.0.1:80"}).status_code, 200)

    def test_chat_websocket_is_open_without_password(self):
        with self.client.websocket_connect("/ws/chat") as websocket:
            self.assertEqual(websocket.receive_json(), {"ok": True})


if __name__ == "__main__":
    unittest.main()
