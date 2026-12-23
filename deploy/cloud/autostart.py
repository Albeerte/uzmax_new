"""Install the API server at boot and its kiosk in the Pi desktop session."""
import argparse
from datetime import datetime
import os
from pathlib import Path
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
UNIT = "robomed-cloud.service"
UNIT_PATH = Path("/etc/systemd/system") / UNIT
BEGIN = "# BEGIN ROBOMED CLOUD KIOSK"
END = "# END ROBOMED CLOUD KIOSK"


def systemd_quote(value, command=False):
    value = str(value)
    if any(c in value for c in "\r\n\0"):
        raise ValueError("Newlines are not supported in installation paths")
    value = value.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%")
    if command:
        value = value.replace("$", "$$")
    return '"' + value + '"'


def desktop_quote(value):
    # Desktop Entry string unescaping happens before Exec argument unescaping.
    value = str(value)
    if any(c in value for c in "\r\n\0"):
        raise ValueError("Newlines are not supported in installation paths")
    value = value.replace("\\", "\\\\\\\\")
    for c in ('"', "`", "$"):
        value = value.replace(c, "\\\\" + c)
    return '"' + value.replace("%", "%%") + '"'


def service_text(root, user, home):
    # WorkingDirectory is a single path value, not an Exec-style argument list.
    # Surrounding quotes would become literal path characters in systemd.
    directory = str(root)
    if any(c in directory for c in "\r\n\0"):
        raise ValueError("Newlines are not supported in installation paths")
    directory = directory.replace("%", "%%")
    # systemd restricts characters in the executable name more than in its
    # arguments. Use the fixed system shell and pass the repository launcher
    # as an argument, so spaces/quotes/dollar signs in the checkout stay literal.
    command = " ".join(systemd_quote(p, command=True) for p in (
        "/bin/bash", root / "START_RPI5_CLOUD.sh", "--port", "1324"))
    return (
        "# Managed by RoboMed deploy/cloud/autostart.py\n"
        "[Unit]\nDescription=RoboMed API voice server\n"
        "Wants=network-online.target\nAfter=network-online.target\nStartLimitIntervalSec=0\n"
        "\n[Service]\nType=simple\nUser=" + user + "\n"
        "WorkingDirectory=" + directory + "\n"
        "Environment=" + systemd_quote("HOME=" + str(home)) + "\n"
        "Environment=PYTHONUNBUFFERED=1\nUMask=0077\nExecStart=" + command + "\n"
        "Restart=always\nRestartSec=5\nTimeoutStopSec=30\nKillMode=control-group\n"
        "\n[Install]\nWantedBy=multi-user.target\n"
    )


def kiosk_argv(root):
    return [str(root / ".venv/bin/python"), str(root / "deploy/cloud/kiosk.py")]


def desktop_text(root):
    return (
        "[Desktop Entry]\nType=Application\nName=RoboMed fullscreen\n"
        "Comment=Open the local RoboMed kiosk after the server is ready\n"
        "Exec=" + " ".join(desktop_quote(p) for p in kiosk_argv(root)) + "\n"
        "Terminal=false\nX-GNOME-Autostart-enabled=true\n"
    )


def managed_block(text, command=None):
    """Change only our block, retaining unrelated compositor startup commands."""
    lines = text.splitlines(keepends=True)
    result, inside = [], False
    for line in lines:
        if line.rstrip("\r\n") == BEGIN:
            if inside:
                raise ValueError("Duplicate RoboMed begin marker")
            inside = True
        elif line.rstrip("\r\n") == END:
            if not inside:
                raise ValueError("Unmatched RoboMed end marker")
            inside = False
        elif not inside:
            result.append(line)
    if inside:
        raise ValueError("Unclosed RoboMed block; restore the autostart backup first")
    output = "".join(result)
    if command is not None:
        if output and not output.endswith("\n"):
            output += "\n"
        output += BEGIN + "\n" + command + "\n" + END + "\n"
    return output


def write_backed_up(path, text):
    if path.exists():
        if path.read_text(encoding="utf-8") == text:
            return
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        shutil.copy2(path, path.with_name(path.name + ".robomed-backup-" + stamp))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def install_desktop(root, home, system_autostart=Path("/etc/xdg/labwc/autostart")):
    log_dir = root / ".runtime/cloud"
    log_dir.mkdir(parents=True, exist_ok=True)
    local = home / ".config/labwc/autostart"
    source = local if local.exists() else system_autostart
    existing = source.read_text(encoding="utf-8") if source.exists() else "#!/bin/sh\n"
    command = shlex.join(kiosk_argv(root)) + " >> " + shlex.quote(str(log_dir / "kiosk.log")) + " 2>&1 &"
    write_backed_up(local, managed_block(existing, command))
    local.chmod(local.stat().st_mode | 0o100)
    # X11/LXDE and other sessions supporting XDG autostart. A shared lock prevents
    # two Chromium launches when a desktop processes both entry points.
    write_backed_up(home / ".config/autostart/robomed-cloud.desktop", desktop_text(root))


