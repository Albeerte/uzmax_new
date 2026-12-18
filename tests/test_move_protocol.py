from pathlib import Path
import os
import sys
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "uzmax_server"))
original_cwd = Path.cwd()
import main as server
os.chdir(original_cwd)


class SerialReply:
    is_open = True

    def __init__(self, reply):
        self.reply = reply
        self.pending = b""
        self.writes = []

    @property
    def in_waiting(self):
        return len(self.pending)

    def readline(self):
        line, _, self.pending = self.pending.partition(b"\n")
        return line + b"\n"

    def write(self, data):
        self.writes.append(data)
        self.pending = self.reply.encode("utf-8") + b"\n"


class MoveProtocolTests(unittest.TestCase):
    def send(self, command, reply):
        fake = SerialReply(reply)
        device = {"ser": fake, "port": "TEST", "lock": threading.Lock()}
        with patch.dict(server._devices, {"move": device}):
            result = server._serial_send_move(command)
        self.assertEqual(fake.writes, [(command + "\n").encode("utf-8")])
        return result

    def test_auto_requires_explicit_acknowledgement(self):
        self.assertTrue(self.send("MOVE AUTO", "OK:AUTO")[0])
        self.assertFalse(self.send("MOVE AUTO", "ERR:SENSOR_NOT_READY_OR_BLOCKED")[0])
        self.assertFalse(self.send("MOVE AUTO", "DEVICE:MOVE")[0])

    def test_status_telemetry_and_emergency_stop(self):
        text = "STATUS:VERSION=5;DISTANCE_MM=900;VALID=1;READY=1;AUTO=0;MOVING=0;REASON=IDLE"
        self.assertEqual(self.send("MOVE STATUS", text), (True, text))
        self.assertTrue(self.send("MOVE ESTOP", "OK:STOP")[0])

    def test_legacy_commands_and_new_normalization(self):
        self.assertTrue(self.send("MOVE FWD", "OK:MOVE_FWD")[0])
        self.assertTrue(self.send("MOVE SPEED 25", "OK:SPEED 25")[0])
        for command in ["MOVE AUTO", "MOVE STATUS", "MOVE ESTOP"]:
            self.assertEqual(server._normalize_move_command(command.lower()), command)
        self.assertEqual(server._normalize_move_command("w"), "MOVE FWD")


if __name__ == "__main__":
    unittest.main()
