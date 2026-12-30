#!/usr/bin/env python3
"""Збирач для Windows: складає пакет PDA з власної гри людини й віддає його апці через Wi-Fi.

Живих даних немає: пам'ять гри не читається, файли гри не змінюються, права адміністратора не потрібні.
Вікном є сторінка в браузері, бо в переносному Python немає tkinter. Сторінка доступна лише з цього комп'ютера
й лише за адресою з випадковим ключем, телефонам її не видно.
"""
import json
import os
import secrets
import sys
import threading
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler
from pathlib import Path

import network
import qr
import settings
import texts
import windows_paths
from pc_client import Server, build
from pda_ui import PdaUi
from profiles import load_profiles
from texts import msg, plain, show, word

PORTS = range(settings.PORT, settings.PORT + 5)  # апка сама знаходить лише перший
PAGE = (Path(__file__).resolve().parent / "windows/page.html")


def page():
    """Сторінка разом із підписами всіма мовами."""
    words = {code: {k[4:]: v for k, v in dict(table, **{"win.fan": table.get("web.fan", ""), "win.game": table.get("web.game", ""), "win.source": table.get("web.source", "")}).items()
                    if k.startswith("win.")} for code, table in texts.known.items()}
    data = json.dumps({"words": words, "names": texts.names(), "spare": texts.SPARE}, ensure_ascii=False).replace("</", "<\\/")
    return PAGE.read_text("utf-8").replace("/*WORDS*/null", data).encode("utf-8")


def candidates(profile):
    """Усі знайдені встановлення гри: Steam, GOG, вибране раніше."""
    config = settings.load()
    found = list(profile.located()) + [Path(f) for f in config["installs"].get(profile.id, [])]
    found += windows_paths.gog_folders()
    unique = {}
    for folder in found:
        if profile.missing(folder) is None:
            unique.setdefault(os.path.normcase(str(folder.resolve())), folder)
    return [str(folder) for folder in unique.values()]


def ask_folder():
    """Звичайне вікно Windows для вибору теки. None, якщо людина передумала."""
    import ctypes
    from ctypes import wintypes

    class Info(ctypes.Structure):
        _fields_ = [("owner", wintypes.HWND), ("root", ctypes.c_void_p), ("name", wintypes.LPWSTR), ("title", wintypes.LPCWSTR),
                    ("flags", wintypes.UINT), ("callback", ctypes.c_void_p), ("param", wintypes.LPARAM), ("image", ctypes.c_int)]
    shell, ole = ctypes.windll.shell32, ctypes.windll.ole32
    shell.SHBrowseForFolderW.argtypes = [ctypes.POINTER(Info)]
    shell.SHBrowseForFolderW.restype = ctypes.c_void_p
    shell.SHGetPathFromIDListW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR]
    ole.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    ole.CoInitialize(None)
    try:
        name = ctypes.create_unicode_buffer(260)
        info = Info(title=word("pc.win_folder"), flags=0x1 | 0x40 | 0x200, name=ctypes.cast(name, wintypes.LPWSTR))
        info.owner = ctypes.windll.user32.GetForegroundWindow()
        chosen = shell.SHBrowseForFolderW(ctypes.byref(info))
        if not chosen:
            return None
        path = ctypes.create_unicode_buffer(1024)
        good = shell.SHGetPathFromIDListW(chosen, path)
        ole.CoTaskMemFree(chosen)
        return path.value if good else None
    finally:
        ole.CoUninitialize()


