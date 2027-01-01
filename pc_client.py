#!/usr/bin/env python3
"""Клієнт на комп'ютері: читає гру і передає її стан та вигляд PDA на телефон.

Запуск: python3 pc_client.py
Потрібен лише Python 3.8+, без додаткових пакетів.
"""
import argparse
import collections
import functools
import hashlib
import json
import os
import queue
import re
import socket
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import settings
import texts
from live_reader import LiveError, LiveGame, find_process
from bundle import Bundle
from live_cop import LiveCop
from live_cs import LiveCs
from network import default_address
from pda_ui import open_ui
from phone_app import PhoneApp
from profiles import ProfileError, load_profiles
from save_reader import SaveError
from task_switch import Refused, switch, switch_cop
from texts import leave, msg, script, show, word

PHONE_DIR = Path(__file__).resolve().parent / "phone"
FILES = {"/": "index.html", "/pda.css": "pda.css", "/words.js": "words.js", "/pda.js": "pda.js", "/cop.js": "cop.js",
         "/pripyat.js": "pripyat.js", "/clearsky.js": "clearsky.js",
         "/lang.js": ""}  # підписи складає texts.py
KINDS = {".html": "text/html", ".css": "text/css", ".js": "text/javascript"}  # у Windows mimetypes залежить від реєстру
READERS = {"xray-1.0": LiveGame, "xray-1.5": LiveCs, "xray-1.6": LiveCop}  # хто читає пам'ять якого рушія
FAST, SLOW, RARE = 0.2, 1.0, 15.0  # секунди між читаннями
QUIET = 600  # секунд чекаємо на мовчазне з'єднання; апка тримає своє відкритим до п'яти хвилин
LIVE_ONLY = ("contacts", "locations", "tasks", "articles", "news", "ranking", "statistics", "attitudes", "sections", "active", "achievements", "war", "second")


def page_file(path):
    """Вміст файлу сторінки."""
    return (PHONE_DIR / FILES[path]).read_bytes() if FILES[path] else script()


class State:
    """Останній стан; кожен телефон отримує лише те, що змінилося."""

    def __init__(self):
        self.changed = threading.Condition()
        self.version = 0
        self.data = {}
        self.versions = {}

    def update(self, **fields):
        with self.changed:
            fresh = [k for k, v in fields.items() if k not in self.data or self.data[k] != v]
            if not fresh:
                return
            self.version += 1
            for key in fresh:
                self.data[key] = fields[key]
                self.versions[key] = self.version
            self.changed.notify_all()

    def wait(self, seen, timeout):
        with self.changed:
            self.changed.wait_for(lambda: self.version > seen, timeout)
            return self.version, {k: self.data[k] for k, v in self.versions.items() if v > seen}


def newest_save(folder, mask="*.sav"):
    newest = None
    for path in folder.glob(mask):
        try:
            info = path.stat()
        except OSError:
            continue
        if newest is None or info.st_mtime_ns > newest[1]:
            newest = (path, info.st_mtime_ns, info.st_size)
    return newest


