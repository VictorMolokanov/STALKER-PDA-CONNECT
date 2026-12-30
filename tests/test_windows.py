import hashlib
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from unittest import mock

import pc_windows
import windows_archive
import windows_paths
from pc_client import Server
from share import ShareError


class FakeRegistry:
    HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE = "HKCU", "HKLM"

    def __init__(self, keys):
        self.keys = keys

    def OpenKey(self, root, key):
        if (root, key) not in self.keys:
            raise FileNotFoundError(key)
        opened = mock.MagicMock()
        opened.__enter__.return_value = (root, key)
        opened.__exit__.return_value = False
        return opened

    def QueryValueEx(self, opened, name):
        if name not in self.keys[opened]:
            raise FileNotFoundError(name)
        return self.keys[opened][name], 1

    def names(self, opened):
        return [k[len(opened[1]) + 1:] for r, k in self.keys if r == opened[0] and k.startswith(opened[1] + "\\")]

    def QueryInfoKey(self, opened):
        return len(self.names(opened)), 0, 0

    def EnumKey(self, opened, i):
        return self.names(opened)[i]


GOG = r"SOFTWARE\WOW6432Node\GOG.com\Games"


class PathsTest(unittest.TestCase):
    def test_steam(self):
        registry = FakeRegistry({("HKCU", r"SOFTWARE\Valve\Steam"): {"SteamPath": "d:/ігри/steam"}})
        roots = windows_paths.steam_roots(registry, [Path("E:/")])
        self.assertEqual(roots[0], Path("d:/ігри/steam"))
        self.assertIn(Path("E:/SteamLibrary"), roots)

    def test_gog(self):
        registry = FakeRegistry({("HKLM", GOG): {}, ("HKLM", GOG + r"\1"): {"path": r"C:\GOG Games\STALKER"}, ("HKLM", GOG + r"\2"): {}})
        self.assertEqual(windows_paths.gog_folders(registry), [Path(r"C:\GOG Games\STALKER")])

    def test_empty(self):
        self.assertEqual(windows_paths.gog_folders(FakeRegistry({})), [])
        self.assertEqual(windows_paths.steam_roots(FakeRegistry({}), []), [])


class PageTest(unittest.TestCase):
    def setUp(self):
        profile = mock.Mock(id="soc", **{"located.return_value": [], "missing.return_value": "bin/xrGame.dll"})
        with mock.patch("settings.load", return_value={"installs": {}}):
            self.packer = pc_windows.Packer(profile)
        self.server = Server(("127.0.0.1", 0), pc_windows.make_page(self.packer, "key", lambda: None))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.home = "http://127.0.0.1:%d/" % self.server.server_address[1]

    def ask(self, path, body=None, **headers):
        return urllib.request.urlopen(urllib.request.Request(self.home + path, body, headers), timeout=5).read()

    def test_needs_key_and_host(self):
        self.assertIn("Живих даних", self.ask("key/").decode())
        for path, headers in (("", {}), ("state", {}), ("bad/state", {}), ("key/state", {"Host": "evil.example"})):
            with self.assertRaises(urllib.error.HTTPError) as error:
                self.ask(path, **headers)
            self.assertEqual(error.exception.code, 403)

    def test_wrong_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            self.ask("key/begin", folder.encode())
        state = json.loads(self.ask("key/state"))
        self.assertEqual(state["step"], "choose")
        self.assertIn("xrGame.dll", state["error"])
        self.ask("key/begin", "Z:/немає".encode())
        self.assertIn("Такої теки", json.loads(self.ask("key/state"))["error"])


class ArchiveTest(unittest.TestCase):
    @unittest.skipUnless((windows_archive.HERE / windows_archive.APK).is_file(), "апку не зібрано")
    def test_contents(self):
        with tempfile.TemporaryDirectory() as folder:
            python, target = Path(folder, "python.zip"), Path(folder, "out.zip")
            with zipfile.ZipFile(python, "w") as z:
                z.writestr("python.exe", "x")
                z.writestr("python313._pth", "python313.zip\r\n.\r\n")
            digest = hashlib.sha256(python.read_bytes()).hexdigest()
            with self.assertRaises(ShareError):
                windows_archive.make(python, "0" * 64, target)
            with zipfile.ZipFile(windows_archive.make(python, digest, target)) as z:
                names = {n[len(windows_archive.TOP):] for n in z.namelist()}
                self.assertIn(b"..\\app", z.read(windows_archive.TOP + "python/python313._pth"))
        self.assertEqual(names, {"app/" + n for n in windows_archive.APP} | set(windows_archive.OUTER.values())
                         | {"python/python.exe", "python/python313._pth"})
