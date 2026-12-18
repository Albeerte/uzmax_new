"""Installer regression: Trixie Python must select an isolated supported runtime."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class PythonBootstrapTests(unittest.TestCase):
    def module(self):
        path = ROOT / "deploy/offline/python_env.py"
        self.assertTrue(path.is_file(), "Installer needs a supported project Python fallback on Trixie")
        spec = importlib.util.spec_from_file_location("robot_python_env", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_trixie_uses_managed_python_without_modifying_system_python(self):
        module = self.module()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            managed = root / ".runtime/python/python3.11"
            commands = []
            with patch.object(module, "compatible", side_effect=lambda p: str(p) == str(managed)), \
                 patch.object(module, "install_managed_python", return_value=managed) as installer, \
                 patch.object(module, "run", side_effect=lambda command, **kw: commands.append(command)):
                selected = module.ensure_environment(root, "rpi5-ai-hat", system_python="/usr/bin/python3.13")
            installer.assert_called_once_with(root, "/usr/bin/python3.13")
            self.assertEqual(selected, root / ".venv/bin/python")
            self.assertEqual(commands, [[str(managed), "-m", "venv", str(root / ".venv")]])

    def test_compatible_existing_environment_is_reused(self):
        module = self.module()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with patch.object(module, "compatible", return_value=True), patch.object(module, "run") as run, patch.object(module, "install_managed_python") as managed:
                result = module.ensure_environment(root, "rpi5-ai-hat", system_python="/usr/bin/python3.13")
            self.assertEqual(result, root / ".venv/bin/python")
            run.assert_not_called(); managed.assert_not_called()

    def test_bookworm_uses_existing_supported_system_python(self):
        module = self.module()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with patch.object(module, "compatible", side_effect=lambda p: str(p) == "/usr/bin/python3.11"), patch.object(module, "run") as run, patch.object(module, "install_managed_python") as managed:
                module.ensure_environment(root, "rpi5-ai-hat", system_python="/usr/bin/python3.11")
            managed.assert_not_called()
            run.assert_called_once_with(["/usr/bin/python3.11", "-m", "venv", "--system-site-packages", str(root / ".venv")])

    def test_incompatible_venv_is_preserved_as_backup(self):
        module = self.module()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / ".venv").mkdir()
            (root / ".venv/old-package.txt").write_text("preserve")
            (root / ".env").write_text("private-config")
            (root / "patient.db").write_text("patient-data")
            managed = root / ".runtime/python/python3.11"
            with patch.object(module, "compatible", return_value=False), patch.object(module, "install_managed_python", return_value=managed), patch.object(module, "run"):
                module.ensure_environment(root, "rpi5-ai-hat", system_python="/usr/bin/python3.13")
            backups = list(root.glob(".venv.backup-*"))
            self.assertEqual(len(backups), 1)
            self.assertEqual((backups[0] / "old-package.txt").read_text(), "preserve")
            self.assertEqual((root / ".env").read_text(), "private-config")
            self.assertEqual((root / "patient.db").read_text(), "patient-data")

    def test_unsupported_jetson_python_is_not_silently_replaced(self):
        module = self.module()
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(module, "compatible", return_value=False), patch.object(module, "install_managed_python") as managed:
                with self.assertRaisesRegex(RuntimeError, "Jetson"):
                    module.ensure_environment(Path(folder), "jetson-orin-nano", system_python="/usr/bin/python3.13")
            managed.assert_not_called()


if __name__ == "__main__": unittest.main()