class Watcher:
    """Стежить за грою і збереженнями. Живі дані мають пріоритет."""

    def __init__(self, state, saves, ui, profile, game, allowed=lambda: False):
        self.allowed = allowed  # чи дозволено міняти активне завдання
        self.orders = queue.Queue(1)
        self.state, self.saves, self.ui = state, saves, ui
        self.profile, self.game = profile, game
        self.live = None
        self.done = self.warned = self.save = self.saved = None
        self.problem = None
        self.next_slow = self.next_rare = 0

    def run(self):
        while True:
            started = time.monotonic()
            try:
                self.tick(started)
            except Exception:  # один збій не має зупиняти клієнт
                traceback.print_exc()
                time.sleep(1)
            try:
                order = self.orders.get(timeout=max(0.02, FAST - (time.monotonic() - started)))
            except queue.Empty:
                continue
            order["answer"].put(self.obey(order["task"], order["step"]))

    def ask(self, task, step):
        """Викликає сервер: ставить команду в чергу й чекає, доки її виконає потік, що читає гру."""
        order = {"task": task, "step": step, "answer": queue.Queue(1)}
        try:
            self.orders.put_nowait(order)
            return order["answer"].get(timeout=5)
        except (queue.Full, queue.Empty):
            return msg("data.order_busy")

    def obey(self, task, step):
        """Перемикає активне завдання. Повертає None або причину відмови."""
        if not self.allowed():
            return msg("data.order_off")
        if not self.profile.switchable:
            return msg("data.order_view")
        if self.live is None or self.state.data.get("status", {}).get("source") != "live":
            return msg("data.order_silent")
        try:
            done = switch_cop(self.live, task) if isinstance(self.live, LiveCop) else switch(self.live, task, step)
        except (Refused, LiveError) as error:
            show(msg("pc.task_kept", error))
            return str(error)
        except Exception:
            traceback.print_exc()
            return msg("data.order_failed")
        self.next_slow = 0
        show(msg("pc.task_changed", task, step, msg("pc.task_yes") if done else msg("pc.task_no")))
        return None if done else msg("data.order_refused")

    def tick(self, now):
        slow = now >= self.next_slow
        if slow:
            self.state.update(control=self.profile.switchable and self.allowed())
            self.next_slow = now + SLOW
            self.read_saves()
        if self.live is None and not slow:
            return
        if not self.profile.live:  # пам'ять цієї гри ще не читаємо, усе береться зі збережень
            running = find_process(self.profile["process"]) is not None
            self.offline(msg("data.off_saves") if running else msg("data.off"))
            return
        try:
            if self.live is None:
                pid = find_process(self.profile["process"])
                if pid is None:
                    self.offline()
                    return
                self.live = READERS[self.profile["engine"]](pid, self.profile["process"], Path(self.profile["module"]).name,
                                     self.profile.memory, self.game)
                self.next_rare = 0
            self.read_live(slow, now)
        except LiveError as error:
            self.trouble(str(error))

    def trouble(self, reason):
        if reason != self.problem:
            show(msg("pc.live_trouble", reason))
            self.problem = reason
        if self.live is not None and find_process(self.profile["process"]) != self.live.pid:
            self.live.close()
            self.live = None
        if self.state.data.get("status", {}).get("source") == "live":
            # меню або завантаження рівня: останні дані лишаються на екрані
            self.state.update(status={"source": "wait", "reason": reason})
        elif self.live is None:
            self.offline(reason)

    def offline(self, reason=msg("data.off")):
        self.problem = None if reason == msg("data.off") else self.problem
        fields = {name: None for name in LIVE_ONLY}
        fields["status"] = {"source": "save" if self.save else "none", "reason": reason}
        if self.save:
            fields.update(self.save)
        self.state.update(**fields)

    def read_live(self, slow, now):
        live, ui = self.live, self.ui
        fields = {"motion": live.motion()}
        if isinstance(live, LiveCop):
            if slow or self.problem is not None:
                fields.update(live.fields(ui, self.saved))
        elif slow or self.problem is not None:
            player, contacts = live.player()
            locations = live.locations()
            here = next((s for s in locations if s["type"] == "actor_location"), None)
            self.community = player["community"]
            fields["level"] = here["level"] if here else ""
            fields["clock"] = live.now().strftime("%H:%M %d/%m/%Y")
            fields["sections"] = live.sections()
            fields["active"] = list(live.active_objective())
            fields["player"] = dict(ui.person(player), money=player["money"], items=player["items"])
            fields["contacts"] = [dict(ui.person(c, self.relation(c)), id=c["id"])
                                  for c in contacts]
            changers = live.level_changers() if any(s["arrow"] and s["level"] != fields["level"] for s in locations) else {}
            fields["locations"] = [
                {"type": s["type"], "object": s["object"], "hint": ui.tr(s["hint"]), "level": s["level"], "position": s["position"], "arrow": s["arrow"],
                 "way": self.way(s, changers) if s["arrow"] and s["level"] != fields["level"] else None}
                for s in locations if s["actual"] and not s["type"].startswith("actor_location")]
            articles = [a for a in live.articles() if a["id"] in ui.articles]
            known = [a["id"] for a in articles if a["type"] == "task"]
            fields["tasks"] = [self.task(t, known) for t in reversed(live.tasks())]
            fields["articles"] = [dict(ui.articles[a["id"]], id=a["id"], type=a["type"], read=a["read"])
                                  for a in articles if a["type"] != "task"]
            fields["news"] = [{"text": n["text"], "time": n["time"], "talk": n["talk"], "icon": ui.picture(n["icon"], n["rect"])}
                              for n in reversed(live.news())]
            fields["attitudes"] = ui.attitudes(player["reputation"], player["community"], lambda group: live.goodwill(None, group))
            fields["statistics"] = {
                name: [dict(d, name=ui.tr(d["key"]), text=ui.tr(d["text"])) for d in details]
                for name, details in live.statistics().items()}
        if now >= self.next_rare and not isinstance(live, LiveCop):
            self.next_rare = now + RARE
            fields["ranking"] = [dict(ui.person(r, None if r["actor"] else self.relation(r)), place=r["place"], actor=r["actor"]) for r in live.ranking()]
        fields["status"] = {"source": "live", "reason": ""}
        if self.problem is not None or self.state.data.get("status", {}).get("source") != "live":
            show(msg("pc.live_on", live.version))
            self.problem = None
        self.state.update(**fields)

    def way(self, spot, changers):
        """Перехід поточного рівня, через який лежить шлях до цілі на іншому рівні, і місце, куди він веде."""
        goal = self.live.far_vertex(spot["object"])
        if goal is None:
            return None
        ui = self.ui
        path = ui.route(self.live.vertex(self.live.actor()), goal)
        at = next((i for i in reversed(range(len(path))) if path[i] in changers), None)
        after = None if at is None else next((v for v in path[at:] if ui.level_of(v) != ui.level_of(path[at])), None)
        if after is None:
            return None
        return {"at": changers[path[at]], "level": ui.level_of(after), "next": ui.graph_points[after]}

    def relation(self, person):
        return self.ui.relation(self.live.goodwill(person["id"], person["community"]), person["community"], self.community)

    def task(self, task, known):
        ui, steps = self.ui, task["objectives"]
        return {
            "id": task["id"], "title": ui.tr(task["title"]), "received": task["received"],
            "left": ui.period(task["left"]) if task["left"] else None,
            "icon": ui.picture(steps[0]["icon"], steps[0]["rect"]) if steps else None,
            "articles": ui.task_articles(task["title"], steps[0]["article"] if steps else "", known),
            "steps": [{"text": ui.tr(s["text"]), "state": s["state"],
                       "spot": [s["map_type"], s["map_object"]] if s["map_type"] else None} for s in steps],
        }

    def read_saves(self):
        found = newest_save(self.saves, self.profile.save_mask)
        if not found or found == self.done:
            return
        try:
            data = self.profile.read_save(found[0])
        except (SaveError, OSError) as error:
            # Гра могла ще не дописати файл, тому спробуємо знову за секунду.
            if self.warned != found:
                show(msg("pc.save_later", found[0].name, error))
                self.warned = found
            return
        self.done = found
        data.update(profile="actor", community=0)
        self.saved = data
        self.save = {
            "level": self.ui.level_of(data["graph"]),
            "clock": data["game_time"].split(" ")[-1],
            "motion": {"position": data["position"], "heading": None, "health": data["health"]},
            "player": dict(self.ui.person(data), money=data["money"], items=data["items"]),
            "save": {"name": found[0].stem,
                     "time": time.strftime("%d.%m %H:%M", time.localtime(found[1] / 1e9))},
        }
        self.save.update(self.ui.from_save(data))
        self.state.update(save=self.save["save"])
        show(msg("pc.save_read", found[0].name))


