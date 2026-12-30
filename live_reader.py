"""Читає стан запущеної гри на рушії X-Ray 1.0 (Тінь Чорнобиля) з пам'яті процесу.

Цей модуль відкриває пам'ять лише на читання, гра не зупиняється і не змінюється.
Єдиний запис, вибір активного завдання, живе окремо в task_switch.py.
Адреси й зміщення приходять із профілю гри й дійсні лише для відомих версій. Кожен об'єкт перед
читанням перевіряється за адресою його таблиці віртуальних методів, тому на
іншій версії або під час завантаження рівня модуль відмовиться, а не вигадає.
"""
import hashlib
import math
import re
import struct
from datetime import datetime, timedelta
from pathlib import Path
from texts import msg

GAME_LEVEL = "?g_pGameLevel@@3PAVIGame_Level@@A"
DEVICE = "?Device@@3VCRenderDevice@@A"

ACTOR_KEY, MAP_KEY = 0, 1
TASK_STATES = {0: "failed", 1: "active", 2: "done"}
DATE = "%d/%m/%Y %H:%M"
LOCATION_ARROW = 0x30  # мітку ввімкнено і гра веде до неї стрілкою
ARTICLE_TYPES = {0: "encyclopedia", 1: "journal", 2: "task"}


class LiveError(Exception):
    """Живі дані зараз недоступні."""


def find_process(name):
    name, renamed = name.lower(), None
    for comm in Path("/proc").glob("[0-9]*/comm"):
        try:
            if comm.read_text(errors="replace").strip().lower() == name[:15]:  # ядро зберігає лише перші 15 символів назви
                return int(comm.parent.name)
            # Поклик Прип'яті після запуску сам перейменовує свій процес, тож його видно лише за командою.
            command = (comm.parent / "cmdline").read_bytes().split(b"\0")[0].decode("utf-8", "replace")
            if re.split(r"[\\/]", command)[-1].lower() == name:
                renamed = renamed or int(comm.parent.name)
        except OSError:
            pass
    return renamed


def module_hash(path):
    return hashlib.md5(Path(path).read_bytes()).hexdigest()


def game_time(milliseconds):
    return datetime(1, 1, 1) + timedelta(milliseconds=milliseconds)


def time_left(now, finish):
    """Скільки лишилося, як це рахує гра: перша одиниця, що відрізняється. (число, одиниця) або None."""
    if finish <= now:
        return None
    for unit in ("month", "day", "hour", "minute", "second"):
        difference = getattr(finish, unit) - getattr(now, unit)
        if difference:
            return difference, unit
    return None


