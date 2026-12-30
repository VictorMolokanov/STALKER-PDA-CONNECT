"""PDA оригінального Чистого неба: карта, війна угруповань, рейтинг, журнал та енциклопедія з файлів гри.

Спільне з Покликом Прип'яті лежить у pda_pripyat.py і pda_cop.py. Тут те, чого там немає: пофарбовані й складені мітки,
загони на карті, правила війни угруповань, провідники, що водять усюди, та вдосконалення спорядження.
Назви людей, місць, угруповань і рівнів беруться лише з файлів гри. Що довелося назвати в коді, описано в CLEAR-SKY.md.
"""
import hashlib
import re
from datetime import timedelta

import pda_ui
from ixray import decode, words
from pda_cop import variants
from pda_pripyat import EPOCH, JOBS, SPAWN, SQUADS, People, PripyatBook, PripyatUi, near
from pda_ui import child
from textures import TextureError, to_png
from texts import msg

PDA_SCRIPT = "scripts/pda.script"
CHANGERS_SCRIPT = "scripts/level_tasks.script"
GUIDES_SCRIPT = "scripts/guiders_table.script"
BOARD_SCRIPT = "scripts/sim_board.script"
SMART_NAMES = "misc/smart_names.ltx"
TREASURES = "misc/treasure_manager.ltx"
SKILLS = "misc/technics_specialization.ltx"
WORKSHOPS = "misc/stalkers_upgarde_info.ltx"
STORY, SIDE = "primary_task_location", "secondary_task_location"
SPOT = "ui_pda2_%s_location"
SQUAD, ATTACK = "alife_presentation_squad_", "alife_presentation_%s_squad_attack_point"
SPOTS = (STORY, SIDE, "treasure", "level_changer_", "actor_location", "ui_pda2_", SQUAD, "alife_presentation_smart_",
         "alife_presentation_friend_", "alife_presentation_enemy_", "alife_presentation_neutral_")
FRIEND, ENEMY = 1000, -1000     # пороги скрипту game_relations
POST = 5                        # як близько до свого шляху стоїть провідник чи торговець, метрів
TINT = re.compile(r"(\d{1,3})-(\d{1,3})-(\d{1,3})")
MARK = re.compile(r"%c\[[^\]]*\]")
KNOWN = re.compile(r"[+\-]\w+")


def effects(text):
    """Значення без дій, які скрипт записує поруч: «річ %=дія%» -> «річ»."""
    return re.sub(r"%[^%]*%", "", text).strip()


def allowed(condition, infos):
    """Чи виконано умову скрипту. None, якщо в ній є те, чого зі збереження не видно."""
    out = True
    for part in condition.split():
        if not KNOWN.fullmatch(part):
            out = None if out else out
        elif (part[1:].lower() in infos) != (part[0] == "+"):
            return False
    return out


def pick(text, infos):
    """Перший варіант, умова якого виконана. Коли до нього стоїть невідома умова, відповіді немає."""
    for condition, value in variants(text):
        fits = allowed(condition, infos)
        if fits is None:
            return None
        if fits:
            return effects(value)
    return None


