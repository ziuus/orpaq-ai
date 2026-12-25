"""Portable loopback launchers and manual startup without the legacy browser."""
import asyncio
import builtins
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]


class PortableLaunchers(unittest.TestCase):
    def test_repository_relative_loopback_launch_commands(self):
        # Execute exact shipped scripts from an unrelated directory, but replace
        # runtime executables with inert argument printers. No sockets open.
        with tempfile.TemporaryDirectory(prefix="orpaq startup fixture ") as directory:
            root = Path(directory)
            unrelated = root / "elsewhere"
            unrelated.mkdir()
            bin_dir = root / "bin"
            bin_dir.mkdir()
            stub = "#!/bin/sh\nprintf '%s\\n' \"$PWD\" \"$@\"\n"
            for name in ("python3", "npm", "python"):
                file = bin_dir / name
                file.write_text(stub)
                file.chmod(0o755)
            env = {**os.environ, "PATH": str(bin_dir) + os.pathsep + os.environ["PATH"]}
            env.pop("VIRTUAL_ENV", None)
            for subdir, expected in (
                ("backend", ["-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"]),
                ("frontend", ["run", "dev", "--", "--hostname", "127.0.0.1", "--port", "3001"]),
            ):
                work = root / subdir
                work.mkdir()
                script = work / "run.sh"
                shutil.copyfile(ROOT / subdir / "run.sh", script)
                result = subprocess.run(
                    ["bash", str(script)], cwd=unrelated, env=env,
                    text=True, capture_output=True, check=True, timeout=5,
                )
                self.assertEqual(result.stdout.splitlines(), [str(work), *expected])


class NoLegacyBrowser(unittest.TestCase):
    def test_missing_browser_is_explicit_only_when_audit_requested(self):
        from app.services.website_analysis import WebsiteAnalysisService

        real_import = builtins.__import__

        def without_browser(name, *args, **kwargs):
            if name == "playwright" or name.startswith("playwright."):
                raise ModuleNotFoundError("fixture missing browser", name="playwright")
            return real_import(name, *args, **kwargs)

        with tempfile.TemporaryDirectory() as directory, patch("builtins.__import__", side_effect=without_browser):
            service = WebsiteAnalysisService()
            service.screenshot_dir = Path(directory) / "not-created"
            with self.assertRaisesRegex(RuntimeError, "manual research does not need it"):
                asyncio.run(service.init_browser())
            self.assertFalse(service.screenshot_dir.exists())
            self.assertIsNone(service.browser)
            self.assertIsNone(service.playwright)
            asyncio.run(service.close_browser())
