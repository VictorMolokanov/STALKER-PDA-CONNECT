import re
import tempfile
import unittest
import zipfile
from pathlib import Path

import share
import texts

HERE = Path(share.__file__).resolve().parent


class ShareTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_only_allowed_files(self):
        with zipfile.ZipFile(share.make(self.root / "a.zip")) as archive:
            names = {n.replace("stalker-pda/", "", 1) for n in archive.namelist()}
            text = b"".join(archive.read(n) for n in archive.namelist() if not n.endswith(".apk"))
        self.assertLessEqual(names, set(share.FILES) | {share.APK})
        self.assertLessEqual(set(share.FILES), names)
        self.assertFalse([n for n in names if re.search(r"\.(dds|png|ttf|db\w?|sav|ltx|spawn|p12|properties)$|config\.json|phones\.json", n)])
        self.assertNotIn(str(Path.home()).encode(), text)

    def test_every_module_is_inside(self):
        # Новий модуль клієнта не має загубитися в архіві.
        self.assertEqual({p.name for p in HERE.glob("*.py")},
                         {n for n in share.FILES if n.endswith(".py")})

    def test_one_version(self):
        gradle = (HERE / "android/app/build.gradle.kts").read_text("utf-8")
        app = re.search(r'versionName = "(.+)"', gradle).group(1)
        self.assertTrue((texts.VERSION + ".").startswith(app + "."), "апка з іншого випуску")

    def test_apk_has_no_game_files(self):
        if not (HERE / share.APK).is_file():
            self.skipTest("апку не зібрано")
        with zipfile.ZipFile(HERE / share.APK) as apk:
            names = [n for n in apk.namelist() if n != "kotlin-tooling-metadata.json"]
        self.assertFalse([n for n in names if re.search(r"\.(png|jpg|webp|dds|ttf|db|json|zip|p12)$|^assets/", n) and not re.fullmatch(r"assets/lang/\w+\.json", n)])
        self.assertLess((HERE / share.APK).stat().st_size, 300_000)

    def test_personal_data_stops_it(self):
        for name in share.FILES:
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_text("ok", "utf-8")
        share.make(self.root / "a.zip", self.root)
        for bad in ("/home/" + "someone/x", "me@" + "mail.com", "PRIVATE" + " KEY"):
            (self.root / "README.md").write_text(bad, "utf-8")
            with self.assertRaises(share.ShareError):
                share.make(self.root / "b.zip", self.root)
            self.assertFalse((self.root / "b.zip").exists())