class ClearSkyUi(PripyatUi):
    KIND = "clearsky"
    AFTER_NAME = ""
    WORDS = ("ui_logs_center_caption", "ui_ranking_center_caption", "st_location", "st_fraction_state", "ui_st_no_faction",
             "st_technic_specialization", "st_technic_specialization_none", "st_upgr_cost", "ui_st_capture", "ui_st_defend")
    # Назви, під якими спільна сторінка шукає рамки, лінії й смугу прокрутки, і чим їх малює ця гра.
    FACES = {"ui_inGame2_pda_buttons_background": "ui_icons_pda_dialog", "ui_inGame2_pda_line_horizontal": "ui_pda2_line_h",
             "ui_inGame2_pda_line_vertical": "ui_pda2_line_v", "ui_inGame2_pda_map_devider": "ui_pda2_line_d",
             "ui_inGame2_pda_map_background": "ui_pda2_fr2", "ui_inGame2_pda_map_frame": "ui_pda2_fr2",
             "ui_inGame2_pda_map_scrollbar_vertical_bckgrnd": "ui_scroll_pda_back", "ui_inGame2_pda_map_scrollbar_vertical_box_e": "ui_scroll_pda_move",
             "ui_inGame2_pda_map_scrollbar_vertical_top_arrow_e": "ui_scroll_pda_btn_up_e",
             "ui_inGame2_pda_map_scrollbar_vertical_bottom_arrow_e": "ui_scroll_pda_btn_down_e"}
    EDGE = {"l": 26, "t": 34, "r": 26, "b": 54}  # ширина корпусу довкола екрана на текстурі ui_pda2
    TEXTURES = ("ui_pda2_line_vl", "ui_pda2_line_vr", "ui_icons_pda_tooltips", "ui_icons_pda_dialog", "ui_pda2_mapframe", "ui_pda2_mtask_overlay", "ui_pda2_secondary_task",
                "ui_cur_task", "ui_pda_checker", "ui_nav_bt")

    def __init__(self, game_dir, profile):
        super().__init__(game_dir, profile)
        story = {number: entry for number, entry in self.world.numbers.items() if entry["section"] == "level_changer"}
        self.world.changers = self._changers(story)
        # У цій грі задачі називають людей їхнім числовим номером.
        self.world.story.update((str(number), entry) for number, entry in self.world.numbers.items() if number != 0xFFFFFFFF)

    def _people(self):
        self.world.levels_named = sorted(set(self.world.levels) - {""}, key=lambda name: -len(name))
        self.smart_names = {}
        config = self.ltx(SMART_NAMES)
        for level in config.get("levels", {}):
            self.smart_names.update(config.get(level, {}))
        self.kinds = {}
        for entry in self.world.objects.values():
            if entry["section"] == "smart_terrain":
                keys = dict(re.findall(r"^\s*(sim_type|sim_avail)\s*=\s*([^\r\n;]+)", entry["ini"], re.M))
                self.kinds[entry["name"]] = (keys.get("sim_type", "default").strip(), keys.get("sim_avail", "true").strip())
        self.factions = self._factions()
        self.walks, self.crossings = self._walks()
        return SkyPeople(self)

    # Вигляд

    def _layout(self):
        out = super()._layout()
        faces = out["textures"]
        for part in pda_ui.FRAME_PARTS:
            for name, own in self.FACES.items():
                region = self.region(own + part)
                if region and name.lower() + part not in faces:
                    faces[name.lower() + part] = region
        for name in ("bckgrnd", "box_e"):  # смуга й повзунок тут одним шматком, а сторінка складає їх із країв та середини
            whole = faces.get("ui_ingame2_pda_map_scrollbar_vertical_" + name)
            if whole:
                sheet, x, y, w, h = whole
                for end, top, tall in (("_b", 0, 4), ("_back", 4, h - 8), ("_e", h - 4, 4)):
                    faces["ui_ingame2_pda_map_scrollbar_vertical_" + name + end] = [sheet, x, y + top, w, tall]
        out["edge"] = self.EDGE
        return out

    def _spot_names(self):
        yield from (name for name in self._spot_nodes() if name.startswith(SPOTS))
        for values in self.ltx(self.wanted["tasks"]["file"]).values() if self.wanted.get("tasks") else ():
            if values.get("spot"):
                yield values["spot"]

    def _spot_nodes(self):
        tree, out = self.configs.xml(self.config["map_spots"]), {}
        for node in (tree["c"][0] if tree["c"] else tree)["c"]:
            out.setdefault(node["t"], node)
        return out

    def painted(self, node):
        """Шматок текстури разом із кольором, на який гра його множить: «назва*червоний-зелений-синій»."""
        region = self.region(node["x"]) if node else None
        if not region:
            return None
        a = self._color(node)
        color = [int(a.get(k, 255)) for k in "rgb"]
        return region if color == [255] * 3 else ["%s*%d-%d-%d" % ((region[0],) + tuple(color))] + list(region[1:])

    def _spots(self, shown):
        nodes, out = self._spot_nodes(), {}
        for name in sorted(shown):
            node = nodes.get(name)
            link = node and (child(node, "level_map") or child(node, "complex_spot"))
            spot = nodes.get(link["a"].get("spot")) if link else None
            if not spot:
                continue
            a, layers = spot["a"], None
            size = [float(a.get(k, 0)) for k in ("width", "height")]
            image = self.painted(child(spot, "texture"))
            if child(spot, "top_icon"):  # складена мітка: рамка й картинка посередині
                layers = []
                for part in (child(spot, "static_border"), child(spot, "top_icon")):
                    picture = self.painted(child(part, "texture")) if part else None
                    if picture and all(size):
                        x, y, w, h = (float(part["a"].get(k, 0)) for k in ("x", "y", "width", "height"))
                        layers.append({"texture": picture, "at": [round(v * 100, 2) for v in (x / size[0], y / size[1], w / size[0], h / size[1])]})
                image = layers[0]["texture"] if layers else None
            if not image:
                continue
            hint, pointer = node["a"].get("hint", ""), nodes.get(link["a"].get("pointer"))
            arrow = self._arrow(pointer) if pointer else None
            if arrow:
                arrow["middle"] = 0.3
            out[name] = {"arrow": arrow, "texture": image, "w": size[0] or image[3], "h": size[1] or image[4], "heading": a.get("heading") == "1",
                         "pulse": None, "stretch": bool(layers) or a.get("stretch") == "1", "scale": a.get("scale") == "1" and not layers,
                         "most": float(a.get("scale_max", 0)), "hint": self.tr(hint) if self.known(hint) else ""}
            if layers:
                out[name]["layers"] = layers
            if a.get("heading_angle"):  # гра повертає проти годинникової стрілки, сторінка за нею
                out[name]["angle"] = -float(a["heading_angle"])
        return out

    def png(self, name, rect):
        plain, star, color = name.partition("*")
        if not star:
            return super().png(name, rect)
        tint, path = TINT.fullmatch(color), "textures/%s.dds" % plain
        if not tint or ".." in name or max(map(int, tint.groups())) > 255 or not self.files.exists(path):
            return None
        target = self.cache / (hashlib.md5(("%s %s" % (name, rect)).encode()).hexdigest() + ".png")
        try:
            body = target.read_bytes()
            if body.endswith(b"IEND\xaeB`\x82"):
                return body
        except OSError:
            pass
        try:
            body = to_png(self.files.read(path), rect, tint=tuple(map(int, tint.groups())))
        except TextureError:
            return None
        self._store(target, body)
        return body

    # Довідники

    def smart_name(self, name):
        key = self.smart_names.get(name, name)
        return self.tr(key)

    def smart_place(self, name):
        entry = self.world.objects.get(name)
        return {"at": entry["at"], "level": entry["level"]} if entry else None

    def _places(self):
        return []

    def _guides(self):
        return {}  # тутешні провідники водять з будь-якого рівня на будь-який, тому шлях стрілки веде справжніми переходами

    def rest(self):
        return iter(())

    def _changers(self, story):
        """Переходи, які скрипт ставить на карту. Решта точок переходу це місця, куди переносять провідники."""
        found = re.findall(r'story_object\((\d+)\)\s*set_lchanger_mapspot\(\s*\w+\s*,\s*"(\w+)"\s*,\s*"(\w+)"', self.script(CHANGERS_SCRIPT))
        out = []
        for number, spot, hint in found:
            entry = story.get(int(number))
            own = next((c for c in self.world.changers if entry and c["from"] == entry["level"] and c["at"] == entry["at"]), None)
            if own:
                out.append(dict(own, name=entry["name"], spot=spot, hint=self.tr(hint)))
        return out

    def _walks(self):
        """({місце: (рівень, умова)}, {рівень: рівні, куди веде провідник}) з таблиць скрипту."""
        text = self.script(GUIDES_SCRIPT)
        first, _, second = text.partition("cross_level_teleport")
        walks = {name.lower(): (level.lower(), condition) for name, level, condition in re.findall(
            r'(\w+)\s*=\s*\{\s*level\s*=\s*"(\w+)"\s*,\s*condlist\s*=\s*"([^"]*)"', first)}
        crossings = {}
        for level, body in re.findall(r"(\w+)\s*=\s*\{([^{}]*)\}", second):
            crossings[level.lower()] = [to.lower() for to in re.findall(r'(\w+)\s*=\s*"\w+"', body)]
        return walks, crossings

    def _factions(self):
        """Угруповання, що воюють: база, стадії війни й те, як їх показує вкладка."""
        out = {}
        for entry in self.world.objects.values():
            if entry["section"] != "sim_faction":
                continue
            keys = {k: v.strip() for k, v in re.findall(r"^\s*(name|base_smart|settings)\s*=\s*([^\r\n;]+)", entry["ini"], re.M)}
            path = keys.get("settings", "").replace("\\", "/").lower()
            config = self.ltx(path) if path and self.configs.exists(path) else {}
            stages, number = [], 0
            while "expansion_%d" % number in config:
                stages.append(config["expansion_%d" % number])
                number += 1
            out[keys["name"].lower()] = {"base": keys.get("base_smart", "").lower(), "stages": stages, "config": config,
                                         "look": {"name": "", "wide": None, "big": None, "location": "", "icons": []}}
        script = self.script(PDA_SCRIPT)
        for name, body in re.findall(r'faction_id\s*==\s*"(\w+)"\s*\)\s*then(.*?)(?=\belse|\Z)', self._flat(script), re.S):
            if name not in out:
                continue
            key = lambda field: (re.search(r"state\.%s\s*=\s*(?:game\.translate_string\()?\"(\w*)\"" % field, body) or [None, ""])[1]
            out[name]["look"] = {
                "name": self.tr(key("name")), "wide": self.region(key("icon")), "big": self.region(key("icon_big")), "location": self.tr(key("location")),
                "icons": [int(n) for _i, n in sorted(re.findall(r"state\.war_state(\d)\s*=\s*faction:get_war_stage_icon\((\d+)\)", body))]}
        fights = re.search(r"\bsim_fight\s*=\s*\{(.*?)\}", self.script(BOARD_SCRIPT), re.S)
        fights = dict(re.findall(r'(\w+)\s*=\s*"(\w+)"', fights.group(1) if fights else ""))
        for name, one in out.items():
            one["against"] = fights.get(name)
        strong = re.search(r"\bchecking_power\s*=\s*\{(.*?)\}", script, re.S)
        self.strong = re.findall(r'"(\w+)"', strong.group(1)) if strong else list(out)
        config = self.ltx(self.config["relations"])
        self.ranked = [name for name in config.get("pda_rank_communities", {}) if name in out]
        self.sides = {who: words(pair) for who, pair in config.get("actor_communities", {}).items()}
        return out

    @staticmethod
    def _flat(script):
        """Вкладені if…else…end у блоках угруповань заважають знайти межу блоку, тому їх прибираємо."""
        return re.sub(r"\bif\s+faction\s*~=\s*nil\s+then.*?\bend\b", "", script, flags=re.S)

    def stands(self, one, other):
        """Як угруповання one ставиться до other на початку гри."""
        order, row = self.relations["order"], self.relations["communities"].get(one, [])
        return row[order.index(other)] if other in order and order.index(other) < len(row) else 0

    def faction_name(self, name):
        look = self.factions.get(name, {}).get("look", {})
        return look.get("name") or self.tr(name)

    # Стан зі збереження

    def from_save(self, data):
        level, places = self.level_of(data["graph"]), data["places"]
        now, infos = EPOCH + timedelta(milliseconds=data["time"]), set(name.lower() for name in data["infos"])
        side = self.community(data["faction"])
        locations, tasks = self._map(data, level, infos, side), []
        spots = {}
        for mark in locations:
            if mark["kind"] == "goal":
                spots.setdefault(mark["task"], [mark["type"], mark["object"]])
        for task in sorted((t for t in data["tasks"] if t["state"] == "active"), key=lambda t: (not t["story"], -t["received"])):
            place = places.get(task["object"])
            tasks.append({"id": task["id"], "title": self.tr(task["title"]), "text": self.tr(task["text"]), "story": task["story"],
                          "icon": self.region(task["icon"]) if task["icon"] else None, "received": self._moment(task["received"]),
                          "spot": spots.get(task["id"]), "where": self.level_name(self.level_of(place[3])) if place and task["spot"] else ""})
        person = self.person(dict(data, profile="actor", community=data["faction"]))
        step = next(name for name, limit in self.relations["rank"] if data["rank"] < limit)
        pair = self.sides.get(side, [side])
        look = self.factions.get(pair[0], {}).get("look", {})
        player = dict(person, money=data["money"], items=data["items"], rank_icon=self.region(step),
                      wide=look.get("wide") or self.region("actor_wide"), big=look.get("big") or self.region("actor_big"))
        return {"clock": now.strftime("%H:%M"), "today": self.date(now), "place": self.tr(level) if self.known(level) else "", "player": player, "tasks": tasks, "active": data["active"], "second": data["second"],
                "locations": locations, "news": self._news(data["news"]), "war": self._war(data, side, infos),
                "statistics": self._counters(data["statistics"], now)}

    def _moment(self, ms):
        moment = EPOCH + timedelta(milliseconds=ms)
        return "%s, %s" % (moment.strftime("%H:%M"), self.date(moment))

    def _counters(self, numbers, now):
        if not numbers:
            return None
        order = ("secrets", "money_received", "money_spent", "tasks", "tasks_done", "tasks_failed", "stalkers", "monsters")
        return {"values": [self.passed(now)] + ["%d%s" % (numbers[k], " RU" if k.startswith("money") else "") for k in order]}

    def _map(self, data, level, infos, side):
        """Мітки карти: те, що записала гра, переходи, загони й люди поруч."""
        places, out, order = data["places"], [], self.relations["order"]
        here = data["position"][0], data["position"][2]

        def add(kind, name, number, place, hint, **more):
            out.append(dict({"kind": kind, "type": name, "object": str(number), "level": place["level"], "position": list(place["at"]), "hint": hint, "arrow": False}, **more))

        for changer in self.world.changers:
            add("changer", changer["spot"], changer["name"], {"level": changer["from"], "at": changer["at"]}, changer["hint"])
        for one in (data["war"] or {}).items():
            self._squads(one, data, infos, side, add)
        for number, (section, name, at, vertex) in places.items():
            place = {"at": at, "level": self.level_of(vertex)}
            if place["level"] != level or number in data["dead"] or not near(at, here, self.near):
                continue
            job, hint = self.people.role(section.lower(), name.lower(), place, infos)
            if not job:
                continue
            who = self.people.community(section.lower(), name.lower())
            if who in order and data["goodwill"].get(order.index(who), 0) + self.stands(who, side) <= ENEMY:
                continue
            add("person", SPOT % job, number, place, hint)
        for mark in data["marks"]:
            place = places.get(mark["object"])
            if not place:
                continue
            place = {"at": place[2], "level": self.level_of(place[3])}
            task = next((t for t in data["tasks"] if t["state"] == "active" and t["object"] == mark["object"] and t["spot"] == mark["type"]), None)
            if task:
                hint = "%s\n%%c[255,150,150,180]%s\n%%c[255,189,189,224]%s" % (self.tr(task["title"]), self._moment(task["received"]), self.tr(task["text"]))
                add("goal", mark["type"], mark["object"], place, hint, task=task["id"], arrow=mark["pointer"],
                    way=self.path(level, place["level"], here) if mark["pointer"] and place["level"] != level else None)
            elif mark["type"] == "treasure":
                add("treasure", "treasure", mark["object"], place, mark["hint"])
        return [m for m in out if m["level"] in self.maps]

    def _squads(self, one, data, infos, side, add):
        """Загони гра позначає там, де стоїть їхній командир."""
        faction, state = one
        for name, squad in state["squads"].items():
            place = data["places"].get(squad["commander"])
            if not place or squad["scripted"] and pick(self.ltx(SQUADS).get(squad["settings"].lower(), {}).get("show_spot", "false"), infos) == "true":
                continue  # у цій грі show_spot = true ховає загін
            relation = squad["relation"]
            if faction == "monster":
                kind = SQUAD + "monster"
            else:
                order = self.relations["order"]
                value = {"friend": FRIEND, "enemy": ENEMY}.get(relation)
                if value is None:
                    value = data["goodwill"].get(order.index(faction), 0) + self.stands(faction, side) if faction in order else 0
                relation = "friend" if value >= FRIEND else "enemy" if value <= ENEMY else "neutral"
                kind = (ATTACK % relation) if squad["attack"] is not None else SQUAD + relation
            hint, target = self.faction_name(faction), data["places"].get(squad["target"])
            if squad["attack"] is not None and target:
                hint += "\n%s: %s" % (self.tr("st_target"), self.smart_name(target[1].lower()))
            add("squad", kind, squad["commander"], {"at": place[2], "level": self.level_of(place[3])}, hint)

    def path(self, level, goal, here):
        """Найближчий перехід, з якого починається найкоротший за рівнями шлях до цілі."""
        def steps(start):
            seen, queue = {start: 0}, [start]
            for place in queue:
                for changer in self.world.changers:
                    if changer["from"] == place and changer["to"] not in seen:
                        seen[changer["to"]] = seen[place] + 1
                        queue.append(changer["to"])
            return seen
        found = [(steps(c["to"]).get(goal), (c["at"][0] - here[0]) ** 2 + (c["at"][1] - here[1]) ** 2, c) for c in self.world.changers if c["from"] == level]
        found = [one for one in found if one[0] is not None]
        if not found:
            return None
        best = min(found, key=lambda one: one[:2])[2]
        return {"at": best["at"], "level": best["to"], "next": best["next"]}

    # Війна угруповань

    def _war(self, data, side, infos):
        """Вкладка «Війна угруповань» і ставлення для рейтингу: усе рахує той самий скрипт гри, правила повторено за ним."""
        states = data["war"]
        if not states:
            return None
        names = {number: entry[1].lower() for number, entry in data["places"].items()}
        owners = {}
        for faction, state in states.items():
            for squad in state["squads"].values():
                if squad["smart"] is not None and squad["attack"] is None and squad["smart"] in names:
                    owners.setdefault(names[squad["smart"]], faction)
        power = {name: sum(s["power"] for s in state["squads"].values()) for name, state in states.items()}
        wealth = {name: sum(1 for smart, owner in owners.items() if owner == name and self.kinds.get(smart, ("",))[0] == "resource") for name in states}
        order, out = self.relations["order"], []
        for name in self.ranked:
            state, own = states.get(name), self.factions[name]
            if not state:
                continue
            look, stage = own["look"], state["stage"]
            icons = []
            for n in look["icons"]:
                part = own["stages"][n - 1] if 0 < n <= len(own["stages"]) else {}
                key = part.get("war_stage_icon" if n >= stage else "war_stage_icon_complete", "")
                if self.region(key):
                    icons.append({"icon": self.region(key), "text": self.tr(key) if self.known(key) else ""})
            title = own["stages"][stage - 1].get("war_target_title", "") if look["icons"] and 0 < stage <= len(own["stages"]) else ""
            out.append({"id": name, "name": look["name"], "wide": look["wide"], "big": look["big"], "location": look["location"],
                        "members": len(state["squads"]), "resource": wealth[name], "power": round(power[name]),
                        "goodwill": data["goodwill"].get(order.index(name), 0) + self.stands(side, name),
                        "title": self.tr(title) if title else "", "text": self._goal(name, states, owners, power, names, infos) if title else "", "stages": icons})
        pair = self.sides.get(side, [side, side])
        return {"me": pair[0], "enemy": pair[-1], "factions": sorted(out, key=lambda f: -power[f["id"]]),
                "most": {"members": max(len(s["squads"]) for s in states.values()), "resource": max(wealth.values()),
                         "power": round(max([power.get(n, 0) for n in self.strong] or [0]))}}

    def _goal(self, name, states, owners, power, names, infos):
        """Що угруповання має захопити й утримати на цій стадії."""
        own, stage = self.factions[name], states[name]["stage"]
        rival = power.get(own["against"])
        share = power[name] * 0.0001 if rival is None else power[name] / (power[name] + rival) if rival else 1
        need = share < float(own["stages"][stage - 1].get("precondition_power", 0))
        targets = []
        for smart, (kind, open_) in self.kinds.items():
            if kind in ("territory", "resource") and (need or owners.get(smart) == name) and pick(open_, infos) == "true":
                targets.append(smart)
        for part in own["stages"][:stage]:
            targets += [s.lower() for key in ("precondition_target", "precondition_target_optional") for s in words(part.get(key, ""))]
            targets += [s.lower() for s in words(part.get("precondition_target_eliminate", ""))
                        if owners.get(s.lower()) and self.stands(name, owners[s.lower()]) <= ENEMY]
        aims = {names.get(number) for number in states[name]["targets"].values()}
        targets = list(dict.fromkeys(targets))
        take = [self.smart_name(s) for s in targets if owners.get(s) != name and s in aims]
        keep = [self.smart_name(s) for s in targets if owners.get(s) == name]
        return "\n\n".join("%s %s" % (self.tr(key), ", ".join(found)) for key, found in (("ui_st_capture", take), ("ui_st_defend", keep)) if found)

    def book_data(self):
        return ClearSkyBook(self).data


