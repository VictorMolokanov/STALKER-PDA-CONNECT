import json
import struct
import unittest

from pda_clearsky import allowed, effects, pick
from pda_ui import open_ui
from profiles import load_profiles
from save_cs import read_counters, read_factions, read_registry
from save_reader import SaveError

PROFILE = load_profiles()[0]["clear-sky"]
FOLDER = PROFILE.locate()


def pack(fmt, *values):
    return struct.pack("<" + fmt, *values)


def text(value):
    return value.encode("cp1251") + b"\0"


def ending(body):
    """Контрольна довжина, якою скрипт гри закриває кожну частину."""
    return body + pack("H", len(body))


def registry():
    one = pack("IH", 1, 0)
    task = (text("12") + pack("IIQQQQ", 1, 0, 5, 0, 5, 5) + text("title") + text("text") + pack("4I", 0, 0, 0, 0)
            + text("icon") + text("") + text("storyline_task_location") + pack("HI", 7, 3))
    return b"".join((
        one, pack("I", 1), text("met"), pack("Q", 1),
        one, pack("I", 0), pack("I", 1), pack("ii", 6, -300),
        pack("II", 0, 0),
        one, pack("II", 1, 1), text("Лебедєв"), text("Слухай"), pack("Q", 9), text("face"),
        pack("I", 0),
        one, pack("IH", 1, 7), text("storyline_task_location"), pack("BH", 0, 0), text("тут"), pack("I", 0x10),
        one, pack("I", 1), task,
        text("12"), text(""), text(""),
        one, pack("II", 1, 1), text("dog_weak"), pack("II", 4, 0), text(""), text("monsterkills")))


def faction(broken=0):
    squad = ending(pack("4HB", 278, 0xFFFF, 0, 0, 0) + pack("BfHB", 2, 1.5, 40, 2) + pack("2H", 40, 41)
                   + pack("BBH", 0, 0, 0) + pack("BBBB", 0, 0, 0, 0))
    state = pack("BBBBB", 1, 0, 3, 0, 1) + text("1") + pack("H", 278) + pack("BBH", 0, 0, 1) + text("1") + text("squad_a") + b"\0" + squad
    state = state + pack("H", len(state) + broken)
    body = pack("H", 0) + text("sim_faction") + text("sim_csky") + b"[sim_faction]\r\nname = csky\r\n\0" + state
    return pack("IH", 1, len(body)) + body + pack("H", 0)


class SaveTest(unittest.TestCase):
    def test_registry(self):
        data = read_registry(registry())
        self.assertEqual((data["infos"], data["goodwill"], data["active"], data["second"]), (["met"], {6: -300}, "12", ""))
        self.assertEqual(data["killed"], {"monsterkills": {"dog_weak": 4}})
        self.assertEqual(data["marks"], [{"object": 7, "type": "storyline_task_location", "hint": "тут", "pointer": True}])
        self.assertEqual((data["tasks"][0]["state"], data["tasks"][0]["story"], data["tasks"][0]["object"]), ("active", True, 7))
        self.assertEqual((data["news"][0]["talk"], data["news"][0]["title"]), (True, "Лебедєв"))

    def test_registry_with_extra_bytes_is_refused(self):
        self.assertRaises(SaveError, read_registry, registry() + b"\0")

    def test_faction(self):
        state = read_factions(faction())["csky"]
        squad = state["squads"]["1"]
        self.assertEqual((state["player"], state["stage"], state["targets"]), (True, 3, {"1": 278}))
        self.assertEqual((squad["smart"], squad["target"], squad["count"], squad["power"], squad["people"], squad["attack"]), (278, None, 2, 1.5, [40, 41], None))

    def test_war_is_all_or_nothing(self):
        self.assertIsNone(read_factions(faction(broken=1)))

    def test_counters(self):
        numbers = (9, 8, 1, 164, 525, 68, 1000, 900)
        body = b"\1\2marsh\0" + pack("HHHIIHII", *numbers) + ending(text("nil") + b"\0" + text("nil"))
        found = read_counters(body)
        self.assertEqual((found["tasks"], found["stalkers"], found["money_spent"]), (9, 525, 900))
        self.assertIsNone(read_counters(body[:-1] + b"\7"))


class ConditionTest(unittest.TestCase):
    def test_pick(self):
        self.assertEqual(effects("true %=run%"), "true")
        self.assertEqual(pick("{+met} one, two", {"met"}), "one")
        self.assertEqual(pick("{+met} one, two", set()), "two")

    def test_unknown_condition_gives_no_answer(self):
        # Умови з функціями скрипту зі збереження не видно, тому нічого не вигадуємо.
        self.assertIsNone(allowed("=is_dead", set()))
        self.assertIsNone(pick("{=is_dead} one, two", set()))


class ProfileTest(unittest.TestCase):
    def test_official_and_never_live_until_checked(self):
        self.assertEqual(PROFILE["type"], "official")
        self.assertFalse(PROFILE.book_only)


@unittest.skipIf(FOLDER is None, "Чистого неба на цьому комп'ютері немає")
class GameTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ui = open_ui(FOLDER, PROFILE)
        cls.layout, cls.book = json.loads(cls.ui.layout), cls.ui.book_data()

    def test_every_mark_can_be_drawn_and_named(self):
        self.assertGreater(len(self.book["locations"]), 600)
        for spot in self.book["locations"]:
            self.assertIn(spot["type"], self.layout["spots"])
            self.assertIn(spot["level"], self.ui.maps)
            self.assertTrue(spot["hint"].strip(), spot)

    def test_book_is_full(self):
        self.assertGreater(len(self.book["tasks"]), 250)
        self.assertGreater(len(self.book["people"]), 50)
        self.assertGreater(len(self.book["upgrades"]), 40)
        self.assertEqual([f["id"] for f in self.book["factions"] if f["war"]], self.ui.ranked)

    def test_changers_join_real_levels(self):
        for changer in self.ui.world.changers:
            self.assertIn(changer["from"], self.ui.world.levels)
            self.assertIn(changer["to"], self.ui.world.levels)

    def test_way_goes_through_neighbours(self):
        way = self.ui.path("marsh", "yantar", (0, 0))
        self.assertIn(way["level"], {c["to"] for c in self.ui.world.changers if c["from"] == "marsh"})
        self.assertIsNone(self.ui.path("marsh", "nowhere", (0, 0)))


if __name__ == "__main__":
    unittest.main()
