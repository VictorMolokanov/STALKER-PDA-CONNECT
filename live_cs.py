"""Живі дані оригінального Чистого неба 1.5.10 з пам'яті запущеної гри. Тут пам'ять лише читається, вибір завдання пише task_switch.py.

Будова близька до Поклику, тому спільне лишається в live_cop.py. Стан складається в тому самому вигляді, що й
save_cs.read_save. Війну угруповань і лічильники веде скрипт гри, їх у пам'яті не читаємо: вони зі збереження.
"""
import struct

from live_cop import LiveCop
from live_reader import LiveError, find_process
from save_reader import ACTOR_ID
from texts import msg, show

SAVED, SQUAD, PERSON = 1, "alife_presentation_squad_", "ui_pda2_"  # прапорець мітки, яку гра кладе у збереження, і назви решти


class LiveCs(LiveCop):
    SLOTS = 3  # гра пам'ятає по одному активному завданню кожного виду: сюжетне, додаткове, незначне

    def slot(self, task):
        return self.u32(task + self.offsets["task.type"])

    def actor(self):
        self.level()
        return self.expect(self.u32(self.game + self.addresses["actor"]), "CActor")

    def infos(self):
        name = self.offsets["infos.name"]
        out = []
        for item in self.registry("infos"):
            record = self.u32(item + name)
            if record not in self.told:
                self.told[record] = self.cstring(record + 16) if record else ""
            out.append(self.told[record])
        return out

    def actives(self):
        return [self.shared(self.game + self.addresses["active_task"] + 4 * i) for i in range(self.SLOTS)]

    def active_task(self):
        return self.actives()[0]

    def tasks(self):
        at, out = self.offsets, super().tasks()
        found = {self.shared(k + at["task_key.id"]): self.u32(k + at["task_key.task"]) for k in self.registry("tasks", limit=5000)}
        for entry in out:
            entry["limit"], entry["timer"] = self.take(found[entry["id"]] + at["task.limit"], "QQ")
        return out

    def all_marks(self):
        at, out = self.offsets, []
        container = self.u32(self.simulator() + at["simulator.registries"])
        for owner, _begin in self.map_walk(container + at["registry.locations"], 1000):
            for key in self.registry("locations", owner):
                kind, spot = self.shared(key + at["location_key.type"]), self.u32(key + at["location_key.location"])
                if spot:
                    flags = self.u32(spot + at["location.flags"])
                    out.append({"object": self.take(key + at["location_key.object"], "H")[0], "type": kind,
                                "hint": self.shared(spot + at["location.hint"]), "saved": bool(flags & SAVED)})
        return out

    def marks(self, everything=None, tasks=None):
        """Мітки, які гра кладе у збереження. Прапорець стрілки блимає, тому дивимося, чиє це завдання."""
        active = set(filter(None, self.actives()))
        goals = {(t["object"], t["spot"]) for t in (self.tasks() if tasks is None else tasks) if t["id"] in active and t["state"] == "active"}
        return [{"object": m["object"], "type": m["type"], "hint": m["hint"], "pointer": (m["object"], m["type"]) in goals}
                for m in (self.all_marks() if everything is None else everything) if m["saved"]]

    def goodwill(self):
        """{номер угруповання: ставлення до гравця}."""
        at = self.offsets
        owner = self.map_find(self.u32(self.simulator() + at["simulator.registries"]) + at["registry.goodwill"], ACTOR_ID)
        if not owner:
            return {}
        out, queue = {}, [self.u32(owner + at["goodwill.communities"] + 4)]
        while queue:
            node = queue.pop()
            if node:
                left, right, key, value = self.take(node + 8, "IIii")
                out[key] = value
                queue += (left, right)
            if len(out) > 1000:
                raise LiveError(msg("data.live_tree"))
        return out

    def character(self):
        at = self.offsets
        info = self.expect(self.u32(self.actor() + at["actor.character"]), "CCharacterInfo")
        return {name: self.take(info + at["character." + name], "i")[0] for name in ("rank", "reputation", "faction")}

    def _name(self, data):
        start = struct.unpack_from("<I", data, self.offsets["object.name"])[0]
        if not start:
            return ""
        if start not in self.titles:
            self.titles[start] = self.cstring(start)
        return self.titles[start]

    def forget(self):
        super().forget()
        self.titles = {}

    def state(self, now=None):
        """Те саме, що дає save_cs.read_save, лише без війни й лічильників."""
        data = super().state(now)
        data.update(self.character(), second=self.actives()[1], goodwill=self.goodwill(), money=self.money(),
                    health=self.motion()["health"], war=None)
        return data

    def signs(self, ui, data):
        """Загони й люди, яких гра показує просто зараз."""
        out, tree = [], self._tree()
        for mark in self.all_marks():
            kind = "squad" if mark["type"].startswith(SQUAD) else "person" if mark["type"].startswith(PERSON) else None
            slot = kind and self.map_find(tree, mark["object"])
            if not slot:
                continue
            _section, at, vertex, _parent, _health, _name = self._object(self.u32(slot))
            level = ui.level_of(vertex)
            if level in ui.maps:
                out.append({"kind": kind, "type": mark["type"], "object": str(mark["object"]), "level": level, "position": at,
                            "hint": ui.tr(mark["hint"]), "arrow": False})
        return out

    @staticmethod
    def follows(data, saved):
        """Чи виросла ця гра з того збереження: війна й лічильники з чужого проходження лише збрехали б."""
        last = max(saved["news"], key=lambda n: n["time"], default=None)
        return saved["time"] <= data["time"] and (last is None or last in data["news"])

    def fields(self, ui, saved):
        data = self.state()
        saved = saved if saved and self.follows(data, saved) else {}
        info = ui.characters.get("actor", {})
        data.update(name=saved.get("name") or ui.tr(info.get("name", "")), war=saved.get("war"), statistics=saved.get("statistics"),
                    killed=saved.get("killed", {}))
        fields = dict(ui.from_save(data), level=self.place())
        # Загони зі збереження застарівають, а гра тримає їхні мітки в пам'яті.
        fields["locations"] = [m for m in fields["locations"] if m["kind"] not in ("squad", "person")] + self.signs(ui, data)
        return fields


def main():
    from profiles import load_profiles
    profile = load_profiles()[0]["clear-sky"]
    pid, folder = find_process(profile["process"]), profile.locate()
    if pid is None or folder is None:
        show(msg("pc.test_off"))
        return
    try:
        game = LiveCs(pid, profile["process"], profile["module"].rsplit("/", 1)[-1], profile.memory, folder)
        data = game.state()
        show(msg("pc.test_state", game.place(), game.now().strftime("%d.%m.%Y %H:%M"), game.money(), game.motion()))
        show(msg("pc.test_counts_cs", [a for a in game.actives() if a], len(data["tasks"]), len(data["news"]), len(data["marks"]), len(data["infos"]), len(data["places"])))
    except LiveError as error:
        show(msg("pc.test_failed", error))


if __name__ == "__main__":
    main()
