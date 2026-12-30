"""Живі дані Чистого неба на вигаданій пам'яті: те, чим ця гра відрізняється від Поклику."""
import types
import unittest
from pathlib import Path
from unittest import mock

import pc_client
import task_switch
import tests.test_pripyat as cop
from live_cs import LiveCs
from pc_client import State, Watcher
from profiles import load_profiles

PROFILE = load_profiles()[0]["clear-sky"]
BUILD = next(iter(PROFILE.memory.values()))


class Marsh(LiveCs):
    """Пам'ять, у якій є лише те, що читає сам LiveCs."""

    def __init__(self):
        self.pid, self.game, self.cells, self.free, self.words = 1, 0x10000000, {}, 0x80000000, {}
        self.addresses, self.offsets = (dict(BUILD[part]) for part in ("addresses", "offsets"))
        self.forget()

    def simulator(self):
        return 0x40000000

    room, word, items, tree = cop.Zone.room, cop.Zone.word, cop.Zone.items, cop.Zone.tree
    put, read = cop.Zone.put, cop.Zone.read


class ReaderTest(unittest.TestCase):
    def setUp(self):
        self.game = game = Marsh()
        at = game.offsets
        self.registries = 0x51000000
        game.put(0x40000000 + at["simulator.registries"], "I", self.registries)
        for i, name in enumerate(("one", "", "")):
            game.put(game.game + game.addresses["active_task"] + 4 * i, "I", game.word(name) if name else 0)

    def test_infos_are_records_with_time(self):
        game, at = self.game, self.game.offsets
        start = game.room(2 * at["infos.item"])
        for i, name in enumerate(("first", "second")):
            game.put(start + i * at["infos.item"] + at["infos.name"], "I", game.word(name))
        game.tree(self.registries + at["registry.infos"], [(0, (start, start + 2 * at["infos.item"]))])
        self.assertEqual(game.infos(), ["first", "second"])

    def test_goodwill_is_a_tree_in_the_players_record(self):
        game, at = self.game, self.game.offsets
        self.assertEqual(game.actives(), ["one", "", ""])
        with mock.patch.object(game, "map_find", return_value=0x60000000):
            inner = 0x60000000 + at["goodwill.communities"]
            for number, (left, right, key, value) in enumerate(((2, 3, 5, -400), (0, 0, 1, 30), (0, 0, 7, 9)), 1):
                game.put(0x61000000 + number * 32 + 8, "IIii", left and 0x61000000 + left * 32, right and 0x61000000 + right * 32, key, value)
            game.put(inner + 4, "I", 0x61000020)
            self.assertEqual(game.goodwill(), {5: -400, 1: 30, 7: 9})

    def test_only_saved_marks_and_the_arrow_of_the_active_task(self):
        marks = [{"object": 9, "type": "goal", "hint": "", "saved": True}, {"object": 8, "type": "goal", "hint": "", "saved": True},
                 {"object": 7, "type": "alife_presentation_squad_enemy", "hint": "", "saved": False}]
        tasks = [{"id": "one", "state": "active", "object": 9, "spot": "goal"}, {"id": "two", "state": "active", "object": 8, "spot": "goal"}]
        self.assertEqual([(m["object"], m["pointer"]) for m in self.game.marks(marks, tasks)], [(9, True), (8, False)])

    def test_squads_and_people_stand_where_the_game_keeps_them(self):
        marks = [{"object": n, "type": kind, "hint": "h", "saved": False} for n, kind in
                 ((7, "alife_presentation_squad_enemy"), (8, "ui_pda2_trader_location"), (9, "level_changer_up"), (10, "ui_pda2_scout_location"))]
        ui = types.SimpleNamespace(level_of=lambda vertex: "marsh" if vertex == 5 else "hidden", maps={"marsh": 1}, tr=str.upper)
        game = self.game
        with mock.patch.object(game, "all_marks", return_value=marks), mock.patch.object(game, "_tree", return_value=1), \
                mock.patch.object(game, "map_find", side_effect=lambda tree, n: n), mock.patch.object(game, "u32", side_effect=lambda n: n), \
                mock.patch.object(game, "_object", side_effect=lambda n: ("s", [n, 1], 5 if n != 10 else 6, 0xFFFF, 1, "x")):
            found = game.signs(ui, {})
        self.assertEqual([(m["kind"], m["object"], m["position"], m["hint"]) for m in found], [("squad", "7", [7, 1], "H"), ("person", "8", [8, 1], "H")])


    def test_save_of_another_playthrough_is_not_used(self):
        old, new = {"time": 5, "text": "a"}, {"time": 9, "text": "b"}
        live = {"time": 20, "news": [old, new]}
        for saved, same in (({"time": 10, "news": [old, new]}, True), ({"time": 2, "news": []}, True),
                            ({"time": 30, "news": [old, new]}, False), ({"time": 10, "news": [old, {"time": 9, "text": "c"}]}, False)):
            self.assertIs(LiveCs.follows(live, saved), same)


class SwitchTest(unittest.TestCase):
    """Кожен вид завдання має своє місце, і чужі місця лишаються недоторканими."""

    def setUp(self):
        self.game = game = Marsh()
        at = game.offsets
        game.put(0x40000000 + at["simulator.registries"], "I", 0x51000000)
        keys = game.room(4 * at["tasks.item"])
        self.tasks = {}
        for i, (name, kind, state) in enumerate((("story", 0, 1), ("one", 1, 1), ("two", 1, 1), ("odd", 7, 1))):
            task, key = game.room(0x100), keys + i * at["tasks.item"]
            self.tasks[name] = task
            game.put(task + at["task.id"], "I", game.word(name))
            game.put(task + at["task.state"], "I", state)
            game.put(task + at["task.type"], "I", kind)
            game.put(key + at["task_key.id"], "II", game.word(name), task)
        game.tree(0x51000000 + at["registry.tasks"], [(0, (keys, keys + 4 * at["tasks.item"]))])
        self.at = game.game + game.addresses["active_task"]
        game.put(self.at, "III", game.word("story"), game.word("one"), 0)

    def switch(self, task):
        pen = cop.Pen(self.game)
        with mock.patch.object(task_switch, "writable", return_value=True):
            return task_switch.switch_cop(self.game, task, pen, 0), pen.log

    def test_second_task_changes_only_its_own_place(self):
        record = self.game.word("two")
        self.assertEqual(self.switch("two"), (True, [record, self.at + 4]))
        self.assertEqual(self.game.actives(), ["story", "two", ""])
        self.assertEqual(self.switch("two"), (True, []))

    def test_refusals(self):
        self.game.put(self.tasks["two"] + self.game.offsets["task.state"], "I", 2)
        for task in ("two", "odd", "none"):
            with self.subTest(task=task), self.assertRaises(task_switch.Refused):
                task_switch.plan_cop(self.game, task)

    def test_client_uses_the_same_switch(self):
        self.assertTrue(PROFILE.live and PROFILE.switchable)
        self.assertIs(pc_client.READERS["xray-1.5"], LiveCs)
        state = State()
        watcher = Watcher(state, Path("/nowhere"), None, PROFILE, Path("/game"), lambda: True)
        watcher.live = LiveCs.__new__(LiveCs)
        state.update(status={"source": "live", "reason": ""})
        with mock.patch("pc_client.switch_cop", return_value=True) as change:
            self.assertIsNone(watcher.obey("511", 1))
        change.assert_called_once_with(watcher.live, "511")


if __name__ == "__main__":
    unittest.main()
