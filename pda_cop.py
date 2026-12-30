"""PDA у стилі Поклику Прип'яті на рушії IX-Ray: вигляд і книга з файлів гри, без живих даних.

Що саме шукати, каже профіль: "ui" для вигляду, "book" для наповнення. Чого профіль не називає, того не буде.
"""
import fnmatch
import hashlib
import json
import os
import re
from pathlib import Path

import pda_ui
from book import RANDOM_PLACE, UNKNOWN_PLACE, chunks, Packet
from game_files import GameFiles, languages as game_languages
from ixray import Configs, decode, words
from pda_ui import CACHE, FRAME_PARTS, PdaUi, child, clean, level_rect, texture_name, walk
from textures import TextureError, dds_size, shrink, to_png

FONTS = {"letterica16": "ui_font_letterica16", "letterica18": "ui_font_letterica18", "letterica25": "ui_font_letterica25"}
FONT_VERSION = "1"
CELL = 50            # клітинка сумки на аркуші іконок
TILE = 1024          # велика карта ріжеться на такі шматки
WHOLE = 2048         # і має зменшену копію такого розміру
CLOSER = 0.7         # масштаб, з якого видно шматки замість копії
PEOPLE_SPOT = "ui_pda2_%s_location"
NUMBER = r"(-?\d+(?:\.\d+)?)"
CONDITION = re.compile(r"\{([^}]*)\}\s*")


def read_places(data):
    """{назва об'єкта: (розділ, x, z)} з файлу спавну."""
    out = {}
    for vertex in chunks(chunks(chunks(data)[1])[1]).values():
        r = Packet(chunks(chunks(vertex)[1])[0])
        r.take("HH")
        section, name = r.text(), r.text()
        r.take("BB")
        x, _y, z = r.take("3f")
        out[name.lower()] = (section.lower(), round(x, 1), round(z, 1))
    return out


def variants(text):
    """«{умова} а, {умова} б, в» -> [(умова, а), (умова, б), ("", в)]."""
    out = []
    for part in re.split(r",(?![^{]*\})", text):
        found = CONDITION.match(part.strip())
        name = CONDITION.sub("", part.strip()).strip()
        if name and name != "nil":
            out.append((found.group(1) if found else "", name))
    return out


def lua(text):
    """Скрипт без коментарів."""
    return re.sub(r"--[^\n]*", "", re.sub(r"--\[\[.*?\]\]", "", text, flags=re.S))


def residents(text):
    """{розділ: (x, z)} з таблиць { section = "…", position = vector():set(x, y, z) }. Розділ буває й сталою скрипту."""
    named = dict(re.findall(r'^\s*local\s+([A-Z][A-Z0-9_]*)\s*=\s*"(\w+)"', text, re.M))
    text = re.sub(r"\bsection\s*=\s*([A-Z][A-Z0-9_]*)\b", lambda m: 'section = "%s"' % named[m.group(1)] if m.group(1) in named else m.group(0), text)
    spot = r"\bposition\s*=\s*vector\(\)\s*:\s*set\(\s*%s\s*,\s*%s\s*,\s*%s\s*\)" % (NUMBER, NUMBER, NUMBER)
    found = re.findall(r"\bsection\s*=\s*\"(\w+)\"((?:(?!\bsection\s*=).)*?)" + spot, text, re.S)
    return {section.lower(): (round(float(x), 1), round(float(z), 1)) for section, _between, x, _y, z in found}


def table(text, name):
    """{ключ: число або текст} з простої таблиці скрипту: name = { a = 1, ["b-c"] = "d" }."""
    found = re.search(r"\b%s\s*=\s*\{(.*?)\n\}" % re.escape(name), text, re.S)
    pairs = re.findall(r"(?:\[\s*\"([^\"]+)\"\s*\]|(\w+))\s*=\s*(?:\"([^\"]*)\"|%s)" % NUMBER, found.group(1)) if found else ()
    return {(a or b).lower(): float(number) if number else word for a, b, word, number in pairs}