class SkyPeople(People):
    """Люди: одні стоять на карті від початку під власним іменем, інші приходять у складі загонів."""

    JOB = 0

    def __init__(self, ui):
        super().__init__(ui)
        world, self.named, self.posts = ui.world, {}, {}
        for entry in world.objects.values():
            number = ui.profiles.get(entry["profile"] or "")
            if not number or not ui.known(ui.characters[number]["name"]):
                continue
            self.named[entry["name"]] = number
            path = re.search(r"^\s*cfg\s*=\s*([^\r\n;]+)", entry["ini"], re.M)
            path = path.group(1).strip().replace("\\", "/").lower() if path else ""
            job = JOBS.get((variants(self._level_spot(path)) or [("", "")])[0][1])
            if job:
                self.jobs[entry["name"]] = job
            early = not re.search(r"^\s*\[spawner\]", entry["ini"], re.M)
            self.places[entry["name"]] = {"at": entry["at"], "level": entry["level"], "early": early, "exact": True}
        self.skills = ui.ltx(SKILLS)
        self._posts()

    def starts(self):
        for faction in self.ui.factions.values():
            yield from faction["config"].get("start_position", {}).items()
        for squad, values in self.ui.ltx(SQUADS).items():
            smart = (variants(values.get("target_smart", "")) or [("", "")])[-1][1]
            if smart and "npc" in values:
                yield squad, smart

    def _level_spot(self, path):
        if not path.startswith("scripts/") or not self.ui.configs.exists(path):
            return ""
        config = self.ui.ltx(path)
        for section, values in config.items():
            if section.startswith("logic") and "level_spot" in values:
                return values["level_spot"]
        return ""

    def _posts(self):
        """Місця, де роботу має не певна людина, а той, хто зараз там стоїть: {шлях: (робота, де, місце)}."""
        ui, paths = self.ui, self.ui.world.paths
        for name, place in paths.items():
            found = re.fullmatch(r"(\w+)_conductor_walk", name)
            if found and found.group(1) in ui.world.objects:
                self.posts[name] = ("scout", place, found.group(1))
        for name in sorted(ui.files.index):
            if not name.startswith("configs/scripts/") or not name.endswith(".ltx"):
                continue
            text = re.sub(r";[^\n]*", "", decode(ui.files.read(name)))
            file = name[len("configs/scripts/"):].replace("/", "\\")
            users = [e["name"] for e in ui.world.objects.values() if e["section"] == "smart_terrain" and file in e["ini"].lower()]
            parts = dict(re.findall(r"^\s*\[([^\]\n]+)\][^\n]*\n(.*?)(?=^\s*\[|\Z)", text, re.M | re.S))
            for title, body in parts.items():
                if not title.startswith("logic") or "level_spot" not in body or "check_npc_name" in body:
                    continue
                keys = dict(re.findall(r"^\s*(\w+)\s*=\s*([^\n]*?)\s*$", body, re.M))
                job = JOBS.get((variants(keys.get("level_spot", "")) or [("", "")])[-1][1])
                active = (variants(keys.get("active", "")) or [("", "")])[-1][1]
                path = re.search(r"^\s*path_walk\s*=\s*(\w+)", parts.get(active, ""), re.M)
                if not job or not path:
                    continue
                for smart in users:  # шлях у файлі записано без назви місця, скрипт додає її сам
                    full = "%s_%s" % (smart, path.group(1).lower())
                    if full in paths:
                        self.posts.setdefault(full, (job, paths[full], smart))

    def number(self, section, name):
        """Номер персонажа за назвою об'єкта або його розділом."""
        found = self.named.get(name)
        return found or self.ui.profiles.get(self.ui.system.get(section, {}).get("character_profile", "").lower())

    def community(self, section, name):
        return self.ui.characters.get(self.number(section, name), {}).get("community", "")

    def role(self, section, name, place, infos):
        """(робота, підпис) для мітки людини або (None, "")."""
        ui = self.ui
        job, smart = self.jobs.get(name) or self.jobs.get(section), ""
        if not job:
            if section != "stalker" and "character_profile" not in ui.system.get(section, {}):
                return None, ""
            for kind, at, where in self.posts.values():
                if at["level"] == place["level"] and near(at["at"], place["at"], POST):
                    job, smart = kind, where
                    break
        return job, self.caption(job, section, smart) if job else ""

    def caption(self, job, section, smart=""):
        """Підпис, який складає скрипт гри."""
        ui = self.ui
        out = ui.tr("st_ui_pda_legend_" + ("vip" if job == "quest_npc" else job))
        if job == "mechanic":
            out += "\n" + "\n".join([ui.tr("st_technic_specialization")] + self.skill(section))
        elif job == "scout" and smart:
            out += "\n%s %s" % (ui.tr("st_location"), ui.smart_name(smart))
        return out

    def skill(self, section):
        found = [self.ui.item_name(item) for item in self.skills.get(section, {})]
        return [name for name in found if name] or [self.ui.tr("st_technic_specialization_none")]


