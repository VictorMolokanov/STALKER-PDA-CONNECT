"""Читає збереження оригінального Чистого неба (.sav), лише для читання.

Будову розібрано на власних збереженнях версії 1.5.10. Перевірок дві: кожен реєстр розбирається до останнього байта,
а у війні угруповань збігаються всі контрольні довжини, які скрипти гри самі ставлять після кожної частини.
"""
import re
import struct
from datetime import datetime

from save_cop import NOBODY, STATES, moment, read_objects
from save_reader import ACTOR_ID, CHUNK_OBJECTS, CHUNK_TIME, NO_PARENT, Reader, SaveError, lzo1x_decompress, split_chunks
from texts import msg

VERSION = 5
CHUNK_REGISTRY = 9
RELATIONS = {1: "friend", 2: "enemy", 3: "neutral"}
COUNTERS = ("tasks", "tasks_done", "tasks_failed", "monsters", "stalkers", "secrets", "money_received", "money_spent")
FACTION_NAME = re.compile(r"^\s*name\s*=\s*([\w.\-]+)", re.M)


def read_registry(data):
    """Те, що гра пам'ятає про гравця: події, ставлення угруповань, новини, мітки карти, завдання й убитих."""
    r = Reader(data)

    def many(one):
        return [one() for _ in range(r.one("I"))]

    def owners(one):
        return {r.one("H"): many(one) for _ in range(r.one("I"))}

    def empty():
        raise SaveError(msg("pc.save_registry"))

    infos = owners(lambda: (r.text(), r.one("Q")))
    goodwill = {}
    for _ in range(r.one("I")):
        number = r.one("H")
        many(lambda: r.take("Hi"))
        goodwill[number] = dict(many(lambda: r.take("ii")))
    owners(empty)
    owners(empty)
    news = owners(lambda: {"talk": r.one("I") == 1, "title": r.text(), "text": r.text(), "time": r.one("Q"), "icon": r.text()})
    many(lambda: (r.text(), r.one("i")))  # уже видані персонажі

    def mark():
        number, kind = r.one("H"), r.text()
        r.take("BH")
        hint, flags = r.text(), r.one("I")
        return {"object": number, "type": kind, "hint": hint, "pointer": bool(flags & 0x10)}

    def task():
        name = r.text()
        state, kind, received, finished, limit, timer = r.take("IIQQQQ")
        title, text = r.text(), r.text()
        for _ in range(4):
            many(r.text)
        icon, hint, spot = r.text(), r.text(), r.text()
        number, order = r.take("HI")
        return {"id": name, "state": STATES[state], "story": kind == 0, "received": received, "finished": finished, "limit": limit,
                "timer": timer, "title": title, "text": text, "icon": icon, "hint": hint, "spot": spot, "object": number, "order": order}

    marks, tasks = owners(mark), owners(task)
    active = [r.text(), r.text(), r.text()]

    def kills():
        items = many(lambda: (r.text(), r.one("I"), r.one("I"), r.text()))
        return r.text(), {name: count for name, count, _points, _text in items}

    killed = owners(kills)
    if r.pos != len(data):
        raise SaveError(msg("pc.save_registries"))
    return {"infos": [name for name, _time in infos.get(ACTOR_ID, [])], "goodwill": goodwill.get(ACTOR_ID, {}),
            "news": news.get(ACTOR_ID, []), "tasks": tasks.get(ACTOR_ID, []), "active": active[0], "second": active[1],
            "killed": dict(killed.get(ACTOR_ID, [])), "marks": [m for group in marks.values() for m in group]}


class Script(Reader):
    """Дані, які зберігають скрипти гри."""

    def flag(self):
        value = self.one("B")
        if value > 1:
            raise SaveError(msg("pc.save_script"))
        return value == 1

    def number(self):
        value = self.one("H")
        return None if value == NOBODY else value

    def when(self):
        year = self.one("B")
        if year in (0, 255):
            return None
        month, day, hour, minute, second, ms = self.take("5BH")
        return datetime(2000 + year, month, day, hour, minute, second, ms * 1000)

    def check(self, start):
        """Скрипт гри пише довжину кожної своєї частини. Якщо вона не збіглася, розібрано хибно."""
        length = self.pos - start
        if self.one("H") != length:
            raise SaveError(msg("pc.save_length"))