def make_handler(state, ui, profile, ask, app):
    phones = collections.Counter()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = QUIET  # телефон, що зник із Wi-Fi, не має лишати потік назавжди
        disable_nagle_algorithm = True  # інакше кожен файл офлайн-пакета чекає зайві 40 мс

        def do_GET(self):
            url = urlsplit(self.path)
            if url.path == "/events":
                self.stream(parse_qs(url.query))
            elif url.path == "/ui.json":
                self.reply(200, ui.layout, "application/json")
            elif url.path == "/tex":
                self.texture(parse_qs(url.query))
            elif url.path == "/font":
                body = ui.font(parse_qs(url.query).get("n", [""])[0])
                self.reply(200 if body else 404, body or b"", "font/ttf", "max-age=604800" if body else "no-store")
            elif url.path == "/status.json" and self.client_address[0] == "127.0.0.1":
                self.reply(200, json.dumps(self.status()).encode(), "application/json")
            elif url.path in FILES:
                body = page_file(url.path)
                kind = KINDS[Path(FILES[url.path] or url.path).suffix]
                self.reply(200, body, kind + "; charset=utf-8")
            else:
                found = app.get(url.path, self.headers, url.query)
                if found is None:
                    self.reply(404, b"", "text/plain")
                else:
                    self.reply(*found[:3], proof=found[3])

        def status(self):
            with state.changed:
                now, saved = state.data.get("status", {}), state.data.get("save")
                # Браузер на цьому ж комп'ютері телефоном не рахуємо.
                count = sum(1 for address, n in phones.items() if n and address)
            return {"app": "stalker-pda", "profile": profile.id, "install": app.install, "pid": os.getpid(), "source": now.get("source", "none"),
                    "reason": now.get("reason", ""), "save": saved, "phones": count}

        def texture(self, query):
            name = query.get("n", [""])[0]
            numbers = re.fullmatch(r"(\d{1,5}),(\d{1,5}),(\d{1,5}),(\d{1,5})", query.get("r", [""])[0])
            body = ui.png(name, tuple(map(int, numbers.groups())) if numbers else None)
            if body is None:
                self.reply(404, b"", "text/plain")
            else:
                self.reply(200, body, "image/png", "max-age=604800")

        def do_POST(self):
            """Команди апки підписані. Сторінка в браузері має одну: {"task": завдання, "step": ціль}."""
            self.close_connection = True
            if self.path.startswith("/app/"):
                body = self.body()
                if body is not None:
                    code, out, proof = app.post(self.path, self.headers, body)
                    self.reply(code, out, "application/json; charset=utf-8", proof=proof)
                return
            host, port = self.connection.getsockname()[:2]
            address = self.headers.get("Host", "")
            if self.path != "/active":
                return self.reply(404, b"", "text/plain")
            if (address not in ["%s:%d" % (h, port) for h in (host, "localhost")]
                    or self.headers.get("Origin") != "http://" + address or self.headers.get("X-Stalker-PDA") != "1"):
                return self.reply(403, b"", "text/plain")
            if self.headers.get("Content-Type", "").split(";")[0].strip() != "application/json":
                return self.reply(415, b"", "text/plain")
            body = self.body()
            if body is None:
                return
            try:
                data = json.loads(body)
            except (ValueError, RecursionError):
                return self.reply(400, b"", "text/plain")
            if (not isinstance(data, dict) or set(data) != {"task", "step"} or type(data["step"]) is not int
                    or not 1 <= data["step"] < 100 or not isinstance(data["task"], str)
                    or not re.fullmatch(r"[\w.-]{1,128}", data["task"], re.A)):
                return self.reply(400, b"", "text/plain")
            problem = ask(data["task"], data["step"])
            body = json.dumps({"problem": problem}, ensure_ascii=False).encode("utf-8")
            self.reply(200 if problem is None else 409, body, "application/json; charset=utf-8")

        def body(self):
            """Тіло запиту або None, якщо вже відповіли відмовою."""
            size = self.headers.get("Content-Length", "")
            if not re.fullmatch(r"[0-9]{1,4}", size) or int(size) > 2048:
                return self.reply(413, b"", "text/plain")
            self.connection.settimeout(5)
            try:
                return self.rfile.read(int(size))
            except OSError:
                return None

        def reply(self, code, body, kind, cache="no-store", proof=None):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            if self.close_connection:
                self.send_header("Connection", "close")
            if proof:
                self.send_header("X-Pda-Proof", proof)
            self.end_headers()
            try:
                self.wfile.write(body)
            except OSError:
                self.close_connection = True

        def stream(self, query):
            self.close_connection = True
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            phone = self.client_address[0]
            # Вкладка на цьому ж комп'ютері приходить з тієї самої адреси, на яку звертається.
            local = phone.startswith("127.") or phone == self.connection.getsockname()[0]
            name = msg("pc.local_browser") if local else msg("pc.phone", phone)
            screen = [query.get(k, [""])[0] for k in "whd"]
            known = all(re.fullmatch(r"\d{1,5}(\.\d{1,6})?", v) for v in screen)
            show(msg("pc.joined", name, msg("pc.joined_screen", *tuple(screen)) if known else ""))
            if hasattr(socket, "TCP_USER_TIMEOUT"):
                # телефон, що зник із мережі, перестає рахуватися за 15 секунд
                self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_USER_TIMEOUT, 15000)
            seen = 0
            with state.changed:
                phones["" if local else phone] += 1
            try:
                while True:
                    seen, data = state.wait(seen, timeout=3)
                    if data:
                        message = "data: %s\n\n" % json.dumps(data, ensure_ascii=False)
                    else:
                        message = "event: alive\ndata: 1\n\n"
                    self.wfile.write(message.encode("utf-8"))
                    self.wfile.flush()
            except OSError:
                show(msg("pc.left", name))
            finally:
                with state.changed:
                    phones["" if local else phone] -= 1

        def log_message(self, *args):
            pass

    return Handler


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"  # у Windows це дозволило б двом програмам зайняти той самий порт

    def handle_error(self, request, client_address):
        # Телефон може зникнути будь-якої миті, це не помилка.
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


