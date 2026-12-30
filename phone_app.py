"""Запити апки: сполучення, офлайн-пакет, вибір і запуск гри, завантаження самої апки."""
import hashlib
import html
import json
import re
import struct
from pathlib import Path

import installs
import settings
import texts
from pairing import Pairing, PairingError
from pda_ui import open_ui
from profiles import ProfileError, load_profiles
from texts import msg, show, word

APK = Path(__file__).resolve().parent / "dist/stalker-pda.apk"
PROTOCOL = 1
SOURCE = "https://github.com/VictorMolokanov/STALKER-PDA-CONNECT"  # AGPL: хто користується через мережу, має знати, де взяти код

PAGE = """<!DOCTYPE html><html lang="%s"><head><meta charset="utf-8"><title>STALKER PDA</title>
<meta name="viewport" content="width=device-width, initial-scale=1"><style>
body{background:#12130f;color:#c9bfa8;font:18px/1.45 sans-serif;margin:0;padding:24px;max-width:560px}
h1{color:#e7dfc8;font-size:24px}a{display:inline-block;background:#4c3d10;border:1px solid #e7a80c;color:#ffe2a0;
padding:14px 22px;text-decoration:none;font-weight:bold}code{word-break:break-all;color:#9a917c;font-size:13px}
a.game,p.lang a{background:none;border:0;padding:0;color:#e7a80c;font-weight:normal;text-decoration:underline}
</style></head><body><h1>STALKER PDA</h1><p>%s<br>
<a class="game" href="https://store.steampowered.com/app/4500/">%s</a><br><a class="game" href="%s">%s</a></p>%s<p class="lang">%s</p></body></html>"""
READY = """<p><a href="/app.apk">%s</a></p><p>%s</p>
<ol><li>%s</li><li>%s</li>
<li>%s</li></ol><p>SHA-256:<br><code>%s</code></p>"""


class Refuse(Exception):
    def __init__(self, code, text):
        super().__init__(text)
        self.code = code


def answer(code=200, **data):
    return code, json.dumps(data, ensure_ascii=False).encode("utf-8")


def speak(body, headers):
    """Відповідь мовою апки. Давня апка мови не називає, їй відповідаємо мовою комп'ютера."""
    if b"\\u0001" not in body:
        return body
    return answer(**texts.unfold(json.loads(body), texts.asked(headers.get("X-Pda-Lang"))))[1]


