"""Налаштування ігор на рушії IX-Ray: ltx та XML разом із доповненнями.

Доповнення не переписує чужий файл, а кладе поруч свій: «mod_<файл>_<назва>.ltx» або «.xml». Тут описано, як
рушій їх складає. Правила взято з документації рушія й перевірено на файлах гри, код написано наново.
"""
import fnmatch
import re

from game_files import codec
from pda_ui import child, clean, parse_xml, walk

SECTION = re.compile(r"^(!!|!|@)?\[([^\]]*)\]\s*:?\s*(.*)$")
INCLUDE = re.compile(r'^\s*#include\s+"([^"]+)"')
REMOVED = object()


def decode(data, codec="cp1251"):
    """Тексти доповнень бувають в UTF-8 і в cp1251, заголовкам XML вірити не можна."""
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode(codec, "replace")


def words(text):
    return [part.strip() for part in text.split(",") if part.strip()]


class Configs:
    def __init__(self, files, folder="configs/"):
        self.files, self.folder = files, folder
        self.known = {}
        self.folders = {}
        for name in files.index:
            place, _, short = name.rpartition("/")
            self.folders.setdefault(place + "/", []).append(short)

    def exists(self, name):
        return self.files.exists(self.folder + name)

    def text(self, name):
        return decode(self.files.read(self.folder + name), codec(self.folder + name))

    def listed(self, folder, pattern):
        """Файли теки за маскою, за абеткою."""
        return [folder + n for n in sorted(self.folders.get(self.folder + folder, [])) if fnmatch.fnmatchcase(n, pattern)]

    def patches(self, name):
        """Файли доповнень, що змінюють цей."""
        folder, _, short = name.rpartition("/")
        base, _, kind = short.rpartition(".")
        return self.listed(folder + "/" if folder else "", "mod_%s_*.%s" % (base.replace("[", "[[]"), kind))

    # LTX

    def lines(self, name, depth=0):
        folder = name.rpartition("/")[0]
        for line in self.text(name).splitlines():
            found = INCLUDE.match(line)
            if not found:
                yield line.split(";")[0].strip()
                continue
            path = found.group(1).replace("\\", "/").lower()
            path = folder + "/" + path if folder else path
            place, _, short = path.rpartition("/")
            for file in self.listed(place + "/" if place else "", short) if "*" in short else [path]:
                if depth < 12 and self.exists(file):
                    yield from self.lines(file, depth + 1)

    def ltx(self, name):
        """{розділ: {ключ: значення}} зі змінами доповнень і вже розгорнутим успадкуванням."""
        if name in self.known:
            return self.known[name]
        own, parents = {}, {}
        for number, file in enumerate([name] + self.patches(name)):
            self._apply(self.lines(file), own, parents, bool(number))
        done = {}

        def full(section, chain=()):
            if section not in done:
                out = {}
                for base in parents.get(section, ()):
                    if base in own and base not in chain:
                        out.update(full(base, chain + (section,)))
                for key, value in own[section].items():
                    if value is REMOVED:
                        out.pop(key, None)
                    else:
                        out[key] = value
                if chain:
                    return out
                done[section] = out
            return done[section]

        self.known[name] = {section: full(section) for section in own}
        return self.known[name]

    @staticmethod
    def _apply(lines, own, parents, patch):
        section = None
        for line in lines:
            head = SECTION.match(line)
            if head:
                mark, title, bases = head.groups()
                title = title.strip().lower()
                if mark == "!!":
                    own.pop(title, None)
                    parents.pop(title, None)
                    section = None
                    continue
                section = own.setdefault(title, {})
                line_up = parents.setdefault(title, [])
                for base in words(bases.lower()):
                    if base.startswith("!"):
                        if base[1:] in line_up:
                            line_up.remove(base[1:])
                    elif base not in line_up:
                        line_up.append(base)
            elif line and section is not None:
                key, equal, value = line.partition("=")
                key, value = key.strip().lower(), value.strip().strip('"')
                if patch and key[:1] == "!" and not equal:
                    section[key[1:].strip()] = REMOVED
                elif patch and key[:1] in "<>" and equal:
                    name = key[1:].strip()
                    now = words(section.get(name, "") if section.get(name) is not REMOVED else "")
                    items = words(value)
                    now = [w for w in now if w not in items] if key[0] == "<" else now + [w for w in items if w not in now]
                    section[name] = ", ".join(now)
                else:
                    section[key] = value

    # XML

    def xml(self, name):
        """Дерево XML зі вставками та змінами доповнень."""
        tree = parse_xml(self._whole(name))
        for file in self.patches(name):
            change = parse_xml(self._whole(file))
            if tree["c"] and change["c"]:
                merge(tree["c"][0], change["c"][0])
        return tree

    def _whole(self, name, depth=0):
        def include(found):
            path = found.group(1).replace("\\", "/").lower()
            return self._whole(path, depth + 1) if depth < 5 and self.exists(path) else ""
        # У Чистому небі одна вставка лишилася без лапок у кінці, гра її все одно читає.
        return re.sub(r'#include\s+"([^"\r\n]+)"?', include, self.text(name))

    # Тексти

    def strings(self, language):
        """{ключ малими літерами: текст} однієї мови. Пізніший файл перекриває раніший."""
        out = {}
        for name in self.listed("text/%s/" % language, "*.xml"):
            if name.rpartition("/")[2].startswith("mod_"):
                continue
            for node in walk(self.xml(name)):
                if node["t"] == "string" and "id" in node["a"]:
                    text = child(node, "text")
                    if text:
                        out[node["a"]["id"].strip().lower()] = clean(text["x"])
        return out


def merge(base, change):
    """Накладає зміну на елемент: спільне шукаємо за назвою та id."""
    for new in change["c"]:
        attributes = dict(new["a"])
        mode = attributes.pop("override", "")
        place = next((i for i, old in enumerate(base["c"])
                      if old["t"] == new["t"] and ("id" not in attributes or old["a"].get("id") == attributes["id"])), None)
        fresh = dict(new, a=attributes)
        if place is None or mode == "add":
            if mode != "remove":
                base["c"].append(fresh)
        elif mode == "remove":
            del base["c"][place]
        elif mode == "replace":
            base["c"][place] = fresh
        else:
            old = base["c"][place]
            old["a"].update(attributes)
            if new["x"].strip():
                old["x"] = new["x"]
            merge(old, new)
