"""Збирає вигляд PDA з файлів гри: розмітку, тексти, карти й текстури.

Нічого з ресурсів гри не лежить у проєкті: PNG складаються в ~/.cache/stalker-pda.
"""
import functools
import hashlib
import heapq
import json
import os
import re
import struct
import threading
from pathlib import Path

import fonts
from game_files import CYRILLIC, SCRIPTS, GameFiles, codec, languages
from profiles import DATA_DIR, write_json
from textures import TextureError, dds_size, to_png
from texts import msg, show

CACHE = DATA_DIR / "cache" if os.name == "nt" else Path.home() / ".cache/stalker-pda"
# Шрифти, які вміє рушій: назва в розмітці -> розділи fonts.ltx
FONTS = {"letterica16": ("ui_font_letterica16_russian", 16), "letterica18": ("ui_font_letterica18_russian", 18),
         "letterica25": ("ui_font_letter_25", 25), "graffiti22": ("ui_font_graffiti22_russian", 22)}
FONT_VERSION = hashlib.md5(Path(fonts.__file__).read_bytes()).hexdigest()[:8]  # змінився спосіб, змінився й кеш
UNITS = {"month": "ui_st_months", "day": "ui_st_days", "hour": "ui_st_hours", "minute": "ui_st_mins",
         "second": "ui_st_secs"}
