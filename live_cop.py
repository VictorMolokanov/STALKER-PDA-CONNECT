"""Живі дані Поклику Прип'яті 1.6.02 з пам'яті запущеної гри. Пам'ять тут лише читається.

Адреси звірено із запущеною грою 30.12.2026: рівень, годинник, гроші, місце, здоров'я, події, журнал, завдання,
мітки й усі об'єкти Зони збіглися зі швидким збереженням, зробленим тієї ж хвилини.
Стан складається в тому самому вигляді, що й зі збереження, тому PDA малює його одним кодом.
Лічильники статистики веде скрипт гри, їх у пам'яті не читаємо: вони зі збереження.
"""
import math
import struct
import time

from live_reader import LiveError, LiveGame, find_process, game_time
from save_cop import STATES
from save_reader import ACTOR_ID, NO_PARENT
from texts import msg, show

PLACES = 15.0  # секунди між повними оглядами об'єктів Зони, їх понад десять тисяч
MARKS = ("treasure", "storyline_task_location", "secondary_task_location")


class LiveCop(LiveGame):
    SLOTS = 1  # скільки активних завдань гра пам'ятає одночасно

    def slot(self, task):
        """Котре з місць активних завдань належить цьому завданню."""
        return 0

    def __init__(self, *args):
        super().__init__(*args)
        self.forget()

    def forget(self):
        self.world, self.told, self.sections_ = None, {}, {}

    def shared(self, address):
        record = self.u32(address)
        return self.cstring(record + 16) if record else ""  # у цій версії рядок лежить на 4 байти далі, ніж у ТЧ

    # Дерева тут інші, ніж у ТЧ: {колір, предок, ліворуч, праворуч, ключ, значення}, а вузол голови лежить у самому реєстрі.

    def map_find(self, header, key):
        node = self.u32(header + 4)
        for _ in range(64):
            if node == header or not node:
                return None
            left, right, current = self.take(node + 8, "IIH")
            if current == key:
                return node + 20
            node = left if key < current else right
        raise LiveError(msg("data.live_tree"))

    def map_walk(self, header, limit=70000):
        """[(ключ, адреса значення)] у довільному порядку."""
        out, queue = [], [self.u32(header + 4)]
        while queue:
            node = queue.pop()
            if not node:
                continue
            left, right, key, value = self.take(node + 8, "IIH2xI")
            out.append((key, value))
            queue += (left, right)
            if len(out) > limit:
                raise LiveError(msg("data.live_tree"))
        return out

    def actor(self):
        self.level()
        return self.expect(self.u32(self.game + self.addresses["actor"]), "CActor")

    def simulator(self):
        holder = self.u32(self.game + self.addresses["alife_holder"])
        if not holder:
            raise LiveError(msg("data.live_no_level"))
        return self.expect(self.u32(holder + self.offsets["alife_holder.simulator"]), "CALifeSimulator")

    def registry(self, name, key=ACTOR_ID, limit=20000):
        at = self.offsets
        value = self.map_find(self.u32(self.simulator() + at["simulator.registries"]) + at["registry." + name], key)
        return self.vector(value, at[name + ".item"], limit) if value else []

    def place(self):
        return self.shared(self.level() + self.offsets["level.name"]).lower()

    def motion(self):
        at = self.offsets
        self.simulator()
        actor = self.actor()
        x, y, z = self.take(actor + at["actor.position"], "fff")
        # Стрілку гравця на карті гра повертає за напрямом камери.
        east, _up, north = self.take(self.device + at["device.direction"], "fff")
        condition = self.expect(self.u32(actor + at["actor.condition"]), "CActorCondition")
        health = self.take(condition + at["condition.health"], "f")[0]
        if not all(map(math.isfinite, (x, y, z, east, north, health))):
            raise LiveError(msg("data.live_no_level"))
        return {"position": [round(x, 1), round(y, 1), round(z, 1)], "heading": round(math.degrees(math.atan2(east, north)) % 360, 1),
                "health": round(max(0.0, min(1.0, health)) * 100)}

    def money(self):
        return self.u32(self.actor() + self.offsets["actor.money"])

    def milliseconds(self):
        at, simulator = self.offsets, self.simulator()
        # Менеджер часу стоїть у віртуальній основі, її зсув лежить у таблиці поруч.
        base = self.u32(self.u32(simulator + at["simulator.bases"]) + 4)
        manager = self.u32(simulator + base + at["simulator.time"])
        start, factor = self.take(manager + at["time.start"], "Qf")
        passed = self.u32(self.device + at["device.time_global"]) - self.u32(manager + at["time.started_at"])
        if not math.isfinite(factor):
            raise LiveError(msg("data.live_no_level"))
        return int(start + passed * factor)

    def now(self):
        return game_time(self.milliseconds())

    # Те, що гра пам'ятає про гравця

    def infos(self):
        out = []
        for item in self.registry("infos"):
            record = self.u32(item)
            if record not in self.told:
                self.told[record] = self.cstring(record + 16) if record else ""
            out.append(self.told[record])
        return out

    def news(self):
        at, out = self.offsets, []
        items = self.registry("news")
        if not items:
            return out
        size = at["news.item"]
        data = self.read(items[0], size * len(items))
        for i in range(len(items)):
            raw = data[i * size:(i + 1) * size]
            if raw not in self.told:  # журнал буває на тисячі записів, і старі не міняються
                number = lambda name, fmt="I": struct.unpack_from("<" + fmt, raw, at["news." + name])[0]
                text = lambda name: self.cstring(number(name) + 16) if number(name) else ""
                self.told[raw] = {"talk": number("type") == 1, "title": text("title"), "text": text("text"), "time": number("time", "Q"), "icon": text("icon")}
            out.append(self.told[raw])
        return out

    def active_task(self):
        return self.shared(self.game + self.addresses["active_task"])

    def tasks(self):
        at, out = self.offsets, []
        for key in self.registry("tasks", limit=5000):
            task = self.u32(key + at["task_key.task"])
            state, kind = self.u32(task + at["task.state"]), self.u32(task + at["task.type"])
            if self.u32(key + at["task_key.id"]) != self.u32(task + at["task.id"]) or state >= len(STATES):
                raise LiveError(msg("data.live_tasks"))
            entry = {name: self.shared(task + at["task." + name]) for name in ("id", "title", "text", "icon", "hint", "spot")}
            entry.update(state=STATES[state], story=kind == 0, received=self.take(task + at["task.received"], "Q")[0],
                         finished=self.take(task + at["task.finished"], "Q")[0], object=self.take(task + at["task.object"], "H")[0],
                         order=self.u32(task + at["task.order"]))
            out.append(entry)
        return out

    def marks(self):
        at, out, active = self.offsets, [], self.active_task()
        container = self.u32(self.simulator() + at["simulator.registries"])
        for owner, _begin in self.map_walk(container + at["registry.locations"], 1000):
            for key in self.registry("locations", owner):
                kind, spot = self.shared(key + at["location_key.type"]), self.u32(key + at["location_key.location"])
                if kind in MARKS and spot:
                    # Прапорець стрілки гра щокадру знімає й ставить знову, тому дивимося, чиє це завдання.
                    task = self.shared(spot + at["location.task"])
                    out.append({"object": self.take(key + at["location_key.object"], "H")[0], "type": kind, "hint": self.shared(spot + at["location.hint"]),
                                "pointer": bool(task) and task == active, "task": task})
        return out

    # Об'єкти Зони

    def _object(self, address):
        """(розділ, місце, точка графа, власник, здоров'я, назва)."""
        at = self.offsets
        data = self.read(address, at["object.size"])
        section = struct.unpack_from("<I", data, at["object.section"])[0]
        if section not in self.sections_:
            self.sections_[section] = self.cstring(section + 16) if section else ""
        x, _y, z = struct.unpack_from("<3f", data, at["object.position"])
        if not (math.isfinite(x) and math.isfinite(z)):
            raise LiveError(msg("data.live_gone"))
        return (self.sections_[section], [round(x, 1), round(z, 1)], struct.unpack_from("<H", data, at["object.vertex"])[0],
                struct.unpack_from("<H", data, at["object.parent"])[0], struct.unpack_from("<f", data, at["object.health"])[0], self._name(data))

    def _name(self, data):
        return ""  # цій грі назви об'єктів для PDA не потрібні

    def _tree(self):
        at = self.offsets
        return self.u32(self.simulator() + at["simulator.objects"]) + at["objects.tree"]

    def survey(self):
        """Де що лежить, як у збереженні: місця, речі гравця й мертві."""
        found = {}
        for number, address in self.map_walk(self._tree()):
            try:
                found[number] = self._object(address)
            except LiveError:  # гра саме прибирає цей об'єкт
                continue
        places, items, dead = {}, {}, set()
        for number, (section, at, vertex, parent, health, name) in found.items():
            if parent == ACTOR_ID:
                items[section] = items.get(section, 0) + 1
            if health <= 0:
                dead.add(number)
            holder, steps = parent, 0
            while holder in found and steps < 5:  # річ у чиїйсь сумці стоїть там, де її власник
                at, vertex, holder, steps = found[holder][1], found[holder][2], found[holder][3], steps + 1
            places[number] = (section, name, at, vertex)
        return {"places": places, "dead": dead, "items": [{"id": k, "count": n} for k, n in sorted(items.items())]}

    def state(self, now=None):
        """Те саме, що дає save_cop.read_save, лише без лічильників."""
        now, level = time.monotonic() if now is None else now, self.place()
        if self.world is None or self.world[0] != level or not 0 <= now - self.world[1] < PLACES:
            self.forget()  # заразом забуваємо рядки: після завантаження гра могла покласти на ті адреси інші
            self.world = level, now, self.survey()
        world, motion = self.world[2], self.motion()
        data = {"infos": self.infos(), "news": self.news(), "tasks": self.tasks(), "active": self.active_task(), "marks": self.marks(),
                "time": self.milliseconds(), "position": motion["position"], "statistics": None}
        places = dict(world["places"])
        tree = self._tree()
        for number in {ACTOR_ID} | {m["object"] for m in data["marks"]}:  # цілі завдань можуть ходити
            slot = self.map_find(tree, number)
            if slot:
                section, at, vertex, parent, _health, name = self._object(self.u32(slot))
                if parent == NO_PARENT:
                    places[number] = (section, name, at, vertex)
        if ACTOR_ID not in places:
            raise LiveError(msg("data.live_no_level"))
        data.update(places=places, dead=world["dead"], items=world["items"], graph=places[ACTOR_ID][3])
        return data

    def fields(self, ui, saved):
        """Поля для телефона. saved це останнє прочитане збереження або None."""
        data = self.state()
        data["statistics"] = saved["statistics"] if saved else None
        info = ui.characters.get("actor", {})
        who = saved or {"name": ui.tr(info.get("name", "")), "rank": 0, "reputation": 0}
        fields = {"level": self.place(),
                  "player": dict(ui.person(dict(who, profile="actor", community=0)), money=self.money(), items=data["items"])}
        fields.update(ui.from_save(data))
        return fields


def main():
    from profiles import load_profiles
    profile = load_profiles()[0]["call-of-pripyat"]
    pid, folder = find_process(profile["process"]), profile.locate()
    if pid is None or folder is None:
        show(msg("pc.test_off"))
        return
    try:
        game = LiveCop(pid, profile["process"], profile["module"].rsplit("/", 1)[-1], profile.memory, folder)
        data = game.state()
        show(msg("pc.test_state", game.place(), game.now().strftime("%d.%m.%Y %H:%M"), game.money(), game.motion()))
        show(msg("pc.test_counts", data["active"], len(data["tasks"]), len(data["news"]), len(data["marks"]), len(data["infos"]), len(data["places"])))
    except LiveError as error:
        show(msg("pc.test_failed", error))


if __name__ == "__main__":
    main()
