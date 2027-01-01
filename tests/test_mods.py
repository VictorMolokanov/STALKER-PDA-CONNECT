"""Автовизначення модів і звірка живих даних."""
import json
import os
import struct
import tempfile
import time
import types
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import live_check
import mod_finder
import pda_ui
from live_reader import LiveError
from mod_finder import ERROR, Finder, NotMod, detect, game_config, game_root
from pda_cop import residents
from profiles import create_mod, load_profiles
from texts import plain

PROFILES = load_profiles()[0]
MOD = PROFILES["chronicles-of-pripyat"]
FSGAME = "$fs_root$ = false|false|\n$app_data_root$ = true|false|$fs_root$|_appdata_\\\n$arch_dir_resources$ = false|false|$fs_root$|resources\\\n$game_data$ = false|true|$fs_root$|gamedata\\\n"
PROGRAM = b"MZ" + bytes(58) + struct.pack("<I", 64) + b"PE\0\0" + struct.pack("<H", 0x14C) + bytes(20)


class Folder(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)

    def put(self, name, data=b""):
        path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data.encode("cp1251") if isinstance(data, str) else data)
        return path

    def game(self, place="", program=PROGRAM):
        self.put(place + "fsgame.ltx", FSGAME)
        self.put(place + "bin/xrEngine.exe", program)
        self.put(place + "bin/xrGame.dll", program)


class FolderTest(Folder):
    def refuse(self, words, folder=None):
        report = detect(folder or self.folder)
        self.assertIsNone(report.profile)
        self.assertEqual(report.rows[-1][1], ERROR)
        self.assertIn(words, report.rows[-1][2], report.rows)
        return report

    def test_not_a_game(self):
        self.refuse("тека порожня")
        self.refuse("такої теки немає", self.folder / "нема")
        self.put("docs/readme.txt", "щось")
        self.refuse("не схоже на S.T.A.L.K.E.R.")
        self.put("gamedata/configs/system.ltx", "[a]")
        self.refuse("лише файли мода без самої гри")

    def test_damaged(self):
        self.game(program=b"\0" * 100)
        self.refuse("це не програма")
        self.game()
        self.refuse("файлів гри не знайдено")
        for data in (b"", b"abc", os.urandom(5000), struct.pack("<II", 1, 1 << 31)):
            self.put("resources/configs.db", data)
            self.refuse("resources/configs.db")
        self.put("resources/configs.db", struct.pack("<II", 0x80000001, 40) + bytes(40))  # таблиця читається, але порожня
        self.refuse("файлів гри не знайдено")

    def test_inner_folder(self):
        self.game("Гра/")
        self.assertEqual(game_root(self.folder), self.folder / "Гра")
        self.game("Друга/")
        with self.assertRaises(NotMod):
            game_root(self.folder)

    def test_outside_paths(self):
        self.put("fsgame.ltx", "$a$ = false|false|..\\..\\x\\\n$b$ = false|false|C:\\x\n$game_data$ = true|true|$fs_root$|gamedata\\\n$d$ = false|false|$d$|x\n")
        places, loose, outside = game_config(self.folder)
        self.assertEqual((sorted(outside), loose, places["$game_data$"]), (["$a$", "$b$"], True, "gamedata"))

    def test_folder_behind_link(self):
        """~/.steam/steam є посиланням, тому вибрана тека й шлях файла можуть починатися по-різному."""
        real, link = self.folder / "справжня", self.folder / "посилання"
        real.mkdir()
        link.symlink_to(real)
        finder = Finder(link)
        self.assertEqual(finder.short(link / "a/b.ltx"), "a/b.ltx")
        self.assertEqual(finder.short(real.resolve() / "a/b.ltx"), "a/b.ltx")

    def test_report_is_impersonal(self):
        report = mod_finder.Report(Path.home() / "ігри/мод")
        report.name = "Мод"
        report.add("Тека", ERROR, "%s і %s" % (report.folder, Path.home() / "інше"), "")
        self.assertNotIn(str(Path.home()), report.text())
        self.assertIn("<тека мода>", report.text())
        self.assertEqual(json.loads(json.dumps(report.data()))["rows"], [["Тека", ERROR, report.rows[0][2], ""]])


