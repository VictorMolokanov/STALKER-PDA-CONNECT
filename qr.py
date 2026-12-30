"""QR-код для адреси PDA: версія 3 (29x29), рівень L, до 53 байтів."""

from texts import msg
SIZE, DATA, CHECK = 29, 55, 15


def _codewords(text):
    raw = text.encode("utf-8")
    if len(raw) > DATA - 2:
        raise ValueError(msg("pc.qr_long"))
    bits = "0100" + format(len(raw), "08b") + "".join(format(b, "08b") for b in raw) + "0000"
    data = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    while len(data) < DATA:
        data += [0xEC, 0x11]
    data = data[:DATA]

    exp, log, value = [0] * 512, [0] * 256, 1
    for i in range(255):
        exp[i] = exp[i + 255] = value
        log[value] = i
        value = value << 1 ^ (0x11D if value & 0x80 else 0)
    generator = [1]
    for i in range(CHECK):
        generator = [(a and exp[log[a] + i]) ^ b for a, b in zip([0] + generator, generator + [0])]
    rest = data + [0] * CHECK
    for i in range(DATA):
        if rest[i]:
            for j, g in enumerate(generator):
                rest[i + j] ^= exp[log[rest[i]] + log[g]] if j else 0
    return data + rest[DATA:]


def matrix(text, mask=None):
    """Рядки з True для чорних клітинок. Без mask обирає найкращу маску."""
    if mask is None:
        return min((matrix(text, m) for m in range(8)), key=_penalty)
    grid = [[None] * SIZE for _ in range(SIZE)]

    def square(row, col, radius, dark):
        for r in range(max(0, row - radius), min(SIZE, row + radius + 1)):
            for c in range(max(0, col - radius), min(SIZE, col + radius + 1)):
                grid[r][c] = max(abs(r - row), abs(c - col)) in dark

    for row, col in ((3, 3), (3, SIZE - 4), (SIZE - 4, 3)):
        square(row, col, 4, (0, 1, 3))
    square(22, 22, 2, (0, 2))
    for i in range(8, SIZE - 8):
        grid[6][i] = grid[i][6] = i % 2 == 0
    # службові біти: рівень L (01) і номер маски
    info = rest = (1 << 3 | mask) << 10
    for i in range(4, -1, -1):
        if rest >> (i + 10) & 1:
            rest ^= 0x537 << i
    info = (info | rest) ^ 0x5412
    for i in range(15):
        bit = bool(info >> i & 1)
        grid[i if i < 6 else i + 1 if i < 8 else SIZE - 15 + i][8] = bit
        grid[8][SIZE - 1 - i if i < 8 else 15 - i if i < 9 else 14 - i] = bit
    grid[SIZE - 8][8] = True

    rules = (lambda r, c: (r + c) % 2, lambda r, c: r % 2, lambda r, c: c % 3, lambda r, c: (r + c) % 3,
             lambda r, c: (r // 2 + c // 3) % 2, lambda r, c: r * c % 2 + r * c % 3,
             lambda r, c: (r * c % 2 + r * c % 3) % 2, lambda r, c: ((r + c) % 2 + r * c % 3) % 2)
    bits = "".join(format(b, "08b") for b in _codewords(text)) + "0" * 7
    index, up = 0, True
    for right in (28, 26, 24, 22, 20, 18, 16, 14, 12, 10, 8, 5, 3, 1):
        for row in (range(SIZE - 1, -1, -1) if up else range(SIZE)):
            for col in (right, right - 1):
                if grid[row][col] is None:
                    grid[row][col] = (bits[index] == "1") != (rules[mask](row, col) == 0)
                    index += 1
        up = not up
    return grid


def _penalty(grid):
    score = 0
    for lines in (grid, list(zip(*grid))):
        for line in lines:
            text = "".join("1" if cell else "0" for cell in line)
            for run in text.replace("01", "0 1").replace("10", "1 0").split():
                score += len(run) - 2 if len(run) >= 5 else 0
            for i in range(SIZE - 10):
                score += 40 * (text[i:i + 11] in ("10111010000", "00001011101"))
    for r in range(SIZE - 1):
        for c in range(SIZE - 1):
            score += 3 * (len({grid[r][c], grid[r][c + 1], grid[r + 1][c], grid[r + 1][c + 1]}) == 1)
    dark = sum(map(sum, grid)) * 100 / SIZE ** 2
    return score + int(abs(dark - 50) / 5) * 10