def restart():
    """Запускає клієнт наново з новими налаштуваннями, щойно піде відповідь на запит."""
    def run():
        sys.stdout.flush()
        os.execv(sys.executable, [sys.executable] + sys.argv)
    threading.Timer(0.5, run).start()


def build(ui, profile, game, saves, port, allowed=lambda: False, again=None):
    """Запускає читання гри й складання пакета. Повертає (сервер, пакет); сервер ще треба крутити."""
    state = State()
    page = hashlib.md5(b"".join(page_file(path) for path in sorted(FILES)))
    state.update(page=page.hexdigest())
    watcher = Watcher(state, saves, ui, profile, game, allowed)
    pages = {path: functools.partial(page_file, path) for path in FILES}
    bundle = Bundle(ui, pages, state)
    ask = watcher.ask
    if profile.book_only:
        ask = lambda task, step: msg("data.order_book")
    elif not profile.live:
        allowed = watcher.allowed = lambda: False
        ask = lambda task, step: msg("data.order_later")
    app = PhoneApp(bundle, profile, game, ask, again)
    state.update(install=app.install)
    server = Server(("0.0.0.0", port), make_handler(state, ui, profile, ask, app))
    if profile.book_only:
        state.update(status={"source": "none", "reason": msg("data.off_book")}, control=False)
    else:
        threading.Thread(target=watcher.run, daemon=True).start()
    threading.Thread(target=bundle.prepare, daemon=True).start()
    return server, bundle


