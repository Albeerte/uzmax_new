"""Direct USB hand controller. Stop RoboMed before opening the same port here."""
import argparse
import json
from pathlib import Path
import sys
import threading
import time

import serial
from serial.tools.list_ports import comports

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "uzmax_server"))
from agent.hand_serial import HandLink, HandProtocolError


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--port", help="/dev/serial/by-id/... or /dev/ttyUSB0")
    parser.add_argument("--command", help="one command; movement requires ARM in interactive mode")
    args = parser.parse_args()
    if args.list:
        for port in comports():
            print(port.device, port.description, port.serial_number or "")
        return
    if not args.port:
        parser.error("Select --port (list devices with --list)")
    port = serial.Serial(port=None, baudrate=115200, timeout=.05, write_timeout=1, exclusive=True)
    port.dtr = False
    port.rts = False
    port.port = args.port
    stop = threading.Event()
    link = None
    worker = None
    try:
        port.open()
        time.sleep(2)  # Some USB UART boards reset when a port opens.
        link = HandLink(port)
        print(link.exchange("PING"))
        print(link.exchange("HAND STATUS"))
        if args.command:
            print(link.exchange(args.command))
            return
        def heartbeat():
            while not stop.wait(.4):
                try:
                    link.heartbeat()
                except (OSError, ValueError, HandProtocolError) as exc:
                    print(f"\nUSB heartbeat stopped: {exc}", file=sys.stderr)
                    return
        worker = threading.Thread(target=heartbeat, daemon=True)
        worker.start()
        print("Use HAND ARM, R 1 95, HAND HOME R, HAND STOP, HAND DISARM, HAND STATUS.")
        print("Initial physical angles are unknown. Test unloaded; SEED can set the software estimate.")
        print("Type exit to stop. STOP holds commanded angles; DISARM releases support.")
        while True:
            command = input("HAND> ").strip()
            if command.lower() in {"exit", "quit"}:
                break
            if not command:
                continue
            try:
                reply = link.exchange(command)
                if reply.startswith("STATUS:"):
                    print(json.dumps(link.status, indent=2))
                else:
                    print(reply)
            except (OSError, ValueError, HandProtocolError) as exc:
                print(exc, file=sys.stderr)
    except (KeyboardInterrupt, EOFError):
        pass
    except (OSError, ValueError, HandProtocolError) as exc:
        print(exc, file=sys.stderr)
        return 1
    finally:
        stop.set()
        if worker:
            worker.join(timeout=2)
        if link and port.is_open:
            try:
                link.exchange("HAND STOP")
            except (OSError, ValueError, HandProtocolError):
                pass
        port.close()


if __name__ == "__main__":
    raise SystemExit(main() or 0)