class LiveGame:
    def __init__(self, pid, process, module, memory, game_dir):
        """process і module: назви файлів гри; memory: описи версій із профілю за md5 модуля."""
        self.pid = pid
        process, module = process.lower(), module.lower()
        modules = {}
        try:
            for line in open("/proc/%d/maps" % pid, encoding="utf-8", errors="replace"):
                parts = line.split(None, 5)
                if len(parts) == 6:
                    path = parts[5].rstrip("\n")
                    name = path.rsplit("/", 1)[-1].lower()
                    if name in (process, module) and name not in modules:
                        modules[name] = (int(parts[0].split("-")[0], 16), path)
            if len(modules) < 2:
                raise LiveError(msg("data.live_starting"))
            path = Path(modules[module][1]).resolve()
            if Path(game_dir).resolve() not in path.parents:
                # У ванільної гри й мода процес зветься однаково, а тека різна.
                raise LiveError(msg("data.live_other_game", path.parent.parent))
            digest = module_hash(path)
            version = memory.get(digest)
            if version is None:
                raise LiveError(msg("data.live_unknown", path.name, digest))
            self.version = version["name"]
            self.addresses = version["addresses"]
            self.offsets = version["offsets"]
            self.memory = open("/proc/%d/mem" % pid, "rb", buffering=0)
        except PermissionError as error:
            raise LiveError(msg("data.live_denied")) from error
        except OSError as error:
            raise LiveError(msg("data.live_starting")) from error
        self.game = modules[module][0]
        exports = self._exports(modules[process][0], (GAME_LEVEL, DEVICE))
        self.level_ptr = exports[GAME_LEVEL]
        self.device = exports[DEVICE]

    def close(self):
        self.memory.close()

    # Найпростіші читання

    def read(self, address, size):
        try:
            self.memory.seek(address)
            data = self.memory.read(size)
        except (OSError, ValueError, OverflowError) as error:
            raise LiveError(msg("data.live_address")) from error
        if len(data) != size:
            raise LiveError(msg("data.live_address"))
        return data

    def take(self, address, fmt):
        return struct.unpack("<" + fmt, self.read(address, struct.calcsize("<" + fmt)))

    def u32(self, address):
        return self.take(address, "I")[0]

    def cstring(self, address, limit=4096):
        out = b""
        while len(out) < limit:
            # не переступати межу сторінки: наступна може бути недоступна
            part = self.read(address, min(256, 4096 - address % 4096))
            out += part
            address += len(part)
            if b"\0" in part:
                break
        return out.split(b"\0")[0].decode("cp1251", "replace")

    def shared(self, address):
        """shared_str: текст лежить за 12 байтів від початку запису."""
        record = self.u32(address)
        return self.cstring(record + 12) if record else ""

    def std_string(self, address):
        size, capacity = self.take(address + 0x14, "II")
        if size > 4096 or capacity < size:
            raise LiveError(msg("data.live_string"))
        start = self.u32(address + 4) if capacity > 15 else address + 4
        return self.read(start, size).decode("cp1251", "replace")

    def vector(self, address, item, limit=5000):
        begin, end = self.take(address, "II")
        if not begin:
            return []
        if end < begin or (end - begin) % item or (end - begin) // item > limit:
            raise LiveError(msg("data.live_list"))
        return list(range(begin, end, item))

    def expect(self, address, name):
        if not address or self.u32(address) != self.game + self.addresses[name]:
            raise LiveError(msg("data.live_no_level"))
        return address

    def _exports(self, base, wanted):
        header = base + self.u32(base + 0x3C)
        table = base + self.u32(header + 24 + 96)
        count = self.u32(table + 24)
        functions, names, ordinals = self.take(table + 28, "III")
        found = {}
        name_list = self.take(base + names, "%dI" % count)
        # Назви відсортовані, тож досить двійкового пошуку.
        for target in wanted:
            low, high = 0, count - 1
            while low <= high:
                middle = (low + high) // 2
                name = self.cstring(base + name_list[middle])
                if name == target:
                    index = self.take(base + ordinals + middle * 2, "H")[0]
                    found[target] = base + self.u32(base + functions + index * 4)
                    break
                if name < target:
                    low = middle + 1
                else:
                    high = middle - 1
            else:
                raise LiveError(msg("data.live_export", target))
        return found

    # Дерева std::map: вузол {ліворуч, предок, праворуч, ключ, значення}

    def map_find(self, header, key):
        node = self.u32(header + 4)
        for _ in range(64):
            if node == header or not node:
                return None
            left, _parent, right, current = self.take(node, "IIIH")
            if current == key:
                return node + 16
            node = left if key < current else right
        raise LiveError(msg("data.live_tree"))

    # Об'єкти гри

    def level(self):
        return self.expect(self.u32(self.level_ptr), "CLevel")

    def actor(self):
        at = self.offsets
        return self.expect(self.u32(self.level() + at["level.actor"]), "CActor")

    def simulator(self):
        """Є лише в одиночній грі, тому мережеву гру модуль не читає."""
        at = self.offsets
        holder = self.u32(self.game + self.addresses["alife_holder"])
        if not holder:
            raise LiveError(msg("data.live_no_level"))
        return self.expect(self.u32(holder + at["alife_holder.simulator"]), "CALifeSimulator")

    def registry(self, name, key):
        at = self.offsets
        container = self.u32(self.simulator() + at["simulator.registries"])
        value = self.map_find(self.u32(container + at["registry." + name] + at["registry.tree"]), key)
        return self.vector(value + 4, at[name + ".item"]) if value else []

    # Дані для PDA

    def motion(self):
        """Позиція, напрям і стан гравця: дешеве читання для частих оновлень."""
        at = self.offsets
        self.simulator()
        actor = self.actor()
        x, y, z = self.take(actor + at["actor.position"], "fff")
        yaw = self.take(actor + at["actor.yaw"], "f")[0]
        condition = self.expect(self.u32(actor + at["actor.condition"]), "CActorCondition")
        health = self.take(condition + at["condition.health"], "f")[0]
        if not all(map(math.isfinite, (x, y, z, yaw, health))):
            raise LiveError(msg("data.live_no_level"))
        return {
            "position": [round(x, 1), round(y, 1), round(z, 1)],
            "heading": round(math.degrees(-yaw) % 360, 1),
            "health": round(max(0.0, min(1.0, health)) * 100),
        }

    def now(self):
        at = self.offsets
        manager = self.u32(self.simulator() + at["simulator.time"])
        start, factor = self.take(manager + at["time.start"], "Qf")
        started = self.u32(manager + at["time.started_at"])
        now = self.take(self.device + at["device.time_global"], "f")[0] * 1000
        return game_time(start + (now - started) * factor)

    def _character(self, info):
        at = self.offsets
        return {
            "profile": self.shared(info + at["character.profile"]),
            "rank": self.take(info + at["character.rank"], "i")[0],
            "reputation": self.take(info + at["character.reputation"], "i")[0],
            "community": self.take(info + at["character.community"], "i")[0],
        }

    def player(self):
        at = self.offsets
        actor = self.actor()
        inventory = self.expect(self.u32(actor + at["actor.inventory"]), "CInventory")
        items = {}
        contacts = []
        for slot in self.vector(inventory + at["inventory.items"], 4, 2000):
            item = self.u32(slot)
            section = self.shared(self.u32(item + at["item.object"]) + at["object.section"])
            if section == "bolt":
                continue
            name = self.shared(item + at["item.name"])
            entry = items.setdefault(section, {"id": section, "name": name, "count": 0})
            entry["count"] += 1
            if section == "device_pda":
                contacts = self.contacts(item)
        data = self._character(self.u32(actor + at["actor.character"]))
        data.update(
            name=self.std_string(actor + at["actor.name"]),
            money=self.u32(actor + at["actor.money"]),
            weight=round(self.take(inventory + at["inventory.weight"], "f")[0], 1),
            items=sorted(items.values(), key=lambda i: i["id"]),
        )
        return data, contacts

    def contacts(self, pda):
        """Персонажі, яких зараз бачить PDA гравця (радіус 50 м)."""
        at = self.offsets
        classes = {
            self.game + self.addresses[name]: owner
            for name, owner in (
                ("CAI_Stalker", at["stalker.character"]), ("CAI_Trader", at["trader.character"]))
        }
        out = []
        for slot in self.vector(pda + at["pda.contacts"], 4, 500):
            person = self.u32(slot)
            owner = classes.get(self.u32(person))
            if owner is None:
                continue
            entry = self._character(self.u32(person + owner))
            entry["name"] = self.std_string(person + owner + 4)
            entry["id"] = self.take(person + at["object.id"], "H")[0]
            out.append(entry)
        return out

    def locations(self):
        """Мітки карти. Перша з них, actor_location, каже, на якому рівні гравець."""
        at = self.offsets
        out = []
        kinds = [self.game + self.addresses[n] for n in ("CMapLocation", "CRelationMapLocation")]
        for key in self.registry("locations", MAP_KEY):
            spot = self.u32(key + at["location_key.location"])
            if not spot or self.u32(spot) not in kinds:
                continue
            x, z = self.take(spot + at["location.position"], "ff")
            out.append({
                "type": self.shared(key + at["location_key.type"]),
                "object": self.take(key + at["location_key.object"], "H")[0],
                "hint": self.shared(spot + at["location.hint"]),
                "level": self.shared(spot + at["location.level"]).lower(),
                "arrow": self.u32(spot + at["location.flags"]) & LOCATION_ARROW == LOCATION_ARROW,
                "actual": bool(self.read(spot + at["location.actual"], 1)[0]),
                "position": [round(x, 1), round(z, 1)],
            })
        return out

    def sections(self):
        """Біти розділів PDA з непереглянутими записами: 0x100 завдання, 0x200 карта і далі за порядком вкладок."""
        return self.u32(self.game + self.addresses["pda_sections"])

    def active_objective(self):
        """Завдання та номер цілі, які гравець вибрав активними."""
        return (self.shared(self.game + self.addresses["active_task"]),
                self.take(self.game + self.addresses["active_objective"], "H")[0])

    def vertex(self, entity):
        """Точка графа гри, на якій стоїть об'єкт поточного рівня."""
        return self.take(self.u32(entity + self.offsets["object.place"]) + self.offsets["place.vertex"], "H")[0]

    def far_vertex(self, number):
        """Точка графа гри для будь-якого об'єкта Зони, зокрема на іншому рівні."""
        at = self.offsets
        found = self.map_find(self.u32(self.u32(self.simulator() + at["simulator.objects"]) + at["objects.tree"]), number)
        return self.take(self.u32(found) + at["server_object.vertex"], "H")[0] if found else None

    def level_changers(self):
        """Переходи поточного рівня: точка графа гри -> [x, z]."""
        at = self.offsets
        out = {}
        for item in self.vector(self.game + self.addresses["level_changers"], 4, 100):
            entity = self.u32(item)
            x, _y, z = self.take(entity + at["object.position"], "3f")
            out.setdefault(self.vertex(entity), [round(x, 1), round(z, 1)])
        return out

    def goodwill(self, person, community):
        """Особисте ставлення персонажа до гравця плюс ставлення його угруповання. Без персонажа лише друге."""
        at = self.offsets
        container = self.u32(self.simulator() + at["simulator.registries"])
        tree = self.u32(container + at["registry.relations"] + at["registry.tree"])
        total = 0
        for owner, part, key in ((person, "relation.personal", 0), (0, "relation.communities", community)):
            if owner is None:
                continue
            data = self.map_find(tree, owner)
            value = self.map_find(self.u32(data + at[part]), key) if data else None
            total += self.take(value, "i")[0] if value else 0
        return total

    def tasks(self):
        at = self.offsets
        out = []
        now = self.now()
        for key in self.registry("tasks", ACTOR_KEY):
            task = self.u32(key + at["task_key.task"])
            received = self.take(task + at["task.received"], "Q")[0]
            finish = self.take(task + at["task.finish"], "Q")[0]
            objectives = []
            for item in self.vector(task + at["task.objectives"], at["objective.size"], 100):
                objectives.append({
                    "text": self.shared(item + at["objective.text"]),
                    "article": self.shared(item + at["objective.article"]),
                    "icon": self.shared(item + at["objective.icon"]),
                    "rect": [round(v) for v in self.take(item + at["objective.rect"], "ffff")],
                    "state": TASK_STATES.get(self.u32(item + at["objective.state"]), "active"),
                    "map_type": self.shared(item + at["objective.map_type"]),
                    "map_object": self.take(item + at["objective.map_object"], "H")[0],
                })
            limited = finish != received and objectives and objectives[0]["state"] == "active"
            out.append({
                "id": self.shared(task),
                "title": self.shared(task + at["task.title"]),
                "received": game_time(received).strftime(DATE),
                "left": time_left(now, game_time(finish)) if limited else None,
                "objectives": objectives,
            })
        return out

    def articles(self):
        at = self.offsets
        out = []
        for item in self.registry("articles", ACTOR_KEY):
            out.append({
                "id": self.shared(item + at["article.id"]),
                "type": ARTICLE_TYPES.get(self.u32(item + at["article.type"]), "encyclopedia"),
                "read": bool(self.read(item + at["article.read"], 1)[0]),
            })
        return out

    def news(self, limit=60):
        at = self.offsets
        out = []
        for item in self.registry("news", ACTOR_KEY)[-limit:]:
            left, top, width, height = self.take(item + at["news.rect"], "ffff")
            out.append({
                "text": self.shared(item + at["news.text"]),
                "talk": self.u32(item + at["news.type"]) == 1,
                "time": game_time(self.take(item + at["news.time"], "Q")[0]).strftime(DATE),
                "icon": self.shared(item + at["news.icon"]),
                "rect": [round(left), round(top), round(width), round(height)],
            })
        return out

    def statistics(self):
        """Розділи статистики гравця. Гра створює розділ разом із першим записом у ньому."""
        at = self.offsets
        out = {}
        for section in self.registry("statistics", ACTOR_KEY):
            details = []
            for item in self.vector(section + at["statistics.details"], at["detail.size"], 1000):
                count, points = self.take(item + at["detail.count"], "i")[0], self.take(item + at["detail.points"], "i")[0]
                details.append({"key": self.shared(item + at["detail.key"]), "count": count, "points": points,
                                "text": self.shared(item + at["detail.text"])})
            out[self.shared(section + at["statistics.section"])] = details
        return out

    def ranking(self):
        """Рейтинг із того самого списку, який гра показує у своєму PDA.

        Кого до нього додавати, вирішують скрипти гри: там немає моноліту, зомбованих і ворогів з арени.
        Гра показує перші 20 рядків, а гравця, якщо він нижче, ставить замість двадцятого."""
        at = self.offsets
        rows = []
        for item in self.vector(self.game + self.addresses["ranking"], at["ranking.item"], 65535):
            person, owner = self.take(item, "H")[0], self.u32(item + at["ranking.owner"])
            rows.append((self.take(owner + at["owner.rank"], "i")[0], person, owner))
        rows.sort(key=lambda row: -row[0])
        places = list(enumerate(rows, 1))
        mine = next((row for row in places if row[1][1] == 0), None)
        shown = places[:20]
        if mine and mine[0] > 20:
            shown[-1] = mine
        return [{
            "place": place, "id": person, "actor": person == 0, "rank": rank,
            "name": self.std_string(owner + at["owner.name"]),
            "profile": self.shared(owner + at["owner.profile"]),
            "community": self.u32(owner + at["owner.community"]),
            "reputation": self.take(owner + at["owner.reputation"], "i")[0],
        } for place, (rank, person, owner) in shown]