def disable_desktop(home):
    local = home / ".config/labwc/autostart"
    if local.exists():
        write_backed_up(local, managed_block(local.read_text(encoding="utf-8")))
    entry = home / ".config/autostart/robomed-cloud.desktop"
    if entry.exists():
        write_backed_up(entry, "[Desktop Entry]\nType=Application\nName=RoboMed fullscreen\nHidden=true\n")


def command(*args, check=True):
    return subprocess.run(list(args), check=check)


def active():
    return command("systemctl", "is-active", "--quiet", UNIT, check=False).returncode == 0


def port_busy():
    try:
        with socket.create_connection(("127.0.0.1", 1324), timeout=1):
            return True
    except OSError:
        return False


def desktop_available():
    return Path("/etc/init.d/lightdm").exists()


def install(root, home, user, autologin=False):
    if not (root / ".venv/bin/python").is_file():
        raise RuntimeError("Run bash INSTALL_RPI5_CLOUD.sh first")
    if not (shutil.which("chromium") or shutil.which("chromium-browser")):
        raise RuntimeError("Chromium missing: sudo apt install chromium")
    if autologin and not shutil.which("raspi-config"):
        raise RuntimeError("Desktop autologin requires Raspberry Pi OS with raspi-config")
    if not desktop_available():
        raise RuntimeError("Raspberry Pi OS Desktop is required; Lite has no graphical login")
    if UNIT_PATH.exists():
        old = UNIT_PATH.read_text(encoding="utf-8")
        if not old.startswith("# Managed by RoboMed ") or "\nUser=" + user + "\n" not in old:
            raise RuntimeError("An unmanaged or another user's robomed-cloud.service already exists")
    command(str(root / ".venv/bin/python"), str(root / "deploy/cloud/run.py"), "--check")
    if not active() and port_busy():
        raise RuntimeError("Port 1324 is occupied. Stop the old terminal with Ctrl+C, or run "
                           "bash deploy/offline/service.sh stop, then retry")
    # Fail before changing session files if there is no administrative access.
    command("sudo", "-v")
    text = service_text(root, user, home)
    with tempfile.TemporaryDirectory(prefix="robomed-autostart-") as folder:
        unit = Path(folder) / UNIT
        unit.write_text(text, encoding="utf-8", newline="\n")
        command("sudo", "systemd-analyze", "verify", str(unit))
        command("sudo", "install", "-m", "0644", str(unit), str(UNIT_PATH))
    install_desktop(root, home)
    # Only disable the previous RoboMed offline unit belonging to this user.
    old_unit = home / ".config/systemd/user/robomed-offline.service"
    if old_unit.exists():
        command("systemctl", "--user", "disable", "--now", "robomed-offline.service")
    if autologin:
        command("sudo", "raspi-config", "nonint", "do_boot_behaviour", "B4")
    command("sudo", "systemctl", "daemon-reload")
    command("sudo", "systemctl", "enable", UNIT)
    command("sudo", "systemctl", "restart", UNIT)
    print("Ready: RoboMed starts at boot; Chromium opens in kiosk mode at desktop login.")
    print("Reboot: sudo reboot")
    print("Server log: journalctl -u robomed-cloud -f")
    print("Browser log: " + str(root / ".runtime/cloud/kiosk.log"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("install", "disable", "status"))
    parser.add_argument("--desktop-autologin", action="store_true",
                        help="Enable Raspberry Pi OS desktop auto login for this user")
    args = parser.parse_args()
    if sys.platform != "linux" or os.geteuid() == 0:
        parser.error("Run on the Pi as its normal desktop user, without sudo")
    import pwd

    user = pwd.getpwuid(os.getuid()).pw_name
    if args.desktop_autologin and args.action != "install":
        parser.error("--desktop-autologin is only valid with install")
    try:
        if args.action == "install":
            install(ROOT, Path.home(), user, args.desktop_autologin)
        elif args.action == "disable":
            command("sudo", "systemctl", "disable", "--now", UNIT)
            disable_desktop(Path.home())
            print("Autostart disabled. Close the current kiosk with Alt+F4.")
            print("Desktop auto login is unchanged; change it separately in raspi-config if needed.")
        else:
            raise SystemExit(command("systemctl", "status", "--no-pager", UNIT, check=False).returncode)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        parser.exit(1, "RoboMed autostart: " + str(exc) + "\n")


if __name__ == "__main__":
    main()
