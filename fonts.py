"""Робить з растрових шрифтів гри шрифт TrueType для браузера.

Гра малює текст готовими картинками літер. Тут їхні краї обводяться контуром, тож на
екрані телефона літери мають ту саму форму, але не розпливаються.
"""
import re
import struct

from textures import dds_pixels

EM = 1024


def symbols(text):
    """Опис символів гри: висота рядка і {код літери: (x1, y1, x2, y2)}."""
    height, cells = 0, {}
    for line in text.splitlines():
        match = re.match(r"\s*(\w+)\s*=\s*([\d\s,]+)", line)
        if not match:
            continue
        numbers = [int(n) for n in re.findall(r"\d+", match.group(2))]
        if match.group(1).lower() == "height":
            height = numbers[0]
        elif match.group(1).isdigit() and len(numbers) == 4 and numbers[2] > numbers[0]:
            cells[int(match.group(1))] = tuple(numbers)
    return height, cells


def outline(alpha, w, h):
    """Замкнені контури літери (marching squares), заповнене лишається праворуч."""
    half = 95  # трохи нижче за середину, щоб тонкі риски дрібних літер не зникали

    def at(x, y):
        return alpha[y][x] if 0 <= x < w and 0 <= y < h else 0

    follow = {}
    for y in range(-1, h):
        for x in range(-1, w):
            a, b, c, d = at(x, y), at(x + 1, y), at(x + 1, y + 1), at(x, y + 1)
            kind = (a > half) | (b > half) << 1 | (c > half) << 2 | (d > half) << 3
            if kind in (0, 15):
                continue

            def cut(p, q):
                return (half - p) / (q - p)

            # Ключ це ребро сітки, спільне для сусідніх клітинок.
            top = lambda: ((x, y, 0), (x + cut(a, b), y))
            left = lambda: ((x, y, 1), (x, y + cut(a, d)))
            right = lambda: ((x + 1, y, 1), (x + 1, y + cut(b, c)))
            bottom = lambda: ((x, y + 1, 0), (x + cut(d, c), y + 1))
            solid = a + b + c + d > 4 * half
            for start, end in {
                1: [(left, top)], 2: [(top, right)], 4: [(right, bottom)], 8: [(bottom, left)],
                3: [(left, right)], 6: [(top, bottom)], 12: [(right, left)], 9: [(bottom, top)],
                14: [(top, left)], 13: [(right, top)], 11: [(bottom, right)], 7: [(left, bottom)],
                5: [(left, bottom), (right, top)] if solid else [(left, top), (right, bottom)],
                10: [(top, left), (bottom, right)] if solid else [(top, right), (bottom, left)],
            }[kind]:
                key, point = start()
                follow[key] = (end()[0], point)
    loops = []
    while follow:
        key = next(iter(follow))
        loop = []
        while key in follow:
            key, point = follow.pop(key)
            loop.append(point)
        if len(loop) > 2:
            loops.append(loop)
    return loops


def _simple(loop, slack=0.12):
    """Прибирає точки, що лежать майже на прямій між сусідами."""
    changed = True
    while changed and len(loop) > 3:
        changed = False
        out = []
        for i, point in enumerate(loop):
            before = out[-1] if out else loop[-1]
            after = loop[(i + 1) % len(loop)]
            dx, dy = after[0] - before[0], after[1] - before[1]
            length = (dx * dx + dy * dy) ** 0.5
            off = abs((point[0] - before[0]) * dy - (point[1] - before[1]) * dx) / length if length else 0
            if off < slack and not changed and len(loop) - 1 >= 3:
                changed = True
                out += loop[i + 1:]
                break
            out.append(point)
        loop = out
    return loop


def _glyph(loops):
    if not loops:
        return b""
    points = [p for loop in loops for p in loop]
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    ends, total = [], -1
    for loop in loops:
        total += len(loop)
        ends.append(total)
    out = struct.pack(">hhhhh", len(loops), min(xs), min(ys), max(xs), max(ys))
    out += struct.pack(">%dH" % len(ends), *ends) + b"\0\0" + b"\1" * len(points)
    for values in (xs, ys):
        last = 0
        for value in values:
            out += struct.pack(">h", value - last)
            last = value
    return out + b"\0" * (-len(out) % 4)


def _cmap(codes):
    """Таблиця символів у форматі 4; codes: {юнікод: номер гліфа}."""
    segments = [(code, code, (glyph - code) & 0xFFFF) for code, glyph in sorted(codes.items())]
    segments.append((0xFFFF, 0xFFFF, 1))
    count = len(segments)
    power = 1
    while power * 2 <= count:
        power *= 2
    body = struct.pack(">HHHH", count * 2, power * 2, power.bit_length() - 1, (count - power) * 2)
    body += b"".join(struct.pack(">H", s[1]) for s in segments) + b"\0\0"
    body += b"".join(struct.pack(">H", s[0]) for s in segments)
    body += b"".join(struct.pack(">H", s[2]) for s in segments) + b"\0\0" * count
    return struct.pack(">HHHHI", 0, 1, 3, 1, 12) + struct.pack(">HHH", 4, len(body) + 6, 0) + body


