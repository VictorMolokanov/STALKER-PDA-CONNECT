#!/usr/bin/env python3
"""Складає архів збирача для Windows: код за переліком і офіційний переносний Python.

python3 windows_archive.py ШЛЯХ/python-3.13.17-embed-amd64.zip SHA256
Контрольну суму бери з сайту python.org, а не з самого файлу.
"""
import hashlib
import os
import sys
import zipfile
from pathlib import Path

from share import APK, HERE, PERSONAL, ShareError
from texts import VERSION, leave, msg, show

ARCHIVE = HERE / ("dist/stalker-pda-windows-%s.zip" % VERSION)
TOP = "STALKER-PDA/"
OUTER = {"windows/START-PDA.bat": "START-PDA.bat", "windows/README.txt": "README.txt"}
APP = (
    "LICENSE", "THIRD-PARTY.md", "licenses/Apache-2.0.txt", "licenses/Expat.txt", "licenses/libmpdec.txt", "profiles/soc/profile.json", "profiles/chronicles-of-pripyat/profile.json", "profiles/call-of-pripyat/profile.json", "profiles/clear-sky/profile.json", "phone/index.html", "phone/pda.css", "phone/pda.js",
    "phone/cop.js", "phone/pripyat.js", "phone/clearsky.js", "phone/words.js", "lang/uk.json", "lang/en.json", "windows/page.html",
    "book.py", "bundle.py", "fonts.py", "game_files.py", "installs.py", "ixray.py", "live_cop.py", "live_cs.py", "live_reader.py", "network.py", "pairing.py", "pc_client.py",
    "pc_windows.py", "pda_clearsky.py", "pda_cop.py", "pda_pripyat.py", "pda_ui.py", "phone_app.py", "profiles.py", "qr.py", "save_cop.py", "save_cs.py", "save_reader.py", "settings.py", "task_switch.py",
    "texts.py", "textures.py", "windows_paths.py", APK,
)


def make(python, digest, target=ARCHIVE):
    raw = Path(python).read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest.lower():
        raise ShareError(msg("pc.python_sum"))
    bodies = {}
    for name in list(OUTER) + list(APP):
        body = (HERE / name).read_bytes()
        if name != APK and PERSONAL.search(body):
            raise ShareError(msg("pc.share_private_short", name))
        if name in OUTER:  # Блокнот і cmd чекають на рядки Windows
            body = body.decode("utf-8").replace("\n", "\r\n").encode("utf-8-sig" if name.endswith(".txt") else "utf-8")
        bodies[OUTER.get(name, "app/" + name)] = body
    with zipfile.ZipFile(python) as source:
        for name in source.namelist():
            if "/" in name or "\\" in name:
                raise ShareError(msg("pc.python_extra", name))
            body = source.read(name)
            if name.endswith("._pth"):  # перелік тек, звідки цей Python бере модулі
                body = body.rstrip() + b"\r\n..\\app\r\n"
            bodies["python/" + name] = body
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, body in bodies.items():
            info = zipfile.ZipInfo(TOP + name, (2026, 1, 1, 0, 0, 0))
            info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o100644 << 16
            archive.writestr(info, body)
    os.replace(part, target)
    return target


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    try:
        show(msg("pc.archive", make(sys.argv[1], sys.argv[2])))
    except (ShareError, OSError, zipfile.BadZipFile) as problem:
        leave(msg("pc.archive_failed", problem))
