import http.server
import importlib.util
import json
import os
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import installs
import network
import qr
import settings
from profiles import load_profiles
from texts import plain


class QrTest(unittest.TestCase):
    # Еталон: qrencode -v3 -l L -8 -m0 для http://192.168.0.10:8765 (маска 0), рядки у шістнадцятковому вигляді.
    TEXT, MASK = "http://192.168.0.10:8765", 0
    REFERENCE = [
        "1fc9937f", "10477741", "175dd65d", "174ee35d", "1744435d", "10488e41", "1fd5557f", "001dde00",
        "1df666c4", "16a66069", "1b4889f7", "0a3220ea", "0051126b", "0ba3b86d", "0f6b7503", "0035de9a",
        "1c7e6443", "002664e5", "17d0888b", "0daa22ea", "156511f0", "001bb917", "1fd7775b", "1055df1a",
        "175a65f8", "174a6798", "175c8a9d", "105a238a", "1fd5114b",
    ]

    def test_reference(self):
        rows = ["%08x" % int("".join("01"[cell] for cell in row), 2) for row in qr.matrix(self.TEXT, self.MASK)]
        self.assertEqual(rows, self.REFERENCE)

    def test_every_mask_is_complete(self):
        for mask in range(8):
            grid = qr.matrix(self.TEXT, mask)
            self.assertEqual({type(cell) for row in grid for cell in row}, {bool})
            self.assertEqual([len(row) for row in grid], [29] * 29)

    def test_too_long(self):
        self.assertEqual(len(qr.matrix("x" * 53)), 29)
        with self.assertRaises(ValueError):
            qr.matrix("x" * 54)


class FirewallTest(unittest.TestCase):
    def allows(self, rule, port=8765, subnet="192.168.0.0/24"):
        return network.ufw_allows("*filter\n### tuple ### %s\n" % rule, port, subnet)

    def test_allowed(self):
        for rule in ("allow tcp 8765 0.0.0.0/0 any 192.168.0.0/24 in", "allow any 8765 0.0.0.0/0 any 0.0.0.0/0 in",
                     "allow tcp 8000:9000 0.0.0.0/0 any 192.168.0.0/16 in", "allow tcp 80,8765 0.0.0.0/0 any 0.0.0.0/0 in",
                     "allow any any 0.0.0.0/0 any 192.168.0.0/24 in"):
            self.assertTrue(self.allows(rule), rule)

    def test_not_allowed(self):
        for rule in ("allow udp 8765 0.0.0.0/0 any 0.0.0.0/0 in", "deny tcp 8765 0.0.0.0/0 any 0.0.0.0/0 in",
                     "allow tcp 8766 0.0.0.0/0 any 0.0.0.0/0 in", "allow tcp 8765 0.0.0.0/0 any 192.168.1.0/24 in",
                     "allow tcp 8765 0.0.0.0/0 any 192.168.0.5 in", "allow tcp 8765 0.0.0.0/0 any 0.0.0.0/0 in_tun0",
                     "allow tcp 8765 ::/0 any ::/0 in", "нісенітниця"):
            self.assertFalse(self.allows(rule), rule)

    def test_command(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(network, "UFW", Path(folder)):
            (Path(folder) / "ufw.conf").write_text("ENABLED=yes\n")
            (Path(folder) / "user.rules").write_text("")
            self.assertEqual(network.firewall(8765, "192.168.0.0/24")[1],
                             "sudo ufw allow from 192.168.0.0/24 to any port 8765 proto tcp")


class PortTest(unittest.TestCase):
    def serve(self, body):
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass
        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server.server_port

    def test_who_is_on_port(self):
        self.assertFalse(network.client_status(self.serve(b"hello")))
        self.assertIs(network.client_status(self.serve(b"[1]")), False)
        good = json.dumps({"app": "stalker-pda", "pid": 1}).encode()
        self.assertEqual(network.client_status(self.serve(good))["pid"], 1)

    def test_free_and_silent(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
            self.assertIs(network.client_status(port), False)
        self.assertIsNone(network.client_status(port))


@unittest.skipUnless(importlib.util.find_spec("PySide6"), "немає PySide6")
class ShortcutTest(unittest.TestCase):
    def test_same_python(self):
        """Ярлик запускає той Python, яким його створено: у venv PySide6 стоїть лише там."""
        import launcher
        with tempfile.TemporaryDirectory() as home, mock.patch.dict(os.environ, HOME=home), mock.patch.object(launcher, "show"), \
                mock.patch.object(sys, "executable", "/x y/.venv/bin/python"):
            launcher.install_shortcut()
            text = (Path(home) / ".local/share/applications/stalker-pda.desktop").read_text("utf-8")
        self.assertIn('\nExec="/x y/.venv/bin/python" "%s"\n' % (Path(launcher.__file__).resolve()), text)


class SettingsTest(unittest.TestCase):
    def test_broken_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sub" / "config.json"
            with mock.patch.object(settings, "CONFIG", path):
                default = {"profile": "soc", "port": 8765, "control": False, "language": "", "game_languages": {}, "folders": {}, "installs": {}}
                self.assertEqual(settings.load(), default)
                settings.save(dict(default, port=9000, folders={"a": "/x"}))
                self.assertEqual(settings.load(), dict(default, port=9000, folders={"a": "/x"}))
                for text in ("", "{", "[]", '{"port": "x", "folders": [], "profile": 5}', '{"port": 80}', '{"port": true}',
                             '{"folders": {"a": 5}}'):
                    path.write_text(text)
                    self.assertEqual(settings.load(), default, text)


class SectionsTest(unittest.TestCase):
    def test_official_games_come_before_mods(self):
        profiles = load_profiles(Path("/nonexistent"))[0]
        order = installs.ordered(profiles)
        self.assertEqual([p.mod for p in order], sorted(p.mod for p in order))
        self.assertEqual([p.id for p in order if p.mod], ["chronicles-of-pripyat"])
        self.assertEqual([plain(x) for x in installs.abilities(profiles["chronicles-of-pripyat"])], ["енциклопедія"])
        self.assertEqual([plain(x) for x in installs.abilities(profiles["soc"])], ["живі дані", "збереження", "енциклопедія"])


if __name__ == "__main__":
    unittest.main()