def read_squad(r, scripted):
    start = r.pos
    smart, target, _combat, _delayed = r.number(), r.number(), r.number(), r.number()
    for _ in range(r.one("B")):
        r.take("HH")
    out = {"smart": smart, "target": target, "count": r.one("B"), "power": r.one("f"), "commander": r.number()}
    out["people"] = list(r.take("%dH" % r.one("B")))
    r.flag()
    r.when()
    r.one("H")
    out["attack"] = None
    if r.flag():
        out["attack"] = r.number() if r.flag() else None
        inner = r.pos
        r.flag()
        r.one("H")
        if out["attack"] is None and r.flag():
            r.when()
        r.check(inner)
    r.flag()
    r.when()
    r.when()
    r.check(start)
    out["relation"] = None
    if scripted:
        start = r.pos
        r.one("B")
        r.flag()
        out["relation"] = RELATIONS.get(r.one("B"))
        r.one("B")
        r.check(start)
    return out


def read_faction(data, pos, end):
    """Стан угруповання: чи в ньому гравець, стадія війни, цілі й загони."""
    r = Script(data, pos)
    out = {"player": r.flag()}
    r.flag()
    out["stage"] = r.one("B")
    r.when()
    out["targets"] = dict((r.text(), r.one("H")) for _ in range(r.one("B")))
    for _ in range(r.one("B")):
        r.take("HH")
    for _ in range(r.one("B")):
        r.take("HB")
    out["squads"] = {}
    for _ in range(r.one("H")):
        name, settings, scripted = r.text(), r.text(), r.flag()
        out["squads"][name] = dict(read_squad(r, scripted), settings=settings, scripted=scripted)
    r.check(pos)
    if r.pos != end:
        raise SaveError(msg("pc.save_rest"))
    return out


def read_factions(data):
    """{угруповання: стан} або None, якщо хоч одне не розібралося: половина війни показала б неправду."""
    out, r = {}, Reader(data)
    for _ in range(r.one("I")):
        size = r.one("H")
        obj = Reader(data, r.pos)
        end = r.pos + size
        r.pos = end
        r.skip(r.one("H"))
        obj.take("H")
        if obj.text() != "sim_faction":
            continue
        obj.text()
        body = data[obj.pos:end]
        name = FACTION_NAME.search(body.decode("latin-1"))
        state = None
        # Перед даними скрипта стоїть опис зони змінної довжини, тож початок показує контрольна довжина в самому кінці.
        length = struct.unpack_from("<H", data, end - 2)[0]
        try:
            state = read_faction(data, end - 2 - length, end) if name else None
        except (struct.error, ValueError, IndexError, SaveError, OverflowError):
            pass
        if state is None:
            return None
        out[name.group(1)] = state
    return out or None




def read_counters(data):
    """Лічильники скрипта гри. Вони стоять між назвою рівня й частиною провідників, яку видно за її контрольною довжиною."""
    found = []
    for start in re.finditer(rb"(?<=[\0-\x20])[a-z_0-9]{3,40}\0", data):
        r = Script(data, start.end())
        try:
            out = dict(zip(COUNTERS, r.take("HHHIIHII")))
            begin = r.pos
            r.text()
            r.flag()
            if r.text() != "nil":
                r.text()
                r.text()
            r.check(begin)
        except (struct.error, ValueError, IndexError, SaveError):
            continue
        found.append(out)
    return found[0] if len(found) == 1 else None


def read_save(path):
    with open(path, "rb") as f:
        blob = f.read()
    try:
        marker, version, size = struct.unpack_from("<iiI", blob)
        if marker != -1 or version != VERSION:
            raise SaveError(msg("pc.save_format"))
        chunks = split_chunks(lzo1x_decompress(blob[12:], size))
        result = read_objects(chunks[CHUNK_OBJECTS], after_name="", counters=read_counters)
        result.update(read_registry(chunks[CHUNK_REGISTRY]))
        result["war"] = read_factions(chunks[CHUNK_OBJECTS])
        result["time"] = struct.unpack_from("<Q", chunks[CHUNK_TIME])[0]
        result["game_time"] = moment(result["time"]).strftime("%d.%m.%Y %H:%M")
    except (struct.error, IndexError, KeyError, ValueError, OverflowError) as error:
        raise SaveError(msg("pc.save_broken", error)) from error
    return result