def build(name, sheet, sheet_text, metric_text=None, encoding="cp1251"):
    """TTF з аркуша літер. metric_text задає ширини, коли аркуш більший за той, на який розраховано PDA."""
    height, cells = symbols(sheet_text)
    metric_height, metric = symbols(metric_text or sheet_text)
    width_all, height_all, pixels = dds_pixels(sheet)
    alpha = [row[3::4] for row in pixels]
    # Низ літери «H» вважаємо базовою лінією.
    x1, y1, x2, y2 = cells[72]
    base = 1 + max(y - y1 for y in range(y1, y2) if max(alpha[y][x1:x2]) > 127)
    scale = EM / height
    glyphs, advances, codes = [b""], [EM // 2], {}
    for code, (x1, y1, x2, y2) in sorted(cells.items()):
        char = bytes([code]).decode(encoding, "ignore")
        if not char or code < 32 or x2 > width_all or y2 > height_all:
            continue
        m = metric.get(code, (0, 0, x2 - x1, height))
        advance = (m[2] - m[0]) * EM / metric_height
        across = advance / (x2 - x1)
        loops = []
        for loop in outline([alpha[y][x1:x2] for y in range(y1, y2)], x2 - x1, height):
            loops.append([(round((x + 0.5) * across), round((base - y - 0.5) * scale)) for x, y in _simple(loop)])
        codes[ord(char)] = len(glyphs)
        glyphs.append(_glyph(loops))
        advances.append(round(advance))
    ascent, descent = round(base * scale), EM - round(base * scale)
    offsets, data = [0], b""
    for glyph in glyphs:
        data += glyph
        offsets.append(len(data))
    count = len(glyphs)
    bounds = [struct.unpack(">hhhh", g[2:10]) for g in glyphs if g]
    box = (min(b[0] for b in bounds), min(b[1] for b in bounds), max(b[2] for b in bounds), max(b[3] for b in bounds))
    bearing = [struct.unpack(">h", g[2:4])[0] if g else 0 for g in glyphs]
    points = max(struct.unpack_from(">H", g, 10 + 2 * (struct.unpack(">h", g[:2])[0] - 1))[0] + 1 for g in glyphs if g)
    contours = max(struct.unpack(">h", g[:2])[0] for g in glyphs if g)
    texts = {1: name, 2: "Regular", 3: name, 4: name, 5: "Version 1.0", 6: name}
    records, strings = b"", b""
    for key, value in texts.items():
        value = value.encode("utf-16-be")
        records += struct.pack(">HHHHHH", 3, 1, 0x409, key, len(value), len(strings))
        strings += value
    chars = sorted(codes)
    tables = {
        b"OS/2": struct.pack(">HhHHHhhhhhhhhhhh10B4I4sHHHhhhHHII", 3, round(sum(advances) / count), 400, 5, 0,
                             650, 700, 0, 140, 650, 700, 0, 480, 50, 260, 0, *([0] * 10), 0x201, 0, 0, 0, b"PDA ",
                             0x40, chars[0], chars[-1], ascent, -descent, 0, ascent, descent, 5, 0)
                + struct.pack(">hhHHH", 500, 700, 0, 32, 1),
        b"cmap": _cmap(codes),
        b"glyf": data or b"\0",
        b"head": struct.pack(">IIIIHHQQhhhhHHhhh", 0x10000, 0x10000, 0, 0x5F0F3CF5, 3, EM, 0, 0, *box, 0, 8, 2, 1, 0),
        b"hhea": struct.pack(">IhhhHhhhhhhhhhhhH", 0x10000, ascent, -descent, 0, max(advances), 0, 0, box[2], 1, 0, 0,
                             0, 0, 0, 0, 0, count),
        b"hmtx": b"".join(struct.pack(">Hh", a, b) for a, b in zip(advances, bearing)),
        b"loca": struct.pack(">%dI" % len(offsets), *offsets),
        b"maxp": struct.pack(">IHHHHHHHHHHHHHH", 0x10000, count, points, contours, 0, 0, 2, 0, 0, 0, 0, 0, 0, 0, 0),
        b"name": struct.pack(">HHH", 0, len(texts), 6 + len(records)) + records + strings,
        b"post": struct.pack(">IIhhIIIII", 0x30000, 0, -100, 50, 0, 0, 0, 0, 0),
    }

    def total(body):
        body += b"\0" * (-len(body) % 4)
        return sum(struct.unpack(">%dI" % (len(body) // 4), body)) & 0xFFFFFFFF

    def pack(tables):
        number = len(tables)
        head = struct.pack(">IHHHH", 0x10000, number, 128, 3, number * 16 - 128)
        position = 12 + 16 * number
        body = b""
        for tag, table in sorted(tables.items()):
            head += struct.pack(">4sIII", tag, total(table), position + len(body), len(table))
            body += table + b"\0" * (-len(table) % 4)
        return head + body

    check = (0xB1B0AFBA - total(pack(tables))) & 0xFFFFFFFF
    tables[b"head"] = tables[b"head"][:8] + struct.pack(">I", check) + tables[b"head"][12:]
    return pack(tables)
