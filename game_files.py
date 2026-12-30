"""Читає файли гри з архівів (лише читання).

Таблиця файлів в архіві стиснена LZHUF, у ТЧ ще й зашифрована перестановкою
байтів, самі файли стиснені LZO1X. Пізніший архів перекриває раніший, а
розпакована тека gamedata має пріоритет, якщо її вмикає fsgame.ltx.
Рушій IX-Ray кладе зверху ще теку доповнень: кожне доповнення з файлом
addon.init це власна gamedata, їхній порядок абетковий.
"""
import os
import re
import struct
from pathlib import Path

from save_reader import lzo1x_decompress
from texts import msg

# Західні й центральноєвропейські тексти гра зберігає у своєму кодуванні й малює своїми аркушами літер.
CENTRAL, WEST = ("cp1250", "_cent"), ("cp1252", "_west")
SCRIPTS = dict({x: CENTRAL for x in ("pol", "cze", "cz", "hg")}, **{x: WEST for x in ("fra", "ger", "spa", "esp", "ita")})
CYRILLIC = ("cp1251", "")
ENOUGH = 0.5  # мову показуємо, якщо в ній хоча б стільки текстів від найповнішої

TABLE_CHUNK = 1
COMPRESSED = 0x80000000
# (зерно перестановки, множник перестановок, зерно потоку): світове й російське видання
CIPHERS = [(0x5BBC4B, 4, 0x16EB2EB), (0x1329436, 8, 0x131A9D3), None]  # None: без шифру
ADDON_MARK = "addon.init"


def step(seed):
    return (seed * 0x8088405 + 1) & 0xFFFFFFFF


def decrypt(data, cipher):
    seed, rounds, stream = cipher
    box = list(range(256))
    for _ in range(rounds * 256):
        seed = step(seed)
        a = seed >> 24
        while True:
            seed = step(seed)
            b = seed >> 24
            if a != b:
                break
        box[a], box[b] = box[b], box[a]
    back = [0] * 256
    for i, value in enumerate(box):
        back[value] = i
    out = bytearray(len(data))
    for i, value in enumerate(data):
        stream = step(stream)
        out[i] = back[value ^ (stream >> 24)]
    return bytes(out)


