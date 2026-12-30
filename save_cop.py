"""Читає збереження оригінального Поклику Прип'яті (.scop), лише для читання.

Будову розібрано на власних збереженнях версії 1.6.02: перевірка в тому, що кожен реєстр розбирається до останнього байта.
"""
import math
import re
import struct
from datetime import datetime, timedelta

from save_reader import (ACTOR_ID, CHUNK_OBJECTS, CHUNK_TIME, NO_PARENT, Reader, SaveError, lzo1x_decompress,
                         read_actor_state, split_chunks)
from texts import msg

VERSION = 6
CHUNK_REGISTRY = 9
NOBODY = 0xFFFF
EPOCH = datetime(1, 1, 1)
STATES = ("failed", "active", "done")
WORD = re.compile(r"[\w.\-]*", re.A)


def moment(milliseconds):
    return EPOCH + timedelta(milliseconds=milliseconds)


def read_registry(data):
    """Те, що гра пам'ятає про гравця: події, новини, мітки карти й завдання."""
    r = Reader(data)

    def many(one):
        return [one() for _ in range(r.one("I"))]

    def owners(one):
        return {r.one("H"): many(one) for _ in range(r.one("I"))}

    infos = owners(r.text)
    for _ in range(r.one("I")):  # ставлення одне до одного: особисте й угруповань
        r.one("H")
        many(lambda: r.take("Hi"))
        many(lambda: r.take("ii"))
    news = owners(lambda: {"talk": r.one("I") == 1, "title": r.text(), "text": r.text(), "time": r.one("Q"), "icon": r.text()})
    many(lambda: (r.text(), r.one("i")))  # уже видані персонажі

    def mark():
        number, kind = r.one("H"), r.text()
        r.one("B")
        hint, flags, task = r.text(), r.one("I"), r.text()
        return {"object": number, "type": kind, "hint": hint, "pointer": bool(flags & 0x10), "task": task}

    def task():
        name = r.text()
        state, kind, received, finished, _limit, _timer = r.take("IIQQQQ")
        title, text = r.text(), r.text()
        for _ in range(4):
            many(r.text)
        icon, hint, spot = r.text(), r.text(), r.text()
        number, order = r.take("HI")
        return {"id": name, "state": STATES[state], "story": kind == 0, "received": received, "finished": finished, "title": title,
                "text": text, "icon": icon, "hint": hint, "spot": spot, "object": number, "order": order}

    marks, tasks, active = owners(mark), owners(task), r.text()
    if r.pos != len(data) - 4 or r.one("I"):
        raise SaveError(msg("pc.save_registries"))
    return {"infos": infos.get(ACTOR_ID, []), "news": news.get(ACTOR_ID, []), "tasks": tasks.get(ACTOR_ID, []), "active": active,
            "marks": [m for group in marks.values() for m in group]}


def read_statistics(data):
    """Лічильники, які веде скрипт гри. Перед ними стоїть якийсь текст, а далі таблиці, які мають розібратися повністю."""
    found = []
    for start in re.finditer(rb"\0", data):
        r = Reader(data, start.end())
        try:
            out = dict(zip(("surges", "quests", "monsters", "stalkers", "secrets", "artefacts", "rank"), r.take("HHIIHHI")))
            out["monster"], out["weapon"] = r.text(), r.text()
            if max(v for v in out.values() if isinstance(v, int)) > 1000000 or not out["weapon"]:
                continue
            weapons = [(r.text(), r.one("f")) for _ in range(r.one("B"))]
            artefacts = [(r.text(), r.one("B")) for _ in range(r.one("B"))]
            r.take("%dI" % r.one("B"))
            spawned = r.one("B")
            r.take("%dH" % (2 * r.one("H")))
            secrets = [r.take("HBBB") for _ in range(r.one("H"))]
        except (struct.error, ValueError, IndexError, TypeError):
            continue
        names = [out["monster"], out["weapon"]] + [n for n, _v in weapons + artefacts]
        if (weapons and artefacts and secrets and spawned < 2 and all(WORD.fullmatch(n) for n in names) and all(math.isfinite(v) for _n, v in weapons)
                and all(v < 2 for _n, v in artefacts) and all(given < 2 and checked < 2 for _o, given, checked, _n in secrets)):
            found.append(out)
    return found[0] if len(found) == 1 else None


