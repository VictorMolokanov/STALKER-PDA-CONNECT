"""PDA оригінального Поклику Прип'яті: вигляд, енциклопедія і стан гри зі збереження.

Спільне з модами на цій основі лежить у pda_cop.py. Тут те, що вміє сама гра: її шрифти, місця людей зі спавну
й скриптів, проводирі між рівнями, тайники з вмістом, досягнення з умовами та журнал.
"""
import fnmatch
import json
import re
from datetime import datetime, timedelta

import pda_ui
from book import Packet, chunks, level_changer
from ixray import decode, words
from pda_cop import CopBook, CopUi, lua, variants
from pda_ui import PdaUi, clean, read_levels, walk
from save_cop import human
from save_reader import Reader
from texts import msg

SPAWN = "spawns/all.spawn"
MARKS_SCRIPT = "scripts/pda.script"
GUIDES_SCRIPT = "scripts/task_objects.script"
POINTS_SCRIPT = "scripts/xr_statistic.script"
SECRETS = "misc/secrets.ltx"
SQUADS = "misc/squad_descr.ltx"
SIMULATION = "misc/simulation.ltx"
EPOCH = datetime(1, 1, 1)
MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december")
# Як скрипт гри перекладає роботу людини в мітку на карті.
JOBS = {"trader": "trader", "mechanic": "mechanic", "guider": "scout", "quest_npc": "quest_npc", "medic": "medic"}
GUIDE, SLEEP, BOX = "ui_pda2_scout_location", "ui_pda2_actor_sleep_location", "ui_pda2_actor_box_location"
STORY, SIDE = "storyline_task_location", "secondary_task_location"
SIDES = ("up", "up_right", "right", "right_down", "down", "down_left", "left", "left_up")
ARROW_MIDDLE = 0.3   # стрілка займає верхню половину свого шматка текстури
MAIN = "ui_font_letterica16_russian"


