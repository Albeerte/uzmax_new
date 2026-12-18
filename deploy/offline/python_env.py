"""Create a supported project interpreter without replacing the OS Python."""
import argparse
from datetime import datetime
import os
from pathlib import Path
import subprocess
import sys

UV_VERSION = "0.9.21"


def run(command, *, env=None, capture=False):
    result = subprocess.run(command, check=True, env=env, text=True,
                            stdout=subprocess.PIPE if capture else sys.stderr, stderr=sys.stderr)
    return result.stdout.strip() if capture else None


def compatible(python):
    try:
        return subprocess.run([str(python), "-I", "-c",
            "import sys; raise SystemExit(not ((3,10) <= sys.version_info[:2] <= (3,12)))"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def install_managed_python(root, system_python):
    bootstrap = root / ".runtime/python-bootstrap"
    bootstrap.parent.mkdir(parents=True, exist_ok=True)
    run([str(system_python), "-m", "venv", str(bootstrap)])
    uv = bootstrap / "bin/uv"
    run([str(bootstrap / "bin/python"), "-m", "pip", "install", "--disable-pip-version-check",
         "--index-url", "https://pypi.org/simple", "uv==" + UV_VERSION])
    env = dict(os.environ, UV_PYTHON_INSTALL_DIR=str(root / ".runtime/python"),
               UV_PYTHON_BIN_DIR=str(root / ".runtime/python-bin"),
               UV_CACHE_DIR=str(root / ".runtime/uv-cache"))
    print("System Python is outside 3.10-3.12. Preparing private CPython 3.11 for RoboMed.", file=sys.stderr)
    run([str(uv), "python", "install", "--no-config", "3.11"], env=env)
    path = run([str(uv), "python", "find", "--no-config", "--managed-python", "3.11"], env=env, capture=True)
    selected = Path(path)
    if not compatible(selected):
        raise RuntimeError("Downloaded Python 3.11 could not start")
    return selected


def ensure_environment(root, profile, system_python=None):
    root = Path(root).resolve()
    environment = root / ".venv"
    executable = environment / "bin/python"
    if compatible(executable):
        print("Using existing supported RoboMed environment", file=sys.stderr)
        return executable
    system_python = str(system_python or sys.executable)
    system_supported = compatible(system_python)
    if system_supported:
        selected = system_python
    elif profile == "rpi5-ai-hat":
        selected = str(install_managed_python(root, system_python))
    else:
        raise RuntimeError("Jetson requires its JetPack Python 3.10-3.12 environment; check the OS/JetPack version.")
    if environment.exists() or environment.is_symlink():
        # Preserve incompatible environments. Never move a resolved external path.
        if environment.is_symlink() or environment.resolve().parent != root:
            raise RuntimeError("The project .venv points outside the repository; select a local environment first.")
        backup = root / (".venv.backup-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
        environment.rename(backup)
        print("Previous Python environment preserved at " + str(backup), file=sys.stderr)
    command = [selected, "-m", "venv"]
    if system_supported:
        command.append("--system-site-packages")
    command.append(str(environment))
    run(command)
    return executable


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=["rpi5-ai-hat", "jetson-orin-nano"], required=True)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    args = parser.parse_args()
    try:
        selected = ensure_environment(args.root, args.profile)
        if not compatible(selected):
            raise RuntimeError("The project Python environment was not created correctly")
        # stdout is the machine-readable interpreter path for install.sh.
        print(selected)
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print("Python environment setup failed: " + str(exc), file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__": main()