ITEM_SHEET = "ui/ui_icon_equipment"
RELATION_COLORS = {"enemy": "#ff0000", "indifferent": "#c0c0c0", "friendly": "#00ff00"}  # записані в самій грі
FRAME_PARTS = ("", "_e", "_t", "_h", "_d", "_b", "_back", "_l", "_r", "_lt", "_rt", "_lb", "_rb")
TAG = re.compile(r"<!--.*?-->|<\?.*?\?>|<(/?)([\w.:-]+)((?:\s+[\w:-]+\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s>/]+))*)\s*(/?)>", re.S)
ATTRIBUTE = re.compile(r"([\w:-]+)\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s>/]+))")
ENTITIES = (("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"'), ("&apos;", "'"), ("&amp;", "&"))


def parse_xml(text):
    """Розбирає XML гри. Він буває без лапок і з хибними коментарями, тому стандартний не годиться."""
    root = {"t": "", "a": {}, "x": "", "c": []}
    stack = [root]
    pos = 0
    for match in TAG.finditer(text):
        stack[-1]["x"] += text[pos:match.start()]
        pos = match.end()
        if match.group(2) is None:
            continue
        closing, name, attributes, single = match.groups()
        if closing:
            for depth in range(len(stack) - 1, 0, -1):
                if stack[depth]["t"] == name:
                    del stack[depth:]
                    break
            continue
        node = {"t": name, "a": {k: a or b or c for k, a, b, c in ATTRIBUTE.findall(attributes)},
                "x": "", "c": []}
        stack[-1]["c"].append(node)
        if not single:
            stack.append(node)
    return root


def walk(node):
    for child in node["c"]:
        yield child
        yield from walk(child)


def child(node, name):
    return next((c for c in node["c"] if c["t"] == name), None)


def clean(text):
    text = text.strip()
    for code, char in ENTITIES:
        text = text.replace(code, char)
    return re.sub(r"&#(\d{1,6});", lambda m: chr(int(m.group(1))), text) if "&#" in text else text


def sign_color(value, limit):
    """Кольори гри для репутації та ставлення: зелений вище межі, червоний нижче, між ними сірий."""
    return "#00ff00" if value > limit else "#ff0000" if value < -limit else "#c0c0c0"


def reveal(text, row):
    """Повертає в розмітку рядок списку, який розробники гри закоментували."""
    part = r"(?:(?!-->).)*"
    return re.sub(r'<!--(%s\bid="%s"%s)-->' % (part, re.escape(row), part), r"\1", text, flags=re.S)


def texture_name(text):
    return text.strip().replace("\\", "/").lower()


def same_sides(windows):
    """Деякі моди міняють місцями назви лівої й правої половини вікна. Сторінка чекає назв оригінальної гри."""
    def node(tree, name):
        return next((c for c in tree.get("c", ()) if c["t"] == name), {"a": {}})

    def size(item, key):
        try:
            return float(item["a"].get(key, 0))
        except ValueError:
            return 0

    def swap(tree, *tails):
        for item in tree.get("c", ()):
            side, _, tail = item["t"].partition("_")
            if side in ("left", "right") and tail in tails:
                item["t"] = ("right_" if side == "left" else "left_") + tail

    book, stats = windows.get("encyclopedia", {}), windows.get("actor_statistic", {})
    if size(node(book, "right_frame_window"), "width") > size(node(book, "left_frame_window"), "width") > 0:
        swap(book, "frame_window", "frame_line", "auto_static")
    wide = max((size(c, "x") for c in stats.get("c", ()) if c["t"] == "right_auto_static"), default=0)
    if wide > size(node(stats, "chicon_frame_window"), "width") > 0:
        swap(stats, "auto_static")


def level_rect(bound, rect):
    """Місце рівня на загальній карті у формі самого рівня.

    Плани в текстурах гри стиснуті до сторін-степенів двійки, і справжню форму їм повертають розміри рівня в метрах.
    У підземеллі X16 місце на карті записано квадратом, хоча рівень уп'ятеро довший за свою ширину, тому план виходив стиснутим.
    """
    wide, tall = rect[2] - rect[0], rect[3] - rect[1]
    if min(wide, tall, bound[2] - bound[0], bound[3] - bound[1]) <= 0:
        return rect
    shape = (bound[2] - bound[0]) / (bound[3] - bound[1])
    if abs(wide / tall / shape - 1) < 0.02:
        return rect
    w, h = min(wide, tall * shape) / 2, min(tall, wide / shape) / 2
    x, y = (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2
    return [round(v, 4) for v in (x - w, y - h, x + w, y + h)]


def game_languages(game_dir, profile):
    """(мова, якою PDA говорить без вибору людини, усі мови з файлів гри).

    Перелік файлів в архівах читається кілька секунд, тому відповідь для незмінених архівів лежить у кеші."""
    archives = profile.archives(game_dir)
    known, key = CACHE / "languages.json", hashlib.md5(repr([(str(p), p.stat().st_size, p.stat().st_mtime) for p in archives]
                                                             + [profile["engine"], profile["languages"]]).encode()).hexdigest()
    try:
        saved = json.loads(known.read_text("utf-8"))
        saved = saved if isinstance(saved, dict) else {}
    except (OSError, ValueError):
        saved = {}
    layers = profile["layers"] or {}
    steady = not layers.get("addons") and not (Path(game_dir) / (layers.get("loose") or "gamedata")).is_dir()
    if steady and isinstance(saved.get(key), list) and len(saved[key]) == 2:
        return saved[key][0], saved[key][1]
    old = profile["engine"] == "xray-1.0"
    files, folder = GameFiles(game_dir, archives, profile["layers"]), "config/" if old else "configs/"
    found = languages(files, folder + "text/")
    name = folder + "localization.ltx"
    table = re.search(rb"^\s*language\s*=\s*(\w+)", files.read(name), re.M) if files.exists(name) and profile["engine"] != "ix-ray" else None
    usual = [table.group(1).decode().lower()] if table else []
    result = next((x for x in usual + (profile["languages"] or []) if x in found), None), sorted(found)
    if steady:
        write_json(known, dict(saved, **{key: result}))
    return result


def open_ui(game_dir, profile):
    """Вигляд PDA цієї гри: його складає код того рушія, який назвав профіль."""
    if profile["engine"] == "ix-ray":
        from pda_cop import CopUi
        return CopUi(game_dir, profile)
    if profile["engine"] == "xray-1.6":
        from pda_pripyat import PripyatUi
        return PripyatUi(game_dir, profile)
    if profile["engine"] == "xray-1.5":
        from pda_clearsky import ClearSkyUi
        return ClearSkyUi(game_dir, profile)
    return PdaUi(game_dir, profile)


def read_levels(data):
    """Початок графа гри: (назва рівня за його номером, скільки точок, де починаються точки)."""
    _version, count = struct.unpack_from("<BH", data)
    pos = 11 + 16
    levels = {}
    total = data[pos]
    pos += 1
    for _ in range(total):
        end = data.index(b"\0", pos)
        name = data[pos:end].decode("cp1251").lower()
        pos = end + 1 + 12
        number = data[pos]
        pos = data.index(b"\0", pos + 1) + 1 + 16
        levels[number] = name
    return levels, count, pos


class PdaUi:
    FONTS, FONT_VERSION = FONTS, FONT_VERSION

    def __init__(self, game_dir, profile):
        archives = profile.archives(game_dir)
        self.config = profile["ui"]
        self.files = GameFiles(game_dir, archives, profile["layers"])
        # Нові архіви або інша тека гри дають інший кеш.
        stamp = "|".join("%s:%d:%d" % (p, p.stat().st_size, p.stat().st_mtime)
                         for p in archives)
        stamp += str(self.files.loose or "")
        for name, entry in sorted(self.files.index.items()) if profile["layers"] else ():
            if len(entry) == 1 and name.startswith(("textures/", "config/ui/", "config/fonts")):  # розпаковані файли мода
                info = os.stat(entry[0])
                stamp += "|%s:%d:%d" % (entry[0], info.st_size, info.st_mtime)
        self.cache = CACHE / hashlib.md5(stamp.encode()).hexdigest()[:12]
        self.cache.mkdir(parents=True, exist_ok=True)
        self.texts = {}
        self.regions = {}
        self.sizes = {}
        self._load_texts(profile.language)
        self._load_keys(profile.saves_dir(game_dir).parent / "user.ltx")
        self._load_regions()
        self.maps = self._load_maps()
        self.icons = {}
        self._load_icons()
        self.articles = self._load_articles()
        self.characters = self._load_characters()
        self.relations = self._load_relations()
        self.graph_levels = self._load_graph()
        for name in FONTS:  # перший раз це дві-три секунди, далі шрифти беруться з кешу
            self.font(name)
        self.groups = self._groups()
        self.layout = json.dumps(self._layout(), ensure_ascii=False).encode("utf-8")

    def book_data(self):
        """Наповнення енциклопедії."""
        from book import Book
        return Book(self).data

    @property
    def lettering(self):
        """(кодування, закінчення назви аркушів літер) вибраної мови."""
        return SCRIPTS.get(self.language, CYRILLIC)

    # Читання файлів

    def text_file(self, name):
        data = self.files.read(name)
        if data[:3] == b"\xef\xbb\xbf":
            data = data[3:]
        return data.decode(codec(name), "replace")

    def xml(self, name, depth=0):
        text = self.text_file("config/" + name)

        def include(match):
            path = match.group(1).replace("\\", "/").lower()
            if depth > 4 or not self.files.exists("config/" + path):
                return ""
            return self.xml(path, depth + 1)

        return re.sub(r'#include\s+"([^"]+)"', include, text)

    def ltx(self, name):
        sections = {}
        section = {}
        for line in self.text_file("config/" + name).splitlines():
            line = line.split(";")[0].strip()
            if line.startswith("["):
                section = sections.setdefault(line[1:].split("]")[0].strip().lower(), {})
            elif "=" in line:
                key, value = line.split("=", 1)
                section[key.strip().lower()] = value.strip()
        return sections

    def _load_icons(self):
        """Де на аркуші спорядження лежить іконка кожного предмета, у клітинках 50 на 50."""
        own, parents = {}, {}

        def read(name, depth=0):
            section = None
            for line in self.text_file(name).splitlines():
                line = line.split(";")[0].strip()
                include = re.match(r'#include\s+"([^"]+)"', line)
                if include and depth < 8:
                    path = name.rsplit("/", 1)[0] + "/" + include.group(1).replace("\\", "/").lower()
                    if self.files.exists(path):
                        read(path, depth + 1)
                    section = None
                elif line.startswith("["):
                    title, _, base = line[1:].partition("]")
                    section = title.strip().lower()
                    own.setdefault(section, {})
                    parents[section] = [b.strip().lower() for b in base.lstrip(" :").split(",") if b.strip()]
                elif section and line.lower().startswith("inv_grid_") and "=" in line:
                    key, value = line.split("=", 1)
                    if value.strip().isdigit():
                        own[section][key.strip().lower()] = int(value)
                elif section and re.match(r"(inv_name|class)\s*=", line, re.I):
                    key, value = line.split("=", 1)
                    own[section][key.strip().lower()] = value.strip().strip('"')

        def full(section, depth=0):
            out = {}
            for base in parents.get(section, []) if depth < 20 else []:
                out.update(full(base, depth + 1))
            out.update(own.get(section, {}))
            return out

        read("config/" + self.config["items"])
        every = {section: full(section) for section in own}
        self.item_names = {s: self.texts[v["inv_name"]] for s, v in every.items() if v.get("inv_name") in self.texts}
        self.classes = {s: v["class"] for s, v in every.items() if v.get("class")}
        sheet = self.region(ITEM_SHEET)
        if not sheet:
            return
        for section in own:
            grid = every[section]
            cells = [grid.get("inv_grid_" + k) for k in ("x", "y", "width", "height")]
            if None not in cells and cells[2] and cells[3]:
                x, y, w, h = (50 * c for c in cells)
                self.icons[section] = (ITEM_SHEET, x, y, min(w, sheet[3] - x), min(h, sheet[4] - y))

    # Довідники

    def _load_texts(self, chosen=None):
        table = self.ltx(self.config["localization"]).get("string_table", {})
        self.language = table.get("language", "eng")
        self._load_language(table)
        if chosen and chosen != self.language and chosen in languages(self.files, "config/text/"):
            self.language = chosen  # чого в ній немає, лишається мовою гри
            self._load_language(table)

    def _load_language(self, table):
        listed = ["config/text/%s/%s.xml" % (self.language, f.strip().lower())
                  for f in table.get("files", "").split(",")]
        folder = "config/text/%s/" % self.language
        for name in sorted(n for n in self.files.index if n.startswith(folder)) + listed:
            if not self.files.exists(name):
                continue
            for node in walk(parse_xml(self.text_file(name))):
                if node["t"] == "string" and "id" in node["a"]:
                    text = child(node, "text")
                    if text:
                        self.texts[node["a"]["id"]] = clean(text["x"])

    def _load_keys(self, path):
        """Замість $$ACTION_jump$$ гра пише клавішу, яку призначив гравець."""
        keys = {}
        try:
            lines = path.read_text("cp1251", "replace").splitlines()
        except OSError:
            return
        for line in lines:
            words = line.split()
            if len(words) == 3 and words[0].startswith("bind"):
                keys.setdefault(words[1].lower(), []).append(re.sub("^k", "", words[2]))
        for name, text in self.texts.items():
            if "$$ACTION_" in text:
                self.texts[name] = re.sub(r"\$\$ACTION_(\w+)\$\$", lambda m: " , ".join(keys.get(m.group(1).lower(), [])), text)

    def tr(self, key):
        return self.texts.get(key.strip(), key.strip())

    def _load_regions(self):
        """Іменовані прямокутники текстур: назва -> (файл, x, y, ширина, висота)."""
        for name in sorted(self.files.index):
            if not re.match(r"config/ui/(textures_descr/[^/]*|ui_[^/]*)\.xml$", name):  # перша тека буває в модів
                continue
            tree = parse_xml(self.text_file(name))
            sheet = next((n for n in walk(tree) if n["t"] == "file_name"), None)
            if sheet is None:
                continue
            for node in walk(tree):
                a = node["a"]
                if node["t"] == "texture" and "id" in a:
                    try:  # у модах трапляються дробові числа й недописані рядки
                        place = [int(float(a[k])) for k in ("x", "y", "width", "height")]
                    except (KeyError, ValueError):
                        continue
                    self.regions[a["id"].lower()] = (texture_name(sheet["x"]), *place)

    def region(self, name):
        name = texture_name(name)
        if name in self.regions:
            return self.regions[name]
        path = "textures/%s.dds" % name
        if not self.files.exists(path):
            return None
        if name not in self.sizes:
            self.sizes[name] = dds_size(self.files.read(path))
        return (name, 0, 0) + self.sizes[name]

    def _load_maps(self):
        maps = {}
        config = self.ltx(self.config["maps"])
        levels = set(self._level_names())
        for name, values in config.items():
            if "bound_rect" not in values or "texture" not in values:
                continue
            # у файлах гри трапляється кома замість крапки, тож беруться перші чотири числа
            bound = [float(v) for v in values["bound_rect"].split(",")[:4]]
            entry = {"texture": self.region(values["texture"]), "bound": bound}
            if name != "global_map":
                if name not in levels:
                    continue
                entry["global"] = level_rect(bound, [float(v) for v in values["global_rect"].split(",")[:4]])
                entry["name"] = self.tr(name)
            else:
                entry["max_zoom"] = float(values.get("max_zoom", 6))
            if entry["texture"]:
                maps[name] = entry
        return maps

    def _level_names(self):
        names = []
        active = False
        for line in self.text_file("config/" + self.config["maps"]).splitlines():
            line = line.split(";")[0].strip().lower()
            if line.startswith("["):
                active = line == "[%s]" % self.config["levels_section"].lower()
            elif active and line:
                names.append(line)
        return names

    def _load_articles(self):
        articles = {}
        self.task_icons = []
        self.article_groups, self.article_types = {}, {}
        for name in self.files.index:
            if not name.startswith("config/gameplay/") or not name.endswith(".xml"):
                continue
            text = self.text_file(name)
            if "<article " not in text and "<game_task" not in text:
                continue
            for node in walk(parse_xml(text)):
                if node["t"] == "icon" and "character_desc" not in name:
                    a = node["a"]
                    sized = all(a.get(k, "").isdigit() for k in ("x", "y", "width", "height"))
                    self.task_icons.append(self.picture(node["x"], [int(a[k]) for k in ("x", "y", "width", "height")] if sized else None))
                if node["t"] != "article" or "id" not in node["a"]:
                    continue
                body, image = child(node, "text"), child(node, "texture")
                item, picture = child(node, "ltx"), None
                if item:  # замість картинки названо предмет, тоді гра бере його іконку
                    picture = self.icons.get(item["x"].strip().lower())
                elif image:
                    a = image["a"]
                    picture = self.region(image["x"])
                    if picture and "width" in a:
                        picture = (picture[0], picture[1] + int(a.get("x", 0)), picture[2] + int(a.get("y", 0)),
                                   int(a["width"]), int(a["height"]))
                self.article_groups[node["a"]["id"]] = node["a"].get("group", "")
                self.article_types[node["a"]["id"]] = node["a"].get("article_type", "encyclopedia").strip().lower()
                articles[node["a"]["id"]] = {
                    "name": self.tr(node["a"].get("name", "")),
                    "group": [self.tr(g) for g in node["a"].get("group", "").split("/") if g],
                    "text": self.tr(clean(body["x"])) if body else "",
                    "image": picture,
                }
        return articles

    def _load_characters(self):
        characters = {}
        for name in self.files.index:
            if not name.startswith("config/gameplay/character_desc"):
                continue
            for node in walk(parse_xml(self.text_file(name))):
                if node["t"] == "specific_character" and "id" in node["a"]:
                    icon, bio = child(node, "icon"), child(node, "bio")
                    plain = {k: (child(node, k) or {"x": ""})["x"].strip() for k in ("name", "class", "community", "rank", "reputation")}
                    characters[node["a"]["id"]] = {
                        **plain,
                        "icon": self.region(icon["x"]) if icon else None,
                        "bio": self.texts.get(bio["x"].strip(), "") if bio else "",
                    }
        return characters

    def _load_relations(self):
        """Сходинки рангів і репутації та перелік угруповань."""
        config = self.ltx(self.config["relations"])
        main = config["game_relations"]
        communities = [v.strip() for v in main["communities"].split(",")]
        order = communities[::2]
        return {
            "rank": self._scale(main["rating_names"]),
            "reputation": self._scale(main["reputation_names"]),
            "reputations": {name: [int(float(v)) for v in row.split(",") if v.strip()]
                            for name, row in config.get("reputation_relations", {}).items()},
            # ставлення угруповання (рядок) до угруповання (стовпець)
            "communities": {name: [int(float(v)) for v in row.split(",") if v.strip()]
                            for name, row in config["communities_relations"].items()},
            "goodwill": self._scale(main["goodwill_names"]),
            # у пам'яті гри номер угруповання це його місце в списку
            "order": order,
        }

    @staticmethod
    def _scale(text):
        parts = [p.strip() for p in text.split(",")]
        return [(name, float(limit)) for name, limit in zip(parts[::2], parts[1::2] + ["inf"])]

    def step(self, scale, value):
        return self.tr(next(name for name, limit in self.relations[scale] if value < limit))

    def community(self, index):
        order = self.relations["order"]
        return order[index] if 0 <= index < len(order) else ""

    def _groups(self):
        """Угруповання, які гра перелічує в подробицях репутації. У ТЧ цей список вимкнено підкресленням."""
        path = self.config["windows"].get("actor_statistic")
        lists = [n for n in walk(parse_xml(self.xml(path))) if n["t"].lstrip("_") == "relation_communities_list"] if path else []
        return [clean(r["x"]) for r in lists[0]["c"] if r["t"] == "r"] if lists else []

    def _load_graph(self):
        """Граф гри: рівень кожної точки й з'єднання між ними. Так видно, де гравець і куди йти."""
        self.graph_edges, self.graph_closed, self.graph_points = [], set(), []
        try:
            data = self.files.read("game.graph")
        except KeyError:
            return []
        levels, count, pos = read_levels(data)
        # Де гравець може ходити: чотири типи місцевості, 255 означає будь-який.
        name, section = self.config["terrain"]
        rules = re.search(r"^\[%s\][^\[]*" % re.escape(section), self.text_file("config/" + name), re.M)
        rules = re.findall(r"^\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", rules.group(0) if rules else "", re.M)
        rules = [[int(v) for v in rule] for rule in rules] or [[255] * 4]
        out = []
        for i in range(count):
            vertex = pos + 42 * i
            out.append(levels.get(data[vertex + 24], ""))
            x, _y, z = struct.unpack_from("<3f", data, vertex)
            self.graph_points.append([round(x, 1), round(z, 1)])
            kinds = data[vertex + 28:vertex + 32]
            if not any(all(r in (255, k) for r, k in zip(rule, kinds)) for rule in rules):
                self.graph_closed.add(i)
            start, edges = struct.unpack_from("<I", data, vertex + 32)[0], data[vertex + 40]
            self.graph_edges.append([struct.unpack_from("<Hf", data, pos + start + 6 * k) for k in range(edges)])
        return out

    @functools.lru_cache(64)
    def route(self, start, goal):
        """Найкоротший шлях графом гри, список точок від start до goal."""
        best, back, queue = {start: 0}, {}, [(0, start)]
        while queue:
            length, vertex = heapq.heappop(queue)
            if vertex == goal:
                path = [goal]
                while path[-1] != start:
                    path.append(back[path[-1]])
                return path[::-1]
            if length > best[vertex] or vertex >= len(self.graph_edges):
                continue
            for other, distance in self.graph_edges[vertex]:
                if other not in self.graph_closed and length + distance < best.get(other, float("inf")):
                    best[other], back[other] = length + distance, vertex
                    heapq.heappush(queue, (length + distance, other))
        return []

    def level_of(self, vertex):
        return self.graph_levels[vertex] if 0 <= vertex < len(self.graph_levels) else ""

    # Опис для телефона

    def _layout(self):
        windows, used = {}, {}

        def use(text):
            for part in FRAME_PARTS:
                name = texture_name(text) + part
                if name not in used:
                    region = self.region(name)
                    if region:
                        used[name] = region

        def convert(node):
            out = {"t": node["t"], "a": node["a"]}
            if "hint" in node["a"]:
                out["a"] = dict(node["a"], hint=self.tr(node["a"]["hint"]))
            text = clean(node["x"])
            if node["t"].startswith("texture") or node["t"] == "base_texture":
                out["x"] = texture_name(text)
                use(text)
            elif text:
                out["x"] = self.tr(text)
            children = [convert(c) for c in node["c"]
                        if not c["t"].startswith(("_", "notused")) or c["t"] == "_biography_list"]
            if children:
                out["c"] = children
            return out

        for name, path in self.config["windows"].items():
            tree = convert(parse_xml(reveal(self.xml(path), "reputation")))
            windows[name] = next(c for c in tree["c"])
        same_sides(windows)
        spots = {}
        nodes = child(parse_xml(self.xml(self.config["map_spots"])), "map_spots")
        by_name = {}
        for node in nodes["c"]:
            by_name.setdefault(node["t"], node)
        for name, node in by_name.items():
            link = child(node, "level_map")
            spot = by_name.get(link["a"].get("spot")) if link else None
            image = child(spot, "texture") if spot else None
            if not image:
                continue
            region, a = self.region(image["x"]), image["a"]
            if region and "width" in a:
                region = (region[0], region[1] + int(a["x"]), region[2] + int(a["y"]), int(a["width"]), int(a["height"]))
            if region:
                s = spot["a"]
                arrow = by_name.get(link["a"].get("pointer"))
                spots[name] = {"arrow": self._arrow(arrow) if arrow else None, "texture": region, "w": float(s.get("width", region[3])),
                               "h": float(s.get("height", region[4])), "heading": s.get("heading") == "1",
                               "pulse": self._pulse(s.get("xform_anim")), "stretch": s.get("stretch") == "1", "scale": s.get("scale") == "1",
                               "hint": self.tr(node["a"].get("hint", ""))}
        # Рамка навколо мітки активної цілі, гра завжди бере саме цю.
        node = by_name.get("level_map_spot_border")
        border = node and self._arrow(node)
        if border:
            spots["border"] = {"texture": border["texture"], "w": float(node["a"]["width"]), "h": float(node["a"]["height"]),
                               "stretch": True, "scale": False, "heading": False, "hint": ""}
        # Текстури, назви яких записані в самій грі, а не в розмітці.
        for name in ("ui_icons_newPDA_showmap", "ui_icons_PDA_subtask_active", "ui_icons_PDA_subtask_failed",
                     "ui_icons_PDA_subtask_accomplished", "ui/ui_pda_over_list"):
            use(name)
        return {"windows": windows, "textures": used, "spots": spots, "maps": self.maps,
                "fonts": {name: size for name, (_section, size) in FONTS.items()},
                "font_version": self.FONT_VERSION + self.lettering[1],
                "blink": {name: self._animation(name) for name in ("ui_too_slow_blinking", "ui_btn_hint")},
                "words": {k: self.tr(k) for k in (
                    "ui_st_time_remains", "st_map_actor", "st_detail_list_for_monsterkills",
                    "st_detail_list_for_stalkerkills", "st_detail_list_for_quests",
                    "st_detail_list_for_community_relations")}}

    def _arrow(self, node):
        """Стрілка на краю карти: шматок текстури, розмір і колір."""
        image = child(node, "texture")
        if not image:
            return None
        a = image["a"]
        region = self.region(image["x"])
        if not region or not all(k in a for k in ("x", "y", "width", "height")):
            return None
        return {"texture": (region[0], region[1] + int(a["x"]), region[2] + int(a["y"]), int(a["width"]), int(a["height"])),
                "color": [int(a.get(k, 255)) for k in "rgb"]}

    def _pulse(self, name):
        """Анімація нової мітки: тривалість і [[частка часу, масштаб], ...]. Червоний канал 64 це звичайний розмір."""
        found = self._keys(name) if name else None
        if not found:
            return None
        fps, frames, keys = found
        return {"time": round(frames / fps, 2), "keys": [[round(f / (frames - 1), 3), (c >> 16 & 255) / 64] for f, c in keys]}

    def _animation(self, name):
        """Світлова анімація гри: тривалість у секундах і [[частка часу, непрозорість], ...]."""
        found = self._keys(name)
        if not found:
            return None
        fps, frames, keys = found
        return {"time": round(frames / fps, 2), "keys": [[round(f / (frames - 1), 3), round((c >> 24) / 255, 2)] for f, c in keys]}

    def _keys(self, name):
        try:
            data = self.files.read("lanims.xr")
            pos = data.index(name.encode() + b"\0") + len(name) + 1
            fps, frames, _chunk, _size, count = struct.unpack_from("<fIIII", data, pos)
            keys = struct.unpack_from("<" + "II" * count, data, pos + 20)
        except (KeyError, ValueError, struct.error):
            return None
        if not 0 < fps < 1000 or not 1 < frames < 100000:
            return None
        return fps, frames, list(zip(keys[::2], keys[1::2]))

    def font(self, name):
        """Шрифт гри як TTF або None, якщо аркуша літер немає."""
        if name not in self.FONTS:
            return None
        target = self.cache / ("%s-%s%s.ttf" % (name, self.FONT_VERSION, self.lettering[1]))
        if target.exists() and target.stat().st_size:
            return target.read_bytes()
        try:
            section = self.ltx(self.config["fonts"])[self.FONTS[name][0]]
            sheets = ["textures/" + texture_name(section[key]) for key in ("texture1600", "texture")]
            encoding, letters = self.lettering if self.files.exists(sheets[0] + self.lettering[1] + ".dds") else CYRILLIC
            sheets = [sheet + letters for sheet in sheets]
            texts = [self.files.read(sheet + ".ini").decode("cp1251", "replace") for sheet in sheets]
            body = fonts.build("PDA " + name, self.files.read(sheets[0] + ".dds"), *texts, encoding=encoding)
        except (KeyError, ValueError, IndexError, ZeroDivisionError, struct.error, TextureError) as error:
            show(msg("pc.font_failed", name, "%r" % error))
            return None
        self._store(target, body)
        return body

    @staticmethod
    def _store(target, body):
        part = target.with_name("%s.%d.part" % (target.name, threading.get_ident()))
        part.write_bytes(body)
        try:
            part.replace(target)
        except PermissionError:  # у Windows файл не замінити, поки його читає інший потік
            part.unlink(missing_ok=True)
            if not target.exists():
                raise

    def png(self, name, rect):
        """PNG прямокутника текстури з кешу або з архіву гри. None, якщо такої текстури немає."""
        path = "textures/%s.dds" % name
        if ".." in name or not self.files.exists(path):
            return None
        target = self.cache / (hashlib.md5(("%s %s" % (name, rect)).encode()).hexdigest() + ".png")
        try:
            body = target.read_bytes()
            if body.endswith(b"IEND\xaeB`\x82"):  # після збою живлення файл може бути обрізаним
                return body
        except OSError:
            pass
        try:
            body = to_png(self.files.read(path), rect)
        except TextureError:
            return None
        self._store(target, body)
        return body

    # Переклад живих даних

    def picture(self, name, rect):
        region = self.region(name) if name else None
        if region is None:
            return None
        if rect and rect[2] > 0 and rect[3] > 0:  # гра зберігає координати від краю аркуша
            return [region[0]] + rect
        return list(region)

    def task_articles(self, title, first, known):
        """Опис завдання: усі отримані статті його групи і стаття першої цілі."""
        out = []
        for name in known:
            group = self.article_groups.get(name)
            if group is not None and (name == first or group == title or group.startswith(title + "/")):
                out.append({k: self.articles[name][k] for k in ("text", "image")})
        return out

    def period(self, left):
        return "%s %d %s" % (self.tr("ui_st_time_remains"), left[0], self.tr(UNITS[left[1]]))

    def relation(self, goodwill, community, player):
        """Сходинка ставлення: так само, як гра, складає особисте ставлення з відносинами угруповань."""
        row = self.relations["communities"].get(self.community(community), [])
        if not 0 <= player < len(row):
            return None
        return next(name for name, limit in self.relations["goodwill"] if goodwill + row[player] < limit)

    def attitudes(self, reputation, player, goodwill):
        """Подробиці репутації: ставлення угруповань зі списку в розмітці гри, пораховане так само, як у ній.

        goodwill(номер) дає набуте ставлення угруповання до гравця."""
        relations = self.relations
        names = [name for name, _limit in relations["reputation"]]
        mine = next(i for i, (_name, limit) in enumerate(relations["reputation"]) if reputation < limit)
        neutral = next(i for i, (_name, limit) in enumerate(relations["reputation"]) if 0 < limit)
        row = relations["reputations"].get(names[mine], [])
        shift = row[neutral] if neutral < len(row) else 0
        own = relations["communities"].get(self.community(player), [])
        out = []
        for name in self.groups:
            index = relations["order"].index(name) if name in relations["order"] else -1
            if not 0 <= index < len(own):
                continue
            out.append(self.attitude(self.tr(name), goodwill(index) + own[index] + shift))
        return out

    def attitude(self, name, value):
        return {"name": name, "text": self.step("goodwill", value), "points": value, "color": sign_color(value, 1000)}

    def from_save(self, data):
        """Що ще, крім гравця й місця, PDA цієї гри вміє показати зі збереження."""
        return {}

    def person(self, entry, relation=None):
        info = self.characters.get(entry.get("profile", ""), {})
        return {
            "name": entry["name"], "icon": info.get("icon"), "bio": info.get("bio", ""),
            "community": self.tr(self.community(entry["community"])),
            "rank": self.step("rank", entry["rank"]), "rank_value": entry["rank"],
            "reputation": self.step("reputation", entry["reputation"]),
            "reputation_value": entry["reputation"], "reputation_color": sign_color(entry["reputation"], 50),
            "relation": self.tr(relation) if relation else None, "relation_color": RELATION_COLORS.get(relation),
        }