class PhoneApp:
    def __init__(self, bundle, profile, game, order, restart=None):
        self.bundle, self.profile, self.game = bundle, profile, game
        self.order = order        # зміна активного завдання
        self.restart = restart    # None, якщо клієнт запущено вручну і гру вибрано в терміналі
        self.install = installs.install_id(profile, game)
        self.pairing = Pairing()

    # Без підпису

    def get(self, path, headers, query=""):
        """(код, тіло, тип, доказ) або None, якщо такої адреси немає."""
        kind = "application/json; charset=utf-8"
        if path == "/app":
            return self.download_page(texts.asked(query.partition("lang=")[2]) or texts.asked(headers.get("Accept-Language")) or texts.SPARE) + ("text/html; charset=utf-8", None)
        if path == "/app.apk" and APK.is_file():
            return 200, APK.read_bytes(), "application/vnd.android.package-archive", None
        if path == "/book.json":
            return 200, self.bundle.book, kind, None
        if path == "/app/info":
            code, body = answer(app="stalker-pda", version=PROTOCOL, install=self.install, name=self.profile.name)
        elif path == "/app/nonce":
            code, body = answer(nonce=self.pairing.nonce())
        elif path == "/app/manifest":
            code, body = answer(mod=self.profile.mod, base=self.base(self.profile), **self.bundle.manifest(self.install, self.profile.name))
        else:
            return None
        body = speak(body, headers)
        return code, body, kind, self.pairing.prove(headers.get("X-Pda-Id", ""), headers.get("X-Pda-Nonce", ""), body)

    @staticmethod
    def base(profile):
        """Назва гри, на якій стоїть мод."""
        game = load_profiles()[0].get(profile.base) if profile.mod else None
        return game.name if game else ""

    @staticmethod
    def download_page(language):
        say = lambda key, *values: html.escape(texts.look(language, "web." + key, values), quote=False)
        links = " · ".join('<a href="/app?lang=%s">%s</a>' % (code, html.escape(name)) for code, name in texts.names().items() if code != language)
        wrap = lambda body: (PAGE % (language, say("fan"), say("game"), SOURCE, say("source"), body, links)).encode("utf-8")
        if not APK.is_file():
            return 404, wrap("<p>%s</p>" % say("none"))
        body = APK.read_bytes()
        steps = [say(key) for key in ("open", "allow", "wifi")]
        return 200, wrap(READY % tuple([say("get"), say("size", "%.1f" % (len(body) / 1e6))] + steps + [hashlib.sha256(body).hexdigest()]))

    # Команди

    def post(self, path, headers, body):
        """(код, тіло, доказ)."""
        phone, nonce = headers.get("X-Pda-Id", ""), headers.get("X-Pda-Nonce", "")
        signed = False
        try:
            if headers.get("Origin") is not None:  # сторінка в браузері, а не апка
                raise Refuse(403, msg("pc.app_only"))
            action = {"/app/pair": self.pair, "/app/paired": self.paired}.get(path)
            if action is None:
                action = {"/app/games": self.games, "/app/select": self.select, "/app/start": self.start,
                          "/app/active": self.active}.get(path)
                if action is None:
                    raise Refuse(404, msg("pc.app_command"))
                if not self.pairing.check(phone, nonce, path, body, headers.get("X-Pda-Sign", "")):
                    raise Refuse(401, msg("pc.app_not_paired"))
                signed = True
            try:
                data = json.loads(body)
            except (ValueError, RecursionError):
                data = None
            if not isinstance(data, dict):
                raise Refuse(400, msg("pc.bad_request"))
            code, out = answer(**action(data))
        except Refuse as error:
            code, out = answer(error.code, problem=str(error))
        except (PairingError, installs.PlayError, ProfileError, OSError) as error:
            code, out = answer(409, problem=str(error))
        out = speak(out, headers)
        return code, out, self.pairing.prove(phone, nonce, out) if signed else None

    @staticmethod
    def text(data, name, pattern):
        value = data.get(name)
        if not isinstance(value, str) or not re.fullmatch(pattern, value):
            raise Refuse(400, msg("pc.bad_request"))
        return value

    def pair(self, data):
        a = int(self.text(data, "a", r"[0-9a-f]{1,512}"), 16)
        name = re.sub(r"[^\w .()-]", "", self.text(data, "name", r"[^\n]{0,60}")).strip() or word("pc.phone_name")
        session, b = self.pairing.begin(a, name)
        return {"session": session, "b": "%x" % b}

    def paired(self, data):
        phone, proof = self.pairing.finish(self.text(data, "session", r"[0-9a-f]{16}"), self.text(data, "proof", r"[0-9a-f]{64}"))
        show(msg("pc.app_paired"))
        return {"id": phone, "proof": proof}

    def games(self, _data):
        return {"games": installs.listing(load_profiles()[0], self.config(), self.install), "switch": self.restart is not None}

    def config(self):
        """Гру, з якою клієнт працює зараз, показуємо, навіть якщо її вказано в терміналі."""
        config = settings.load()
        own = config["installs"].get(self.profile.id, [])
        return dict(config, installs=dict(config["installs"], **{self.profile.id: own + [str(self.game)]}))

    def find(self, number):
        for profile in load_profiles()[0].values():
            for folder in installs.folders(profile, self.config()):
                if installs.install_id(profile, folder) == number:
                    return profile, folder
        raise Refuse(404, msg("pc.app_game_gone"))

    def ready_to_switch(self, profile, folder):
        if self.restart is None:
            raise Refuse(409, msg("pc.app_terminal"))
        try:
            profile.language = settings.load()["game_languages"].get(profile.id)
            ui = open_ui(folder, profile)
            if profile.book_only:
                ui.book_data()
            else:
                profile.saves_dir(folder)
        except (ProfileError, KeyError, ValueError, OSError, IndexError, AttributeError, TypeError, struct.error) as error:
            raise Refuse(409, msg("pc.app_no_start", error)) from error

    def switch(self, profile, folder):
        settings.pick_folder(profile.id, folder, profile=profile.id)
        show(msg("pc.app_chose", profile.name, folder))
        self.restart()

    def select(self, data):
        number = self.text(data, "id", r"[a-z0-9_-]{1,80}")
        if number != self.install:
            profile, folder = self.find(number)
            self.ready_to_switch(profile, folder)
            self.switch(profile, folder)
        return {"install": number}

    def start(self, data):
        number = self.text(data, "id", r"[a-z0-9_-]{1,80}")
        profile, folder = self.find(number)
        if number != self.install:
            self.ready_to_switch(profile, folder)
        installs.play(profile, folder)
        show(msg("pc.app_started", profile.name))
        if number != self.install:
            self.switch(profile, folder)
        return {"install": number}

    def active(self, data):
        # Назви задач у різних іграх збігаються, а телефон міг показувати збережений стан іншої.
        if data.get("install") != self.install:
            raise Refuse(409, msg("pc.app_other_game"))
        step = data.get("step")
        if type(step) is not int or not 1 <= step < 100:
            raise Refuse(400, msg("pc.bad_request"))
        return {"problem": self.order(self.text(data, "task", r"[A-Za-z0-9_.-]{1,128}"), step)}
