"""Офлайн-пакет для апки: перелік усього, що потрібно PDA без комп'ютера, з хешами.

Самі файли апка завантажує за тими самими адресами, якими користується сторінка.
"""
import hashlib
import json
import threading
import traceback
from urllib.parse import quote


def texture_path(region):
    """Адреса картинки, така сама, як її складає pda.js."""
    return "/tex?n=%s&r=%d,%d,%d,%d" % ((quote(region[0], safe="~!*'()"),) + tuple(region[1:5]))


def regions(data):
    """Усі картинки в довільних даних: [назва, x, y, ширина, висота]."""
    if isinstance(data, dict):
        for value in data.values():
            yield from regions(value)
    elif isinstance(data, (list, tuple)):
        if len(data) == 5 and isinstance(data[0], str) and all(type(v) in (int, float) for v in data[1:]):
            yield tuple(data)
        else:
            for value in data:
                yield from regions(value)


class Bundle:
    def __init__(self, ui, pages, state):
        self.ui, self.pages, self.state = ui, pages, state
        self.book = json.dumps(ui.book_data(), ensure_ascii=False).encode("utf-8")
        self.known = {}        # картинка -> (хеш, розмір) або None, якщо її немає
        self.done = self.total = 0
        self.ready = False
        self.lock = threading.Lock()

    def prepare(self):
        """Перший раз розпаковує всі картинки в кеш, це може тривати хвилину; далі лише читає."""
        ui = self.ui
        wanted = set(regions([json.loads(ui.layout), json.loads(self.book), ui.characters, ui.task_icons]))
        self.total = len(wanted)
        for region in sorted(wanted):
            try:
                self.look(region)
            except Exception:  # одна зіпсована картинка не має лишити апку без пакета
                traceback.print_exc()
                self.known[region] = None
            self.done += 1
        ui.held = None  # велика текстура карти більше не потрібна
        self.ready = True

    def look(self, region):
        if region not in self.known:
            body = self.ui.png(region[0], tuple(region[1:]))
            self.known[region] = self.entry(body) if body else None
        return self.known[region]

    @staticmethod
    def entry(body):
        return hashlib.sha256(body).hexdigest(), len(body)

    def manifest(self, install, name):
        head = {"install": install, "name": name, "book_only": bool(json.loads(self.ui.layout).get("book")), "ready": self.ready, "done": self.done, "total": self.total}
        if not self.ready:
            return head
        with self.lock:
            with self.state.changed:
                shown = [self.state.data.get(k) for k in ("news", "tasks", "contacts", "statistics", "war", "player")]
            for region in set(regions(shown)):
                self.look(region)
            files = {texture_path(r): e for r, e in self.known.items() if e}
        files.update({path: self.entry(read()) for path, read in self.pages.items()})
        files["/ui.json"] = self.entry(self.ui.layout)
        files["/book.json"] = self.entry(self.book)
        layout = json.loads(self.ui.layout)
        for font in layout["fonts"]:
            body = self.ui.font(font)
            if body:
                files["/font?n=%s&v=%s" % (font, layout["font_version"])] = self.entry(body)
        head["files"] = [{"path": p, "hash": h, "size": s} for p, (h, s) in sorted(files.items())]
        head["version"] = hashlib.sha256(json.dumps(head["files"]).encode()).hexdigest()
        return head
