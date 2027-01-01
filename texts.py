"""Мови програми. Усі підписи лежать у lang/<мова>.json, один файл на мову, спільний для лаунчера, клієнта, сторінки PDA й апки.

Клієнт не знає, якою мовою дивляться на телефоні, тому в дані кладе не готовий підпис, а позначку: msg("data.level", 3).
Сторінка й апка розгортають її самі, лаунчер і термінал роблять це через plain(). Чого немає в мові, те беруть з англійської.
Тексти самої гри сюди не входять: їхню мову задають файли гри.
"""
import json
import locale
import os
import re
import sys
from pathlib import Path

VERSION = "0.1.1"  # версія проєкту: лаунчер, клієнт, назви архівів. Апка має власну, у android/app/build.gradle.kts
FOLDER = Path(__file__).resolve().parent / "lang"
SPARE = "en"
OPEN, CLOSE, NEXT = "\x01", "\x02", "\x03"
MARK = re.compile("\x01([^\x01\x02]*)\x02")
SHARED = ("page.", "data.")  # лише це потрібно сторінці


def load(folder=FOLDER):
    """{код: {ключ: підпис}}. Зіпсований файл мови не заважає решті."""
    out = {}
    for path in sorted(folder.glob("*.json")):
        try:
            data = json.loads(path.read_text("utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            out[path.stem] = {k: v for k, v in data.items() if isinstance(v, str)}
    return out


known = load()


def names():
    """{код: назва мови нею самою}."""
    return {code: table.get("_name", code) for code, table in known.items()}


def system():
    """Мова системи, якщо її перекладено, інакше англійська."""
    wanted = [os.environ.get(n, "") for n in ("LC_ALL", "LC_MESSAGES", "LANG")]
    if os.name == "nt":
        try:
            import ctypes
            wanted.insert(0, locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), ""))
        except (AttributeError, OSError):
            pass
    first = next((w for w in wanted if w), "")
    code = re.split(r"[_.\-@]", first)[0].lower()
    return code if code in known else SPARE


current = system()


def use(code):
    """Вибирає мову програми. Порожня або невідома: мова системи."""
    global current
    current = code if code in known else system()
    return current


def fill(text, values):
    return re.sub(r"\{(\d)\}", lambda m: str(values[int(m.group(1))]) if int(m.group(1)) < len(values) else "", text)


def look(code, key, values):
    text = known.get(code, {}).get(key) or known.get(SPARE, {}).get(key) or key
    return fill(text, [plain(v, code) for v in values])


def word(key, *values):
    """Підпис поточною мовою."""
    return look(current, key, values)


def msg(key, *values):
    """Позначка підпису, яку розгорне той, хто його показує."""
    return OPEN + NEXT.join([key] + [str(v) for v in values]) + CLOSE


def plain(text, code=None):
    """Розгортає всі позначки названою мовою, типово поточною."""
    text, steps, code = str(text), 0, code or current
    while OPEN in text and steps < 8:
        text, steps = MARK.sub(lambda m: look(code, *split(m.group(1))), text), steps + 1
    return text


def split(inner):
    parts = inner.split(NEXT)
    return parts[0], parts[1:]


def unfold(value, code=None):
    """Те саме для довільних даних."""
    if isinstance(value, str):
        return plain(value, code) if OPEN in value else value
    if isinstance(value, dict):
        return {k: unfold(v, code) for k, v in value.items()}
    return [unfold(v, code) for v in value] if isinstance(value, (list, tuple)) else value


def asked(header):
    """Мова із заголовка на зразок "uk-UA,uk;q=0.9,en;q=0.8" або None, якщо жодної не знаємо."""
    codes = [re.split(r"[-_;]", part.strip())[0].lower() for part in (header or "").split(",")]
    return next((c for c in codes if c in known), None)


def linked(value):
    """У профілях підпис записано як "@ключ"."""
    if isinstance(value, str):
        return msg(value[1:]) if value[:1] == "@" and value[1:] in known.get(SPARE, {}) else value
    if isinstance(value, dict):
        return {k: linked(v) for k, v in value.items()}
    return [linked(v) for v in value] if isinstance(value, list) else value


def script():
    """Файл /lang.js для сторінки."""
    tables = {code: {k: v for k, v in table.items() if k.startswith(SHARED)} for code, table in known.items()}
    return ("window.PdaLang = %s;\n" % json.dumps(tables, ensure_ascii=False, sort_keys=True)).encode("utf-8")


def show(text):
    print(plain(text), flush=True)


def leave(text):
    sys.exit(plain(text))