def human(data, pos, end, after_name="BB"):
    """У людей перед місцем стоять гроші, профіль і ранг. Повертає, де починається місце, або None, якщо це не людина.

    after_name це поля після імені: у Чистому небі їх ще немає."""
    r = Reader(data, pos)
    try:
        r.take("I")
        character = r.text()
        r.take("I")
        profile = r.text()
        r.take("3i")
        r.text()
        r.take(after_name)
    except (struct.error, ValueError):
        return None
    return r.pos if r.pos < end and profile and WORD.fullmatch(profile) and WORD.fullmatch(character) else None


def read_objects(data, after_name="BB", counters=read_statistics):
    """Гравець і де стоїть кожен об'єкт: {номер: (розділ, назва, [x, z], точка графа)}."""
    r = Reader(data)
    places, parents, items, dead, actor, own = {}, {}, {}, set(), None, b""
    for _ in range(r.one("I")):
        size = r.one("H")
        obj = Reader(data, r.pos)
        end = r.pos + size
        r.pos = end
        update = r.pos + 2
        r.skip(r.one("H"))
        obj.take("H")
        section, name = obj.text(), obj.text()
        obj.take("BB")
        x, y, z = obj.take("fff")
        obj.take("fff")
        _respawn, number, parent = obj.take("HHH")
        obj.take("5H")
        size = obj.one("H")
        script = obj.pos
        obj.skip(size)
        obj.take("HH")
        if obj.pos + 2 <= end:
            at = human(data, obj.pos, end, after_name)
            if at and struct.unpack_from("<Hf", data, update)[1] <= 0:
                dead.add(number)
            at = at or obj.pos
            places[number] = (section, name, [round(x, 1), round(z, 1)], struct.unpack_from("<H", data, at)[0])
        if parent != NO_PARENT:
            parents[number] = parent
        if parent == ACTOR_ID:
            items[section] = items.get(section, 0) + 1
        elif number == ACTOR_ID and section == "actor":
            actor, own = read_actor_state(obj), data[script:script + size]
            actor["position"] = [round(x, 1), round(y, 1), round(z, 1)]
    if actor is None:
        raise SaveError(msg("pc.save_no_player"))
    for number in parents:  # річ у чиїйсь сумці стоїть там, де її власник
        holder, steps = number, 0
        while holder in parents and steps < 5:
            holder, steps = parents[holder], steps + 1
        if number in places and holder in places:
            places[number] = places[number][:2] + places[holder][2:]
    actor["items"] = [{"id": k, "count": n} for k, n in sorted(items.items())]
    actor["statistics"] = counters(own)
    actor["places"], actor["dead"] = places, dead
    return actor


def read_save(path):
    with open(path, "rb") as f:
        blob = f.read()
    try:
        marker, version, size = struct.unpack_from("<iiI", blob)
        if marker != -1 or version != VERSION:
            raise SaveError(msg("pc.save_format"))
        chunks = split_chunks(lzo1x_decompress(blob[12:], size))
        result = read_objects(chunks[CHUNK_OBJECTS])
        result.update(read_registry(chunks[CHUNK_REGISTRY]))
        result["time"] = struct.unpack_from("<Q", chunks[CHUNK_TIME])[0]
        result["game_time"] = moment(result["time"]).strftime("%d.%m.%Y %H:%M")
    except (struct.error, IndexError, KeyError, ValueError, OverflowError) as error:
        raise SaveError(msg("pc.save_broken", error)) from error
    return result