class ContentTest(unittest.TestCase):
    """Пошук за будовою скриптів, без файлів гри."""

    def finder(self, strings=()):
        finder = Finder(".", profiles=PROFILES)
        finder.report.base = "call-of-pripyat"
        finder.strings = {k: v for k, v in dict(strings).items()}
        finder.configs = types.SimpleNamespace(ltx=lambda _name: {"mod_hermit": {"character_profile": "x"}, "mod_box": {}},
                                               xml=lambda _name: {"t": "map", "a": {}, "x": "", "c": [{"t": "red_spot", "a": {}, "x": "", "c": []}]})
        return finder

    def test_constants_give_places(self):
        found = self.finder({"box_name": "Скарб"}).named_places({
            "scripts/a.script": 'local HERMIT_SECTION = "mod_hermit"\nlocal BOX_SECTION = "mod_box"\nlocal HERMIT_POSITION = {1, 2, 3}\n'
                                'local BOX_POSITION = vector():set(4.5, 0, -6)\nlocal BOX_HINT = "box_name"\nlocal BOX_MARKER = "red_spot"\nlocal FIRE_POSITION = {7, 8, 9}',
            "scripts/b.script": 'local WHO_SECTION = "mod_hermit"\nlocal TARGET_POSITION = {x = 1, y = 2, z = 3}',
            "scripts/c.script": 'local WHO_SECTION = "mod_hermit"\nlocal A_POSITION = {1, 2, 3}\nlocal B_POSITION = {1, 2, 3}'})
        people, places = found
        self.assertEqual([(p["script"], p["after"]) for p in people], [("scripts/a.script", "local HERMIT_POSITION"), ("scripts/b.script", "local TARGET_POSITION")])
        self.assertEqual([(p["after"], p["spot"], p["kind"]) for p in places], [("local BOX_POSITION", "red_spot", "goal")])

    def test_hunts_and_order(self):
        text = ('local HUNT_ICON = "icon_x"\nlocal t = {\n a = {kind = "k_dogs", reward = 5},\n b = {kind = "k_boars", tier = "x", reward = 7}\n}\n'
                'f(tr("hunt_title")) f(tr("hunt_text"))\nlocal o = { second = 20, first = 10 }')
        finder = self.finder({"k_dogs": "Пси", "k_boars": "Кабани", "hunt_title": "Полювання: %s", "hunt_text": "%s за %s"})
        self.assertEqual(finder.hunts({"scripts/a.script": text}), {"script": "scripts/a.script", "title": "hunt_title", "text": "hunt_text", "icon": "icon_x"})
        self.assertIsNone(self.finder().hunts({"scripts/a.script": text}))
        self.assertEqual(finder.order_of({"first", "second"}, {"a": text}), ["first", "second"])
        self.assertIsNone(finder.order_of({"first", "second", "third"}, {"a": text}))

    def test_section_from_constant(self):
        text = 'local WHO = "mod_guard"\nreturn { section=WHO, visual=v, position=vector():set(1, 2, 3) }'
        self.assertEqual(residents(text), {"mod_guard": (1.0, 3.0)})
        self.assertEqual(residents(text.replace('"mod_guard"', "other()")), {})

    def test_broken_part_does_not_stop_others(self):
        finder = self.finder()
        self.assertIsNone(finder.part("find.p_hunts", lambda: {}["нема"]))
        self.assertEqual(finder.report.rows[-1][:2], ("Полювання", ERROR))


@unittest.skipUnless(MOD.locate(), "немає встановленого мода")
class ChroniclesTest(unittest.TestCase):
    """Автоматичний профіль проти складеного вручну."""

    def test_same_as_by_hand(self):
        from pda_ui import open_ui
        folder = MOD.locate()
        finder = Finder(folder, languages=["eng", "rus"])
        report = finder.run()
        self.assertIsNotNone(report.profile, report.rows[-1:])
        self.assertEqual((report.base, report.engine), ("call-of-pripyat", "ix-ray"))
        hand = open_ui(folder, MOD).book_data()
        # Одну людину й одну мітку знайти у файлах нема за чим, тому номери міток зсунуті: порівнюємо все, крім них.
        plans = lambda book: [{k: v for k, v in t.items() if k not in ("spots", "note")} for t in book["tasks"]]
        self.assertEqual(plans(finder.book), plans(hand))
        for part in ("articles", "orders", "achievements", "statistics", "applications"):
            same = lambda rows: sorted(json.dumps(r, sort_keys=True) for r in rows)  # порядок може бути іншим
            self.assertEqual(same(finder.book[part]), same(hand[part]), part)
        self.assertGreaterEqual(len(finder.book["people"]), len(hand["people"]) - 1)
        self.assertGreaterEqual(len(finder.book["locations"]), len(hand["locations"]) - 1)


