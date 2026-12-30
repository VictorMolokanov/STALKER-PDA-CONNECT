#!/usr/bin/env python3
"""Архів клієнта для інших людей.

Входить лише перелічене нижче: код, сторінка, профілі ігор й апка. Ресурсів гри, кешу, ключів і налаштувань
у теці проєкту немає, але перелік дозволеного надійніший за перелік забороненого.
"""
import os
import re
import sys
import zipfile
from pathlib import Path
from texts import VERSION, leave, msg, show

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE / ("dist/stalker-pda-client-%s-linux.zip" % VERSION)
APK = "dist/stalker-pda.apk"
FILES = (
    "README.md", "README.en.md", "THIRD-PARTY.md", "CONTRIBUTING.md", "CLEAR-SKY.md", "LICENSE", "licenses/Apache-2.0.txt", "licenses/Expat.txt", "licenses/libmpdec.txt", "requirements.txt", "icon.svg", "profiles/soc/profile.json",
    "profiles/chronicles-of-pripyat/profile.json", "profiles/call-of-pripyat/profile.json", "profiles/clear-sky/profile.json",
    "mod_finder.py", "mod_dialog.py", "live_check.py", "phone/index.html", "phone/pda.css", "phone/pda.js", "phone/cop.js", "phone/pripyat.js", "phone/clearsky.js", "phone/words.js", "lang/uk.json", "lang/en.json",
    "book.py", "bundle.py", "fonts.py", "game_files.py", "installs.py", "ixray.py", "launcher.py", "live_cop.py", "live_cs.py", "live_reader.py", "network.py", "pairing.py",
    "pc_client.py", "pda_clearsky.py", "pda_cop.py", "pda_pripyat.py", "pda_ui.py", "phone_app.py", "profiles.py", "qr.py", "save_cop.py", "save_cs.py", "save_reader.py", "service.py", "settings.py", "share.py",
    "task_switch.py", "texts.py", "textures.py", "pc_windows.py", "windows_archive.py", "windows_paths.py",
    "windows/page.html", "windows/START-PDA.bat", "windows/README.txt",
)
PERSONAL = re.compile(rb"/home/[a-z_][\w.-]*/|/Users/\w+/|PRIVATE[ ]KEY|[\w.+-]+@(?!example)[\w-]+\.[a-z]{2,}")


class ShareError(Exception):
    pass


def make(target=ARCHIVE, root=HERE):
    """Складає архів і повертає його шлях. З особистим шляхом чи адресою всередині архіву не буде."""
    names = [n for n in FILES + (APK,) if n != APK or (root / n).is_file()]
    bodies = {}
    for name in names:
        try:
            bodies[name] = (root / name).read_bytes()
        except OSError as error:
            raise ShareError(msg("pc.share_missing", name)) from error
        found = name != APK and PERSONAL.search(bodies[name])
        if found:
            raise ShareError(msg("pc.share_private", name, found.group().decode("utf-8", "replace")))
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, body in bodies.items():
            info = zipfile.ZipInfo("stalker-pda/" + name, (2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (0o100755 if name in ("launcher.py", "pc_client.py") else 0o100644) << 16
            archive.writestr(info, body)
    os.replace(part, target)
    return target


if __name__ == "__main__":
    try:
        show(msg("pc.archive", make()))
    except (ShareError, OSError) as problem:
        leave(msg("pc.archive_failed", problem))
