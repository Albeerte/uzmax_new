import os
from pathlib import Path
import re
import sys
import threading
import time
import unittest
from unittest.mock import patch
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "uzmax_server"))
original_cwd = Path.cwd()
import main as server
os.chdir(original_cwd)
from test_hand_serial import FakeUSB


class HandApiTests(unittest.TestCase):
    def setUp(self):
        self.usb = FakeUSB()
        self.device = {"ser": self.usb, "port": "FAKE_USB", "lock": threading.Lock()}
        patcher = patch.dict(server._devices, {"hand": self.device})
        patcher.start(); self.addCleanup(patcher.stop)
        self.client = TestClient(server.app)
        self.addCleanup(self.client.close)

    def test_config_limits_match_firmware(self):
        text = (ROOT / "hand/hand_config.h").read_text()
        rows = re.findall(r"\{'([RL])',\s*(\d+),\s*(\d+),\s*(\d+),\s*(\d+),\s*(\d+),", text)
        self.assertEqual(len(rows), 12)
        for side, number, pin, home, low, high in rows:
            self.assertEqual(server.HAND_SERVO_LIMITS[side][int(number)], (int(low), int(high)))
            self.assertTrue(int(low) <= int(home) <= int(high))

    def test_state_arm_stop_and_move_use_tagged_usb(self):
        self.assertTrue(self.client.get("/api/hand/status").json()["ok"])
        for command in ["HAND ARM", "HAND STOP"]:
            self.assertTrue(self.client.post("/api/hand/command", json={"command": command}).json()["ok"])
        reply = self.client.post("/api/hand/move", json={"hand": "R", "servo": 1, "angle": 95}).json()
        self.assertTrue(reply["ok"])
        self.assertTrue(self.usb.writes[-1].endswith(b" R 1 95\n"))
        self.assertTrue(all(write.startswith(b"@") for write in self.usb.writes))

    def test_invalid_angles_are_rejected_without_touching_usb(self):
        for angle in [-1, 0, 181, 95.5, True, "bad"]:
            response = self.client.post("/api/hand/move", json={"hand": "R", "servo": 1, "angle": angle})
            self.assertEqual(response.status_code, 400, angle)
        self.assertEqual(self.usb.writes, [])

    def test_full_pose_validates_all_joints_before_one_frame(self):
        angles = [95,175,95,5,5,5,95,5,85,5,175,85]
        bad = list(angles); bad[-1] = 100
        self.assertEqual(self.client.post("/api/hand/pose", json={"angles": bad}).status_code, 400)
        self.assertEqual(self.usb.writes, [])
        reply = self.client.post("/api/hand/pose", json={"angles": angles, "duration_ms": 2000}).json()
        self.assertTrue(reply["ok"])
        self.assertEqual(len(self.usb.writes), 2)  # Identity + one atomic pose.
        self.assertIn(b"HAND FRAME 2000", self.usb.writes[-1])

    def test_firmware_disarm_error_is_visible_to_operator(self):
        self.usb.error = True
        reply = self.client.post("/api/hand/move", json={"hand": "R", "servo": 1, "angle": 95}).json()
        self.assertFalse(reply["ok"])
        self.assertIn("NOT_ARMED", reply["response"])

    def test_downloaded_firmware_is_a_complete_standalone_sketch(self):
        code = server._firmware_canonical_code("hand")
        self.assertNotIn('#include "hand_config.h"', code)
        self.assertNotIn('#include "hand_core.h"', code)
        self.assertIn("class Controller", code)
        self.assertIn("WATCHDOG_MS = 2000", code)

    def test_server_supplies_heartbeat_and_stops_hand_on_shutdown(self):
        with patch.object(server, "init_hospital_robot_db"), patch.object(server, "load_registered_faces"):
            with TestClient(server.app) as client:
                self.assertTrue(client.post("/api/hand/command", json={"command": "HAND ARM"}).json()["ok"])
                deadline = time.monotonic() + 2
                while not any(write.endswith(b"HAND STATUS\n") for write in self.usb.writes):
                    self.assertLess(time.monotonic(), deadline)
                    time.sleep(.02)
            self.assertTrue(self.usb.writes[-1].endswith(b"HAND STOP\n"))


if __name__ == "__main__": unittest.main()
