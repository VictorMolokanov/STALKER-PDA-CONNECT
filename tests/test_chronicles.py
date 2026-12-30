import json
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import installs
import pda_cop
from game_files import GameFiles
from ixray import Configs
from pda_ui import open_ui
from profiles import load_profiles
from textures import TextureError, shrink, to_png


class LayersTest(unittest.TestCase):
    """Порядок шарів і зміни доповнень, як у рушії IX-Ray."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def put(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))

    def configs(self):
        return Configs(GameFiles(self.root, [], {"loose": "gamedata", "addons": "ixr_addons", "platform": "platforms/cop"}))

    def test_addon_wins_only_when_enabled(self):
        self.put("gamedata/configs/a.ltx", "[s]\nk = game\n")
        self.put("ixr_addons/off/configs/a.ltx", "[s]\nk = off\n")
        self.assertEqual(self.configs().ltx("a.ltx")["s"]["k"], "game")
        self.put("ixr_addons/on/addon.init", "")
        self.put("ixr_addons/on/configs/a.ltx", "[s]\nk = on\n")
        self.assertEqual(self.configs().ltx("a.ltx")["s"]["k"], "on")

    def test_addon_order(self):
        # Рушій порівнює назви з урахуванням регістру: «_» стоїть перед малими літерами, але після великих.
        for name in ("zz_a", "zzz_b", "~b", "~C"):
            self.put("ixr_addons/%s/addon.init" % name, "")
            self.put("ixr_addons/%s/configs/a.ltx" % name, "[s]\nk = %s\n" % name)
        self.assertEqual(self.configs().ltx("a.ltx")["s"]["k"], "~b")
        for name in ("~b", "~C"):
            (self.root / "ixr_addons" / name / "addon.init").unlink()
        self.assertEqual(self.configs().ltx("a.ltx")["s"]["k"], "zzz_b")

    def test_ltx_patches(self):
        self.put("gamedata/configs/a.ltx", "[base]\nx = 1\ny = 2\n[s]:base\nlist = a, b\nz = 3 ; примітка\n[gone]\nq = 1\n")
        self.put("gamedata/configs/mod_a_one.ltx", "![s]\n!z\nx = 9\n>list = c\n<list = a\n!![gone]\n")
        found = self.configs().ltx("a.ltx")
        self.assertEqual(found["s"], {"x": "9", "y": "2", "list": "b, c"})
        self.assertNotIn("gone", found)

    def test_strings_and_encoding(self):
        self.put("gamedata/configs/text/eng/t.xml", "<string_table><string id=\"A\"><text>Zone</text></string></string_table>")
        (self.root / "gamedata/configs/text/eng/u.xml").write_bytes(
            "<string_table><string id=\"b\"><text>Зона</text></string></string_table>".encode("cp1251"))
        self.assertEqual(self.configs().strings("eng"), {"a": "Zone", "b": "Зона"})


class PartsTest(unittest.TestCase):
    def test_variants(self):
        self.assertEqual(pda_cop.variants("{+a -b} one, {=f(x, y)} two, three, nil"), [("+a -b", "one"), ("=f(x, y)", "two"), ("", "three")])

    def test_residents(self):
        text = pda_cop.lua('{ section = "Npc_A", position = vector():set(1.25, 2, -3) },\n-- { section = "old", position = vector():set(1, 1, 1) }\n'
                           '{ section = "no_place" }, { section = "npc_b", position = vector():set(4, 5, 6) }')
        self.assertEqual(pda_cop.residents(text), {"npc_a": (1.2, -3.0), "npc_b": (4.0, 6.0)})

    def test_table(self):
        text = 'local prices = {\n\tab = 700,\n\t["c-d"] = 5\n}\nlocal names = {\n\tx = "st_x"\n}'
        self.assertEqual(pda_cop.table(text, "prices"), {"ab": 700, "c-d": 5})
        self.assertEqual(pda_cop.table(text, "names"), {"x": "st_x"})
        self.assertEqual(pda_cop.table(text, "none"), {})
        self.assertEqual([pda_cop.fifty(v) for v in (1, 1424, 1425, 16690)], [50, 1400, 1450, 16700])

    def test_after(self):
        self.assertEqual(pda_cop.after("a = {x = 1, y = 2, z = 3}\nb = vector(7, 8, 9)", "b ="), (7.0, 9.0))
        self.assertIsNone(pda_cop.after("a = 1", "b ="))


def dxt1(size, color):
    head = bytearray(128)
    head[:4] = b"DDS "
    struct.pack_into("<II", head, 12, size, size)
    head[80] = 4  # формат названо чотирма літерами
    head[84:88] = b"DXT1"
    return bytes(head) + struct.pack("<HHI", color, 0, 0) * (size // 4) ** 2


class ShrinkTest(unittest.TestCase):
    def test_same_color(self):
        data = dxt1(32, 0xF800)
        for times in (2, 4, 8):
            png = shrink(data, times)
            self.assertEqual(struct.unpack(">II", png[16:24]), (32 // times,) * 2)
        self.assertEqual(shrink(data, 4), to_png(dxt1(8, 0xF800)))

    def test_refuses(self):
        for data, times in ((dxt1(32, 1), 3), (dxt1(32, 1).replace(b"DXT1", b"DXT5"), 4)):
            with self.assertRaises(TextureError):
                shrink(data, times)


class BookOnlyTest(unittest.TestCase):
    def setUp(self):
        profiles, errors = load_profiles()
        self.assertFalse(errors)
        self.mod, self.soc = profiles["chronicles-of-pripyat"], profiles["soc"]

    def test_profile(self):
        self.assertTrue(self.mod.book_only)
        self.assertFalse(self.soc.book_only)
        self.assertEqual(self.mod["languages"], ["eng", "rus"])

    def test_listing(self):
        # Без живих даних і запуску, але це режим, а не вада.
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(self.mod, "missing", lambda _: None), \
                mock.patch.object(self.mod, "located", lambda: iter(())), mock.patch.object(installs, "find_process", side_effect=AssertionError):
            config = {"installs": {}, "folders": {self.mod.id: folder}}
            found = installs.listing({self.mod.id: self.mod}, config, None)
        self.assertEqual([(g["state"], g["note"], g["book_only"], g["playable"], g["running"]) for g in found], [("ok", "", True, False, False)])

    def test_installed(self):
        """Повна перевірка на справжніх файлах, якщо мод встановлено."""
        folder = self.mod.locate()
        if folder is None:
            self.skipTest("мод не встановлено")
        ui = open_ui(folder, self.mod)
        layout, data = json.loads(ui.layout), ui.book_data()
        self.assertEqual((layout["kind"], layout["book"], layout["language"]), ("cop", True, "eng"))
        for name in ("articles", "tasks", "locations", "people", "orders", "achievements", "statistics", "applications"):
            self.assertTrue(data[name], name)
        spots = {(l["type"], l["object"]) for l in data["locations"]}
        for owner in data["tasks"]:
            self.assertLessEqual({tuple(s) for s in owner["spots"]}, spots)
        self.assertLessEqual({l["type"] for l in data["locations"]}, set(layout["spots"]))
        self.assertTrue(all(o["items"] and o["reward"] for o in data["orders"]))
        self.assertNotRegex(json.dumps(data, ensure_ascii=False), r"\$\$|&#|%s")
        self.assertTrue(all(ui.font(name) for name in layout["fonts"]))