class ClearSkyBook(PripyatBook):
    """Енциклопедія: усе з файлів гри, незалежно від того, що вже відкрив гравець."""

    def __init__(self, ui):
        self.ui, self.wanted, self.spots, self.where, self.goals = ui, ui.wanted, [], {}, {}
        self.workers = {}
        people = self.people()
        self.changers()
        self.guides()
        factions = self.factions()
        self.stashes()
        self.data = {"articles": [], "tasks": self.tasks(), "locations": self.spots, "people": people, "factions": factions,
                     "upgrades": self.upgrades(), "messages": self.messages()}

    # Люди

    def people(self):
        ui, out, seen = self.ui, [], set()
        listed = [(name, ui.world.objects[name]["profile"], number) for name, number in ui.people.named.items()]
        listed += [(section, section, ui.profiles.get(values.get("character_profile", "").lower())) for section, values in ui.system.items()
                   if values.get("character_profile")]
        for name, section, number in listed:
            info, place = ui.characters.get(number), ui.people.places.get(name)
            if not info or not place or number in seen or not ui.known(info["name"]) or place["level"] not in ui.world.levels:
                continue
            if info["name"] == ui.characters.get("actor", {}).get("name"):
                continue
            seen.add(number)
            job, title = ui.people.jobs.get(name), ui.tr(info["name"])
            group, rank = ui.tr(info["community"]), int(info["rank"]) if info["rank"].isdigit() else 0
            smart = min((s for s in ui.kinds if ui.world.objects[s]["level"] == place["level"]), default="",
                        key=lambda s: sum((a - b) ** 2 for a, b in zip(ui.world.objects[s]["at"], place["at"])))
            role = ui.people.caption(job, section, smart if smart in ui.smart_names else "") if job and job != "quest_npc" else ""
            hint = "\n".join([title, group] + ([role] if role else []))
            spot = self.mark("person", SPOT % (job or "quest_npc"), place, hint)
            if spot:
                self.where[name] = self.where[section] = spot
                story = next((n for n, e in ui.world.numbers.items() if e["name"] == name), None)
                if story is not None:
                    self.where[str(story)] = spot
            note = [ui.level_name(place["level"]) + "."] if spot else [msg("data.level_off_map")]
            if not place["exact"]:
                note.append(msg("data.squad_camp"))
            if not place["early"]:
                note.append(msg("data.story_later"))
            good = int(info["reputation"]) if re.fullmatch(r"-?\d+", info["reputation"]) else None
            self.workers.setdefault(section, title)
            self.workers.setdefault(name, title)
            out.append({"id": name, "name": title, "icon": info["icon"], "bio": info["bio"] if info["bio_known"] else "", "community": group,
                        "rank": ui.step("rank", rank), "reputation": ui.step("reputation", good) if good is not None else "",
                        "spot": spot, "role": role, "note": " ".join(note), "rules": self.workshop(section) if job == "mechanic" else []})
        return sorted(out, key=lambda p: (p["community"], p["name"]))

    def workshop(self, section):
        """Що технік удосконалює і де йому бракує вміння чи даних."""
        ui, config = self.ui, self.config(WORKSHOPS)
        names = [ui.item_name(item) for item in config.get(section, {})]
        return list(dict.fromkeys(name for name in names if name))

    def factions(self):
        ui, shown = self.ui, {f["name"]: f for f in super().factions()}
        out = []
        for name, one in ui.factions.items():
            look, base = one["look"], one["base"]
            place = ui.smart_place(base)
            full = look["name"] or ui.tr(name)
            spot = self.mark("base", "alife_presentation_smart_base_neutral", place, msg("data.base_of", full, ui.smart_name(base))) if place else None
            stages = []
            for number, stage in enumerate(one["stages"], 1):
                title = stage.get("war_target_title", "")
                if not ui.known(title):
                    continue
                targets = [s.lower() for key in ("precondition_target", "precondition_target_optional", "precondition_target_eliminate") for s in words(stage.get(key, ""))]
                key = stage.get("war_stage_icon_complete", "")
                stages.append({"title": ui.tr(title), "icon": ui.region(key) if key and number in look["icons"] else None,
                               "places": [{"name": ui.smart_name(s), "spot": self.point(s, full)} for s in targets]})
            relations = shown.get(ui.tr(name), {}).get("relations", [])
            if spot or stages or name in ui.ranked:
                out.append({"id": name, "name": full, "wide": look["wide"], "big": look["big"], "location": look["location"], "base": ui.smart_name(base) if base else "",
                            "spot": spot, "stages": stages, "relations": relations, "war": name in ui.ranked})
        # Ключові точки, за які воюють: у грі їх видно лише в назвах цілей.
        for smart, (kind, _open) in ui.kinds.items():
            if kind in ("base", "territory", "resource") and smart in ui.smart_names:
                self.point(smart, "")
        return sorted(out, key=lambda f: (not f["war"], ui.ranked.index(f["id"]) if f["war"] else 0))

    def point(self, smart, _faction):
        if smart in self.where:
            return self.where[smart]
        kind = self.ui.kinds.get(smart, ("default",))[0]
        name = "alife_presentation_smart_%s_neutral" % (kind if kind in ("base", "territory", "resource") else "territory")
        note = {"base": msg("data.nl_base"), "resource": msg("data.nl_resource"), "territory": msg("data.nl_key")}.get(kind, "")
        self.where[smart] = self.mark("point", name, self.ui.smart_place(smart), self.ui.smart_name(smart) + note)
        return self.where[smart]

    # Карта

    def changers(self):
        for changer in self.ui.world.changers:
            self.mark("changer", changer["spot"], {"level": changer["from"], "at": changer["at"]}, changer["hint"])

    def guides(self):
        ui = self.ui
        for job, place, smart in ui.people.posts.values():
            if any(s["type"] == SPOT % job and s["level"] == place["level"] and near(s["position"], place["at"], POST) for s in self.spots):
                continue
            hint = ui.people.caption(job, "", smart)
            if job == "scout":
                names = [ui.level_name(level) for level in ui.crossings.get(place["level"], []) if level in ui.maps]
                near_ = [ui.smart_name(s) for s, (level, _c) in ui.walks.items() if level == place["level"] and s != smart]
                hint += msg("data.nl_leads", ", ".join(names)) + (msg("data.nl_here", ", ".join(near_)) if near_ else "")
            self.mark("person", SPOT % job, place, hint)

    def stashes(self):
        ui, config = self.ui, self.config(TREASURES)
        for number in config.get("list", {}):
            values = config.get(number, {})
            target = values.get("target", "").strip().lower()
            place = ui.world.objects.get(target) or ui.world.story.get(target)
            if not place or not ui.known(values.get("name", "")):
                continue
            inside, items = [], words(values.get("items", ""))
            for section, count in zip(items[::2], items[1::2]):
                name = ui.item_name(section.lower())
                if name:
                    inside.append(name + (" ×" + count if count != "1" else ""))
            lines = ["%c[255,238,155,23]" + ui.tr(values["name"]) + "%c[default]"]
            lines += [ui.tr(values["description"])] if ui.known(values.get("description", "")) else []
            self.mark("treasure", "treasure", place, "\n".join(lines + ([msg("data.inside") + ", ".join(inside)] if inside else [])))

    # Завдання

    TITLES = {"eliminate_smart": "sim_eliminate_smart", "capture_smart": "sim_capture_smart", "defend_smart": "sim_defend_smart",
              "recover_item": "sim_recover_item", "find_upgrade": "sim_find_upgrade", "bring_item": "sim_bring_item"}

    def tasks(self):
        ui, out = self.ui, []
        config = self.config(self.wanted["tasks"]["file"])
        for number in config.get("list", {}):
            values = config.get(number, {})
            if not values or number.startswith("test"):
                continue
            kind, story = values.get("type", ""), values.get("task_type", values.get("type")) == "storyline"
            smarts = re.findall(r"target_smart_name\((\w+)\)", values.get("target_cond", ""))
            targets = [t.lower() for t in words(values.get("target_story_ids", "")) + smarts]
            targets += [t.lower() for t in words(values.get("target_npc_or_box_name", "")) + [values.get("target", "").strip()] if t]
            place = next((s for s in targets if s in ui.kinds), "")
            item = effects(values.get("requested_item", values.get("requested_items", ""))).split(",")[0].strip().lower()
            title = ui.tr(values["name"]) if ui.known(values.get("name", "")) else self.title(kind)
            tail = ui.smart_name(place) if place and kind in ("eliminate_smart", "capture_smart", "defend_smart") else ui.item_name(item) if kind == "recover_item" else ""
            title = title.rstrip(". ") + ": " + tail if title and tail and values.get("auto_name", "true") != "false" else title
            text = ui.tr(values["text"]) if ui.known(values.get("text", "")) else ""
            if not title:
                continue
            spots = [s for s in (self.aim(t, story, title) for t in dict.fromkeys(targets)) if s]
            faction = values.get("faction", "").strip().lower()
            note = "" if spots else msg("data.no_fixed_place")
            out.append({"id": number, "title": title, "story": story, "icon": ui.region(values.get("icon") or "ui_pda2_mtask_overlay"),
                        "from": ui.faction_name(faction) if faction and not story and (faction in ui.factions or ui.known(faction)) else "",
                        "steps": [{"text": text}], "spots": spots, "reward": self.reward(values), "note": note, "order": int(values.get("prior", "0") or 0)})
        return sorted(out, key=lambda t: (not t["story"], t["from"]))

    def title(self, kind):
        key = self.TITLES.get(kind, "sim_" + kind)
        return self.ui.tr(key) if self.ui.known(key) else ""

    def aim(self, target, story, title):
        if target in self.where:
            return self.where[target]
        place = self.ui.world.story.get(target) or self.ui.world.objects.get(target) or self.ui.people.squads.get(target) or self.ui.people.places.get(target)
        spot = self.mark("goal", STORY if story else SIDE, place, title) if place else None
        if spot:
            self.where[target] = spot
        return spot

    def reward(self, values):
        ui, parts = self.ui, []
        money = [effects(v) for _c, v in variants(values.get("reward_money", "")) if effects(v).isdigit()]
        if money and set(money) != {"0"}:
            low, high = min(map(int, money)), max(map(int, money))
            parts.append("%d RU" % low if low == high else "%d–%d RU" % (low, high))
        for _condition, value in variants(values.get("reward_item", "")):
            for piece in effects(value).split(":"):
                name = ui.item_name(piece.strip().lower())
                if name:
                    parts.append(name)
        return ", ".join("%s%s" % (p, " ×%d" % parts.count(p) if parts.count(p) > 1 else "") for p in dict.fromkeys(parts))

    def messages(self):
        """Те, що передають по рації: гра дописує ці слова в журнал, коли їх чути."""
        ui, out = self.ui, {}
        for name in ui.configs.listed("misc/", "script_sound*.ltx"):
            for values in ui.ltx(name).values():
                path = values.get("path", "").lower()
                key = "characters_voice_" + re.sub(r"^characters_voice\\|^human_\d\d\\", "", path).replace("\\", "_")
                level = next((level for level in ui.world.levels_named if "_%s_" % level in key), "")
                for one in [key] + [key + str(n) for n in range(1, 10)] + ["%s_%d" % (key, n) for n in range(1, 10)]:
                    if path and "_scenario_" in one and ui.known(one):
                        out.setdefault(ui.tr(one), {"id": one, "text": ui.tr(one), "place": ui.tr(level) if ui.known(level) else ""})
        return sorted(out.values(), key=lambda m: m["place"])

    # Удосконалення

    def upgrades(self):
        ui, out, workshops = self.ui, [], self.config(WORKSHOPS)
        for section, values in ui.system.items():
            name = ui.item_name(section)
            if not values.get("upgrades") or not values.get("upgrade_scheme") or not name:
                continue
            tiers, groups, seen = [], words(values["upgrades"].lower()), set()
            while groups:
                tier, following = [], []
                for group in groups:
                    if group in seen:
                        continue
                    seen.add(group)
                    for element in words(ui.system.get(group, {}).get("elements", "").lower()):
                        one = self.upgrade(element)
                        if one:
                            tier.append(dict(one, group=len(seen)))
                        following += words(ui.system.get(element, {}).get("effects", "").lower())
                if tier:
                    tiers.append(tier)
                groups = list(dict.fromkeys(following))
            who = [self.workers[s] for s, items in workshops.items() if section in items and s in self.workers]
            for one in (one for tier in tiers for one in tier):
                rules = [(self.workers[s[:-5]], items.get(one["rule"])) for s, items in workshops.items()
                         if s.endswith("_upgr") and s[:-5] in self.workers and section in workshops.get(s[:-5], {})]
                one["unable"] = [name for name, rule in rules if rule == "false"]
                one["data"] = [name for name, rule in rules if rule and rule != "false"]
            if tiers:
                out.append({"id": section, "name": name, "icon": ui.item_icon(section), "outfit": "outfit" in values.get("class", "").lower() or section.endswith("outfit") or "_outfit" in section,
                            "tiers": tiers, "who": list(dict.fromkeys(who))})
        # Та сама зброя буває ще й уже поліпшеною: однакова назва й однакові вдосконалення ставимо один раз.
        kept = {}
        for item in sorted(out, key=lambda i: (i["outfit"], i["name"], len(i["id"]))):
            kept.setdefault((item["name"], str([[u["name"], u["text"], u["cost"]] for t in item["tiers"] for u in t])), item)
        return list(kept.values())

    def upgrade(self, element):
        ui, values = self.ui, self.ui.system.get(element, {})
        if not ui.known(values.get("name", "")):
            return None
        numbers, kind = ui.system.get(values.get("section", "").lower(), {}), values.get("property", "").lower()
        about = values.get("description", "")
        return {"rule": values.get("section", "").lower(), "name": ui.tr(values["name"]), "text": ui.tr(about) if ui.known(about) else "", "gain": self.gain(kind, numbers),
                "cost": numbers.get("cost", ""), "icon": ui.region(values["icon"]) if values.get("icon") else None}

    def gain(self, kind, numbers):
        """Напис про користь, за правилами скрипту inventory_upgrades."""
        ui, rule = self.ui, self.ui.system.get(kind, {})
        if not ui.known(rule.get("name", "")):
            return ""
        name, value, second = ui.tr(rule["name"]), numbers.get("value", ""), numbers.get("value2", "")
        second = ui.tr(second) if second else ""
        if not value:
            return name
        if not rule.get("functor", "").endswith("_a"):
            return "%s %s" % (name, value)  # лапки довкола значення вже зняв читач ltx, скрипт гри зрізає їх сам
        if kind == "prop_ammo_size":
            return "%s %s %s" % (name, value, ui.tr("st_upgr_ammunition"))
        if kind == "prop_tonnage":
            return "%s %s %s" % (name, value, ui.tr("st_kg"))
        if kind == "prop_armor" and second:
            return "%s %s" % (name, second)
        return "%s %s%%%s" % (name, value, ", " + second if second else "")
