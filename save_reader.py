"""Читає збереження оригінальної S.T.A.L.K.E.R.: Тінь Чорнобиля (.sav).

Файл гри лише читається. Перевірено на збереженнях версії 1.0006.
"""
import struct
from datetime import datetime, timedelta
from texts import msg

CHUNK_TIME = 5
CHUNK_OBJECTS = 2
NO_PARENT = 0xFFFF
ACTOR_ID = 0


class SaveError(Exception):
    """Файл не є збереженням ТЧ або записаний ще не до кінця."""


def lzo1x_decompress(src, size):
    """Розпаковує потік LZO1X (без заголовка) у size байтів."""
    out = bytearray()
    pos = 0
    state = 0  # скільки літералів скопійовано перед цим; 4 означає «довга серія»

    def extended(base):
        nonlocal pos
        length = base
        while src[pos] == 0:
            length += 255
            pos += 1
        length += src[pos]
        pos += 1
        return length

    if src[0] > 17:
        count = src[0] - 17
        out += src[1:1 + count]
        pos = 1 + count
        state = min(count, 4)

    while True:
        op = src[pos]
        pos += 1
        if op < 16 and state == 0:
            count = (op or extended(15)) + 3
            out += src[pos:pos + count]
            pos += count
            state = 4
            continue
        if op < 16:
            distance = (src[pos] << 2) + (op >> 2) + (2049 if state == 4 else 1)
            length = 3 if state == 4 else 2
            pos += 1
            trailing = op & 3
        elif op < 64:
            if op < 32:
                length = (op & 7 or extended(7)) + 2
                base = 16384 + ((op & 8) << 11)
            else:
                length = (op & 31 or extended(31)) + 2
                base = 1
            word = src[pos] | src[pos + 1] << 8
            pos += 2
            distance = base + (word >> 2)
            if op < 32 and distance == 16384:
                break
            trailing = word & 3
        else:
            if op < 128:
                length = 3 + (op >> 5 & 1)
            else:
                length = 5 + (op >> 5 & 3)
            distance = (src[pos] << 3) + (op >> 2 & 7) + 1
            pos += 1
            trailing = op & 3

        start = len(out) - distance
        if start < 0 or len(out) + length > size:
            raise SaveError(msg("pc.save_packed"))
        if distance >= length:
            out += out[start:start + length]
        else:
            pattern = bytes(out[start:])
            out += (pattern * (length // distance + 1))[:length]
        out += src[pos:pos + trailing]
        pos += trailing
        state = trailing

    if len(out) != size:
        raise SaveError(msg("pc.save_size"))
    return bytes(out)


class Reader:
    def __init__(self, data, pos=0):
        self.data = data
        self.pos = pos

    def take(self, fmt):
        values = struct.unpack_from("<" + fmt, self.data, self.pos)
        self.pos += struct.calcsize("<" + fmt)
        return values

    def one(self, fmt):
        return self.take(fmt)[0]

    def skip(self, count):
        self.pos += count

    def text(self):
        end = self.data.index(b"\0", self.pos)
        value = self.data[self.pos:end].decode("cp1251", "replace")
        self.pos = end + 1
        return value


def split_chunks(raw):
    chunks = {}
    pos = 0
    while pos < len(raw):
        number, size = struct.unpack_from("<II", raw, pos)
        chunks[number] = raw[pos + 8:pos + 8 + size]
        pos += 8 + size
    return chunks


def read_actor_state(r):
    graph = r.take("HfIII")[0]  # точка графа, відстань, керування, вузол, прапорці
    r.text()              # власний ini
    r.take("II")          # story id
    r.text()              # модель
    r.take("4B")          # прапорці моделі, команда, загін, група
    health = r.one("f")
    for _ in range(2):    # динамічні обмежувачі
        r.take("%dH" % r.one("I"))
    r.take("HQ")          # хто вбив і коли
    money = r.one("I")
    r.text()              # особливий персонаж
    r.take("I")           # прапорці торгівця
    r.text()              # профіль
    community, rank, reputation = r.take("iii")
    return {
        "health": round(max(0.0, min(1.0, health)) * 100),
        "money": money,
        "rank": rank,
        "reputation": reputation,
        "faction": community,
        "name": r.text(),
        "graph": graph,
    }


def read_objects(data):
    r = Reader(data)
    actor = None
    items = {}
    for _ in range(r.one("I")):
        size = r.one("H")
        obj = Reader(data, r.pos)
        r.pos += size
        r.skip(r.one("H"))  # пакет оновлення тут не потрібен

        obj.take("H")
        section = obj.text()
        obj.text()
        obj.take("BB")
        x, y, z = obj.take("fff")
        obj.take("fff")
        _respawn, object_id, parent = obj.take("HHH")
        if parent == ACTOR_ID:
            items[section] = items.get(section, 0) + 1
        elif object_id == ACTOR_ID and parent == NO_PARENT and section == "actor":
            obj.take("HHHH")
            obj.skip(obj.one("H"))
            obj.take("HH")
            actor = read_actor_state(obj)
            actor["position"] = [round(x, 1), round(y, 1), round(z, 1)]
    if actor is None:
        raise SaveError(msg("pc.save_no_player"))
    actor["items"] = [{"id": k, "count": n} for k, n in sorted(items.items())]
    return actor


def read_save(path):
    with open(path, "rb") as f:
        blob = f.read()
    try:
        marker, version, size = struct.unpack_from("<iiI", blob)
        if marker != -1 or version != 3:
            raise SaveError(msg("pc.save_format"))
        chunks = split_chunks(lzo1x_decompress(blob[12:], size))
        result = read_objects(chunks[CHUNK_OBJECTS])
        milliseconds = struct.unpack_from("<Q", chunks[CHUNK_TIME])[0]
        moment = datetime(1, 1, 1) + timedelta(milliseconds=milliseconds)
    except (struct.error, IndexError, KeyError, ValueError, OverflowError) as error:
        raise SaveError(msg("pc.save_broken", error)) from error
    result["game_time"] = moment.strftime("%d.%m.%Y %H:%M")
    return result
