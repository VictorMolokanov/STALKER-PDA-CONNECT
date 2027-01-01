import http.client
import io
import json
import secrets
import socket
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import installs
import pairing
import pc_client
import phone_app
import settings
from bundle import Bundle, texture_path


class FakeUi:
    layout = json.dumps({"fonts": {"a": 16}, "font_version": "1", "textures": {"x": ["ui/x", 0, 0, 2, 2], "gone": ["ui/gone", 0, 0, 1, 1]}}).encode()
    articles = {"a1": {"name": "Хліб", "group": [], "text": "", "image": ["ui/x", 0, 0, 1, 1]}, "t1": {"name": "Завдання"}}
    article_types = {"a1": "encyclopedia", "t1": "task"}
    characters, task_icons = {}, [None]

    def png(self, name, rect):
        return b"png%s" % str(rect).encode() if name == "ui/x" else None

    def font(self, _name):
        return b"font"

    def book_data(self):
        return {"articles": [dict(self.articles["a1"], id="a1")]}


class FakeProfile(dict):
    id, name, builtin, book_only = "soc", "ТЧ", True, False
    mod, base, live = False, None, True

    def __getitem__(self, key):
        return self.get(key)

    def located(self):
        return iter(())

    def locate(self):
        return None


class Phone:
    """Те, що робить апка."""

    def __init__(self, port):
        self.port, self.id, self.key = port, "", b""

    def ask(self, method, path, body=b"", headers=None):
        link = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        link.request(method, path, body or None, headers or {})
        answer = link.getresponse()
        data = answer.read()
        link.close()
        return answer.status, data, answer.getheader("X-Pda-Proof")

    def pair(self, code):
        secret = secrets.randbits(512)
        a = pairing.public(code, secret)
        status, body, _ = self.ask("POST", "/app/pair", json.dumps({"a": "%x" % a, "name": "Тест"}).encode())
        data = json.loads(body)
        if status != 200:
            return status, data
        key = pairing.shared_key(int(data["b"], 16), secret, a, int(data["b"], 16))
        status, body, _ = self.ask("POST", "/app/paired", json.dumps({"session": data["session"], "proof": pairing.mac(key, "phone")}).encode())
        data = json.loads(body)
        if status == 200:
            assert data["proof"] == pairing.mac(key, "computer")
            self.id, self.key = data["id"], bytes.fromhex(pairing.mac(key, "commands"))
        return status, data

    def sign(self, path, body, nonce=None):
        nonce = nonce or json.loads(self.ask("GET", "/app/nonce")[1])["nonce"]
        return {"X-Pda-Id": self.id, "X-Pda-Nonce": nonce,
                "X-Pda-Sign": pairing.mac(self.key, "command", nonce, path, pairing.digest(body))}

    def command(self, path, **data):
        body = json.dumps(data).encode()
        headers = self.sign(path, body)
        status, out, proof = self.ask("POST", path, body, headers)
        return status, json.loads(out), proof == pairing.mac(self.key, "answer", headers["X-Pda-Nonce"], pairing.digest(out))


class AppTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for target, name, value in ((pairing, "CODE_FILE", "pairing.json"), (pairing, "PHONES_FILE", "phones.json"),
                                    (settings, "CONFIG", "config.json"), (phone_app, "APK", "app.apk")):
            patch = mock.patch.object(target, name, self.root / value)
            patch.start()
            self.addCleanup(patch.stop)
        self.profile, self.orders, self.restarts = FakeProfile(process="no-such-game"), [], []
        for name, value in (("load_profiles", lambda: ({"soc": self.profile}, [])), ("open_ui", lambda *_: None)):
            patch = mock.patch.object(phone_app, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.profile.saves_dir = lambda folder: folder
        patch = mock.patch.object(installs, "describe", lambda *_: [("ok", "Гра", "є")])
        patch.start()
        self.addCleanup(patch.stop)
        state = pc_client.State()
        state.update(news=[{"icon": ["ui/x", 5, 5, 5, 5]}])
        self.bundle = Bundle(FakeUi(), {"/": lambda: b"page"}, state)
        self.app = phone_app.PhoneApp(self.bundle, self.profile, self.root / "one", self.order, lambda: self.restarts.append(1))
        server = ThreadingHTTPServer(("127.0.0.1", 0), pc_client.make_handler(state, FakeUi(), self.profile, None, self.app))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.phone = Phone(server.server_port)

    def order(self, task, step):
        self.orders.append((task, step))

    def test_pairing(self):
        self.assertEqual(self.phone.pair("000000")[0], 409)  # код ніхто не просив
        code = pairing.new_code()
        self.assertEqual(pairing.CODE_FILE.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.phone.pair("%06d" % ((int(code) + 1) % 1000000))[1]["problem"], "код не підходить")
        self.assertEqual(self.phone.pair(code)[0], 200)
        self.assertEqual(pairing.PHONES_FILE.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.phone.pair(code)[0], 409)  # той самий код удруге не діє
        self.assertEqual(self.phone.command("/app/active", install=self.app.install, task="t", step=1), (200, {"problem": None}, True))
        self.assertEqual(self.phone.command("/app/active", install="mod-1", task="t", step=1)[0], 409)  # інша гра
        self.assertEqual(self.orders, [("t", 1)])

    def test_attempts_and_time(self):
        code = pairing.new_code()
        wrong = "%06d" % ((int(code) + 1) % 1000000)
        for _ in range(pairing.ATTEMPTS):
            self.assertEqual(self.phone.pair(wrong)[0], 409)
        self.assertEqual(self.phone.pair(code)[0], 409)
        code = pairing.new_code()
        with mock.patch.object(pairing.time, "time", lambda now=pairing.time.time(): now + pairing.LIFETIME + 1):
            self.assertEqual(self.phone.pair(code)[0], 409)

    def test_weak_number(self):
        pairing.new_code()
        for a in (0, 1, pairing.PRIME - 1, pairing.PRIME):
            self.assertEqual(self.phone.ask("POST", "/app/pair", json.dumps({"a": "%x" % a, "name": ""}).encode())[0], 409)

    def test_signature(self):
        self.phone.pair(pairing.new_code())
        body = json.dumps({"install": self.app.install, "task": "t", "step": 1}).encode()
        headers = self.phone.sign("/app/active", body)
        self.assertEqual(self.phone.ask("POST", "/app/active", body, headers)[0], 200)
        self.assertEqual(self.phone.ask("POST", "/app/active", body, headers)[0], 401)  # повтор
        self.assertEqual(self.phone.ask("POST", "/app/active", body)[0], 401)
        self.assertEqual(self.phone.ask("POST", "/app/active", b'{"task": "t", "step": 2}', self.phone.sign("/app/active", body))[0], 401)
        self.assertEqual(self.phone.ask("POST", "/app/start", body, self.phone.sign("/app/active", body))[0], 401)
        self.assertEqual(self.phone.ask("POST", "/app/active", body, dict(self.phone.sign("/app/active", body), Origin="http://x"))[0], 403)
        self.phone.key = b"x" * 32
        self.assertEqual(self.phone.ask("POST", "/app/active", body, self.phone.sign("/app/active", body))[0], 401)
        self.assertEqual(len(self.orders), 1)

    def test_strange_signature(self):
        """Не-ASCII у підписі чи доказі дає звичайну відмову, а не обрив з'єднання."""
        self.phone.pair(pairing.new_code())
        body = json.dumps({"install": self.app.install, "task": "t", "step": 1}).encode()
        headers = dict(self.phone.sign("/app/active", body), **{"X-Pda-Sign": "\u00e9" * 64})
        self.assertEqual(self.phone.ask("POST", "/app/active", body, headers)[0], 401)
        self.assertEqual(self.orders, [])
        keys = pairing.Pairing()
        for proof in ("підпис", "\udcff"):
            number, _ = keys.begin(4, "Тест") if pairing.new_code() else None
            with self.assertRaises(pairing.PairingError):
                keys.finish(number, proof)

    def test_silent_connection(self):
        """Мовчазне з'єднання закривається саме, а потік подій живе довше за цей час."""
        state = pc_client.State()
        state.update(clock="12:00")
        handler = pc_client.make_handler(state, FakeUi(), self.profile, None, self.app)
        self.assertGreater(handler.timeout, 300)  # апка тримає з'єднання відкритим до п'яти хвилин
        handler.timeout = 0.3
        server = pc_client.Server(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with mock.patch("sys.stderr", io.StringIO()) as errors, mock.patch.object(pc_client, "show"):
            with socket.create_connection(("127.0.0.1", server.server_port), timeout=5) as silent:
                self.assertEqual(silent.recv(1), b"")
            with socket.create_connection(("127.0.0.1", server.server_port), timeout=10) as events:
                events.sendall(b"GET /events HTTP/1.1\r\nHost: x\r\n\r\n")
                got = b""
                while b"event: alive" not in got:  # перше нагадування приходить через три секунди
                    part = events.recv(4096)
                    self.assertTrue(part, got)
                    got += part
        self.assertEqual(errors.getvalue(), "")

    def test_start_needs_key(self):
        with mock.patch.object(installs, "play") as play:
            self.assertEqual(self.phone.ask("POST", "/app/start", b'{"id": "%s"}' % self.app.install.encode())[0], 401)
            play.assert_not_called()
            self.phone.pair(pairing.new_code())
            self.assertEqual(self.phone.command("/app/start", id=self.app.install)[0], 200)
            play.assert_called_once()
        self.assertEqual(self.phone.command("/app/start", id=self.app.install)[0], 409)  # команда запуску невідома

    def test_two_installs(self):
        self.phone.pair(pairing.new_code())
        settings.change(installs={"soc": [str(self.root / "two")]})
        games = self.phone.command("/app/games")[1]["games"]
        self.assertEqual([(g["current"], g["playable"]) for g in games], [(False, False), (True, False)])
        self.assertEqual(self.phone.command("/app/select", id=games[1]["id"])[0], 200)
        self.assertEqual(self.restarts, [])
        self.assertEqual(self.phone.command("/app/select", id=games[0]["id"])[0], 200)
        self.assertEqual(self.restarts, [1])
        self.assertEqual(settings.load()["folders"], {"soc": str(self.root / "two")})
        self.assertEqual(self.phone.command("/app/select", id="soc-00000000")[0], 404)

    def test_manifest(self):
        self.assertFalse(json.loads(self.phone.ask("GET", "/app/manifest")[1])["ready"])
        self.bundle.prepare()
        self.phone.pair(pairing.new_code())
        _, body, proof = self.phone.ask("GET", "/app/manifest", headers={"X-Pda-Id": self.phone.id, "X-Pda-Nonce": "abc"})
        self.assertEqual(proof, pairing.mac(self.phone.key, "answer", "abc", pairing.digest(body)))
        files = {f["path"]: f for f in json.loads(body)["files"]}
        self.assertEqual(set(files), {"/", "/ui.json", "/book.json", "/font?n=a&v=1", "/tex?n=ui%2Fx&r=0,0,2,2",
                                      "/tex?n=ui%2Fx&r=0,0,1,1", "/tex?n=ui%2Fx&r=5,5,5,5"})
        for path in set(files) - {"/"}:
            data = self.phone.ask("GET", path)[1]
            self.assertEqual((pairing.digest(data), len(data)), (files[path]["hash"], files[path]["size"]), path)
        self.assertEqual([a["id"] for a in json.loads(self.phone.ask("GET", "/book.json")[1])["articles"]], ["a1"])

    def test_download(self):
        self.assertEqual(self.phone.ask("GET", "/app")[0], 404)
        self.assertEqual(self.phone.ask("GET", "/app.apk")[0], 404)
        phone_app.APK.write_bytes(b"apk")
        self.assertIn(pairing.digest(b"apk").encode(), self.phone.ask("GET", "/app")[1])
        self.assertEqual(self.phone.ask("GET", "/app.apk")[1], b"apk")

    def test_texture_path(self):
        self.assertEqual(texture_path(["ui/a b(1)", 1, 2, 3, 4]), "/tex?n=ui%2Fa%20b(1)&r=1,2,3,4")


if __name__ == "__main__":
    unittest.main()
