import io
import json
import re
import struct
import tempfile
import types
import unittest
import zlib
from datetime import datetime
from pathlib import Path
from unittest import mock

import installs
import pc_client
import task_switch
from live_cop import LiveCop
from live_reader import LiveError, find_process
from pc_client import State, Watcher
from pda_pripyat import PripyatUi, World
from pda_ui import open_ui
from profiles import load_profiles
from task_switch import Refused, plan_cop, switch_cop
from texts import plain

PROFILE = load_profiles()[0]["call-of-pripyat"]
FOLDER = PROFILE.locate()


class Memory(LiveCop):
    """Клаптик пам'яті гри, складений за адресами з профілю."""

    def __init__(self):
        version = next(iter(PROFILE.memory.values()))
        self.addresses, self.offsets, self.cells = version["addresses"], version["offsets"], {}
        self.game, self.level_ptr, self.device = 0x1000000, 0x100, 0x200
        self.put(0x100, "I", 0x10000000)
        for address, name in ((0x10000000, "CLevel"), (0x20000000, "CActor"), (0x30000000, "CActorCondition"), (0x40000000, "CALifeSimulator")):
            self.put(address, "I", self.game + self.addresses[name])
        at = self.offsets
        self.put(self.game + self.addresses["actor"], "I", 0x20000000)
        self.put(self.game + self.addresses["alife_holder"], "I", 0x50000000)
        self.put(0x50000000 + at["alife_holder.simulator"], "I", 0x40000000)
        self.put(0x20000000 + at["actor.condition"], "I", 0x30000000)
        self.put(0x20000000 + at["actor.position"], "fff", 10, 2, -30)
        self.put(0x20000000 + at["actor.money"], "I", 777)
        self.put(0x30000000 + at["condition.health"], "f", 0.5)
        self.put(self.device + at["device.direction"], "fff", 1, 0, 0)
        self.put(0x10000000 + at["level.name"], "I", 0x60000000)
        self.put(0x60000010, "7s", b"Zaton\0")
        self.put(0x40000000 + at["simulator.bases"], "I", 0x70000000)
        self.put(0x70000004, "I", 0x288)
        self.put(0x40000000 + 0x288 + at["simulator.time"], "I", 0x71000000)
        self.put(0x71000000 + at["time.start"], "Qf", 5000, 10)
        self.put(0x71000000 + at["time.started_at"], "I", 1000)
        self.put(self.device + at["device.time_global"], "I", 3000)

    def put(self, address, fmt, *values):
        for i, byte in enumerate(struct.pack("<" + fmt, *values)):
            self.cells[address + i] = byte

    def read(self, address, size):
        if address not in self.cells:
            raise LiveError("адреса недоступна")
        return bytes(self.cells.get(address + i, 0) for i in range(size))


class LiveTest(unittest.TestCase):
    def test_reads(self):
        game = Memory()
        self.assertEqual(game.motion(), {"position": [10.0, 2.0, -30.0], "heading": 90.0, "health": 50})
        self.assertEqual((game.place(), game.money(), game.now()), ("zaton", 777, datetime(1, 1, 1, 0, 0, 25)))

    def test_refuses_unknown_object(self):
        game = Memory()
        game.put(0x20000000, "I", 1)
        self.assertRaises(LiveError, game.motion)

    def test_process_keeps_command_name(self):
        # Гра перейменовує свій процес на «X-RAY Primary thread», а в команді лишається повний шлях Windows.
        with tempfile.TemporaryDirectory() as root:
            for pid, name, command in (("7", "steam.exe", b"c:\\windows\\steam.exe\0S:\\bin\\xrEngine.exe\0"), ("8", "X-RAY Primary t", b"S:\\bin\\xrEngine.exe\0")):
                (Path(root) / pid).mkdir()
                (Path(root) / pid / "comm").write_text(name + "\n")
                (Path(root) / pid / "cmdline").write_bytes(command)
            with mock.patch("live_reader.Path", lambda _path: Path(root)):
                self.assertEqual(find_process("xrEngine.exe"), 8)
                self.assertIsNone(find_process("XR_3DA.exe"))


