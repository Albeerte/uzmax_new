import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from deploy.cloud.paired_camera import COOKIE, Device, Gateway


class PairedCameraTests(unittest.TestCase):
    def setUp(self):
        origin = "https://robot.example"
        self.gateway = Gateway(origin)
        self.client = TestClient(self.gateway.public, base_url=origin, headers={"origin": origin})
        self.addCleanup(self.client.close)

    def pair(self):
        code = self.gateway.invite_code()
        response = self.client.post("/pair", json={"code": code})
        self.assertEqual(response.status_code, 204)
        for flag in ["Secure", "HttpOnly", "SameSite=strict"]:
            self.assertIn(flag, response.headers["set-cookie"])
        return code

    def test_pairing_is_local_single_use_and_revocable(self):
        with self.assertRaises(ValueError):
            Gateway("https://robot.example", demo=1324)
        self.assertEqual(self.client.get("/").status_code, 403)
        self.assertEqual(self.client.post("/api/faces/detect").status_code, 401)
        with TestClient(self.gateway.local, base_url="http://127.0.0.1:1329") as local:
            self.assertEqual(local.get("/", headers={"x-forwarded-host": "robot.example"}).status_code, 403)
            self.assertIn("/pair#", local.get("/").text)
        code = self.pair()
        self.assertEqual(self.client.post("/pair", json={"code": code}).status_code, 403)
        self.assertEqual(self.client.post("/unpair").status_code, 204)
        self.assertFalse(self.gateway.devices)

    def test_timeouts_origin_and_admin_boundaries(self):
        code = self.gateway.invite_code()
        self.gateway.codes[code] = 0
        self.assertEqual(self.client.post("/pair", json={"code": code}).status_code, 403)
        self.pair()
        for path in ["/api/patients/full", "/api/settings", "/api/ports", "/static/index.html"]:
            self.assertEqual(self.client.get(path).status_code, 403)
        self.assertEqual(self.client.post("/api/faces/reset").status_code, 403)
        self.assertEqual(self.client.post("/api/faces/detect", headers={"origin": "null"}).status_code, 403)
        self.gateway.devices[self.client.cookies[COOKIE]].expires = 0
        self.assertEqual(self.client.post("/api/faces/detect").status_code, 401)

    def test_only_device_issued_samples_can_be_submitted(self):
        self.pair()
        device = self.gateway.devices[self.client.cookies[COOKIE]]
        payload = {"faces": [{"status": "unknown", "snapshot_path": "private.jpg",
                             "embedding": [0.2], "quality": {"area": 5000}}]}
        with patch.object(httpx.AsyncClient, "request", return_value=httpx.Response(200, json=payload)) as upstream:
            result = self.client.post("/api/faces/identify-local", json={"faces": []})
            self.assertIn("127.0.0.1:1324", upstream.call_args.args[1])
        self.assertNotIn("private.jpg", result.text)
        self.assertNotIn("embedding", result.text)
        sample = result.json()["faces"][0]
        sample["embedding"] = [9]
        msg = {"registration_id": "abc", "pending_registration": {"samples": [sample]}}
        self.assertIsNone(Device(1).identity(msg))
        restored = device.identity(msg)
        self.assertEqual(restored["registration_id"], "abc")
        self.assertEqual(restored["pending_registration"]["samples"][0]["embedding"], [0.2])
        sample["snapshot_path"] = "fake.jpg"
        self.assertIsNone(device.identity(msg))

    def test_known_patient_requires_a_match_on_same_device(self):
        first, second = Device(1), Device(1)
        face = {"status": "known", "person": {"person_id": "one", "metadata": {"phone": "private"}}}
        first.filter_face(face)
        self.assertNotIn("metadata", face["person"])
        self.assertIsNone(second.identity(face))
        self.assertEqual(first.identity(face)["person"], {"person_id": "one"})