def near(a, b, limit):
    return (a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 <= limit ** 2


class World:
    """Що й де стоїть на початку гри: об'єкти спавну, шляхи людей і рівні графа."""

    def __init__(self, data, after_name=None):
        """after_name вмикає ще й людей: це поля після їхнього імені, у кожного покоління гри свої (див. save_cop.human)."""
        self.after_name = after_name
        top = chunks(data)
        graph = top[4]
        levels, count, start = read_levels(graph)
        self.levels = [levels.get(graph[start + 42 * i + 24], "") for i in range(count)]
        self.objects, self.story, self.numbers, self.changers = {}, {}, {}, []
        for vertex in chunks(chunks(top[1])[1]).values():
            self._object(Packet(chunks(chunks(vertex)[1])[0]))
        self.paths = {}
        for path in chunks(chunks(top[3])[1]).values():
            self._path(chunks(path))

    def level(self, vertex):
        return self.levels[vertex] if 0 <= vertex < len(self.levels) else ""

    def _object(self, r):
        r.take("HH")
        section, name = r.text().lower(), r.text().lower()
        r.take("BB")
        x, _y, z = r.take("3f")
        r.take("3f8H")
        size = r.take("H")[0]
        r.pos += size
        r.take("HH")
        profile = None
        at = human(r.data, r.pos, len(r.data), self.after_name) if self.after_name is not None else None
        if at:  # перед місцем людини стоять гроші, зброя для торгівлі й профіль
            who = Reader(r.data, r.pos)
            who.take("I")
            who.text()
            who.take("I")
            profile, r.pos = who.text().lower(), at
        try:
            vertex, ini = r.take("HfIII")[0], r.text()
            number = r.take("II")[0]
        except Exception:  # лампи й ящики мають коротший опис, для PDA вони не потрібні
            return
        entry = {"section": section, "name": name, "at": [round(x, 1), round(z, 1)], "level": self.level(vertex), "ini": ini, "profile": profile}
        self.objects[name] = entry
        self.numbers[number] = entry
        found = re.search(r"^\s*story_id\s*=\s*(\S+)", ini, re.M)
        if found:
            self.story[found.group(1).lower()] = entry
        if section == "level_changer":
            level, at = level_changer({"rest": r})
            self.changers.append({"from": entry["level"], "at": entry["at"], "to": level, "next": at})

    def _path(self, parts):
        points = chunks(chunks(parts[1])[1])
        if points:
            r = Packet(chunks(points[min(points)])[1])
            r.text()
            x, _y, z = r.take("3f")
            _flags, _node, vertex = r.take("IIH")
            self.paths[Packet(parts[0]).text().lower()] = {"at": [round(x, 1), round(z, 1)], "level": self.level(vertex)}


class PripyatUi(CopUi):
    KIND, BOOK = "pripyat", False
    AFTER_NAME = None  # чи читати зі спавну ще й людей
    FONTS = {"letterica16": (MAIN, 16), "letterica18": ("ui_font_letterica18_russian", 18), "letterica25": ("ui_font_letter_25", 25),
             "graffiti19": ("ui_font_graffiti19_russian", 19)}
    FONT_VERSION = pda_ui.FONT_VERSION
    WORDS = ("ui_logs_center_caption", "ui_ranking_center_caption")
    TEXTURES = CopUi.TEXTURES + ("ui_inGame2_pda_ranking_center_caption", "ui_PDA_checker")

    def __init__(self, game_dir, profile):
        super().__init__(game_dir, profile)
        self.world = World(self.files.read(SPAWN), self.AFTER_NAME)
        self.graph_levels = self.world.levels
        self.places, self.guides = self._places(), self._guides()
        self.people = self._people()
        self.gained = self._gained()
        distance = self.system.get("alife", {})
        self.near = float(distance.get("switch_distance", 150)) * (1 - float(distance.get("switch_factor", 0)))
        self.begin = datetime.strptime("%s %s" % (distance["start_date"], distance["start_time"]), "%d.%m.%Y %H:%M:%S")

    def _people(self):
        return People(self)

    def _big(self, name):
        """Карти рівнів тут по 2048 точок. Округлені кольори роблять пакет для телефона на третину меншим."""
        region = self.region(name)
        return bool(region) and max(region[3:]) >= 2048

    def ltx(self, name):
        return self.configs.ltx(name)

    def script(self, name):
        return lua(decode(self.files.read(name))) if self.files.exists(name) else ""

    def _languages(self, wanted):
        """Мова, яку вибрано в самій грі, стоїть першою."""
        chosen = self.configs.ltx("localization.ltx").get("string_table", {}).get("language") if self.configs.exists("localization.ltx") else None
        return [chosen] + [w for w in wanted if w != chosen] if chosen else wanted

    def _load_relations(self):
        return PdaUi._load_relations(self)

    def font(self, name):
        return PdaUi.font(self, name)

    def _font_size(self, name):
        return self.FONTS[name][1]

    def _spot_names(self):
        yield from super()._spot_names()
        yield from ("actor_location", "actor_location_p", "treasure", SLEEP, BOX)
        yield from ("level_changer_" + side for side in SIDES)

    def _spot_more(self, node, spot, pointer):
        arrow = self._arrow(pointer) if pointer else None
        if arrow:
            arrow["middle"] = ARROW_MIDDLE
        hint = node["a"].get("hint", "")
        return {"arrow": arrow, "heading": spot["a"].get("heading") == "1", "hint": self.tr(hint) if self.known(hint) else ""}

    def _arrow(self, node):
        """Стрілка тут іменований шматок текстури, без власних координат."""
        image = pda_ui.child(node, "texture")
        region = self.region(image["x"]) if image else None
        return {"texture": region, "color": [int(image["a"].get(k, 255)) for k in "rgb"]} if region else None

    # Довідники, спільні для книги й збереження

    def _places(self):
        """Місця, які PDA показує завжди, з таблиці скрипту: [(об'єкт, підпис)]."""
        text = self.script(MARKS_SCRIPT)
        found = re.search(r"\bprimary_objects_tbl\s*=\s*\{(.*?)\n\}", text, re.S)
        rows = re.findall(r'target\s*=\s*"(\w+)"\s*,\s*hint\s*=\s*"(\w+)"', found.group(1) if found else "")
        return [(self.world.story[t.lower()], self.tr(h)) for t, h in rows if t.lower() in self.world.story and self.known(h)]

    def rest(self):
        """Де можна поспати й особисті ящики: [(мітка, об'єкт)]."""
        for name in re.findall(r'"(\w+_sleep_id)"', self.script(MARKS_SCRIPT)):
            if name.lower() in self.world.story:
                yield SLEEP, self.world.story[name.lower()]
        for entry in self.world.objects.values():
            if re.search(r"^\s*actor_box\b", entry["ini"], re.M):
                yield BOX, entry

    def _guides(self):
        """{рівень: {куди: хто веде}} з таблиці скрипту."""
        text, out = self.script(GUIDES_SCRIPT), {}
        found = re.search(r"\bguiders_by_level\s*=\s*(\{.*?\n\s*\})", text, re.S)
        for level, body in re.findall(r"(\w+)[\"\]]*\s*=\s*\{([^{}]*)\}", found.group(1) if found else ""):
            out[level.lower()] = {to.lower(): who.lower() for to, who in re.findall(r"(\w+)[\"\]]*\s*=\s*\"(\w+)\"", body)}
        return out

    def first_step(self, start, goal):
        """Перший крок з рівня на рівень: ("guide", хто) або ("changer", перехід)."""
        seen, queue = {start}, [(start, None)]
        for level, first in queue:
            if level == goal:
                return first
            steps = [(to, ("guide", who)) for to, who in self.guides.get(level, {}).items()]
            steps += [(c["to"], ("changer", c)) for c in self.world.changers if c["from"] == level and c["to"] not in self.guides.get(level, {})]
            for to, step in steps:
                if to not in seen:
                    seen.add(to)
                    queue.append((to, first or step))
        return None

    def _gained(self):
        """{досягнення: інформація, яку гра видає разом із ним}."""
        text, out = self.script(POINTS_SCRIPT), {}
        for number in self.achievements_list():
            body = re.search(r"\bfunction\s+%s_functor\s*\(\)(.*?)\nend\b" % re.escape(number), text, re.S)
            found = re.search(r'give_info_portion\("(\w+)"', body.group(1)) if body else None
            if found:
                out[number] = found.group(1).lower()
        return out

    def achievements_list(self):
        config = self.configs.ltx("misc/achievements.ltx") if self.configs.exists("misc/achievements.ltx") else {}
        return {n: config[n] for n in config.get("achievements", {}) if self.known(config.get(n, {}).get("name", ""))}

    # Стан зі збереження

    def date(self, moment):
        return "%s %d, %04d" % (self.tr("month_" + MONTHS[moment.month - 1]), moment.day, moment.year)

    def from_save(self, data):
        """Усе, що PDA показує в грі, з файлу збереження."""
        level, places = self.level_of(data["graph"]), data["places"]
        now, infos = EPOCH + timedelta(milliseconds=data["time"]), set(name.lower() for name in data["infos"])
        locations, targets = self._marks(data, level), {}
        for mark in locations:
            if mark["kind"] == "goal":
                targets.setdefault(mark["task"], [mark["type"], mark["object"]])
        tasks = []
        for task in sorted((t for t in data["tasks"] if t["state"] == "active"), key=lambda t: -t["order"]):
            moment, place = EPOCH + timedelta(milliseconds=task["received"]), places.get(task["object"])
            tasks.append({"id": task["id"], "title": self.tr(task["title"]), "text": self.tr(task["text"]), "story": task["story"],
                          "icon": self.region(task["icon"]) if task["icon"] else None, "received": "%s, %s" % (moment.strftime("%H:%M"), self.date(moment)),
                          "spot": targets.get(task["id"]), "where": self.level_name(self.level_of(place[3])) if place else ""})
        numbers = data["statistics"]
        return {"clock": now.strftime("%H:%M"), "today": self.date(now), "tasks": tasks, "active": data["active"], "locations": locations,
                "news": self._news(data["news"]), "statistics": self._numbers(numbers, now) if numbers else None,
                "achievements": [self.achievement(n, v) for n, v in self.achievements_list().items() if self.gained.get(n) in infos]}

    def level_name(self, level):
        return self.maps[level]["name"] if level in self.maps else ""

    def _marks(self, data, level):
        places, out = data["places"], []
        tasks = {t["id"]: t for t in data["tasks"]}
        here = data["position"][0], data["position"][2]

        def add(kind, name, number, at, where, hint, **more):
            out.append(dict({"kind": kind, "type": name, "object": str(number), "level": where, "position": at, "hint": hint, "arrow": False}, **more))

        for mark in data["marks"]:
            place, task = places.get(mark["object"]), tasks.get(mark["task"])
            if not place or mark["type"] not in ("treasure", STORY, SIDE):
                continue
            where = self.level_of(place[3])
            if task:
                hint = "%%c[255,220,220,220]%s\n%%c[255,170,170,170]%s" % (self.tr(task["title"]), self.tr(task["text"]))
                add("goal", mark["type"], mark["object"], place[2], where, hint, task=task["id"], arrow=mark["pointer"],
                    way=self.way(level, where, place[2], places) if mark["pointer"] and where != level else None)
            elif mark["type"] == "treasure":
                add("treasure", "treasure", mark["object"], place[2], where, self.tr("st_ui_pda_secret"))
        for entry, hint in self.places:
            add("place", "primary_object", entry["name"], entry["at"], entry["level"], hint)
        # Людей, ящики й місця сну гра позначає лише поруч із гравцем.
        for name, entry in self.rest():
            if entry["level"] == level and near(entry["at"], here, self.near):
                add("rest", name, entry["name"], entry["at"], level, "")
        for number, (section, _name, at, vertex) in places.items():
            job = self.people.jobs.get(section.lower())
            if job and number not in data["dead"] and self.level_of(vertex) == level and near(at, here, self.near):
                add("person", "ui_pda2_%s_location" % job, number, at, level, "")
        return [m for m in out if m["level"] in self.maps]

    def way(self, level, goal, at, places=None):
        """Куди йти, коли ціль на іншому рівні: проводир або перехід, і напрям до самої цілі."""
        step = self.first_step(level, goal)
        if not step:
            return None
        if step[0] == "changer":
            return {"at": step[1]["at"], "level": step[1]["to"], "next": step[1]["next"]}
        found = next((p[2] for p in (places or {}).values() if p[0].lower() == step[1] and self.level_of(p[3]) == level), None)
        found = found or (self.people.places.get(step[1]) or {}).get("at")
        return {"at": found, "level": goal, "next": at} if found else None

    def _news(self, news):
        """Журнал буває на тисячі записів, тому тексти й картинки йдуть окремими списками, а рядок лише посилається на них."""
        days, words_, icons, out = [], {"": 0}, {}, []
        for item in news:
            moment = EPOCH + timedelta(milliseconds=item["time"])
            day = self.date(moment)
            if not days or days[-1] != day:
                days.append(day)
            title, text = (words_.setdefault(self.tr(item[k]), len(words_)) for k in ("title", "text"))
            icon = icons.setdefault(item["icon"], len(icons))
            out.append([len(days) - 1, moment.strftime("%H:%M"), 1 if item["talk"] else 0, title, text, icon])
        return {"days": days, "words": list(words_), "icons": [self.region(i) if i else None for i in icons], "rows": out}

    def _numbers(self, numbers, now):
        monsters = dict(re.findall(r'(\w+)\s*=\s*\{\s*back\s*=\s*"(\w+)"', self.script(MARKS_SCRIPT)))
        back = monsters.get(numbers["monster"])
        weapon = numbers["weapon"] if numbers["weapon"] in self.system else "wpn_knife"
        values = [numbers[k] for k in ("surges", "quests", "monsters", "stalkers", "artefacts", "secrets")]
        return {"values": [self.passed(now)] + [str(v) for v in values], "monster": self.region(back) if back else None,
                "weapon": self.item_icon(weapon), "weapon_name": self.item_name(weapon)}

    def passed(self, now):
        """Час у Зоні гра показує однією, найбільшою одиницею."""
        months = (now.year - self.begin.year) * 12 + now.month - self.begin.month
        gone = now - self.begin
        if months and now.day >= self.begin.day:
            return "%d %s" % (months, self.tr("ui_st_months"))
        for name, seconds in (("days", 86400), ("hours", 3600), ("mins", 60)):
            if gone.total_seconds() >= seconds:
                return "%d %s" % (gone.total_seconds() // seconds, self.tr("ui_st_" + name))
        return "%d %s" % (gone.total_seconds(), self.tr("ui_st_secs"))

    def item_name(self, section):
        name = self.system.get(section, {}).get("inv_name", "")
        return self.tr(name) if self.known(name) else ""

    def achievement(self, number, values):
        return {"id": number, "name": self.tr(values["name"]), "text": self.tr(values.get("desc", "")), "about": self.tr(values.get("hint", "")),
                "icon": self.region(values["icon"]) if values.get("icon") else None}

    def book_data(self):
        return PripyatBook(self).data


class People:
    """Де на початку гри стоять люди з іменами й ким вони позначені на карті."""

    JOB = -1  # котрий варіант роботи описує самого персонажа, коли їх кілька

    def __init__(self, ui):
        self.ui, self.jobs, self.places, spots = ui, {}, {}, {}
        configs, world = ui.configs, ui.world
        texts = []
        for name in sorted(ui.files.index):
            if name.startswith("configs/scripts/") and name.endswith(".ltx") and "peacemaker" not in name:
                texts.append(decode(ui.files.read(name)))
        for text in texts:
            parts = dict(re.findall(r"^\s*\[([^\]\n]+)\][^\n]*\n(.*?)(?=^\s*\[|\Z)", re.sub(r";[^\n]*", "", text), re.M | re.S))
            for title, body in parts.items():
                who = re.search(r"check_npc_name\((\w+)\)", body)
                if not title.startswith("logic") or not who:
                    continue
                keys = dict(re.findall(r"^\s*(\w+)\s*=\s*([^\n]*?)\s*$", body, re.M))
                first = (variants(keys.get("active", "")) or [("", "")])[-1][1]
                own = dict(re.findall(r"^\s*(\w+)\s*=\s*([^\n]*?)\s*$", parts.get(first, ""), re.M))
                who = who.group(1).lower()
                spots.setdefault(who, []).append(self._spot(own))
                job = JOBS.get((variants(keys.get("level_spot", "")) or [("", "")])[self.JOB][1])
                if job:
                    self.jobs.setdefault(who, job)
        squads, start = configs.ltx(SQUADS), {}
        for squad, smart in self.starts():
            start.setdefault(squad, (smart.lower(), True))
        scripts = [decode(ui.files.read(n)) for n in ui.files.index if n.startswith("scripts/") and n.endswith(".script")]
        scripts += [ui.configs.text(n) for n in configs.listed("misc/", "tm_*.ltx")] + texts
        for text in scripts:  # решту загонів гра створює під час сюжету
            for squad, smart in re.findall(r"create_squad\((\w+):(\w+)\)", text):
                start.setdefault(squad.lower(), (smart.lower(), False))
        self.squads = {}
        for squad, values in squads.items():
            smart, early = start.get(squad, ("", False))
            place = world.objects.get(smart)
            if not place:
                continue
            place = {"at": place["at"], "level": place["level"], "early": early, "exact": False}
            self.squads[values.get("story_id", squad).lower()] = place
            for section in words(values.get("npc", "").lower()):
                known = [s for s in spots.get(section, []) if s and s["level"] == place["level"]]
                known.sort(key=lambda s: (s["at"][0] - place["at"][0]) ** 2 + (s["at"][1] - place["at"][1]) ** 2)
                best = dict(place, at=known[0]["at"], exact=True) if known else place
                if section not in self.places or best["early"] and not self.places[section]["early"]:
                    self.places[section] = best

    def starts(self):
        """Загони, які стоять на карті від початку: [(загін, місце)]."""
        simulation = self.ui.configs.ltx(SIMULATION)
        for level in self.ui.maps:
            yield from simulation.get("start_position_" + level, {}).items()

    def _spot(self, keys):
        world = self.ui.world
        cover = world.objects.get(keys.get("cover_name", "").lower())
        if cover:
            return {"at": cover["at"], "level": cover["level"]}
        path = (variants(keys.get("path_walk", "")) or [("", "")])[-1][1].lower()
        found = [p for name, p in world.paths.items() if path and (name == path or name.endswith("_" + path))]
        return found[0] if len(found) == 1 else None


class PripyatBook(CopBook):
    """Енциклопедія: усе з файлів гри, незалежно від того, що вже відкрив гравець."""

    def __init__(self, ui):
        self.ui, self.wanted, self.spots, self.where, self.goals = ui, ui.wanted, [], {}, {}
        people = self.people()
        self.changers()
        self.places()
        self.stashes()
        tasks = self.tasks()
        self.data = {"articles": [], "tasks": tasks, "locations": self.spots, "people": people, "factions": self.factions(),
                     "achievements": self.achievements(), "messages": self.messages(),
                     "statistics": [{"name": ui.tr(key)} for key in self.wanted.get("statistics", []) if ui.known(key)]}

    def mark(self, kind, name, place, hint, **more):
        """Мітка на карті. Повертає посилання на неї або None, якщо рівня на карті немає."""
        if not place or place["level"] not in self.ui.maps:
            return None
        number = "%s%d" % (kind, len(self.spots))
        self.spots.append(dict({"kind": kind, "type": name, "object": number, "level": place["level"], "position": list(place["at"]), "hint": hint}, **more))
        return [name, number]

    # Люди й угруповання

    def people(self):
        ui, out, seen = self.ui, [], set()
        for section, values in ui.system.items():
            number = ui.profiles.get(values.get("character_profile", "").lower())
            info, place = ui.characters.get(number), ui.people.places.get(section)
            if not info or not ui.known(info["name"]) or not place or number in seen:
                continue
            if info["name"] == ui.characters.get("actor", {}).get("name"):
                continue
            seen.add(number)
            name, value = ui.tr(info["name"]), int(info["rank"]) if info["rank"].isdigit() else 0
            group = ui.tr(info["community"])
            job = ui.people.jobs.get(section, "quest_npc")
            hint = "\n".join([name, group] + ([ui.tr("st_ui_pda_legend_" + job)] if job != "quest_npc" else []))
            spot = self.mark("person", "ui_pda2_%s_location" % job, place, hint)
            if spot:
                self.where[section] = self.where[values.get("story_id", section).lower()] = spot
            note = [] if place["exact"] else [msg("data.squad_camp")]
            if not place["early"]:
                note.append(msg("data.story_later"))
            good = int(info["reputation"]) if re.fullmatch(r"-?\d+", info["reputation"]) else None
            out.append({"id": section, "name": name, "icon": info["icon"], "bio": info["bio"] if info["bio_known"] else "", "community": group,
                        "rank": ui.step("rank", value), "reputation": ui.step("reputation", good) if good is not None else "",
                        "spot": spot, "note": " ".join(note)})
        return sorted(out, key=lambda p: (p["community"], p["name"]))

    def factions(self):
        """Хто як ставиться до інших на початку гри."""
        ui, out = self.ui, []
        order, rows = ui.relations["order"], ui.relations["communities"]
        shown = [name for name in order if name not in ("actor", "monster") and ui.known(name)]
        for name in shown:
            row = rows.get(name, [])
            if len(row) != len(order):
                continue
            relations = []
            for other in shown:
                value = row[order.index(other)]
                step = next(step for step, limit in ui.relations["goodwill"] if value < limit)
                relations.append({"name": ui.tr(other), "text": {"enemy": msg("data.enemies"), "friendly": msg("data.friends")}.get(step, msg("data.neutral")),
                                  "color": pda_ui.RELATION_COLORS[step]})
            out.append({"id": name, "name": ui.tr(name), "relations": relations})
        return out

    # Карта

    def changers(self):
        ui = self.ui
        for level, steps in ui.guides.items():
            led = {}
            for to, who in steps.items():
                led.setdefault(who, []).append(ui.level_name(to))
            for who, names in led.items():
                info = ui.characters.get(ui.profiles.get(ui.system.get(who, {}).get("character_profile", "").lower()), {})
                place = ui.people.places.get(who)
                if place and place["level"] == level:
                    name = ": " + ui.tr(info["name"]) if info else ""
                    self.mark("changer", GUIDE, place, msg("data.nl_goes", ui.tr("st_ui_pda_legend_scout"), name, ", ".join(names)))
        for changer in ui.world.changers:
            if changer["to"] in ui.guides.get(changer["from"], {}) or changer["to"] not in ui.maps:
                continue
            self.mark("changer", "level_changer_up", {"level": changer["from"], "at": changer["at"]}, msg("data.passage_goes") + ui.level_name(changer["to"]))

    def places(self):
        """Місця з назвами. Біля аномалій названо артефакти, які там народжуються."""
        ui, zones = self.ui, []
        for entry in ui.world.objects.values():
            found = re.search(r"^\s*cfg\s*=\s*(\S+)", entry["ini"], re.M) if entry["section"] == "anomal_zone" else None
            path = found.group(1).replace("\\", "/").lower() if found else ""
            if path and ui.configs.exists(path):
                names = [ui.item_name(s) for s in words(ui.configs.ltx(path).get("anomal_zone", {}).get("artefacts", ""))]
                zones.append((entry, ", ".join(n for n in names if n)))
        for place, hint in ui.places:
            near_ = [(z, names) for z, names in zones if z["level"] == place["level"] and near(z["at"], place["at"], 70)]
            same = [n for z, n in near_ if z["name"].split("_anomal")[0] == place["name"].split("_spot")[0]] or [n for _z, n in near_]
            self.mark("place", "primary_object", place, hint + (msg("data.nl_artefacts") + same[0] if same and same[0] else ""))
        for name, entry in ui.rest():
            self.mark("rest", name, entry, ui.tr("st_ui_pda_sleep_place" if name == SLEEP else "st_ui_pda_actor_box"))

    def stashes(self):
        ui, config = self.ui, self.config(SECRETS)
        for number in config.get("list", {}):
            place, inside = ui.world.objects.get(number), []
            for section, value in config.get(number, {}).items():
                numbers = [float(v) for v in re.findall(r"\d+(?:\.\d+)?", value)]
                name = ui.item_name(section)
                if section in ("empty", "refreshing") or not name or not numbers:
                    continue
                sure = [(int(count), chance) for count, chance in zip(numbers[::2], numbers[1::2] + [1.0])]
                inside.append(name + ", ".join(" ×%d%s" % (count, "" if chance >= 1 else msg("data.chance", round(chance * 100))) for count, chance in sure))
            self.mark("treasure", "treasure", place, "\n".join([ui.tr("st_ui_pda_secret")] + inside))

    # Завдання

    def goal(self, target, story, title):
        """Місце цілі: людина, об'єкт гри або загін."""
        target = target.lower()
        if target in self.where:
            return self.where[target]
        place = self.ui.world.story.get(target) or self.ui.people.squads.get(target) or self.ui.people.places.get(target)
        spot = self.mark("goal", STORY if story else SIDE, place, title) if place else None
        if spot:
            self.where[target] = spot
        return spot

    def tasks(self):
        ui, wanted, out = self.ui, self.wanted["tasks"], []
        for number, values in self.config(wanted["file"]).items():
            if not any(fnmatch.fnmatchcase(number, mask) for mask in wanted["only"]):
                continue
            given, story, steps = wanted.get("titles", {}).get(number), values.get("storyline") == "true", []
            if given:
                steps = [{"text": ui.tr(t)} for t in given[1:] if ui.known(t)]
                titles = [given[0]]
            else:
                titles = [t for _c, t in variants(values.get("title", "")) if ui.known(t)]
                names, targets = dict(variants(values.get("title", ""))[::-1]), variants(values.get("target", ""))
                for condition, text in variants(values.get("descr", ""))[::-1]:
                    title = names.get(condition) or (titles[0] if len(set(titles)) == 1 else None)
                    if not ui.known(text) and not (title and ui.known(title)):
                        continue
                    step = {"text": ui.tr(text) if ui.known(text) else "", "title": ui.tr(title) if title and ui.known(title) else ""}
                    spots = [self.goal(t, story, step["title"] or ui.tr(titles[-1])) for c, t in targets if c == condition]
                    step["spot"] = next((s for s in spots if s), None)
                    if step not in steps:
                        steps.append(step)
            if not titles or not steps:
                continue
            shown = [ui.tr(t) for t in titles]
            common = {t.split(": ")[0] for t in shown}
            name = common.pop() if len(common) == 1 and (given is None or len(given) > 4) and all(": " in t for t in shown) else shown[-1]
            spots = [s["spot"] for s in steps if s.get("spot")]
            for condition, target in variants(values.get("target", "")):
                spots.append(self.goal(target, story, name))
            spots = [s for i, s in enumerate(spots) if s and s not in spots[:i]]
            out.append({"id": number, "title": name, "first": shown[-1], "story": story, "icon": ui.region(values["icon"]) if values.get("icon") else None, "steps": steps,
                        "spots": spots, "reward": self.reward(values), "note": "" if spots else msg("data.no_fixed_place"),
                        "order": -int(values.get("prior", "0") or 0)})
        # Кілька завдань мають спільну назву, тоді розрізняє їх перший крок.
        names = [t["title"] for t in out]
        for task in out:
            first = task.pop("first")
            if names.count(task["title"]) > 1:
                task["title"] = first
        return sorted(out, key=lambda t: (0, -t["order"]) if t["story"] else (1, t["order"]))

    def reward(self, values):
        """Нагорода, записана в самому завданні. Решту дають у розмові, у файлі завдання її немає."""
        money = variants(values.get("reward_money", ""))
        parts = ["%s RU" % money[-1][1]] if money and money[-1][1].isdigit() else []
        parts += [self.ui.item_name(name) for _c, name in variants(values.get("reward_item", "")) if self.ui.item_name(name)]
        return ", ".join(parts)

    # Досягнення й журнал

    def achievements(self):
        ui, how = self.ui, self.wanted.get("conditions", {})
        return [dict(ui.achievement(number, values), how=how.get(number, "")) for number, values in ui.achievements_list().items()]

    def messages(self):
        """Повідомлення, текст яких записано у файлах. Решту журналу гра складає з розмов і подій."""
        ui, found = self.ui, {}
        for name in sorted(ui.files.index):
            if not name.startswith(("scripts/", "configs/scripts/", "configs/misc/", "configs/gameplay/")) or "peacemaker" in name or not name.endswith((".script", ".ltx", ".xml")):
                continue
            text = decode(ui.files.read(name))
            text = lua(text) if name.endswith(".script") else re.sub(r";[^\n]*", "", text)
            for body in re.findall(r"\bsend_tip\s*\(([^)]*)\)", text):
                for key in re.findall(r"\bst_\w+", body):
                    if ui.known(key):
                        found.setdefault(key.lower(), ui.tr(key))
        return [{"id": key, "text": text} for key, text in found.items()]