class Zone(Memory):
    """До гравця додано два завдання з мітками, журнал, події й об'єкти Зони."""

    def __init__(self):
        super().__init__()
        self.forget()
        at, self.free, self.words = self.offsets, 0x80000000, {}
        self.put(0x40000000 + at["simulator.registries"], "I", 0x51000000)
        self.put(0x40000000 + at["simulator.objects"], "I", 0x52000000)
        self.tree(0x52000000 + at["objects.tree"], [(n, (self.thing(*o),)) for n, o in
                  ((0, ("actor", 10, -30, 5, 0xFFFF, 1)), (7, ("bandage", 1, 1, 65535, 0, 0)), (9, ("box", 50, 60, 6, 0xFFFF, 0)))])
        self.tree(0x51000000 + at["registry.infos"], [(0, self.items([self.word("met")], "I")), (9, self.items([], "I"))])
        news = self.room(at["news.item"])
        for name, value in (("title", "Ной"), ("text", "Хто?"), ("icon", "face")):
            self.put(news + at["news." + name], "I", self.word(value))
        self.put(news + at["news.type"], "I", 1)
        self.put(news + at["news.time"], "Q", 77)
        self.tree(0x51000000 + at["registry.news"], [(0, (news, news + at["news.item"]))])
        self.keys, keys = {}, self.room(2 * at["tasks.item"])
        marks = self.room(2 * at["locations.item"])
        for i, name in enumerate(("one", "two")):
            task, key, spot, mark = self.room(0x100), keys + i * at["tasks.item"], self.room(0x100), marks + i * at["locations.item"]
            self.keys[name] = task
            for field, value in (("id", name), ("title", name + "_name"), ("spot", "storyline_task_location")):
                self.put(task + at["task." + field], "I", self.word(value))
            self.put(task + at["task.state"], "II", 1, 0)
            self.put(task + at["task.object"], "H", 9)
            self.put(key + at["task_key.id"], "II", self.word(name), task)
            self.put(mark + at["location_key.type"], "IHHI", self.word("storyline_task_location"), 9, 0, spot)
            self.put(spot + at["location.task"], "I", self.word(name))
        self.tree(0x51000000 + at["registry.tasks"], [(0, (keys, keys + 2 * at["tasks.item"]))])
        self.tree(0x51000000 + at["registry.locations"], [(1, (marks, marks + 2 * at["locations.item"]))])
        self.active_at = self.game + self.addresses["active_task"]
        self.put(self.active_at, "I", self.word("one"))

    def room(self, size):
        self.free += size + 16 - size % 16
        address = self.free - size - 16 + size % 16
        self.put(address, "%ds" % size, b"")
        return address

    def word(self, text):
        if text not in self.words:
            raw = text.encode("cp1251")
            self.words[text] = address = self.room(17 + len(raw))
            self.put(address, "III4x%ds" % (len(raw) + 1), 4, len(raw), zlib.crc32(raw), raw)
        return self.words[text]

    def items(self, values, fmt):
        start = self.room(4 * len(values) + 4)
        for i, value in enumerate(values):
            self.put(start + 4 * i, fmt, value)
        return start, start + 4 * len(values)

    def tree(self, header, pairs):
        """Перший ключ у корені, менші ліворуч, більші праворуч."""
        self.put(header, "IIII", 0, 0, 0, 0)
        at = [(self.room(32), key, value) for key, value in sorted(pairs, key=lambda p: p[0])]

        def grow(part, parent):
            if not part:
                return 0
            node, key, value = part[len(part) // 2]
            left, right = grow(part[:len(part) // 2], node), grow(part[len(part) // 2 + 1:], node)
            self.put(node, "IIIIH2x%dI" % len(value), 1, parent, left, right, key, *value)
            return node
        self.put(header + 4, "I", grow(at, header))

    def thing(self, section, x, z, vertex, parent, health):
        at, address = self.offsets, self.room(self.offsets["object.size"])
        for name, fmt, *values in (("section", "I", self.word(section)), ("position", "fff", x, 0, z), ("vertex", "H", vertex), ("parent", "H", parent), ("health", "f", health)):
            self.put(address + at["object." + name], fmt, *values)
        return address


class Pen(io.RawIOBase):
    def __init__(self, game):
        self.game, self.at, self.log = game, 0, []

    def seek(self, address):
        self.at = address

    def write(self, data):
        self.log.append(self.at)
        self.game.put(self.at, "4s", data)
        return len(data)


class StateTest(unittest.TestCase):
    def test_state_looks_like_a_save(self):
        data = Zone().state(0)
        self.assertEqual((data["infos"], data["active"], data["graph"], data["dead"]), (["met"], "one", 5, {7, 9}))
        self.assertEqual(data["news"], [{"talk": True, "title": "Ной", "text": "Хто?", "time": 77, "icon": "face"}])
        self.assertEqual(data["items"], [{"id": "bandage", "count": 1}])
        self.assertEqual(data["places"][7], ("bandage", "", [10, -30], 5))  # у сумці гравця
        self.assertEqual([(t["id"], t["state"], t["story"], t["object"]) for t in data["tasks"]], [("one", "active", True, 9), ("two", "active", True, 9)])
        self.assertEqual([(m["task"], m["object"], m["pointer"]) for m in data["marks"]], [("one", 9, True), ("two", 9, False)])

    def test_new_level_is_surveyed_again(self):
        game = Zone()
        game.state(0)
        with mock.patch.object(game, "survey", wraps=game.survey) as survey:
            game.state(1)
            self.assertFalse(survey.called)
            game.put(0x60000010, "9s", b"Pripyat\0")
            game.state(2)
            game.state(2 + 16)
            self.assertEqual(survey.call_count, 2)

    def switch(self, game, task):
        pen = Pen(game)
        with mock.patch.object(task_switch, "writable", return_value=True):
            return switch_cop(game, task, pen, 0), pen.log

    def test_switch_gives_the_record_spare_references_first(self):
        game = Zone()
        record = game.word("two")
        self.assertEqual(self.switch(game, "two"), (True, [record, game.active_at]))
        self.assertEqual((game.active_task(), game.u32(record)), ("two", 1004))
        self.assertEqual(self.switch(game, "two"), (True, []))
        self.assertEqual(self.switch(game, "one")[1], [game.word("one"), game.active_at])
        self.assertEqual(self.switch(game, "two")[1], [game.active_at])

    def test_switch_refusals(self):
        closed, broken, strange, odd = Zone(), Zone(), Zone(), Zone()
        closed.put(closed.keys["two"] + closed.offsets["task.state"], "I", 2)
        broken.put(broken.word("two") + 8, "I", 1)
        strange.put(strange.active_at, "I", strange.word("other"))
        odd.put(odd.word("two"), "I", 0)
        for game, task in ((Zone(), "none"), (closed, "two"), (broken, "two"), (strange, "two"), (odd, "two")):
            with self.subTest(task=task), self.assertRaises(Refused):
                plan_cop(game, task)


class ClientTest(unittest.TestCase):
    def test_client_reads_memory(self):
        self.assertTrue(PROFILE.live)
        state, live = State(), LiveCop.__new__(LiveCop)
        live.version = "1.6.02"
        watcher = Watcher(state, Path("/nowhere"), None, PROFILE, Path("/game"), lambda: True)
        with mock.patch("pc_client.find_process", return_value=1), mock.patch.dict(pc_client.READERS, {"xray-1.6": lambda *_: live}), \
                mock.patch.object(live, "motion", lambda: {"health": 5}), mock.patch.object(live, "fields", lambda ui, saved: {"clock": "09:15"}):
            watcher.tick(10)
        self.assertEqual((state.data["status"]["source"], state.data["motion"], state.data["clock"]), ("live", {"health": 5}, "09:15"))
        with mock.patch("pc_client.switch_cop", return_value=True) as switch:
            self.assertIsNone(watcher.obey("two", 1))
        switch.assert_called_once_with(live, "two")


class RouteTest(unittest.TestCase):
    def setUp(self):
        self.ui = ui = PripyatUi.__new__(PripyatUi)
        ui.world = World.__new__(World)
        ui.world.changers = [{"from": "pripyat", "at": [1, 2], "to": "labx8", "next": [3, 4]}, {"from": "zaton", "at": [0, 0], "to": "pripyat", "next": [0, 0]}]
        ui.guides = {"zaton": {"pripyat": "guide"}}
        ui.graph_levels = ["zaton", "pripyat"]
        ui.people = types.SimpleNamespace(places={"guide": {"at": [7, 7]}})

    def test_guide_goes_before_changer(self):
        self.assertEqual(self.ui.way("zaton", "labx8", [9, 9], {5: ("guide", "x", [6, 6], 0)}), {"at": [6, 6], "level": "labx8", "next": [9, 9]})
        self.assertEqual(self.ui.way("zaton", "labx8", [9, 9])["at"], [7, 7])

    def test_changer_and_dead_end(self):
        self.assertEqual(self.ui.way("pripyat", "labx8", [9, 9]), {"at": [1, 2], "level": "labx8", "next": [3, 4]})
        self.assertIsNone(self.ui.way("labx8", "zaton", [9, 9]))

    def test_passed_time(self):
        self.ui.begin = datetime(2012, 8, 3, 9)
        self.ui.texts = {"ui_st_days": "дн.", "ui_st_hours": "год."}
        self.assertEqual(self.ui.passed(datetime(2012, 8, 23, 14)), "20 дн.")
        self.assertEqual(self.ui.passed(datetime(2012, 8, 3, 12, 30)), "3 год.")


class PageTest(unittest.TestCase):
    def test_map_methods_declare_self(self):
        # У браузері self є завжди, це вікно, тому забуте оголошення помітно лише після дотику.
        page = (Path(__file__).resolve().parent.parent / "phone/pda.js").read_text(encoding="utf-8")
        methods = re.findall(r"  MapView\.prototype\.(\w+) = function(.*?)\n  };", page, re.S)
        self.assertGreater(len(methods), 10)
        for name, body in methods:
            if re.search(r"\bself\.", body):
                self.assertIn("self = this", body, name)


@unittest.skipUnless(FOLDER, "гри немає на цьому комп'ютері")
class GameTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ui = open_ui(FOLDER, PROFILE)
        cls.book = cls.ui.book_data()

    def test_layout(self):
        layout = json.loads(self.ui.layout)
        self.assertEqual((layout["kind"], layout["book"]), ("pripyat", False))
        self.assertEqual({"zaton", "jupiter", "pripyat", "labx8", "jupiter_underground", "global_map"}, set(layout["maps"]))
        for name in layout["fonts"]:
            self.assertTrue(self.ui.font(name), name)

    def test_book(self):
        self.assertTrue(all(isinstance(value, list) for value in self.book.values()))
        self.assertEqual(len(self.book["achievements"]), 21)
        self.assertTrue(all(a["how"] and a["icon"] for a in self.book["achievements"]))
        spots = {(s["type"], s["object"]) for s in self.book["locations"]}
        self.assertEqual(len(spots), len(self.book["locations"]))
        for item in self.book["tasks"] + self.book["people"]:
            for spot in item.get("spots", [item.get("spot")]):
                self.assertTrue(spot is None or tuple(spot) in spots, item["id"])
        guides = [s for s in self.book["locations"] if s["type"] == "ui_pda2_scout_location" and s["kind"] == "changer"]
        self.assertEqual(sorted(s["level"] for s in guides), ["jupiter", "jupiter", "pripyat", "zaton"])

    def test_every_save(self):
        saves = sorted(PROFILE.saves_dir(FOLDER).glob(PROFILE.save_mask))
        if not saves:
            self.skipTest("збережень немає")
        for path in saves[::max(1, len(saves) // 8)]:
            data = self.ui.from_save(PROFILE.read_save(path))
            self.assertLessEqual(sum(mark["arrow"] for mark in data["locations"]), 1, path.name)
            news = data["news"]
            for day, _time, talk, title, text, icon in news["rows"]:
                self.assertTrue(day < len(news["days"]) and talk in (0, 1) and max(title, text) < len(news["words"]) and icon < len(news["icons"]))

    def test_listing_is_honest(self):
        rows = {plain(name): (mark, text) for mark, name, text in installs.describe(PROFILE, FOLDER)}
        self.assertEqual(rows["Живі дані"][0], installs.OK)


if __name__ == "__main__":
    unittest.main()