def fifty(value):
    """Гра округлює нагороду до 50."""
    return max(50, int(value / 50 + 0.5) * 50)


def after(text, mark):
    """Перша трійка чисел за позначкою. Коли перед числами стоять назви, як у {x = 1, y = 2, z = 3}, вони не заважають."""
    pos = text.find(mark)
    found = re.search(r"[({]\s*(?:x\s*=\s*)?%s\s*,\s*(?:y\s*=\s*)?%s\s*,\s*(?:z\s*=\s*)?%s" % (NUMBER, NUMBER, NUMBER), text[pos:]) if pos >= 0 else None
    return (round(float(found.group(1)), 1), round(float(found.group(3)), 1)) if found else None


class CopUi(PdaUi):
    """Ті самі дані для сторінки, що й PdaUi, але зібрані з файлів Поклику Прип'яті."""

    # Чим відрізняються ігри на цій основі: вигляд сторінки, чи є в них лише енциклопедія, підписи й текстури з коду гри.
    KIND, BOOK, FONTS, FONT_VERSION = "cop", True, FONTS, FONT_VERSION
    WORDS = ("pf_bc_empty", "lz_order_money_format", "lz_order_time_days_hours", "pda_encyclopedia_ghost_counter",
             "lz_nm_beacon_empty", "pf_irc_tab", "pf_irc_tab_hint", "st_achievements")
    TEXTURES = ("ui_inGame2_pda_texture", "ui_icons_PDA_tooltips", "ui_inGame2_pda_buttons_background", "ui_inGame2_pda_map_devider_line")

    def __init__(self, game_dir, profile):
        archives = profile.archives(game_dir)
        self.config, self.wanted = profile["ui"], profile["book"] or {}
        self.files = GameFiles(game_dir, archives, profile["layers"])
        self.cache = CACHE / hashlib.md5(self._stamp(archives).encode()).hexdigest()[:12]
        self.cache.mkdir(parents=True, exist_ok=True)
        self.configs = Configs(self.files)
        languages = self._languages(profile["languages"])
        if profile.language in game_languages(self.files, "configs/text/"):
            languages = [profile.language] + [x for x in languages if x != profile.language]
        self.language = languages[0]
        self.texts, self.borrowed = {}, 0
        for language in languages:  # чого немає в першій мові, те беремо з наступної
            strings = self.configs.strings(language)
            missing = [key for key in strings if key not in self.texts]
            if self.texts:
                self.borrowed += len(missing)
            self.texts.update((key, strings[key]) for key in missing)
        self._load_keys(Path(game_dir) / profile["user_config"] if profile["user_config"] else None)
        self.system = self.configs.ltx(self.config["items"])
        self.regions, self.sizes, self.icons = {}, {}, {}
        self._load_regions()
        self.maps = self._load_maps()
        self.relations = self._load_relations()
        self.characters = self._load_characters()
        self.task_icons = []
        self.sections = self.configs.ltx(self.config["fonts"])
        self.layout = json.dumps(self._layout(), ensure_ascii=False).encode("utf-8")

    def _languages(self, wanted):
        return wanted

    def _stamp(self, archives):
        """Нові архіви, доповнення чи зміни в них дають інший кеш."""
        parts = ["%s:%d:%d" % (p, p.stat().st_size, p.stat().st_mtime) for p in archives]
        for name, entry in sorted(self.files.index.items()):
            if len(entry) == 1 and name.startswith(("textures/", "fonts/")):
                info = os.stat(entry[0])
                parts.append("%s:%d:%d" % (name, info.st_size, info.st_mtime))
        return "|".join(parts)

    def _load_keys(self, path):
        """Замість $$ACTION_use$$ гра пише призначену клавішу. Якщо її не видно, лишається назва дії."""
        keys = {}
        try:
            lines = path.read_text("cp1251", "replace").splitlines() if path else []
        except OSError:
            lines = []
        for words in map(str.split, lines):
            if len(words) == 3 and words[0].startswith("bind"):
                keys.setdefault(words[1].lower(), re.sub("^k", "", words[2]))
        for name, text in self.texts.items():
            if "$$ACTION_" in text:
                self.texts[name] = re.sub(r"\$\$ACTION_(\w+)\$\$", lambda m: keys.get(m.group(1).lower(), m.group(1).lower()), text)

    def tr(self, key):
        return self.texts.get(key.strip().lower(), key.strip())

    def known(self, key):
        return bool(self.texts.get(key.strip().lower(), "").strip())

    # Текстури

    def _load_regions(self):
        def read(node, sheet):
            for item in node["c"]:
                a, inner = item["a"], sheet
                if item["t"] == "file_name":
                    sheet = texture_name(item["x"])
                    continue
                if item["t"] == "file" and "name" in a:
                    inner = texture_name(a["name"])
                if item["t"] == "texture" and "id" in a and sheet:
                    try:
                        self.regions[texture_name(a["id"])] = (sheet,) + tuple(int(float(a[k])) for k in ("x", "y", "width", "height"))
                    except (KeyError, ValueError):
                        continue
                read(item, inner)

        for name in self.configs.listed("ui/textures_descr/", "*.xml"):
            read(self.configs.xml(name), None)

    def png(self, name, rect):
        """«текстура@4» це вона ж, зменшена вчетверо: великі карти телефон цілком не покаже."""
        plain, _, times = name.partition("@")
        path = "textures/%s.dds" % plain
        if ".." in name or not self.files.exists(path):
            return None
        if not times and rect != (0, 0, TILE, TILE) and not self._big(plain):
            return super().png(name, rect)
        if times not in ("", "2", "4", "8"):
            return None
        target = self.cache / (hashlib.md5(("%s %s" % (name, rect)).encode()).hexdigest() + ".png")
        try:
            body = target.read_bytes()
            if body.endswith(b"IEND\xaeB`\x82"):
                return body
        except OSError:
            pass
        try:
            data = self._sheet(path)
            body = shrink(data, int(times)) if times else to_png(data, rect, coarse=True)
        except TextureError:
            return None
        self._store(target, body)
        return body

    def _big(self, name):
        region = self.region(name)
        return bool(region) and max(region[3:]) > WHOLE

    def _sheet(self, path):
        """Карту на десятки мегабайтів ріжемо на шматки, тому тримаємо її розпакованою, поки ріжемо."""
        held = getattr(self, "held", None)
        if not held or held[0] != path:
            held = self.held = (path, self.files.read(path))
        return held[1]

    def item_icon(self, section):
        """Іконка предмета. Доповнення кладуть свої аркуші, часом у кілька разів детальніші."""
        values = self.system.get(section, {})
        try:
            x, y, w, h = (float(values["inv_grid_" + k]) for k in ("x", "y", "width", "height"))
            cell = CELL * float(values.get("inv_scale", 1))
        except (KeyError, ValueError):
            return None
        sheet = self.region(values.get("icons_texture") or pda_ui.ITEM_SHEET)
        if not sheet or w <= 0 or h <= 0 or x * cell >= sheet[3] or y * cell >= sheet[4]:
            return None
        return [sheet[0]] + [int(v * cell) for v in (x, y)] + [int(min(w * cell, sheet[3] - x * cell)), int(min(h * cell, sheet[4] - y * cell))]

    # Довідники

    def _load_maps(self):
        """Кожен рівень на загальній карті. Межі рівня гра бере з його власного файлу."""
        config, maps = self.configs.ltx(self.config["maps"]), {}
        whole = config.get("global_map", {})
        numbers = lambda text: [float(v) for v in text.split(",")[:4]]
        if "bound_rect" not in whole:
            return maps
        picture = self._map_picture(whole["texture"])
        if not picture:
            return maps
        maps["global_map"] = {"bound": numbers(whole["bound_rect"]), "max_zoom": float(whole.get("max_zoom", 6)), "texture": picture["texture"]}
        for level in config.get(self.config["levels_section"], {}):
            values, own = config.get(level, {}), {}
            path = "levels/%s/level.ltx" % level
            if self.files.exists(path):
                section = None
                for line in decode(self.files.read(path)).splitlines():
                    line = line.split(";")[0].strip()
                    if line.startswith("["):
                        section = line[1:].split("]")[0].strip().lower()
                    elif section == "level_map" and "=" in line:
                        key, value = line.split("=", 1)
                        own[key.strip().lower()] = value.strip()
            values = dict(own, **values)
            if "global_rect" not in values or "bound_rect" not in values or "texture" not in values:
                continue
            entry = {"bound": numbers(values["bound_rect"]), "global": level_rect(numbers(values["bound_rect"]), numbers(values["global_rect"])), "name": self.tr(level)}
            picture = self._map_picture(values["texture"])
            if picture:
                entry.update(picture)
                if picture["texture"] == maps["global_map"]["texture"] and entry["global"] == maps["global_map"]["bound"]:
                    del entry["texture"]  # те саме вже намальовано під ним
                maps[level] = entry
        return maps

    def _map_picture(self, name):
        region = self.region(name)
        if not region:
            return None
        size = max(region[3:])
        if size <= WHOLE:
            return {"texture": region}
        times = 2
        while size // times > WHOLE:
            times *= 2
        out = {"texture": [region[0] + "@%d" % times, 0, 0, region[3] // times, region[4] // times]}
        out["tiles"] = {"from": CLOSER, "size": [region[3], region[4]], "parts": [
            [region[0], x, y, min(TILE, region[3] - x), min(TILE, region[4] - y)]
            for y in range(0, region[4], TILE) for x in range(0, region[3], TILE)]}
        return out

    def _load_relations(self):
        main = self.configs.ltx(self.config["relations"])["game_relations"]
        return {"rank": self._scale(main["rating_names"]), "reputation": self._scale(main["reputation_names"])}

    def step(self, scale, value):
        name = next(name for name, limit in self.relations[scale] if value < limit)
        return next((self.tr(k) for k in (name, "st_%s_%s" % (scale, name), "st_" + name) if self.known(k)), name)

    def _load_characters(self):
        """Лише ті файли персонажів, які гра справді читає."""
        out, self.profiles = {}, {}
        listed = self.system.get("profiles", {})

        def nodes(key, kind):
            for name in words(listed.get(key, "")):
                path = "gameplay/%s.xml" % name.lower()
                if self.configs.exists(path):
                    yield from (n for n in walk(self.configs.xml(path)) if n["t"] == kind and "id" in n["a"])

        def plain(node, name):
            return clean((child(node, name) or {"x": ""})["x"])

        for node in nodes("specific_characters_files", "specific_character"):
            icon, bio = plain(node, "icon"), plain(node, "bio")
            out[node["a"]["id"]] = {
                **{k: plain(node, k) for k in ("name", "class", "community", "rank", "reputation")},
                "icon": self.region(icon) if icon else None, "bio": self.texts.get(bio.lower(), ""), "bio_known": self.known(bio)}
        for node in nodes("files", "character"):
            exact, kind = plain(node, "specific_character"), plain(node, "class").lower()
            found = [exact] if exact else [n for n, info in out.items() if info["class"].lower() == kind] if kind else []
            if len(found) == 1 and found[0] in out:
                self.profiles[node["a"]["id"].lower()] = found[0]
        return out

    # Опис для телефона

    def _color(self, node):
        """Кольори розмітки, названі словом."""
        a = node["a"]
        if "color" in a and "r" not in a:
            named = self.colors.get(a["color"].strip().lower())
            if named:
                return dict(a, **named)
        return a

    def _layout(self):
        self.colors = {}
        if self.configs.exists("ui/color_defs.xml"):
            for node in walk(self.configs.xml("ui/color_defs.xml")):
                if node["t"] == "color" and "name" in node["a"]:
                    self.colors[node["a"]["name"].strip().lower()] = {k: node["a"].get(k, "255") for k in "rgb"}
        windows, used = {}, {}

        def use(text):
            for part in FRAME_PARTS + ("_h_t",):
                for name in (texture_name(text) + part,):
                    region = self.region(name) if name not in used else None
                    if region:
                        used[name] = region

        def convert(node):
            out, text = {"t": node["t"], "a": self._color(node)}, clean(node["x"])
            for key in ("hint",):
                if key in out["a"]:
                    out["a"] = dict(out["a"], **{key: self.tr(out["a"][key])})
            if node["t"].startswith("texture"):
                out["x"] = texture_name(text)
                use(text)
            elif text:
                out["x"] = self.tr(text)
            children = [convert(c) for c in node["c"]]
            if children:
                out["c"] = children
            return out

        for name, path in self.config["windows"].items():
            if self.configs.exists(path):
                windows[name] = convert(self.configs.xml(path))["c"][0]
        for name in self.TEXTURES:
            use(name)
        shown = {"primary_object", "level_map_spot_border", "storyline_task_location", "secondary_task_location"} | {s for s in self._spot_names()}
        return {"kind": self.KIND, "book": self.BOOK, "language": self.language, "windows": windows, "textures": used,
                "spots": self._spots(shown), "maps": self.maps, "fonts": {name: self._font_size(name) for name in self.FONTS},
                "font_version": self.FONT_VERSION + (self.lettering[1] if self.KIND != "cop" else self.language), "blink": {}, "words": {k: self.tr(k) for k in self.WORDS if self.known(k)}}

    def _spot_names(self):
        """Мітки, які ставить книга: люди, тайники й усе, що назвав профіль."""
        yield from (PEOPLE_SPOT % kind for kind in ("trader", "mechanic", "quest_npc", "medic", "scout"))
        yield from (place["spot"] for place in self.wanted.get("places", []))
        yield self.wanted.get("stash_spot", "pf_qa_stash_catalog")

    def _spots(self, shown):
        tree = self.configs.xml(self.config["map_spots"])
        by_name, out = {}, {}
        for node in (tree["c"][0] if tree["c"] else tree)["c"]:
            by_name.setdefault(node["t"], node)
        for name in shown:
            node = by_name.get(name)
            link = child(node, "level_map") if node else None
            spot = by_name.get(link["a"].get("spot")) if link else None
            image = child(spot, "texture") if spot else None
            region = self.region(image["x"]) if image else None
            if region:
                s = spot["a"]
                out[name] = {"arrow": None, "texture": region, "w": float(s.get("width", region[3])), "h": float(s.get("height", region[4])),
                             "heading": False, "pulse": None, "stretch": s.get("stretch") == "1", "scale": s.get("scale") == "1",
                             "most": float(s.get("scale_max", 0)), "hint": ""}
                out[name].update(self._spot_more(node, spot, by_name.get(link["a"].get("pointer"))))
        return out

    def _spot_more(self, node, spot, pointer):
        """Чого не вміє вигляд без гравця: стрілка до цілі, поворот і підпис."""
        return {}

    # Шрифти: рушій бере звичайні TTF, тож перемальовувати нічого не треба

    def _font_size(self, name):
        return float(self.sections[self.FONTS[name]]["size"])

    def font(self, name):
        if name not in self.FONTS:
            return None
        family = self.sections[self.FONTS[name]]["name"].strip().lower()
        for path in ("fonts/%s/%s.ttf" % (self.language, family), "fonts/%s.ttf" % family):
            if self.files.exists(path):
                return self.files.read(path)
        return None

    def book_data(self):
        return CopBook(self).data


class CopBook:
    """Усе, що профіль знаходить у файлах, незалежно від того, що відкрив гравець."""

    def __init__(self, ui):
        self.ui, self.wanted, self.spots, self.goals = ui, ui.wanted, [], {}
        self.level = next((name for name, m in ui.maps.items() if "global" in m), None)
        spawn = "spawns/all.spawn"
        self.objects = read_places(ui.files.read(spawn)) if ui.files.exists(spawn) else {}
        people = self.people()
        self.anomalies()
        self.stashes()
        self.data = {
            "articles": self.articles(), "tasks": self.tasks(), "locations": self.spots, "people": people,
            "orders": self.orders(), "achievements": self.achievements(),
            "statistics": [{"name": ui.tr(key)} for key in self.wanted.get("statistics", []) if ui.known(key)],
            "applications": self.applications(),
        }

    def config(self, name):
        return self.ui.configs.ltx(name) if name and self.ui.configs.exists(name) else {}

    def script(self, name):
        return lua(decode(self.ui.files.read(name))) if self.ui.files.exists(name) else ""

    def spot(self, kind, kind_type, at, hint):
        """Мітка на карті. Повертає посилання на неї або None, якщо такої позначки чи рівня немає."""
        if not at or not self.level:
            return None
        name = "%s%d" % (kind, len(self.spots))
        self.spots.append({"kind": kind, "type": kind_type, "object": name, "level": self.level, "position": list(at), "hint": hint})
        return [kind_type, name]

    # Люди

    def people(self):
        ui, out, self.where = self.ui, [], {}
        for entry in self.wanted.get("people", []):
            text = self.script(entry["script"]) if "script" in entry else ""
            if "object" in entry:
                found = self.objects.get(entry["object"].lower())
                places = {entry["object"].lower(): found and found[1:]}
            elif "section" in entry:
                places = {entry["section"].lower(): after(text, entry["after"]) if "after" in entry else None}
            else:
                places = residents(text)
            for section, at in places.items():
                person = self.person(section, at)
                if person:
                    person["note"] = entry.get("note", "")
                    out.append(person)
        return sorted(out, key=lambda p: (p["community"], p["name"]))

    def person(self, section, at):
        ui, values = self.ui, self.ui.system.get(section, {})
        number = ui.profiles.get(values.get("character_profile", section).lower())
        info = ui.characters.get(number)
        if not info:
            return None
        named = ui.known(info["name"])  # решті гра вигадує ім'я щоразу наново
        name = ui.tr(info["name"]) if named else ui.tr(info["community"])
        value = int(info["rank"]) if re.fullmatch(r"-?\d+", info["rank"]) else 0
        spot = self.spot("person", PEOPLE_SPOT % self.job(values), at, name)
        if spot:
            self.where[section] = spot
        return {"id": section, "name": name, "random": not named, "icon": info["icon"], "bio": info["bio"], "community": ui.tr(info["community"]),
                "rank": ui.step("rank", value), "rank_value": value, "spot": spot, "walks": at is None,
                "reputation": ui.step("reputation", int(info["reputation"])) if re.fullmatch(r"-?\d+", info["reputation"]) else ""}

    def job(self, values):
        """Чим людина позначена на карті: торговець, технік чи просто важлива особа."""
        path = values.get("custom_data", "").replace("\\", "/").lower()
        if path and self.ui.configs.exists(path):
            found = re.search(r"^\s*level_spot\s*=\s*(\w+)", self.ui.configs.text(path), re.M)
            if found and PEOPLE_SPOT % found.group(1) in self.layout_spots():
                return found.group(1)
        return "quest_npc"

    def layout_spots(self):
        if not hasattr(self, "_spots"):
            self._spots = json.loads(self.ui.layout)["spots"]
        return self._spots

    # Карта

    def anomalies(self):
        name = self.wanted.get("anomalies")
        for item, hint in re.findall(r'object_name\s*=\s*"(\w+)"\s*,\s*hint\s*=\s*"(\w+)"', self.script(name) if name else ""):
            found = self.objects.get(item.lower())
            if found and self.ui.known(hint):
                self.spot("anomaly", "primary_object", found[1:], self.ui.tr(hint))

    def stashes(self):
        kind = self.wanted.get("stash_spot", "pf_qa_stash_catalog")
        for place in self.wanted.get("places", []):
            spot = self.spot(place["kind"], place["spot"], after(self.script(place["script"]), place["after"]), self.ui.tr(place["text"]))
            if spot and "task" in place:
                self.goals.setdefault(place["task"], []).append(spot)
        for entry in self.wanted.get("stashes", []):
            for body in re.findall(r"\{[^{}]*\}", self.script(entry["script"])):
                at = dict(re.findall(r"\b([xz])\s*=\s*" + NUMBER, body))
                if len(at) == 2:
                    self.spot("treasure", kind, (round(float(at["x"]), 1), round(float(at["z"]), 1)), entry["name"])

    # Вкладки

    def articles(self):
        ui, out = self.ui, []
        config = self.config(self.wanted.get("articles"))
        titles, texts = config.get("encyclopedia_article_titles", {}), config.get("encyclopedia_article_texts", {})
        for folder in config.get("encyclopedia", {}):
            for number in config.get(folder, {}):
                title, text = titles.get(number, number), texts.get(number, number + "_text")
                if ui.known(title) and ui.known(text) and ui.tr(text).strip(" -\xa0"):
                    out.append({"id": number, "name": ui.tr(title), "group": [ui.tr(folder)], "text": ui.tr(text), "image": None, "type": "encyclopedia", "folder": folder})
        order = self.wanted.get("article_groups", [])  # у грі порядок розділів задає скрипт
        out.sort(key=lambda a: order.index(a["folder"]) if a["folder"] in order else len(order))
        return out

    def tasks(self):
        ui, wanted, out = self.ui, self.wanted.get("tasks"), []
        for number, values in self.config(wanted["file"]).items() if wanted else ():
            if not any(fnmatch.fnmatchcase(number, mask) for mask in wanted["only"]):
                continue
            given = wanted.get("titles", {}).get(number)
            titles = [("", given[0])] if given else variants(values.get("title", ""))
            texts = [("", t) for t in given[1:]] if given else variants(values.get("descr", ""))[::-1]
            titles = [t for t in titles if ui.known(t[1])]
            steps = [{"text": ui.tr(t)} for _condition, t in texts if ui.known(t)]
            if not titles or not steps:
                continue
            names = list(dict.fromkeys(ui.tr(t) for _condition, t in titles[::-1]))
            if len(names) == len(steps) > 1:  # у кожного кроку своя назва
                for name, step in zip(names, steps):
                    step["title"] = name
            targets = [t.lower() for _condition, t in variants(values.get("target", ""))]
            targets += [t.lower() for t in wanted.get("targets", {}).get(number, [])]
            spots = [self.where[t] for t in dict.fromkeys(targets) if t in self.where] + self.goals.get(number, [])
            icon = ui.region(values["icon"]) if values.get("icon") else None
            out.append({"id": number, "title": names[0], "story": values.get("storyline") == "true", "icon": icon, "steps": steps, "spots": spots,
                        "note": "" if spots else RANDOM_PLACE if number in wanted.get("titles", {}) else UNKNOWN_PLACE,
                        "order": -int(values.get("prior", "0") or 0)})
        return sorted(out, key=lambda t: (not t["story"], t["order"])) + self.hunts()

    def hunts(self):
        """Завдання, які складає скрипт: одна назва на всіх, а здобич, нагорода й місце в таблиці."""
        ui, wanted, out = self.ui, self.wanted.get("hunts"), []
        text = self.script(wanted["script"]) if wanted else ""
        for place, body in re.findall(r"(\w+)\s*=\s*\{([^{}]*\bkind\s*=[^{}]*)\}", text):
            kind, reward = re.search(r'\bkind\s*=\s*"(\w+)"', body), re.search(r"\breward\s*=\s*(\d+)", body)
            at = self.objects.get(place.lower())
            if not kind or not reward or not ui.known(kind.group(1)):
                continue
            name = ui.tr(kind.group(1))
            title = ui.tr(wanted["title"]).replace("%s", name)
            steps = [{"text": ui.tr(wanted["text"]).replace("%s", name, 1).replace("%s", reward.group(1), 1)}]
            spot = self.spot("goal", "secondary_task_location", at and at[1:], title)
            out.append({"id": place, "title": title, "story": False, "icon": ui.region(wanted["icon"]) if "icon" in wanted else None,
                        "steps": steps, "spots": [spot] if spot else [], "note": "" if spot else UNKNOWN_PLACE, "order": 0})
        return out

    def orders(self):
        """Основний варіант кожного замовлення з тією нагородою, яку рахує скрипт гри."""
        ui, out, wanted = self.ui, [], self.wanted.get("orders", {})
        config, text = self.config(wanted.get("file")), self.script(wanted.get("script", ""))
        least, names = table(text, "minimum_reward_values"), table(text, "order_item_name_overrides")
        head = config.get("lz_orders", {})
        listed = [head[k] for k in sorted((k for k in head if re.fullmatch(r"template_\d+", k)), key=lambda k: int(k[9:]))]

        def item(section, count, own=None):
            values = ui.system.get(section, {})
            name = next((n for n in (own, names.get(section), values.get("inv_name"), values.get("inv_name_short")) if n and ui.known(n)), None)
            return {"name": ui.tr(name) if name else values.get("inv_name", section), "count": count, "icon": ui.item_icon(section)}

        for number in listed:
            values = config.get(number.lower(), {})
            if not ui.known(values.get("title", "")):
                continue
            items = []
            for key in sorted((k for k in values if re.fullmatch(r"item_\d+", k)), key=lambda k: int(k[5:])):
                section, _, count = values[key].partition(",")
                items.append((section.strip().lower(), int(count) if count.strip().isdigit() else 1, values.get(key.replace("item_", "item_name_"))))
            pool = [s for s in re.split(r"[\s,]+", values.get("item_pool", "").lower()) if s in ui.system]
            reward = int(values.get("reward", 0))
            if pool:  # одна річ із переліку; ціну гра бере як є або рахує від вартості речі
                if values.get("reward_from_item_cost") == "true":
                    share = int(values.get("reward_percent_of_cost", 100)) / 100
                    prices = sorted(int(float(ui.system[s].get("cost", 0)) * share + 0.5) for s in pool)
                    reward = prices[0] if prices[0] == prices[-1] else "%d–%d" % (prices[0], prices[-1])
            elif "variant_reward_1" in values:
                reward = int(values["variant_reward_1"])
            elif values.get("fixed_reward") != "true":
                reward = int(max(fifty(reward), sum(least.get(s, 0) * n for s, n, _name in items)))
            out.append({"id": number, "client": ui.tr(values.get("client", "")), "title": ui.tr(values["title"]),
                        "text": ui.tr(values.get("board_descr", values.get("descr", ""))),
                        "items": [item(*i) for i in items] or [item(s, 1) for s in pool], "any": not items and len(pool) > 1,
                        "recipe": values.get("recipe_gated") == "true", "hours": int(values.get("deadline_hours", 0)), "reward": reward})
        return out

    def achievements(self):
        ui, out = self.ui, []
        for number in ui.system.get("achievements", {}):
            values = ui.system.get(number, {})
            if ui.known(values.get("name", "")):
                out.append({"id": number, "name": ui.tr(values["name"]), "text": ui.tr(values.get("desc", "")),
                            "about": ui.tr(values.get("hint", "")), "icon": ui.region(values["icon"]) if values.get("icon") else None})
        return out

    def applications(self):
        """Програми з вкладки застосунків: назва, опис і правила. Грати в них можна лише в самій грі."""
        ui, out = self.ui, []
        for number in self.wanted.get("applications", []):
            if not ui.known(number + "_name"):
                continue
            keys = [k for k in ui.texts if k.startswith(number + "_rules_") and k.endswith("_body")]
            if not keys and number == "pf_puzzles_samegame":  # перша гра мода, її правила ще без власної назви
                keys = [k for k in ui.texts if k.startswith("pf_puzzles_rules_") and k.endswith("_body")]
            rules = [{"name": ui.tr(k[:-5] + "_heading") if ui.known(k[:-5] + "_heading") else "", "text": ui.tr(k)} for k in keys]
            about = next((ui.tr(number + end) for end in ("_description", "_description_short") if ui.known(number + end)), "")
            out.append({"id": number, "name": ui.tr(number + "_name"), "text": about, "rules": rules})
        return out
