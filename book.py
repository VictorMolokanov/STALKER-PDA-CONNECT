"""Енциклопедія: усе, що є у файлах гри, незалежно від того, що відкрив гравець.

Чого в моді немає, того просто не буде в книзі: кожен розділ складається окремо.
Записи без перекладеної назви (заготовки й перевірки розробників) гравець не бачить, тому їх пропускаємо.
"""
import re
import struct
from collections import Counter

from pda_ui import child, clean, parse_xml, walk
from texts import msg

BOOK_TYPES = ("encyclopedia", "journal")
SPAWN = "spawns/all.spawn"
STORY_IDS = "game_story_ids.ltx"
TREASURES = "misc/treasure_manager.ltx"
CYCLIC = "misc/task_manager.ltx"
CYCLIC_SCRIPT = "scripts/task_manager.script"
POINTS_SCRIPT = "scripts/xr_statistic.script"
NO_STORY = 0xFFFFFFFF
UNKNOWN_PLACE = msg("data.found_in_game")
RANDOM_PLACE = msg("data.random_place")


def chunks(data):
    out, pos = {}, 0
    while pos + 8 <= len(data):
        number, size = struct.unpack_from("<II", data, pos)
        out[number] = data[pos + 8:pos + 8 + size]
        pos += 8 + size
    return out


class Packet:
    def __init__(self, data):
        self.data, self.pos = data, 0

    def take(self, fmt):
        values = struct.unpack_from("<" + fmt, self.data, self.pos)
        self.pos += struct.calcsize("<" + fmt)
        return values

    def text(self):
        end = self.data.index(b"\0", self.pos)
        value = self.data[self.pos:end].decode("cp1251", "replace")
        self.pos = end + 1
        return value


def read_object(data, humans=()):
    """Опис об'єкта з файлу спавну. rest стоїть на початку даних, своїх для кожного виду об'єктів."""
    r = Packet(data)
    r.take("HH")
    section, name = r.text(), r.text()
    r.take("BB")
    x, _y, z = r.take("3f")
    r.take("3f7H")
    size = r.take("H")[0]
    r.pos += size
    r.take("HH")
    profile = read_profile(r) if section.lower() in humans else ""
    graph = r.take("HfIII")[0]
    r.text()
    story = r.take("II")[0]
    return {"section": section.lower(), "name": name, "position": [round(x, 1), round(z, 1)], "graph": graph,
            "story": story, "profile": profile, "rest": r}


def read_profile(r):
    """Гроші, профіль, угруповання, ранг і репутація. У людей вони стоять перед рештою даних."""
    r.take("I")
    r.text()
    r.take("I")
    profile = r.text()
    r.take("3I")
    r.text()
    return profile


def read_spawn(data, humans=()):
    vertices = chunks(chunks(data)[1])[1]
    return [read_object(chunks(chunks(vertex)[1])[0], humans) for vertex in chunks(vertices).values()]


def level_changer(item):
    """Куди веде перехід: рівень і точка на ньому."""
    r = item["rest"]
    for _ in range(r.take("B")[0]):
        r.take("12f" if r.take("B")[0] else "4f")
    r.take("B")
    _graph, _node, x, _y, z = r.take("HI3f")
    r.take("3f")
    return r.text().lower(), [round(x, 1), round(z, 1)]


def pairs(text):
    """«предмет, 2, інший» -> {предмет: 2, інший: 1}. Повторені предмети гра видає стільки разів, скільки написано."""
    out, last = Counter(), None
    for part in (p.strip() for p in text.split(",")):
        if re.fullmatch(r"\d+", part) and last:
            out[last] += int(part) - 1
        elif part:
            last = part.lower()
            out[last] += 1
    return out


def lua_table(text, name):
    """Прості пари ключ = число з таблиці скрипта."""
    found = re.search(r"\b%s\s*=\s*\{([^{}]*)\}" % re.escape(name), re.sub(r"--[^\n]*", "", text))
    return {k: int(v) for k, v in re.findall(r"\b([A-Za-z_]\w*)\s*=\s*(\d+)", found.group(1))} if found else {}


