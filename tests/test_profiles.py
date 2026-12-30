import json
import os
import tempfile
import unittest
from pathlib import Path

import profiles
from profiles import ProfileError, create_mod, load_profiles
from texts import plain

MD5 = "0123456789abcdef0123456789abcdef"


class ProfileTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.user = self.root / "profiles"
        self.user.mkdir()

    def add(self, name, data):
        text = data if isinstance(data, str) else json.dumps(data)
        (self.user / name).write_text(text, "utf-8")

    def load(self):
        return load_profiles(self.user)

    def refuse(self, words, **fields):
        """Поганий профіль відхилено з поясненням, а ТЧ далі працює."""
        self.add("bad.json", dict({"id": "bad", "name": "Bad", "extends": "soc"}, **fields))
        found, errors = self.load()
        self.assertNotIn("bad", found)
        self.assertIn("soc", found)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn(words, plain(errors[0][1]))

    def test_builtin(self):
        found, errors = self.load()
        self.assertEqual((list(found), errors), (["call-of-pripyat", "chronicles-of-pripyat", "clear-sky", "soc"], []))
        soc = found["soc"]
        self.assertEqual(soc["steam_appid"], 4500)
        for version in soc.memory.values():
            self.assertTrue(all(type(n) is int for part in ("addresses", "offsets") for n in version[part].values()))

    def test_inheritance(self):
        self.add("mod.json", {"id": "mod", "name": "Mod", "extends": "soc", "archives": ["mod.db*"],
                              "ui": {"windows": {"pda": "ui/my_pda.xml"}}})
        found, errors = self.load()
        self.assertEqual(errors, [])
        mod, soc = found["mod"], found["soc"]
        self.assertEqual(mod["process"], soc["process"])
        self.assertEqual(mod["archives"], ["mod.db*"])
        self.assertEqual(mod["ui"]["windows"]["pda"], "ui/my_pda.xml")
        self.assertEqual(mod["ui"]["windows"]["pda_map"], soc["ui"]["windows"]["pda_map"])
        self.assertNotEqual(soc["ui"]["windows"]["pda"], "ui/my_pda.xml")

    def test_own_keys_not_inherited(self):
        self.add("mod.json", {"id": "mod", "name": "Mod", "extends": "soc"})
        mod = self.load()[0]["mod"]
        for key in ("steam_appid", "locate", "icon", "description"):
            self.assertIsNone(mod[key], key)
        self.assertIsNone(mod.locate())

    def test_memory_base(self):
        known = next(iter(self.load()[0]["soc"].memory))
        self.add("mod.json", {"id": "mod", "name": "Mod", "extends": "soc", "memory": {
            MD5: {"name": "Mod 1", "base": known, "offsets": {"actor.position": "0x10"}}}})
        found, errors = self.load()
        self.assertEqual(errors, [])
        versions = found["mod"].memory
        self.assertEqual(versions[MD5]["offsets"]["actor.position"], 16)
        self.assertEqual(versions[MD5]["addresses"], versions[known]["addresses"])

    def test_bad_memory(self):
        known = next(iter(self.load()[0]["soc"].memory))
        self.refuse("потрібне число", memory={MD5: {"base": known, "offsets": {"actor.position": "16"}}})
        self.refuse("потрібне число", memory={MD5: {"base": known, "offsets": {"actor.position": -1}}})
        self.refuse("бракує", memory={MD5: {"offsets": {"actor.position": "0x10"}}})
        self.refuse("невідоме", memory={MD5: {"base": known, "offsets": {"nonsense": "0x10"}}})
        self.refuse("не знайдено", memory={MD5: {"base": "f" * 32}})
        self.refuse("в коло", memory={MD5: {"base": MD5}})
        self.refuse("md5", memory={"xyz": {"base": known}})

    def test_path_escape(self):
        for path in ("../secret", "/etc/passwd", "~/x", "C:/x", "a\\b", "a/../../b", ""):
            with self.subTest(path):
                self.refuse("module", module=path)
        self.refuse("archives", archives=["../*.db"])
        self.refuse("ui.windows.pda", ui={"windows": {"pda": "../../x.xml"}})
        self.refuse("process", process="a/b.exe")

    def test_unknown_values(self):
        self.refuse("невідоме поле", script="x.py")
        self.refuse("невідоме поле", ui={"colour": "red"})
        self.refuse("не підтримується", engine="xray-9")
        self.refuse("не підтримується", save_format=["soc-3"])
        self.refuse("потрібен текст", name=5)
        self.refuse("Steam", steam_appid=True)

    def test_wrong_types_never_raise(self):
        for key in profiles.FIELDS:
            for value in (None, 5, [], {}, "x", [None], {"a": None}, True, 1.5):
                self.add("bad.json", dict({"id": "bad", "name": "Bad", "extends": "soc"}, **{key: value}))
                with self.subTest(key=key, value=value):
                    self.assertIn("soc", self.load()[0])

    def test_cycle_and_missing_base(self):
        self.add("a.json", {"id": "a", "name": "A", "extends": "b"})
        self.add("b.json", {"id": "b", "name": "B", "extends": "a"})
        self.add("c.json", {"id": "c", "name": "C", "extends": "nobody"})
        self.add("d.json", {"id": "d", "name": "D"})
        found, errors = self.load()
        self.assertEqual(list(found), ["call-of-pripyat", "chronicles-of-pripyat", "clear-sky", "soc"])
        text = " ".join(plain(reason) for _, reason in errors)
        for words in ("в коло", "«nobody» немає", "немає поля"):
            self.assertIn(words, text)

    def test_duplicate_and_broken_files(self):
        self.add("soc.json", {"id": "soc", "name": "Fake", "extends": "soc"})
        self.add("text.json", "{ не json")
        self.add("list.json", "[]")
        self.add("deep.json", "[" * 100000)
        (self.user / "bytes.json").write_bytes(b"\xff\xfe\x00")
        found, errors = self.load()
        self.assertTrue(found["soc"].builtin)
        self.assertEqual(len(errors), 5)

    def test_symlink_escape(self):
        game, outside = self.root / "game", self.root / "outside"
        game.mkdir()
        outside.mkdir()
        (outside / "gamedata.dbx").write_text("x")
        os.symlink(outside / "gamedata.dbx", game / "gamedata.dbx")
        os.symlink(outside, game / "bin")
        (outside / "xrGame.dll").write_text("x")
        (game / "fsgame.ltx").write_text("")
        soc = self.load()[0]["soc"]
        self.assertEqual(soc.missing(game), "bin/xrGame.dll")
        with self.assertRaises(ProfileError):
            soc.archives(game)
        (game / "fsgame.ltx").write_text("$app_data_root$ = false | false | ..\\outside\\")
        with self.assertRaises(ProfileError):
            soc.saves_dir(game)

    def test_create_mod(self):
        first = create_mod(" Мій Мод! ", user_dir=self.user)
        second = create_mod("Мій мод", user_dir=self.user)
        third = create_mod("***", user_dir=self.user)
        self.assertEqual((first, second, third), ("mii-mod", "mii-mod-2", "mod"))
        found, errors = self.load()
        self.assertEqual(errors, [])
        self.assertEqual(found[first].name, "Мій Мод!")
        with self.assertRaises(ProfileError):
            create_mod("  ", user_dir=self.user)


if __name__ == "__main__":
    unittest.main()
