"""Open the local RoboMed kiosk after readiness, once per desktop session."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import urllib.error
import urllib.request

URL = "http://127.0.0.1:1324/"


def healthy():
    # Local readiness should never be sent through an environment HTTP proxy.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(URL + "health", timeout=2) as response:
            return response.status == 200 and json.loads(response.read(4096)).get("status") == "ok"
    except (OSError, ValueError, AttributeError, urllib.error.URLError):
        return False


def wait_for_server(timeout=0):
    started = time.monotonic()
    while not healthy():
        if timeout and time.monotonic() - started >= timeout:
            return False
        time.sleep(2)
    return True


def browser_argv(browser, home):
    return [browser, "--user-data-dir=" + str(home / ".config/robomed-cloud-chromium"),
            "--kiosk", "--start-fullscreen", "--no-first-run", "--no-default-browser-check",
            "--autoplay-policy=no-user-gesture-required",
            # Desktop autologin leaves the keyring locked; its password dialog would cover the robot.
            "--password-store=basic", URL]


def run(home, timeout=0):
    import fcntl

    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        raise RuntimeError("No graphical desktop session; log into Raspberry Pi OS Desktop first")
    browser = shutil.which("chromium") or shutil.which("chromium-browser")
    if not browser:
        raise RuntimeError("Chromium missing: sudo apt install chromium")
    lock_path = home / ".cache/robomed-cloud/kiosk.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("RoboMed kiosk is already running.", flush=True)
            return 0
        print("Waiting for " + URL + "health", flush=True)
        if not wait_for_server(timeout):
            raise RuntimeError("Server did not become ready; journalctl -u robomed-cloud -f")
        print("Opening RoboMed fullscreen.", flush=True)
        # Keep the parent and lock alive while Chromium owns the dedicated profile.
        # Normal Alt+F4 is respected; crashes are retried after server readiness.
        while True:
            code = subprocess.run(browser_argv(browser, home), check=False).returncode
            if code == 0:
                return 0
            print("Chromium exited unexpectedly; retrying in five seconds.", flush=True)
            time.sleep(5)
            if not wait_for_server(timeout):
                raise RuntimeError("Server is not ready after browser restart")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wait-seconds", type=int, default=0,
                        help="Readiness timeout; 0 waits until the server is ready")
    args = parser.parse_args()
    if args.wait_seconds < 0:
        parser.error("--wait-seconds must be nonnegative")
    try:
        raise SystemExit(run(Path.home(), args.wait_seconds))
    except (OSError, RuntimeError) as exc:
        parser.exit(1, "RoboMed kiosk: " + str(exc) + "\n")


if __name__ == "__main__":
    main()