class Book:
    def __init__(self, ui):
        self.ui = ui
        self.spots, self.index, self.numbers = [], {}, {}
        humans = {section for section, kind in ui.classes.items() if kind.startswith("AI_STL")}
        self.objects = read_spawn(ui.files.read(SPAWN), humans) if ui.files.exists(SPAWN) else []
        for item in self.objects:
            if ui.classes.get(item["section"], "").startswith("AI_TRD"):
                item["rest"].text()      # модель
                item["rest"].take("B")
                item["profile"] = read_profile(item["rest"])
        self.by_story = {o["story"]: o for o in self.objects if o["story"] != NO_STORY}
        self.stories = {}
        if ui.files.exists("config/" + STORY_IDS):
            for number, name in ui.ltx(STORY_IDS).get("story_ids", {}).items():
                if number.isdigit():
                    self.stories[name.strip('" ').lower()] = int(number)
        self.load_people()
        self.changers()
        tasks = self.story_tasks() + self.cyclic_tasks()
        self.treasures()
        self.meetings()
        people = self.people()
        self.data = {
            "articles": self.articles(),
            "tasks": tasks,
            "locations": self.spots,
            "contacts": people,
            "ranking": [dict(p, place=i) for i, p in enumerate(sorted(people, key=lambda p: -p["rank_value"]), 1)],
            "groups": self.groups(),
            "points": self.points(),
        }

    def texts_file(self, name):
        return self.ui.text_file(name) if self.ui.files.exists(name) else ""

    def articles(self):
        """Довідка й журнал без заготовок: де замість тексту стоїть його номер або тека без назви,
        а гра такий запис ніколи не видає."""
        ui, given = self.ui, set()
        for name in ui.files.index:
            if name.startswith("config/gameplay/") and name.endswith(".xml"):
                given.update(re.findall(r"<article>\s*([^<]+?)\s*</article>", ui.text_file(name)))
        out = []
        for name, article in ui.articles.items():
            folder = ui.article_groups[name].split("/")[0]
            stub = re.fullmatch(r"[A-Za-z][\w.-]*_[\w.-]*", article["text"].strip())
            if ui.article_types[name] in BOOK_TYPES and not stub and (name in given or self.known(folder)):
                out.append(dict(article, id=name, type=ui.article_types[name], read=True))
        return out

    def listed(self, name):
        """Назви з розділу [list]: лише їх гра й читає."""
        found = re.search(r"^\[list\][^\n]*\n(.*?)(?=^\[|\Z)", self.ui.text_file("config/" + name), re.M | re.S)
        lines = (line.split(";")[0].strip().lower() for line in (found.group(1) if found else "").splitlines())
        return [line for line in lines if line]

    def known(self, key):
        return bool(self.ui.texts.get(key, "").strip())

    # Карта

    def spot(self, kind, kind_type, item, hint, **more):
        """Додає мітку або ще один підпис до вже доданої. Повертає посилання на неї чи None, якщо рівня немає на карті."""
        level = self.ui.level_of(item["graph"])
        if not self.ui.maps.get(level, {}).get("global"):
            return None
        number = self.numbers.setdefault(id(item), len(self.numbers))
        name = self.person_name(item) if kind == "person" else ""
        key = (kind, kind_type, number)
        if key not in self.index:
            self.index[key] = dict({"kind": kind, "type": kind_type, "object": "%s%d" % (kind, number), "level": level,
                                    "position": item["position"], "hint": name}, **more)
            self.spots.append(self.index[key])
        spot = self.index[key]
        if hint and hint not in spot["hint"].split("\n"):
            spot["hint"] = (spot["hint"] + "\n" + hint).strip()
        return [kind_type, spot["object"]]

    def off_map(self, item):
        name = self.ui.maps.get(self.ui.level_of(item["graph"]), {}).get("name")
        return msg("data.not_on_map_named", name) if name else msg("data.not_on_map")

    def changers(self):
        for item in self.objects:
            if item["section"] == "level_changer":
                try:
                    level, _at = level_changer(item)
                except (struct.error, ValueError):
                    continue
                name = self.ui.maps.get(level, {}).get("name")
                self.spot("changer", "level_changer", item, msg("data.passage_to") + name if name else msg("data.passage"))

    def treasures(self):
        if not self.ui.files.exists("config/" + TREASURES):
            return
        config = self.ui.ltx(TREASURES)
        for name in self.listed(TREASURES):
            entry = config.get(name, {})
            item = self.by_story.get(int(entry["target"])) if entry.get("target", "").isdigit() else None
            if item is None or not self.known(entry.get("name", "")):
                continue
            lines = [self.ui.tr(entry["name"]), self.ui.tr(entry.get("description", "")), self.items(entry.get("items", ""))]
            self.spot("treasure", "treasure", item, "\n".join(line for line in lines if line))

    def items(self, text):
        names = self.ui.item_names
        return ", ".join(names[k] + (" ×%d" % n if n > 1 else "") for k, n in pairs(text).items() if names.get(k))

    # Завдання

    def story_tasks(self):
        ui, out, seen = self.ui, [], set()
        config = ui.ltx(CYCLIC) if ui.files.exists("config/" + CYCLIC) else {}
        for name in ui.files.index:
            if not name.startswith("config/gameplay/") or not name.endswith(".xml"):
                continue
            text = ui.text_file(name)
            if "<game_task" not in text:
                continue
            for node in walk(parse_xml(text)):
                number = node["a"].get("id")
                title = child(node, "title")
                if node["t"] != "game_task" or not title or number in seen or not self.known(title["x"].strip()):
                    continue
                seen.add(number)
                out.append(self.story_task(number, title["x"].strip(), node, config.get(number.lower(), {})))
        return out

    def story_task(self, number, title, node, reward):
        ui, steps, first = self.ui, [], None
        for goal in (c for c in node["c"] if c["t"] == "objective"):
            text, icon, article = child(goal, "text"), child(goal, "icon"), child(goal, "article")
            if first is None:
                sized = icon and all(icon["a"].get(k, "").isdigit() for k in ("x", "y", "width", "height"))
                first = {"icon": ui.picture(icon["x"], [int(icon["a"][k]) for k in ("x", "y", "width", "height")] if sized else None)
                         if icon else None, "article": article["x"].strip() if article else ""}
            words = clean(text["x"]) if text else ""
            step = {"text": ui.tr(words) if self.known(words) else ui.tr(title), "state": "active", "spot": None}
            kind, story = child(goal, "map_location_type"), child(goal, "object_story_id")
            if kind and story:
                item = self.by_story.get(self.stories.get(story["x"].strip().lower()))
                hint = kind["a"].get("hint", "")
                who = kind["x"].strip() == "blue_location"
                step["spot"] = self.spot("person" if who else "goal", kind["x"].strip(), item,
                                         ui.tr(hint) if self.known(hint) else step["text"]) if item else None
                if not step["spot"]:
                    step["note"] = self.off_map(item) if item else UNKNOWN_PLACE
            steps.append(step)
        every = [a for a, kind in ui.article_types.items() if kind == "task"]
        first = first or {"icon": None, "article": ""}
        return self.task(number, 0, ui.tr(title), first["icon"], steps,
                         ui.task_articles(title, first["article"], every), self.reward(reward))

    def cyclic_tasks(self):
        ui, out = self.ui, []
        if not ui.files.exists("config/" + CYCLIC):
            return out
        script = self.texts_file(CYCLIC_SCRIPT)
        vendors = lua_table(script, "story_by_parent")
        returns = dict(re.findall(r'(\w+)\s*=\s*"(return_\w+)"', script))
        config = ui.ltx(CYCLIC)
        for number in self.listed(CYCLIC):
            entry = config.get(number, {})
            kind, target = entry.get("type", ""), entry.get("target", "")
            if not target or not self.known(number):
                continue
            goal = {"text": ui.tr(number), "state": "active", "spot": None}
            places = self.targets(kind, target)
            if len(places) == 1:
                goal["spot"] = self.spot("goal", kind + "_location", places[0], ui.tr(number))
                if not goal["spot"]:
                    goal["note"] = self.off_map(places[0])
            elif kind not in ("artefact", "monster_part"):
                goal["note"] = RANDOM_PLACE
            steps = [{"text": "", "state": "active", "spot": None}, goal]
            vendor = self.by_story.get(vendors.get(entry.get("parent", "")))
            who = self.person_name(vendor) if vendor else ""
            if entry.get("need_return", "true") != "false" and returns.get(kind):
                back = {"text": ui.tr(returns[kind]), "state": "active", "spot": None}
                if vendor:
                    back["spot"] = self.spot("person", "blue_location", vendor, who)
                steps.append(back)
            story = [ui.tr(entry[k]) for k in ("text", "description") if self.known(entry.get(k, ""))]
            icon = ui.picture("ui_iconsTotal_" + kind, None) or ui.picture("ui_icons_task_" + kind, None)
            about = [{"text": text, "image": None} for text in story]
            out.append(self.task(number, 1, ui.tr(number), icon, steps, about, self.reward(entry, who)))
        return out

    def targets(self, kind, target):
        """Об'єкти, які скрипт гри вважає ціллю такого завдання."""
        if kind in ("eliminate_lager", "defend_lager"):
            return [o for o in self.objects if o["name"] == target]
        if kind == "kill_stalker":
            return [o for o in self.objects if o["profile"].lower() == target.lower()]
        if kind == "find_item":
            return [o for o in self.objects if o["section"] == target.lower()]
        return []

    def person(self, item):
        """Номер персонажа з власним ім'ям, якщо профіль об'єкта веде саме до нього."""
        return self.named.get(item["profile"].lower())

    def person_name(self, item):
        number = self.person(item)
        return self.ui.tr(self.ui.characters[number]["name"]) if number else ""

    def load_people(self):
        """Профіль називає персонажа прямо або через клас. Кого не називає жоден профіль, того в грі не зустріти."""
        ui = self.ui
        classes = {}
        for number, info in ui.characters.items():
            classes.setdefault(info["class"].lower(), []).append(number)
        self.used, self.named = set(), {}
        for name in ui.files.index:
            if not name.startswith("config/gameplay/npc_profile"):
                continue
            for node in walk(parse_xml(ui.text_file(name))):
                if node["t"] != "character":
                    continue
                exact, kind = child(node, "specific_character"), child(node, "class")
                found = [exact["x"].strip()] if exact else classes.get(kind["x"].strip().lower(), []) if kind else []
                found = [n for n in found if n in ui.characters]
                self.used.update(found)
                if len(found) == 1 and self.known(ui.characters[found[0]]["name"]):
                    self.named[node["a"].get("id", "").lower()] = found[0]

    def meetings(self):
        """Де стоять персонажі з власними іменами. Хто є в кількох місцях, той має кілька міток."""
        self.places = {}
        for item in self.objects:
            number = self.person(item) if item["profile"] else None
            spot = self.spot("person", "blue_location", item, "") if number else None
            if spot:
                self.places.setdefault(number, []).append(spot)

    def reward(self, entry, who=""):
        lines = []
        if who:
            lines.append(msg("data.gives") + who)
        items = self.items(entry.get("reward_item", ""))
        if entry.get("reward_money", "").isdigit():
            lines.append(msg("data.gives_money") + entry["reward_money"])
        if items:
            lines.append(msg("data.gives_items") + items)
        for key, title in (("reward_rank", msg("data.rank")), ("reward_reputation", msg("data.reputation"))):
            value = entry.get(key, "").replace(" ", "")
            if re.fullmatch(r"[+-]?\d+", value) and int(value):
                lines.append("%s: %+d" % (title, int(value)))
        parts = [p.strip() for p in entry.get("reward_relation", "").split(",")]
        for group, value in zip(parts[::2], parts[1::2]):
            if re.fullmatch(r"[+-]?\d+", value):
                lines.append(msg("data.attitude", self.ui.tr(group), "%+d" % int(value)))
        if entry.get("time", "").isdigit():
            lines.append(msg("data.time_limit", int(entry["time"]) // 3600))
        return "\n".join(lines)

    def task(self, number, group, title, icon, steps, articles, reward):
        levels = []
        for step in steps:
            for spot in self.spots:
                if step["spot"] == [spot["type"], spot["object"]]:
                    name = self.ui.maps[spot["level"]]["name"]
                    if name not in levels:
                        levels.append(name)
        if reward:
            articles = articles + [{"text": reward, "image": None}]
        return {"id": number, "group": group, "title": title, "received": ", ".join(levels), "left": None, "icon": icon,
                "articles": articles, "steps": steps}

    # Люди

    def people(self):
        """Персонажі з власним ім'ям. Решті гра вигадує ім'я під час гри, тому їх у списку немає.

        Кілька однойменних персонажів без певного місця («Зомбований») стають одним записом із діапазоном рангу.
        """
        ui, out, same = self.ui, [], {}
        for number, info in ui.characters.items():
            if number not in self.used or not self.known(info["name"]) or info["community"] in ("", "actor") or not re.fullmatch(r"-?\d+", info["rank"]):
                continue
            value = int(info["rank"])
            person = {
                "name": ui.tr(info["name"]), "icon": info["icon"], "bio": info["bio"], "community": ui.tr(info["community"]),
                "rank": ui.step("rank", value), "rank_value": value,
                "reputation": ui.step("reputation", int(info["reputation"])) if re.fullmatch(r"-?\d+", info["reputation"]) else "",
            }
            places = self.places.get(number, [])
            person["spot"] = places[0] if len(places) == 1 else None
            twin = same.get((person["name"], person["community"])) if not places else None
            if twin:
                low, high = min(value, twin["rank_low"]), max(value, twin["rank_value"])
                twin.update(rank_low=low, rank_value=high, icon=twin["icon"] or person["icon"], bio=twin["bio"] or person["bio"])
                names = [ui.step("rank", low), ui.step("rank", high)]
                twin["rank"] = names[0] if names[0] == names[1] else " – ".join(names)
                continue
            person.update(id=number, rank_low=value)
            if not places:
                same[person["name"], person["community"]] = person
            out.append(person)
        return sorted(out, key=lambda p: (p["community"], p["name"]))

    # Дані

    def groups(self):
        """Початкове ставлення угруповань: до гравця й одне до одного."""
        ui, order = self.ui, self.ui.relations["order"]
        shown = []
        for name in order:  # службові угруповання гра показує під чужою назвою, вдруге їх не пишемо
            if self.known(name) and not name.startswith("actor") and ui.tr(name) not in map(ui.tr, shown):
                shown.append(name)
        out = []
        for name in shown:
            row = ui.relations["communities"].get(name, [])
            rows = [[msg("data.to_player"), "actor"]] + [[ui.tr(n), n] for n in shown]
            out.append({"id": name, "name": ui.tr(name), "rows": [
                ui.attitude(title, row[order.index(n)]) for title, n in rows if n in order and order.index(n) < len(row)]})
        return out

    def points(self):
        """Очки, які гра дає за вбивство."""
        table = lua_table(self.texts_file(POINTS_SCRIPT), "killCountProps")
        return [{"name": self.ui.tr(name), "points": value} for name, value in table.items() if self.known(name)]
