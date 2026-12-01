"""Hardware-free checks for Pi desktop compatibility and demo reporting."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import website
from tools import pi_launcher


class PiFallbackTests(unittest.TestCase):
    def test_successful_http_requests_do_not_fill_error_log(self):
        handler = object.__new__(website.OrderRequestHandler)
        with patch.object(website.SimpleHTTPRequestHandler, 'log_request') as log:
            handler.log_request(200)
            handler.log_request(304)
            log.assert_not_called()
            handler.log_request(500)
            log.assert_called_once_with(500, '-')

    def test_x11_desktop_does_not_require_wayland(self):
        with patch.dict(os.environ, {"DISPLAY": ":0"}, clear=True), patch.object(Path, "glob", return_value=[]):
            env = website.desktop_environment()
        self.assertEqual(env["DISPLAY"], ":0")
        self.assertEqual(env["XDG_SESSION_TYPE"], "x11")

    def test_demo_progress_is_visibly_labeled(self):
        with patch.dict(website.PROGRESS, website.PROGRESS.copy(), clear=True):
            website.update_progress("water", "Dispensing water…", demo=True)
            self.assertEqual(website.get_progress()["message"], "DEMO · Dispensing water…")
            website.update_progress("complete", "Demo complete", busy=False)
            self.assertTrue(website.get_progress()["message"].startswith("DEMO ·"))
            website.update_progress("idle", "Waiting", demo=False)
            self.assertEqual(website.get_progress()["message"], "Waiting")

    def test_system_gpio_is_preferred_over_venv_without_gpio(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            candidate = project / '.venv/bin/python3'
            candidate.parent.mkdir(parents=True)
            candidate.touch()
            candidate.chmod(0o755)
            def probe(command, **kwargs):
                available = command[-1] == "import sys" or command[0] == sys.executable
                return Mock(returncode=0 if available else 1)
            with patch.object(pi_launcher.sys, 'platform', 'linux'), patch.object(pi_launcher.subprocess, 'run', side_effect=probe):
                self.assertEqual(pi_launcher.choose_python(project), sys.executable)
