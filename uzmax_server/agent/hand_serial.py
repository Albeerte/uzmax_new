"""RoboMed HAND v2 USB protocol. One writer, tagged ACKs, no motion replay."""
import json
import secrets
import threading
import time


class HandProtocolError(RuntimeError):
    pass


class HandLink:
    def __init__(self, serial_port, lock=None, timeout=1.0):
        self.serial = serial_port
        self.lock = lock or threading.Lock()
        self.timeout = timeout
        # A newly opened client must not reuse IDs left in a USB receive buffer.
        self.sequence = secrets.randbelow(900000000) + 10000000
        self.verified = False
        self.armed = False
        self.status = None
        self.pending = bytearray()

    def _request(self, command):
        self.sequence = self.sequence % 999999999 + 1
        prefix = f"@{self.sequence} "
        self.serial.write((prefix + command + "\n").encode("ascii"))
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            if not self.serial.is_open:
                raise HandProtocolError("HAND USB connection closed")
            amount = min(max(self.serial.in_waiting, 1), 4096)
            self.pending.extend(self.serial.read(amount))
            if len(self.pending) > 8192:
                self.pending.clear()
                raise HandProtocolError("HAND reply exceeds the protocol limit")
            while b"\n" in self.pending:
                line, _, rest = self.pending.partition(b"\n")
                self.pending = bytearray(rest)
                text = line.decode("ascii", errors="replace").strip()
                if not text.startswith(prefix):
                    continue  # Boot messages and old ACKs cannot confirm this request.
                reply = text[len(prefix):]
                if reply.startswith("ERR:"):
                    raise HandProtocolError(reply)
                if not reply.startswith(("OK:", "DEVICE:HAND", "STATUS:")):
                    raise HandProtocolError("Unexpected HAND reply")
                return reply
            time.sleep(0.002)
        raise HandProtocolError("HAND ACK timeout. Check cable, firmware v2 and power; command was not retried.")

    def exchange(self, command):
        command = command.strip().upper()
        if not command or len(command) > 175 or any(ord(c) < 32 or ord(c) > 126 for c in command) or command.startswith("@"):
            raise ValueError("Send one ASCII HAND command per request")
        with self.lock:
            try:
                if not self.verified:
                    identity = self._request("PING")
                    if not identity.startswith("DEVICE:HAND;") or "PROTO=2" not in identity:
                        raise HandProtocolError("Install RoboMed HAND v2 firmware first")
                    self.verified = True
                reply = self._request(command)
                words = command.split()
                verb = words[1] if words[0] == "HAND" and len(words) > 1 else words[0]
                expected = {"PING": "DEVICE:HAND;", "STATUS": "STATUS:", "ARM": "OK:ARM",
                    "STOP": "OK:STOP", "ESTOP": "OK:ESTOP", "DISARM": "OK:DISARM",
                    "HB": "OK:HB", "SPEED": "OK:SPEED ", "HOME": "OK:MOVE ",
                    "FRAME": "OK:MOVE ", "R": "OK:MOVE ", "L": "OK:MOVE ",
                    "SEED": "OK:SEED", "HELP": "OK:HELP "}.get(verb)
                if not expected or not reply.startswith(expected):
                    raise HandProtocolError("HAND reply does not match the command")
                if reply.startswith("STATUS:"):
                    status = json.loads(reply[len("STATUS:"):])
                    if status.get("protocol") != 2 or not isinstance(status.get("joints"), list) or len(status["joints"]) != 12:
                        raise HandProtocolError("Invalid HAND status")
                    self.status = status
                    self.armed = status.get("state") == "ARMED"
                elif reply == "OK:ARM":
                    self.armed = True
                elif reply in {"OK:STOP", "OK:ESTOP", "OK:DISARM"}:
                    self.armed = False
                return reply
            except Exception:
                # The ESP32 watchdog stops an uncertain motion independently.
                self.armed = False
                self.verified = False
                raise

    def heartbeat(self):
        if self.armed:
            return self.exchange("HAND STATUS")
        return None