def main():
    texts.use(settings.load()["language"])
    parser = argparse.ArgumentParser(description=word("pc.arg_about"))
    parser.add_argument("--profile", help=word("pc.arg_profile"))
    parser.add_argument("--game", type=Path, help=word("pc.arg_game"))
    parser.add_argument("--saves", type=Path, help=word("pc.arg_saves"))
    parser.add_argument("--port", type=int, help=word("pc.arg_port", settings.PORT))
    parser.add_argument("--control", action="store_true", help=word("pc.arg_control"))
    parser.add_argument("--from-launcher", action="store_true", help=word("pc.arg_launcher"))
    parser.add_argument("--version", action="version", version="STALKER PDA " + texts.VERSION, help=word("pc.arg_version"))
    args = parser.parse_args()
    # Запуск у терміналі не залежить від того, що вибрано в лаунчері.
    config = settings.load() if args.from_launcher else {"profile": "soc", "port": settings.PORT, "folders": {}}
    args.profile = args.profile or config["profile"]
    args.port = args.port or config["port"]

    profiles, errors = load_profiles()
    for path, reason in errors:
        show(msg("pc.profile_skipped", path, reason))
    profile = profiles.get(args.profile)
    if profile is None:
        leave(msg("pc.no_profile", args.profile, ", ".join(sorted(profiles))))
    game = args.game or settings.game_folder(profile, config)
    if game is None:
        leave(msg("pc.no_game"))
    profile.language = config.get("game_languages", {}).get(profile.id, profile.language)
    missing = profile.missing(game)
    if missing:
        leave(msg("pc.not_this_game", game, missing, profile.name))
    try:
        saves = args.saves or (None if profile.book_only else profile.saves_dir(game))
        show(msg("pc.reading", game))
        ui = open_ui(game, profile)
    except ProfileError as error:
        leave(msg("pc.profile_error", profile.name, error))
    except (KeyError, ValueError, OSError) as error:
        what = msg("pc.no_file", error) if isinstance(error, KeyError) else str(error)
        leave(msg("pc.profile_unfit", profile.name, what))
    try:
        # Позначку в лаунчері можна міняти, не перезапускаючи службу.
        server, _bundle = build(ui, profile, game, saves, args.port,
                                lambda: args.control or args.from_launcher and settings.load()["control"],
                                restart if args.from_launcher else None)
    except OSError as error:
        leave(msg("pc.port_taken", args.port, error))

    show(msg("pc.book_only") if profile.book_only else msg("pc.saves_at", saves))
    show(msg("pc.open_at", default_address() or "127.0.0.1", args.port))
    show(msg("pc.stop_key"))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        show(msg("pc.stopped"))


if __name__ == "__main__":
    main()