class Packer:
    """Один запуск: вибрати теку, зібрати, роздавати до закриття програми."""

    def __init__(self, profile, ports=PORTS):
        self.profile, self.ports = profile, ports
        self.lock = threading.Lock()
        self.step = "choose"  # choose, reading, packing, ready
        self.folder, self.error, self.url = "", "", ""
        self.server = self.bundle = None
        self.found = candidates(profile)

    def state(self):
        step = self.step
        if step == "packing" and self.bundle.ready:
            step = self.step = "ready"
        done, total = (self.bundle.done, self.bundle.total) if self.bundle else (0, 0)
        return {"language": texts.current, "step": step, "folder": self.folder, "error": plain(self.error), "found": self.found, "url": self.url,
                "done": done, "total": total, "qr": qr.matrix(self.url) if self.url else None,
                "usual": self.server is None or self.server.server_address[1] == settings.PORT, "pick": os.name == "nt"}

    def begin(self, folder):
        """Починає збирати. Повертає причину відмови або None."""
        folder = folder.strip().strip('"')
        with self.lock:
            if self.step != "choose":
                return msg("pc.win_busy")
            try:
                missing = "folder" if not folder or not Path(folder).is_dir() else self.profile.missing(folder)
            except (OSError, ValueError):
                missing = "folder"
            if missing:
                self.error = (msg("pc.win_no_folder") if missing == "folder" else
                              msg("pc.win_not_game", missing))
                return self.error
            self.step, self.folder, self.error = "reading", folder, ""
        threading.Thread(target=self.work, args=(Path(folder),), daemon=True).start()
        return None

    def work(self, folder):
        try:
            ui = PdaUi(folder, self.profile)
            saves = self.profile.saves_dir(folder)
            for port in self.ports:
                try:
                    self.server, self.bundle = build(ui, self.profile, folder, saves, port)
                    break
                except OSError:
                    if port == self.ports[-1]:
                        raise
        except Exception as error:  # будь-яку причину треба показати на сторінці
            traceback.print_exc()
            reason = msg("pc.no_file", error) if isinstance(error, KeyError) else str(error) or type(error).__name__
            self.error, self.step = msg("pc.win_unread", reason), "choose"
            return
        self.url = "http://%s:%d" % (network.default_address() or "127.0.0.1", self.server.server_address[1])
        self.step = "packing"
        try:
            settings.pick_folder(self.profile.id, folder)
        except OSError:
            pass  # не запам'ятали теку, це не заважає
        show(msg("pc.win_address", self.url))
        self.server.serve_forever()


def make_page(packer, key, quit_):
    class Page(BaseHTTPRequestHandler):
        def allowed(self):
            # Чужа сторінка в браузері не знає ключа, а підмінена адреса не збігається з Host.
            port = self.server.server_address[1]
            return (self.headers.get("Host") == "127.0.0.1:%d" % port
                    and secrets.compare_digest(self.path.split("/")[1].encode(), key.encode()))

        def do_GET(self):
            if not self.allowed():
                return self.reply(403, b"", "text/plain")
            name = self.path.split("/", 2)[-1]
            if name == "":
                self.reply(200, page(), "text/html; charset=utf-8")
            elif name == "state":
                self.reply(200, json.dumps(packer.state(), ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
            else:
                self.reply(404, b"", "text/plain")

        def do_POST(self):
            size = self.headers.get("Content-Length", "")
            if not self.allowed() or not size.isdecimal() or int(size) > 8192:
                self.close_connection = True
                return self.reply(403, b"", "text/plain")
            body, name = self.rfile.read(int(size)).decode("utf-8", "replace"), self.path.split("/", 2)[-1]
            if name == "begin":
                packer.begin(body)
            elif name == "pick" and os.name == "nt":
                try:
                    folder = ask_folder()
                except (OSError, AttributeError, ValueError):
                    folder, packer.error = None, msg("pc.win_dialog")
                if folder:
                    packer.begin(folder)
            elif name == "language":
                texts.use(body)
                try:
                    settings.change(language=texts.current)
                except OSError:
                    pass  # не запам'ятали мову, це не заважає
            elif name == "quit":
                self.reply(200, b"{}", "application/json")
                return quit_()
            else:
                return self.reply(404, b"", "text/plain")
            self.reply(200, b"{}", "application/json")

        def reply(self, code, body, kind):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass
    return Page


def prepare_console():
    """Українські літери у вікні консолі."""
    if os.name == "nt":
        import ctypes
        ctypes.windll.kernel32.SetConsoleOutputCP(65001)
    for stream in (sys.stdout, sys.stderr):
        if stream is not None:
            stream.reconfigure(encoding="utf-8", errors="replace")


def main():
    prepare_console()
    texts.use(settings.load()["language"])
    profile = load_profiles()[0]["soc"]
    show(word("pc.win_title"))
    show(msg("launcher.fan"))
    show(word("pc.win_search"))
    packer, key, stop = Packer(profile), secrets.token_urlsafe(16), threading.Event()
    window = Server(("127.0.0.1", 0), make_page(packer, key, stop.set))
    threading.Thread(target=window.serve_forever, daemon=True).start()
    address = "http://127.0.0.1:%d/%s/" % (window.server_address[1], key)
    show(word("pc.win_page", address))
    show(word("pc.win_keep"))
    if "--no-browser" not in sys.argv:
        webbrowser.open(address)
    try:
        while not stop.wait(0.5):
            pass
    except KeyboardInterrupt:
        pass
    show(word("pc.win_stopped"))


if __name__ == "__main__":
    main()