def lzhuf_decompress(src):
    """LZSS з адаптивним кодом Гаффмана (класичний LZHUF, вікно 4096)."""
    window, longest, threshold, max_freq = 4096, 60, 2, 0x4000
    chars = 256 - threshold + longest
    table = chars * 2 - 1
    root = table - 1
    high, extra = [], []
    code = 0
    for bits, count in ((3, 1), (4, 3), (5, 8), (6, 12), (7, 24), (8, 16)):
        for _ in range(count):
            high += [code] * (1 << (8 - bits))
            extra += [bits - 2] * (1 << (8 - bits))
            code += 1

    freq = [1] * chars + [0] * (table - chars) + [0xFFFF]
    son = [i + table for i in range(chars)] + [0] * (table - chars)
    parent = [0] * (table + chars)
    for i in range(chars):
        parent[i + table] = i
    for j in range(chars, table):
        i = (j - chars) * 2
        freq[j] = freq[i] + freq[i + 1]
        son[j] = i
        parent[i] = parent[i + 1] = j

    def rebuild():
        leaves = [((freq[i] + 1) // 2, son[i]) for i in range(table) if son[i] >= table]
        freq[:chars] = [f for f, _ in leaves]
        son[:chars] = [s for _, s in leaves]
        for j in range(chars, table):
            i = (j - chars) * 2
            f = freq[i] + freq[i + 1]
            k = j
            while f < freq[k - 1]:
                k -= 1
            freq[k + 1:j + 1] = freq[k:j]
            son[k + 1:j + 1] = son[k:j]
            freq[k] = f
            son[k] = i
        for i in range(table):
            k = son[i]
            parent[k] = i
            if k < table:
                parent[k + 1] = i

    def update(symbol):
        if freq[root] == max_freq:
            rebuild()
        c = parent[symbol + table]
        while True:
            freq[c] += 1
            k = freq[c]
            other = c + 1
            if k > freq[other]:
                while k > freq[other + 1]:
                    other += 1
                freq[c], freq[other] = freq[other], k
                i, j = son[c], son[other]
                parent[i] = other
                if i < table:
                    parent[i + 1] = other
                parent[j] = c
                if j < table:
                    parent[j + 1] = c
                son[other], son[c] = i, j
                c = other
            if c == root:
                break
            c = parent[c]

    size = struct.unpack_from("<I", src)[0]
    if size > 64 << 20:
        raise ValueError(msg("pc.table_bad"))
    total = (len(src) + 4) * 8
    data = src[4:] + b"\0" * 8
    pos = 0
    ring = bytearray(b" " * window)
    r = window - longest
    out = bytearray()
    while len(out) < size:
        if pos > total:
            raise ValueError(msg("pc.table_cut"))
        c = son[root]
        while c < table:
            c = son[c + (data[pos >> 3] >> (7 - (pos & 7)) & 1)]
            pos += 1
        c -= table
        update(c)
        if c < 256:
            out.append(c)
            ring[r] = c
            r = (r + 1) & (window - 1)
            continue
        at = pos >> 3
        i = (data[at] << 8 | data[at + 1]) >> (8 - (pos & 7)) & 0xFF
        pos += 8
        upper = high[i] << 6
        for _ in range(extra[i]):
            i = i << 1 | (data[pos >> 3] >> (7 - (pos & 7)) & 1)
            pos += 1
        start = r - (upper | (i & 63)) - 1
        for k in range(c - 255 + threshold):
            value = ring[(start + k) & (window - 1)]
            out.append(value)
            ring[r] = value
            r = (r + 1) & (window - 1)
    return bytes(out[:size])


def read_table(path):
    """Повертає {назва: (розмір, стиснений розмір, зміщення)} одного архіву."""
    with open(path, "rb") as f:
        while True:
            header = f.read(8)
            if len(header) < 8:
                raise ValueError(msg("pc.no_table", path.name))
            number, size = struct.unpack("<II", header)
            if number & ~COMPRESSED == TABLE_CHUNK:
                raw = f.read(size)
                if len(raw) < size:  # архів обірвано
                    raise ValueError(msg("pc.no_table", path.name))
                break
            f.seek(size, 1)
    if not number & COMPRESSED:
        return parse_table(raw)
    for cipher in CIPHERS:
        try:
            return parse_table(lzhuf_decompress(decrypt(raw, cipher) if cipher else raw))
        except (ValueError, IndexError, struct.error):
            continue
    raise ValueError(msg("pc.unknown_cipher", path.name))


def parse_table(raw):
    files = {}
    pos = 0
    while pos < len(raw):
        length, real, packed, _crc = struct.unpack_from("<HIII", raw, pos)
        end = pos + 2 + length
        name = raw[pos + 14:end - 4].decode("cp1251").lower().replace("\\", "/")
        offset = struct.unpack_from("<I", raw, end - 4)[0]
        if real:
            files[name] = (real, packed, offset)
        pos = end
    return files


def codec(name):
    """Кодування тексту гри: його визначає мова, у теці якої лежить файл."""
    parts = name.lower().replace("\\", "/").split("/")
    return SCRIPTS.get(parts[2], CYRILLIC)[0] if len(parts) > 3 and parts[1] == "text" else "cp1251"


def languages(files, folder):
    """{мова: розмір її текстів} за теками, що справді є у файлах гри. Майже порожні не рахуються: у них лише залишки."""
    size = {}
    names = [(name, entry[1] if len(entry) > 1 else os.stat(entry[0]).st_size) for name, entry in files.index.items() if name.startswith(folder)]
    if files.loose is not None:
        names += [(name, os.stat(path).st_size) for name, path in loose_files(files.loose) if name.startswith(folder)]
    for name, weight in names:
        if name.endswith(".xml") and name.count("/") == 3:
            language = name.split("/")[2]
            size[language] = size.get(language, 0) + weight
    return {language: weight for language, weight in size.items() if weight >= ENOUGH * max(size.values())}


def loose_files(root):
    """Файли розпакованої теки: (назва малими літерами, шлях). Посилання назовні пропускаємо."""
    root = os.path.realpath(root)
    for folder, folders, names in os.walk(root):
        folders.sort()
        for name in sorted(names):
            path = os.path.join(folder, name)
            if os.path.islink(path) and not os.path.realpath(path).startswith(root + os.sep):
                continue
            yield os.path.relpath(path, root).replace(os.sep, "/").lower(), path


def addon_folders(folder):
    """Увімкнені доповнення в тому порядку, у якому їх підключає рушій."""
    try:
        found = [p for p in Path(folder).iterdir() if (p / ADDON_MARK).is_file()]
    except OSError:
        return []
    return sorted(found, key=lambda p: p.name)


class GameFiles:
    """Файли гри за назвою відносно gamedata, наприклад config/ui/pda.xml.

    layers: шари поверх архівів, як їх описує профіль: loose, addons і platform."""

    def __init__(self, game_dir, archives, layers=None):
        self.index = {}
        self.loose = None
        self.addons = []
        if layers:
            self._stack(Path(game_dir), archives, layers)
            return
        config = Path(game_dir) / "fsgame.ltx"
        if config.is_file():
            for line in config.read_text("cp1251", "replace").splitlines():
                if re.match(r"\s*\$game_data\$\s*=\s*true", line):
                    self.loose = Path(game_dir) / "gamedata"
        for path in archives:
            for name, entry in read_table(path).items():
                self.index[name] = (path,) + entry

    def _stack(self, game_dir, archives, layers):
        for path in archives:
            for name, entry in read_table(path).items():
                self.index[name] = (path,) + entry
        folders = [game_dir / layers["loose"]] if layers.get("loose") else []
        if layers.get("addons"):
            self.addons = addon_folders(game_dir / layers["addons"])
            for folder in self.addons:
                folders += [folder] + ([folder / layers["platform"]] if layers.get("platform") else [])
        for folder in folders:
            for name, path in loose_files(folder):
                self.index[name] = (path,)

    def _loose_path(self, name):
        if self.loose is None:
            return None
        path = self.loose
        for part in name.split("/"):  # на Linux регістр літер має значення
            try:
                path = next(p for p in path.iterdir() if p.name.lower() == part)
            except (StopIteration, OSError):
                return None
        # посилання з теки мода не має виводити за її межі
        return path if self.loose.resolve() in path.resolve().parents else None

    def exists(self, name):
        name = name.lower().replace("\\", "/")
        return name in self.index or self._loose_path(name) is not None

    def read(self, name):
        name = name.lower().replace("\\", "/")
        loose = self._loose_path(name)
        if loose is not None:
            return loose.read_bytes()
        if len(self.index[name]) == 1:
            return Path(self.index[name][0]).read_bytes()
        path, real, packed, offset = self.index[name]
        with open(path, "rb") as f:
            f.seek(offset)
            data = f.read(packed)
        return data if real == packed else lzo1x_decompress(data, real)
