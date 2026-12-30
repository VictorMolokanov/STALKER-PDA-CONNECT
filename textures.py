"""Перетворює текстури гри (DDS) на PNG, цілком або прямокутником."""
import struct
import zlib
from texts import msg


class TextureError(Exception):
    """Формат текстури не підтримується."""


COARSE = bytes(min(255, (i + 4) // 8 * 8) for i in range(256))


def dds_size(data):
    if data[:4] != b"DDS ":
        raise TextureError(msg("pc.dds_not"))
    height, width = struct.unpack_from("<II", data, 12)
    return width, height


def _colors(block, pos, opaque):
    a, b = block[pos] | block[pos + 1] << 8, block[pos + 2] | block[pos + 3] << 8
    out = []
    for c in (a, b):
        red, green, blue = c >> 11, c >> 5 & 63, c & 31
        out.append((red << 3 | red >> 2, green << 2 | green >> 4, blue << 3 | blue >> 2))
    p, q = out
    if opaque or a > b:
        out.append(tuple((2 * i + j) // 3 for i, j in zip(p, q)))
        out.append(tuple((i + 2 * j) // 3 for i, j in zip(p, q)))
        return [bytes(c) + b"\xff" for c in out]
    out.append(tuple((i + j) // 2 for i, j in zip(p, q)))
    return [bytes(c) + b"\xff" for c in out] + [b"\0\0\0\0"]


def _alphas(first, second):
    if first > second:
        return [first, second] + [((7 - i) * first + i * second) // 7 for i in range(1, 7)]
    return [first, second] + [((5 - i) * first + i * second) // 5 for i in range(1, 5)] + [0, 255]


def _decode(data, x, y, w, h):
    """Повертає рядки RGBA прямокутника; розпаковує лише потрібні блоки."""
    width, height = dds_size(data)
    flags = struct.unpack_from("<I", data, 80)[0]
    if flags & 4 == 0:
        bits, red = struct.unpack_from("<II", data, 88)
        if bits == 8 and flags & 2:  # лише прозорість: так гра зберігає аркуші літер
            rows = []
            for start in range(128 + y * width + x, 128 + (y + h) * width + x, width):
                row = bytearray(b"\xff" * (w * 4))
                row[3::4] = data[start:start + w]
                rows.append(row)
            return rows
        if bits not in (24, 32):
            raise TextureError(msg("pc.dds_bits", bits))
        step = bits // 8
        rows = []
        for line in range(y, y + h):
            start = 128 + (line * width + x) * step
            part = data[start:start + w * step]
            row = bytearray(b"\xff" * (w * 4))
            order = (2, 1, 0) if red == 0xFF0000 else (0, 1, 2)
            for target, source in enumerate(order):
                row[target::4] = part[source::step]
            if step == 4 and flags & 1:
                row[3::4] = part[3::4]
            rows.append(row)
        return rows
    code = data[84:88]
    if code not in (b"DXT1", b"DXT3", b"DXT5"):
        raise TextureError(msg("pc.dds_format", "%r" % code))
    size = 8 if code == b"DXT1" else 16
    left, right = x // 4, (x + w + 3) // 4
    per_row = (width + 3) // 4
    rows = []
    for block_y in range(y // 4, (y + h + 3) // 4):
        lines = [bytearray(), bytearray(), bytearray(), bytearray()]
        pos = 128 + (block_y * per_row + left) * size
        for _ in range(left, right):
            block = data[pos:pos + size]
            pos += size
            c = size - 8
            colors = _colors(block, c, size == 16)
            if size == 16:
                if code == b"DXT5":
                    table = _alphas(block[0], block[1])
                    indexes = int.from_bytes(block[2:8], "little")
                else:
                    indexes = int.from_bytes(block[:8], "little")
            for i in range(4):
                bits = block[c + 4 + i]
                four = bytearray(colors[bits & 3] + colors[bits >> 2 & 3]
                                 + colors[bits >> 4 & 3] + colors[bits >> 6])
                if size == 16:
                    if code == b"DXT5":
                        part = indexes >> 12 * i
                        four[3], four[7] = table[part & 7], table[part >> 3 & 7]
                        four[11], four[15] = table[part >> 6 & 7], table[part >> 9 & 7]
                    else:
                        part = indexes >> 16 * i
                        four[3], four[7] = (part & 15) * 17, (part >> 4 & 15) * 17
                        four[11], four[15] = (part >> 8 & 15) * 17, (part >> 12 & 15) * 17
                lines[i] += four
        rows += lines
    top = y % 4
    skip = (x - left * 4) * 4
    return [row[skip:skip + w * 4] for row in rows[top:top + h]]


def dds_pixels(data):
    """Уся текстура: ширина, висота, рядки RGBA."""
    width, height = dds_size(data)
    return width, height, _decode(data, 0, 0, width, height)


def to_png(data, rect=None, coarse=False, tint=None):
    """coarse округлює кольори до 32 рівнів, як у самому DXT1: велика карта займає на третину менше.

    tint це колір, на який гра множить текстуру."""
    width, height = dds_size(data)
    x, y, w, h = rect or (0, 0, width, height)
    x, y = max(0, min(x, width - 1)), max(0, min(y, height - 1))
    w, h = max(1, min(w, width - x)), max(1, min(h, height - y))
    rows = _decode(data, x, y, w, h)
    kind = 6
    if all(row[3::4].count(255) == w for row in rows):
        kind = 2
        for i, row in enumerate(rows):
            slim = bytearray(w * 3)
            for c in range(3):
                slim[c::3] = row[c::4]
            rows[i] = slim
    for c, value in enumerate(tint or ()):
        table = bytes(i * value // 255 for i in range(256))
        for row in rows:
            row[c::3 if kind == 2 else 4] = row[c::3 if kind == 2 else 4].translate(table)
    if coarse:
        rows = [row.translate(COARSE) for row in rows]
    return _png(w, h, kind, rows)


def _png(w, h, kind, rows):
    raw = b"".join(b"\0" + bytes(row) for row in rows)

    def chunk(name, body):
        return struct.pack(">I", len(body)) + name + body + struct.pack(">I", zlib.crc32(name + body))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, kind, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def shrink(data, times):
    """Ціла текстура DXT1, зменшена в 2, 4 чи 8 разів. Рахує прямо з блоків 4 на 4, тому карта 8192 на 8192 не з'їдає пам'ять."""
    width, height = dds_size(data)
    if data[84:88] != b"DXT1" or times not in (2, 4, 8) or width % 8 or height % 8:
        raise TextureError(msg("pc.dds_shrink"))
    per_row, small = width // 4, []
    for block_y in range(height // 4):
        top, bottom = [], []
        blocks = struct.iter_unpack("<HHI", data[128 + block_y * per_row * 8:128 + (block_y + 1) * per_row * 8])
        for a, b, bits in blocks:
            # Кольори складаються одним числом: червоний, зелений і синій стоять на відстані 16 біт.
            p = ((a >> 11) * 255 // 31) << 32 | (a >> 5 & 63) * 255 // 63 << 16 | (a & 31) * 255 // 31
            q = ((b >> 11) * 255 // 31) << 32 | (b >> 5 & 63) * 255 // 63 << 16 | (b & 31) * 255 // 31
            table = (3 * p, 3 * q, 2 * p + q, p + 2 * q) if a > b else (2 * p, 2 * q, p + q, 0)
            part = 3 if a > b else 2
            if times == 2:
                for start, line in ((0, top), (16, bottom)):
                    piece = bits >> start
                    for shift in (0, 4):
                        total = (table[piece >> shift & 3] + table[piece >> shift + 2 & 3]
                                 + table[piece >> shift + 8 & 3] + table[piece >> shift + 10 & 3])
                        line.append((total, 4 * part))
            else:
                total = 0
                for shift in range(0, 32, 2):
                    total += table[bits >> shift & 3]
                top.append((total, 16 * part))
        # Рядок одразу стає байтами: мільйони кортежів з'їли б понад гігабайт.
        small += [bytes(c for v, n in line for c in ((v >> 32) // n, (v >> 16 & 0xFFFF) // n, (v & 0xFFFF) // n)) for line in (top, bottom) if line]
    rows = small
    if times == 8:
        rows = [bytes((up[i + c] + up[i + 3 + c] + down[i + c] + down[i + 3 + c]) // 4 for i in range(0, len(up), 6) for c in range(3))
                for up, down in zip(small[::2], small[1::2])]
    return _png(width // times, height // times, 2, rows)