class SidesTest(unittest.TestCase):
    """Prosectors: назви лівої й правої половини довідки та ліній у статистиці переставлено."""

    @staticmethod
    def item(name, x, width):
        return {"t": name, "a": {"x": str(x), "width": str(width)}}

    def names(self, left, right, lines):
        book = {"c": [self.item("left_frame_window", 0, left), self.item("right_frame_window", 1, right),
                      self.item("left_auto_static", 2, 4), self.item("idx_list", 3, 9)]}
        stats = {"c": [self.item("chicon_frame_window", 0, 298), self.item("right_auto_static", lines, 4),
                       self.item("left_auto_static", 9, 4)]}
        pda_ui.same_sides({"encyclopedia": book, "actor_statistic": stats})
        return [c["t"] for c in book["c"]], [c["t"] for c in stats["c"]]

    def test_swapped(self):
        self.assertEqual(self.names(298, 448, 416), (
            ["right_frame_window", "left_frame_window", "right_auto_static", "idx_list"],
            ["chicon_frame_window", "left_auto_static", "right_auto_static"]))

    def test_original_untouched(self):
        self.assertEqual(self.names(448, 298, 269), (
            ["left_frame_window", "right_frame_window", "left_auto_static", "idx_list"],
            ["chicon_frame_window", "right_auto_static", "left_auto_static"]))

    def test_no_windows(self):
        pda_ui.same_sides({})


class FakeLive:
    """Гра, у якій правильні лише адреси версії «true»."""
    saved = {"position": [1.0, 2.0, 3.0], "money": 50, "game_time": "01.05.2012 10:00", "items": [{"id": "medkit", "count": 2}]}

    def __init__(self, _pid, _process, _module, memory, _folder):
        self.version = next(iter(memory.values()))["name"]
        if self.version == "broken":
            raise LiveError("не те")

    def player(self):
        return {"money": 50 if self.version == "true" else 7, "items": self.saved["items"]}, []

    def motion(self):
        return {"position": [1.5, 2.0, 3.0]}

    def now(self):
        return datetime(2012, 5, 1, 10, 3)

    def close(self):
        pass


class LiveCheckTest(Folder):
    def setUp(self):
        super().setUp()
        self.game()
        self.put("bin/XR_3DA.exe", PROGRAM)
        self.save = self.put("_appdata_/savedgames/quick.sav")
        user = self.folder / "profiles"
        self.number = create_mod("Мод", {"extends": "soc"}, user)
        self.load = lambda: load_profiles(user)[0][self.number]
        self.profile = self.load()
        for target, value in ((live_check, "find_process"), (type(self.profile), "read_save")):
            patch = mock.patch.object(target, value, lambda *_: 1 if value == "find_process" else FakeLive.saved)
            patch.start()
            self.addCleanup(patch.stop)

    def probe(self, *versions):
        known = list(self.profile.memory)
        self.profile.memory = {known[0] if name == "true" else "%032x" % i: {"name": name} for i, name in enumerate(versions)}
        return live_check.probe(self.profile, self.folder, {"xray-1.0": FakeLive})

    def test_full_match_turns_live_on(self):
        known, rows = self.probe("broken", "false", "true")
        self.assertTrue(known and all(ok for _name, ok in rows))
        self.profile = self.load()
        self.assertFalse(self.profile.guessed)
        live_check.remember(self.profile, self.folder, known)
        again = self.load()
        self.assertIsNotNone(again.version(self.folder)[0])
        self.assertEqual(again.memory[again.version(self.folder)[1]]["addresses"], again.memory[known]["addresses"])
        self.assertTrue(again.live)
        self.assertFalse(again.switchable, "у звірену людиною версію писати не можна")

    def test_part_match_keeps_live_off(self):
        known, rows = self.probe("false")
        self.assertIsNone(known)
        self.assertEqual([plain(name) for name, ok in rows if not ok], ["гроші"])
        with self.assertRaises(live_check.CheckError):
            self.probe("broken")

    def test_old_save_and_closed_game(self):
        os.utime(self.save, (time.time() - 3600,) * 2)
        with self.assertRaises(live_check.CheckError):
            self.probe("true")
        with mock.patch.object(live_check, "find_process", lambda _name: None), self.assertRaises(live_check.CheckError):
            self.probe("true")

    def test_empty_proves_nothing(self):
        empty = dict(FakeLive.saved, items=[])
        rows = live_check.compare({"position": [1, 2, 3], "money": 50, "time": datetime(2012, 5, 1, 10, 1), "items": []}, empty)
        self.assertEqual([ok for _name, ok in rows], [True, True, True, False])

    def test_known_versions_are_left_alone(self):
        self.assertIsNone(live_check.unknown(PROFILES["soc"], self.folder))
        self.assertTrue(PROFILES["soc"].switchable)


if __name__ == "__main__":
    unittest.main()
