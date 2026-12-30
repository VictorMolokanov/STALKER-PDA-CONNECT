"""Мови: файли збігаються за ключами, у коді не лишилося написів, кожен названий ключ існує."""
import ast
import json
import re
import unittest
from pathlib import Path
from unittest import mock

import game_files
import texts

HERE = Path(texts.__file__).resolve().parent
CYRILLIC = re.compile("[а-яіїєґА-ЯІЇЄҐ]")
# Тут кирилиця не підпис: заміна літер у назві профілю.
ALLOWED = {"profiles.py": ["абвгґдеєжзиіїйклмнопрстуфхцчшщьюяыэъё"]}
KEY = r"(?:app|launcher|find|page|data|web|win|pc)\.\w+"


def written(path):
    """Рядки коду, крім пояснень на початку функцій."""
    tree = ast.parse(path.read_text("utf-8"))
    notes = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)}
    return [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in notes]


def bare(path):
    """Код JavaScript, Kotlin чи HTML без пояснень."""
    text = re.sub(r"/\*.*?\*/|<!--.*?-->", "", path.read_text("utf-8"), flags=re.S)
    return re.sub(r"(?m)(?<![:\"'])//.*$", "", text)


def pages():
    kotlin = HERE / "android/app/src/main"
    return (list(HERE.glob("phone/*.js")) + list(HERE.glob("phone/*.html")) + [HERE / "windows/page.html"]
            + list(kotlin.glob("kotlin/**/*.kt")) + list(kotlin.glob("res/values/strings.xml")))


class FilesTest(unittest.TestCase):
    def setUp(self):
        self.tables = {p.stem: json.loads(p.read_text("utf-8")) for p in HERE.glob("lang/*.json")}

    def test_same_keys(self):
        self.assertLessEqual({"uk", "en"}, set(self.tables))
        spare = self.tables["en"]
        for code in ("uk", "en"):
            self.assertEqual(set(self.tables[code]), set(spare), code)
        for code, table in self.tables.items():  # інша мова може бути неповною, але зайвого в ній немає
            self.assertLessEqual(set(table), set(spare), code)
            self.assertTrue(table.get("_name"), code)
            for key, text in table.items():
                self.assertTrue(text.strip(), key)
                self.assertEqual(set(re.findall(r"\{\d\}", text)), set(re.findall(r"\{\d\}", spare[key])), "%s: %s" % (code, key))

    def test_english_is_english(self):
        self.assertEqual([k for k, v in self.tables["en"].items() if CYRILLIC.search(v)], [])

    def test_nothing_in_code(self):
        for path in HERE.glob("*.py"):
            self.assertEqual([t for t in written(path) if CYRILLIC.search(t)], ALLOWED.get(path.name, []), path.name)
        for path in pages():
            self.assertEqual([line.strip() for line in bare(path).splitlines() if CYRILLIC.search(line)], [], path.name)

    def test_keys_exist_and_are_used(self):
        known, used = set(self.tables["en"]) - {"_name"}, set()
        for path in HERE.glob("*.py"):
            used.update(t.lstrip("@") for t in written(path) if re.fullmatch("@?" + KEY, t) and t != "launcher.py")
        for path in pages():
            used.update(re.findall(r"['\"](%s)['\"]" % KEY, bare(path)))
        used.update("win." + k for k in re.findall(r"data-t=\"(\w+)\"|say\(\"(\w+)\"", (HERE / "windows/page.html").read_text("utf-8")) for k in k if k)
        used.update("web." + k for k in re.findall(r"say\(\"(\w+)\"", (HERE / "phone_app.py").read_text("utf-8")))
        used.update("web." + k for k in ("open", "allow", "wifi"))
        for path in HERE.glob("profiles/*/profile.json"):
            used.update(re.findall(r'"@(%s)"' % KEY, path.read_text("utf-8")))
            self.assertIsNone(CYRILLIC.search(path.read_text("utf-8")), path)
        used.update("launcher.lang_" + code for code in ["ukr", "rus", "eng"] + list(game_files.SCRIPTS))
        used -= {"launcher.lang_", "win.fan", "win.game", "win.source", "find.txt"}  # складені ключі
        self.assertEqual(used - known, set())
        self.assertEqual({k for k in known - used}, set())


class WordsTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(texts.use, texts.current)
        tables = {"en": {"a": "All", "b": "{0} of {1}"}, "uk": {"a": "Усе"}}
        patch = mock.patch.object(texts, "known", tables)
        patch.start()
        self.addCleanup(patch.stop)

    def test_missing_is_english(self):
        texts.use("uk")
        self.assertEqual(texts.word("a"), "Усе")
        self.assertEqual(texts.word("b", 1, 2), "1 of 2")
        self.assertEqual(texts.word("нема"), "нема")

    def test_system(self):
        for value, code in (("uk_UA.UTF-8", "uk"), ("fr_FR", "en"), ("C", "en"), ("en_US", "en")):
            with mock.patch.dict("os.environ", {"LC_ALL": value}):
                self.assertEqual(texts.use(""), code)
        self.assertEqual(texts.use("uk"), "uk")

    def test_marks(self):
        mark = texts.msg("b", texts.msg("a"), "{1}")
        self.assertEqual(texts.plain("x " + mark, "uk"), "x Усе of {1}")
        self.assertEqual(texts.unfold({"k": [mark, 5, None]}, "en"), {"k": ["All of {1}", 5, None]})
        self.assertEqual(texts.linked({"n": "@a", "m": "@інше"}), {"n": texts.msg("a"), "m": "@інше"})

    def test_browser_language(self):
        self.assertEqual(texts.asked("fr-FR,uk-UA;q=0.9,en;q=0.8"), "uk")
        self.assertIsNone(texts.asked("fr"))
        self.assertIsNone(texts.asked(None))

    def test_broken_file(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "xx.json").write_text("{", "utf-8")
            (Path(folder) / "yy.json").write_text('{"a": "1", "b": 2}', "utf-8")
            self.assertEqual(texts.load(Path(folder)), {"yy": {"a": "1"}})


class GameLanguagesTest(unittest.TestCase):
    def test_only_what_is_in_files(self):
        files = mock.Mock(loose=None, index={
            "configs/text/ukr/a.xml": ("x.db", 1000, 1, 0), "configs/text/rus/a.xml": ("x.db", 900, 1, 0),
            "configs/text/eng/a.xml": ("x.db", 30, 1, 0), "configs/text/a.xml": ("x.db", 5000, 1, 0), "configs/ui/ger/b.xml": ("x.db", 5000, 1, 0)})
        self.assertEqual(set(game_files.languages(files, "configs/text/")), {"ukr", "rus"})
        files.index = {}
        self.assertEqual(game_files.languages(files, "configs/text/"), {})

    def test_codec(self):
        for name, codec in (("config/text/pol/a.xml", "cp1250"), ("configs/text/fra/a.xml", "cp1252"), ("configs/text/ukr/a.xml", "cp1251"),
                            ("config/system.ltx", "cp1251"), ("text/pol", "cp1251")):
            self.assertEqual(game_files.codec(name), codec, name)


if __name__ == "__main__":
    unittest.main()
