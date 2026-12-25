"""Pi startup provisioning and kiosk readiness without touching host services."""
import contextlib
import importlib.util
import io
import os
from pathlib import Path, PurePosixPath
import shlex
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location("cloud_" + name, ROOT / "deploy/cloud" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


startup = load("autostart")
kiosk = load("kiosk")


class AutostartTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.root = self.folder / "robot with spaces"
        self.home = self.folder / "home"
        self.home.mkdir()
        self.python = self.root / ".venv/bin/python"
        self.python.parent.mkdir(parents=True)
        self.python.touch()

    def test_labwc_inherits_system_panel_and_is_idempotent(self):
        defaults = self.folder / "system-autostart"
        original = "#!/bin/sh\n# desktop defaults\nwf-panel-pi &\n"
        defaults.write_text(original)
        startup.install_desktop(self.root, self.home, defaults)
        local = self.home / ".config/labwc/autostart"
        first = local.read_text()
        self.assertTrue(first.startswith(original))
        self.assertEqual(first.count(startup.BEGIN), 1)
        command = first.split(startup.BEGIN + "\n")[1].splitlines()[0]
        argv = shlex.split(command)
        self.assertEqual(argv[:2], startup.kiosk_argv(self.root))
        startup.install_desktop(self.root, self.home, defaults)
        self.assertEqual(local.read_text(), first)
        self.assertEqual(list(local.parent.glob("*.robomed-backup-*")), [])

    def test_update_retains_custom_startup_and_disable_only_removes_our_entry(self):
        local = self.home / ".config/labwc/autostart"
        local.parent.mkdir(parents=True)
        original = "#!/bin/sh\nmy-panel &\n"
        local.write_text(original)
        startup.install_desktop(self.root, self.home)
        local.write_text(local.read_text() + "custom-command &\n")
        startup.disable_desktop(self.home)
        self.assertEqual(local.read_text(), original + "custom-command &\n")
        self.assertTrue(list(local.parent.glob("*.robomed-backup-*")))
        entry = self.home / ".config/autostart/robomed-cloud.desktop"
        self.assertIn("Hidden=true", entry.read_text())

    def test_malformed_marker_is_not_silently_erased(self):
        with self.assertRaisesRegex(ValueError, "Unclosed"):
            startup.managed_block("panel &\n" + startup.BEGIN + "\ncustom &\n")

    def test_installed_unit_runs_as_user_with_private_data_and_restart(self):
        text = startup.service_text(PurePosixPath('/home/robot/100% $data "x"'), "robot", PurePosixPath("/home/robot"))
        self.assertIn("User=robot\n", text)
        self.assertIn("Restart=always\n", text)
        self.assertIn("WantedBy=multi-user.target", text)
        self.assertIn("UMask=0077", text)
        self.assertIn('WorkingDirectory=/home/robot/100%% $data "x"\n', text)
        execution = next(line for line in text.splitlines() if line.startswith("ExecStart="))
        self.assertIn("100%% $$data", execution)
        self.assertIn("--port", execution)
        self.assertNotIn("API_KEY", text)
        self.assertNotIn("EnvironmentFile", text)

    def test_desktop_entry_has_literal_percent_and_preserves_spaces(self):
        text = startup.desktop_text(PurePosixPath("/home/pi/100% robot"))
        self.assertIn('Exec="/home/pi/100%% robot/.venv/bin/python" ', text)
        self.assertIn("Terminal=false", text)
        for value in ("line\nbreak", "nul\0path"):
            with self.assertRaises(ValueError):
                startup.desktop_quote(value)

    def provision(self, busy=False, autologin=True):
        calls = []
        units = []

        def execute(*args, check=True):
            calls.append(args)
            if args[:2] == ("sudo", "install"):
                units.append(Path(args[-2]).read_text())
            return SimpleNamespace(returncode=0)

        with patch.object(startup, "UNIT_PATH", self.folder / "service"), \
                patch.object(startup.shutil, "which", return_value="/usr/bin/tool"), \
                patch.object(startup, "desktop_available", return_value=True), \
                patch.object(startup, "active", return_value=False), \
                patch.object(startup, "port_busy", return_value=busy), \
                patch.object(startup, "command", side_effect=execute), contextlib.redirect_stdout(io.StringIO()):
            startup.install(self.root, self.home, "robot", autologin)
        return calls, units

    def test_install_verifies_before_enabling_and_does_not_put_keys_in_unit(self):
        old = self.home / ".config/systemd/user/robomed-offline.service"
        old.parent.mkdir(parents=True)
        old.write_text("old local voice unit")
        calls, units = self.provision()
        self.assertIn("--check", calls[0])
        verify = next(i for i, call in enumerate(calls) if call[:2] == ("sudo", "systemd-analyze"))
        install = next(i for i, call in enumerate(calls) if call[:2] == ("sudo", "install"))
        self.assertLess(verify, install)
        self.assertIn(("systemctl", "--user", "disable", "--now", "robomed-offline.service"), calls)
        self.assertIn(("sudo", "raspi-config", "nonint", "do_boot_behaviour", "B4"), calls)
        self.assertEqual(calls[-1], ("sudo", "systemctl", "restart", "robomed-cloud.service"))
        self.assertIn("User=robot", units[0])

    def test_busy_port_leaves_desktop_and_admin_state_untouched(self):
        with self.assertRaisesRegex(RuntimeError, "Port 1324"):
            self.provision(busy=True)
        self.assertFalse((self.home / ".config").exists())

    def test_plain_install_does_not_enable_desktop_autologin(self):
        calls, _ = self.provision(autologin=False)
        self.assertFalse(any("raspi-config" in call for call in calls))


class KioskTests(unittest.TestCase):
    def test_ready_check_rejects_html_and_bypasses_proxies(self):
        for data, expected in [(b'{"status":"ok"}', True), (b'{"status":"loading"}', False),
                               (b"<html>not ready</html>", False), (b"[]", False)]:
            reply = Mock(status=200)
            reply.read.return_value = data
            opener = Mock()
            opener.open.return_value.__enter__ = Mock(return_value=reply)
            opener.open.return_value.__exit__ = Mock(return_value=False)
            with patch.object(kiosk.urllib.request, "build_opener", return_value=opener) as build:
                self.assertEqual(kiosk.healthy(), expected)
                self.assertEqual(build.call_args.args[0].proxies, {})
                self.assertEqual(opener.open.call_args.args[0], "http://127.0.0.1:1324/health")

    def test_slow_start_waits_and_a_real_timeout_is_reported(self):
        with patch.object(kiosk, "healthy", side_effect=[False, False, True]), \
                patch.object(kiosk.time, "sleep") as sleep:
            self.assertTrue(kiosk.wait_for_server())
            self.assertEqual(sleep.call_count, 2)
        with patch.object(kiosk, "healthy", return_value=False), \
                patch.object(kiosk.time, "monotonic", side_effect=[0, 11]), \
                patch.object(kiosk.time, "sleep") as sleep:
            self.assertFalse(kiosk.wait_for_server(timeout=10))
            sleep.assert_not_called()

    def test_browser_uses_kiosk_and_a_dedicated_persistent_profile(self):
        argv = kiosk.browser_argv("chromium", PurePosixPath("/home/robot"))
        self.assertIn("--kiosk", argv)
        self.assertIn("--user-data-dir=/home/robot/.config/robomed-cloud-chromium", argv)
        self.assertEqual(argv[-1], "http://127.0.0.1:1324/")
        self.assertNotIn("--incognito", argv)
        # A locked desktop keyring must not open its password dialog over the robot screen.
        self.assertIn("--password-store=basic", argv)
        self.assertFalse(any("fake" in p or "no-sandbox" in p or "disable-web-security" in p for p in argv))

    def execute_kiosk(self, *, duplicate=False, ready=True, exits=(0,)):
        lock_api = SimpleNamespace(LOCK_EX=2, LOCK_NB=4, flock=Mock())
        if duplicate:
            lock_api.flock.side_effect = BlockingIOError
        with tempfile.TemporaryDirectory() as folder, \
                patch.dict(sys.modules, {"fcntl": lock_api}), \
                patch.dict(kiosk.os.environ, {"WAYLAND_DISPLAY": "wayland-0"}), \
                patch.object(kiosk.shutil, "which", return_value="chromium"), \
                patch.object(kiosk, "wait_for_server", return_value=ready) as wait, \
                patch.object(kiosk.time, "sleep"), \
                patch.object(kiosk.subprocess, "run", side_effect=[SimpleNamespace(returncode=c) for c in exits]) as browser, \
                contextlib.redirect_stdout(io.StringIO()):
            result = kiosk.run(Path(folder), 10)
            return result, wait.call_count, browser.call_count

    def test_two_autostart_entries_do_not_open_two_windows(self):
        self.assertEqual(self.execute_kiosk(duplicate=True), (0, 0, 0))

    def test_alt_f4_normal_exit_stays_closed(self):
        self.assertEqual(self.execute_kiosk(), (0, 1, 1))

    def test_crash_retries_after_readiness(self):
        self.assertEqual(self.execute_kiosk(exits=(1, 0)), (0, 2, 2))

    def test_browser_never_opens_when_readiness_times_out(self):
        with self.assertRaisesRegex(RuntimeError, "Server did not become ready"):
            self.execute_kiosk(ready=False)


@unittest.skipUnless(sys.platform == "linux", "Requires native Linux startup tools and file locks")
class LinuxStartupTests(unittest.TestCase):
    def test_actual_file_lock_blocks_a_second_launcher_process(self):
        import fcntl

        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            lock_path = home / ".cache/robomed-cloud/kiosk.lock"
            lock_path.parent.mkdir(parents=True)
            binary = home / "bin/chromium"
            binary.parent.mkdir()
            binary.write_text("#!/bin/sh\nexit 99\n")
            binary.chmod(0o755)
            env = dict(os.environ, HOME=str(home), WAYLAND_DISPLAY="test-wayland",
                       PATH=str(binary.parent) + os.pathsep + os.environ.get("PATH", ""))
            with lock_path.open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                reply = subprocess.run([sys.executable, str(ROOT / "deploy/cloud/kiosk.py"),
                                        "--wait-seconds", "1"], env=env, capture_output=True,
                                       text=True, timeout=10)
            self.assertEqual(reply.returncode, 0, reply.stderr)
            self.assertIn("already running", reply.stdout)

    def test_native_parsers_accept_generated_unit_and_desktop_entry(self):
        if not shutil.which("systemd-analyze") or not shutil.which("desktop-file-validate"):
            self.skipTest("Install systemd and desktop-file-utils for native validation")
        import pwd

        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            root = home / '100% $data "quoted" robot'
            python = root / ".venv/bin/python"
            python.parent.mkdir(parents=True)
            python.write_text("#!/bin/sh\nexit 0\n")
            python.chmod(0o755)
            unit = home / "robomed-cloud.service"
            unit.write_text(startup.service_text(root, pwd.getpwuid(os.getuid()).pw_name, home))
            desktop = home / "robomed-cloud.desktop"
            desktop.write_text(startup.desktop_text(root))
            failures = []
            for argv in (["systemd-analyze", "verify", str(unit)], ["desktop-file-validate", str(desktop)]):
                reply = subprocess.run(argv, capture_output=True, text=True, timeout=20)
                if reply.returncode:
                    failures.append(argv[0] + ": " + reply.stdout + reply.stderr)
            self.assertEqual(failures, [])


if __name__ == "__main__":
    unittest.main()
