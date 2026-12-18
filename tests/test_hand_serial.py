import json
from pathlib import Path
import sys
import threading
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "uzmax_server"))
from agent.hand_serial import HandLink, HandProtocolError


class FakeUSB:
    is_open = True
    def __init__(self):
        self.pending = bytearray()
        self.writes = []
        self.silent = False
        self.error = False
        self.state = "DISARMED"
    @property
    def in_waiting(self):
        return len(self.pending)
    def read(self, amount):
        result = bytes(self.pending[:amount]); del self.pending[:amount]
        return result
    def write(self, data):
        self.writes.append(data)
        prefix, command = data.decode().strip().split(" ", 1)
        if self.silent:
            self.pending.extend(b"@999999 OK:ARM\n")
            return
        if command == "PING":
            reply = "DEVICE:HAND;PROTO=2;FW=2.0.0"
        elif self.error:
            reply = "ERR:NOT_ARMED"
        elif command == "HAND STATUS":
            reply = "STATUS:" + json.dumps({"protocol": 2, "state": self.state, "joints": [{}] * 12})
        elif command == "HAND ARM":
            self.state = "ARMED"; reply = "OK:ARM"
        elif command == "HAND STOP":
            self.state = "STOPPED"; reply = "OK:STOP"
        else:
            reply = "OK:MOVE duration_ms=1200"
        self.pending.extend(b"DEVICE:HAND;PROTO=2\n@999999 OK:ARM\n")
        self.pending.extend((prefix + " " + reply + "\n").encode())


class HandSerialTests(unittest.TestCase):
    def test_only_matching_tag_acknowledges_the_command(self):
        usb = FakeUSB(); link = HandLink(usb, timeout=.03)
        self.assertEqual(link.exchange("HAND ARM"), "OK:ARM")
        self.assertTrue(link.armed)
        self.assertEqual(len(usb.writes), 2)
        link.exchange("HAND STOP")
        self.assertFalse(link.armed)

    def test_timeout_never_replays_a_movement_or_accepts_a_stale_ack(self):
        usb = FakeUSB(); link = HandLink(usb, timeout=.01)
        link.exchange("HAND ARM"); usb.silent = True
        with self.assertRaises(HandProtocolError): link.exchange("R 1 100")
        self.assertFalse(link.armed)
        self.assertEqual(sum(b"R 1 100" in write for write in usb.writes), 1)

    def test_firmware_error_is_not_reported_as_success(self):
        usb = FakeUSB(); link = HandLink(usb)
        link.exchange("PING"); usb.error = True
        with self.assertRaisesRegex(HandProtocolError, "NOT_ARMED"): link.exchange("R 1 100")

    def test_heartbeat_never_arms_or_sends_motion(self):
        usb = FakeUSB(); link = HandLink(usb)
        self.assertIsNone(link.heartbeat()); self.assertEqual(usb.writes, [])
        link.exchange("HAND ARM"); usb.state = "ESTOP"
        link.heartbeat(); self.assertFalse(link.armed)
        self.assertTrue(usb.writes[-1].endswith(b"HAND STATUS\n"))

    def test_concurrent_writers_have_distinct_ordered_requests(self):
        usb = FakeUSB(); link = HandLink(usb)
        errors = []
        def send():
            try: link.exchange("HAND STATUS")
            except Exception as exc: errors.append(exc)
        threads = [threading.Thread(target=send) for _ in range(12)]
        for thread in threads: thread.start()
        for thread in threads: thread.join()
        tags = [write.split(b" ")[0] for write in usb.writes]
        self.assertEqual(len(tags), len(set(tags)))
        self.assertEqual(len(tags), 13)
        self.assertEqual(errors, [])

    def test_command_cannot_inject_newlines_or_request_ids(self):
        link = HandLink(FakeUSB())
        for command in ["HAND ARM\nR 1 120", "@42 HAND ARM", "HAND\0 ARM", "x" * 180]:
            with self.assertRaises(ValueError): link.exchange(command)

    def test_wrong_ack_kind_cannot_confirm_arm(self):
        usb = FakeUSB(); link = HandLink(usb)
        link.exchange("PING")
        original = usb.write
        def wrong(data):
            original(data)
            usb.pending = usb.pending.replace(b"OK:ARM", b"OK:MOVE duration_ms=1200")
        usb.write = wrong
        with self.assertRaisesRegex(HandProtocolError, "does not match"):
            link.exchange("HAND ARM")
        self.assertFalse(link.armed)


if __name__ == "__main__": unittest.main()
