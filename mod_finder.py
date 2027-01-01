"""Автовизначення мода: за текою з'ясовує гру-основу, рушій, архіви, мови, карти, вікна PDA й наповнення.

Результат це звичайний профіль (лише дані) і перелік того, що знайдено, а чого ні. Код мода не виконується,
файли лише читаються. Чого не знайдено, того у профілі немає, тож PDA цього не покаже.
"""
import json
import os
import re
import struct
import sys
import tempfile
from pathlib import Path

import texts
from game_files import ENOUGH as LEFTOVERS, GameFiles, addon_folders, loose_files, read_table
from ixray import Configs, decode
from live_reader import module_hash
from pda_ui import child, clean, open_ui, walk
from profiles import ProfileError, load_profiles, steam_libraries
from texts import show, word

FOUND, BASE, NONE, ERROR = "found", "base", "none", "error"
STATES = {FOUND: "find.found", BASE: "find.base", NONE: "find.none", ERROR: "find.error"}
FAILURES = (ProfileError, KeyError, ValueError, OSError, IndexError, AttributeError, TypeError, StopIteration, struct.error)

BASES = {"soc": "xray-1.0", "clear-sky": "xray-1.5", "call-of-pripyat": "xray-1.6"}
# Рівні, за якими видно, що світ гри-основи лишився в моді.
WORLDS = {"soc": {"l01_escape", "l05_bar", "l12_stancia"}, "clear-sky": {"marsh", "escape", "stancia_2"}, "call-of-pripyat": {"zaton", "jupiter"}}
# Мова текстів гри, яку пробуємо першою для кожної мови програми.
SPOKEN = {"uk": "ukr", "en": "eng", "pl": "pol", "de": "ger", "fr": "fra", "es": "spa", "it": "ita", "cs": "cze", "hu": "hg"}
ENGINES = {"ix-ray": "IX-Ray", "xray-1.0": "X-Ray 1.0", "xray-1.5": "X-Ray 1.5", "xray-1.6": "X-Ray 1.6"}
ENGINE_EXE = re.compile(r"(xrengine|xr_3da|anomaly.*|stalker.*|ogsr.*)\.exe$", re.I)
ARCHIVE = re.compile(r"\.x?db\w{0,4}$", re.I)
DEEP = 2                 # на скільки тек углиб шукати гру, якщо вказано теку над нею
STASH = re.compile(r"\{[^{}]*\bx\s*=\s*-?\d[^{}]*\bz\s*=\s*-?\d[^{}]*\}|\{[^{}]*\bz\s*=\s*-?\d[^{}]*\bx\s*=\s*-?\d[^{}]*\}")

CONSTANT = re.compile(r'^\s*local\s+([A-Z][A-Z0-9_]*)\s*=\s*"([^"\n]*)"', re.M)
AXES = r"\s*(?:x\s*=\s*)?{0}\s*,\s*(?:y\s*=\s*)?{0}\s*,\s*(?:z\s*=\s*)?{0}".format(r"-?\d+(?:\.\d+)?")
PLACE = re.compile(r"^\s*local\s+([A-Z][A-Z0-9_]*)_POSITION\s*=\s*(?:vector\(\)\s*:\s*set\s*\(|\{)" + AXES, re.M)
HUNT = re.compile(r'\b\w+\s*=\s*\{[^{}]*\bkind\s*=\s*"(\w+)"[^{}]*\breward\s*=\s*\d+[^{}]*\}')
APPLICATION = re.compile(r'\bname_id\s*=\s*"(\w+)_name"\s*,\s*description_id\s*=')
BOOK_PARTS = {"articles": "find.p_articles", "orders": "find.p_orders", "people": "find.p_people", "stashes": "find.p_stashes", "places": "find.p_places",
              "anomalies": "find.p_anomalies", "hunts": "find.p_hunts", "statistics": "find.p_statistics", "applications": "find.p_applications", "tasks": "find.p_tasks"}


def language_name(code):
    return word("launcher.lang_" + code) if "launcher.lang_" + code in texts.known[texts.SPARE] else code


class NotMod(Exception):
    """Теку не можна використати; текст пояснює чому."""


class Report:
    """Що знайдено: рядки (частина, стан, пояснення, файл), готовий профіль або None."""

    def __init__(self, folder):
        self.folder, self.rows, self.profile = Path(folder), [], None
        self.base = self.engine = self.digest = None
        self.known = False           # чи це точна бібліотека гри, адреси якої перевірено
        self.languages, self.name = [], ""

    def add(self, part, state, text, file=""):
        self.rows.append((part, state, text, file))

    @property
    def usable(self):
        return self.profile is not None

    def text(self):
        """Звіт для копіювання: без шляхів цього комп'ютера й без імені користувача."""
        home, out = str(Path.home()), ["STALKER PDA", word("find.r_mod", self.name)]
        out += [word("find.r_base", self.base or "?", self.engine or "?"), word("find.r_library", self.digest or "?")]
        for part, state, text, file in self.rows:
            out.append("[%s] %s: %s%s" % (word(STATES[state]), part, text, " (%s)" % file if file else ""))
        body = "\n".join(out)
        for secret, instead in sorted(((str(self.folder), word("find.r_folder")), (str(self.folder.resolve()), word("find.r_folder")), (home, "~")), key=lambda s: -len(s[0])):
            body = body.replace(secret, instead)
        user = Path(home).name
        return re.sub(r"(?<![\w])%s(?![\w])" % re.escape(user), lambda _: word("find.r_user"), body) if len(user) > 2 else body

    def data(self):
        """Те саме для вікна лаунчера, яке запускає пошук окремим процесом."""
        return {"folder": str(self.folder), "name": self.name, "base": self.base, "engine": self.engine, "digest": self.digest, "known": self.known,
                "languages": self.languages, "rows": self.rows, "profile": self.profile, "text": self.text()}


# Тека

def game_config(folder):
    """{змінна: відносний шлях} з fsgame.ltx. Другий результат: чи вмикає він gamedata, третій: шляхи назовні."""
    raw, loose, outside = {}, False, []
    text = (Path(folder) / "fsgame.ltx").read_text("cp1251", "replace")
    for line in text.splitlines():
        found = re.match(r"\s*(\$\w+\$)\s*=\s*(.*)", line.split(";")[0])
        if not found:
            continue
        name, parts = found.group(1).lower(), [p.strip() for p in found.group(2).split("|")]
        if name == "$game_data$":
            loose = parts[0].lower() == "true"
        words = parts[2:] if len(parts) > 2 else parts[-1:]
        parent = words[0].lower() if words and words[0].startswith("$") else None
        tail = (words[1] if len(words) > 1 else "") if parent else (words[0] if words else "")
        raw[name] = (parent, tail.replace("\\", "/").strip("/ "))

    def full(name, depth=0):
        if name == "$fs_root$" or name not in raw or depth > 8:
            return ""
        parent, tail = raw[name]
        return "/".join(p for p in (full(parent, depth + 1) if parent else "", tail) if p)

    places = {}
    for name in raw:
        path = full(name)
        if ":" in path or path.startswith(("/", "~")) or ".." in path.split("/"):
            outside.append(name)
        else:
            places[name] = path
    return places, loose, outside


def binaries(folder):
    """[(бібліотека гри, програма)] у теках bin*. У деяких рушіїв бібліотеки немає, усе в одній програмі."""
    out = []
    for place in sorted((p for p in Path(folder).iterdir() if p.is_dir() and p.name.lower().startswith("bin")), key=lambda p: (p.name.lower() != "bin", p.name.lower())):
        files = sorted((p for p in place.iterdir() if p.is_file()), key=lambda p: p.name.lower())
        library = next((p for p in files if p.name.lower() == "xrgame.dll"), None)
        programs = sorted((p for p in files if ENGINE_EXE.match(p.name)), key=lambda p: not p.name.lower().startswith(("xrengine", "xr_3da")))
        if programs:
            out.append((library or programs[0], programs[0]))
    return sorted(out, key=lambda pair: pair[0] == pair[1])


def is_game(folder):
    try:
        return (Path(folder) / "fsgame.ltx").is_file() and bool(binaries(folder))
    except OSError:
        return False


def game_root(folder):
    """Тека, у якій лежить сама гра: вказана або вкладена в неї."""
    folder = Path(folder)
    if not folder.is_dir():
        raise NotMod(word("find.e_no_folder"))
    if is_game(folder):
        return folder
    level = [folder]
    for _ in range(DEEP):
        below = []
        for place in level:
            try:
                below += [p for p in sorted(place.iterdir()) if p.is_dir() and not p.is_symlink()]
            except OSError:
                continue
        found = [p for p in below if is_game(p)]
        if len(found) == 1:
            return found[0]
        if found:
            raise NotMod(word("find.e_many", ", ".join(p.name for p in found[:5])))
        level = below[:300]
    if folder.name.lower() == "gamedata" or any((folder / n).is_dir() for n in ("gamedata", "config", "configs")):
        raise NotMod(word("find.e_only_files"))
    try:
        empty = not any(folder.iterdir())
    except OSError as error:
        raise NotMod(word("find.e_unread", error.strerror)) from error
    raise NotMod(word("find.e_empty") if empty else word("find.e_foreign"))


def word_size(path):
    """32 або 64 біти, None якщо це не програма Windows."""
    with open(path, "rb") as f:
        head = f.read(64)
        if head[:2] != b"MZ" or len(head) < 64:
            return None
        f.seek(struct.unpack_from("<I", head, 60)[0])
        mark = f.read(6)
    return {0x14C: 32, 0x8664: 64}.get(struct.unpack_from("<H", mark, 4)[0]) if mark[:4] == b"PE\0\0" else None


# Визначення

class Finder:
    def __init__(self, folder, base=None, languages=None, profiles=None, step=lambda text: None):
        self.report = Report(folder)
        self.folder, self.wanted_base, self.wanted_languages = Path(folder), base, languages
        self.profiles = profiles or load_profiles()[0]
        self.step = step
        self.data = {}

    def run(self):
        report = self.report
        try:
            self.folder = report.folder = game_root(self.folder)
            report.name = self.guess_name()
            self.step(word("find.s_layout"))
            self.layout()
            self.step(word("find.s_archives"))
            self.stock()
            self.identify()
            self.step(word("find.s_pages"))
            self.texts()
            self.pages()
            self.step(word("find.s_fill"))
            self.fill()
            self.step(word("find.s_check"))
            self.check()
        except NotMod as error:
            report.add(word("find.p_folder"), ERROR, str(error))
        except Exception as error:  # чужі файли можуть зламатися будь-де
            report.add(word("find.p_check"), ERROR, self.explain(error))
        return report

    def explain(self, error):
        return word("find.e_key", error) if isinstance(error, KeyError) else str(error) or type(error).__name__

    def guess_name(self):
        parts = [p for p in self.folder.resolve().parts if p.lower() not in ("game", "bin", "stalker")]
        return re.sub(r"[_]+", " ", parts[-1]).strip()[:80] or "Mod"

    def short(self, path):
        # Теку могли вибрати через посилання, як ~/.steam/steam, а файли всередині вже мають справжній шлях.
        path, real = Path(path), self.folder.resolve()
        return path.relative_to(real if real in path.parents else self.folder).as_posix()

    # Крок 1: тека, програма, архіви

    def layout(self):
        report, folder = self.report, self.folder
        self.places, loose, outside = game_config(folder)
        report.add(word("find.p_game"), FOUND, folder.name, "fsgame.ltx")
        if outside:
            report.add(word("find.p_outside"), ERROR, word("find.outside", ", ".join(outside)), "fsgame.ltx")
        library, program = binaries(folder)[0]
        bits = word_size(library)
        if bits is None:
            raise NotMod(word("find.e_program", self.short(library)))
        self.library, self.program, self.bits = library, program, bits
        report.digest = module_hash(library)
        archives = [n for n in ("$arch_dir$", "$arch_dir_levels$", "$arch_dir_resources$", "$arch_dir_localization$", "$arch_dir_patches$") if n in self.places]
        more = [n for n in self.places if n.startswith("$arch_dir") and n not in archives + ["$arch_dir_addons$"]]
        patterns, count = [], 0
        for place in [self.places[n] for n in archives + sorted(more)] or [""]:
            for mask in ("*.db*", "*.xdb*"):
                pattern = place + "/" + mask if place else mask
                found = [p for p in folder.glob(pattern) if ARCHIVE.search(p.name)]
                if found and pattern not in patterns:
                    patterns.append(pattern)
                    count += len(found)
        self.data["archives"] = patterns
        report.add(word("find.p_archives"), FOUND if count else NONE, word("find.archives", count, ", ".join(patterns)) if count else word("find.no_archives"))
        layers, game_data = {}, self.places.get("$game_data$", "gamedata")
        modern = any(n.startswith("$arch_dir_") for n in self.places)  # новіші рушії беруть gamedata завжди, старий лише коли її ввімкнено
        if game_data and (folder / game_data).is_dir():
            if loose or modern:
                layers["loose"] = game_data
                report.add(word("find.p_loose"), FOUND, word("find.loose"), game_data)
            else:
                report.add(word("find.p_loose"), NONE, word("find.loose_off"), game_data)
        addons = self.places.get("$arch_dir_addons$")
        listed = addon_folders(folder / addons) if addons else []
        if listed:
            layers["addons"] = addons
            report.add(word("find.p_addons"), FOUND, word("find.addons", len(listed)), addons)
            self.addons = listed
        self.layers = layers

    def stock(self):
        """Файли з архівів окремо від накладених: так видно, що змінив мод."""
        paths = [p for pattern in self.data["archives"] for p in sorted(self.folder.glob(pattern))]
        self.tables, broken = {}, []
        for path in dict.fromkeys(paths):
            try:
                self.tables[path] = read_table(path)
            except FAILURES as error:
                broken.append("%s: %s" % (self.short(path), str(error).split(":")[0]))
        if broken:
            raise NotMod(word("find.e_archive", "; ".join(broken[:3])))
        self.files = self.gather(dict(self.layers))
        if not self.files.index:
            raise NotMod(word("find.e_nothing"))

    def gather(self, layers):
        files = GameFiles.__new__(GameFiles)
        files.index, files.loose, files.addons = {}, None, []
        for path, table in self.tables.items():
            for name, entry in table.items():
                files.index[name] = (path,) + entry
        self.archived = dict(files.index)
        folders = [self.folder / layers["loose"]] if "loose" in layers else []
        for addon in getattr(self, "addons", []) if "addons" in layers else []:
            folders += [addon] + ([addon / layers["platform"]] if "platform" in layers else [])
        for place in folders:
            for name, path in loose_files(place):
                files.index[name] = (path,)
        return files

    def identify(self):
        report, exists = self.report, self.files.exists
        old, new = exists("config/system.ltx"), exists("configs/system.ltx")
        if not old and not new:
            raise NotMod(word("find.e_system"))
        known = next((p for p in self.profiles.values() if p.builtin and report.digest in p.memory), None)
        guess = "soc" if old and not new else "call-of-pripyat" if exists("configs/misc/achievements.ltx") else "clear-sky"
        why = word("find.by_files")
        if known and known.id in BASES:
            guess, why = known.id, word("find.by_library")
        if self.wanted_base and self.wanted_base != guess:
            if (self.wanted_base == "soc") != (guess == "soc"):
                raise NotMod(word("find.e_base", self.profiles[self.wanted_base].name, "config" if old and not new else "configs", self.profiles[guess].name))
            guess, why = self.wanted_base, word("find.by_hand")
        self.old = guess == "soc"
        brand = b"IX-Ray" in self.program.read_bytes() or "$arch_dir_addons$" in self.places
        engine = "ix-ray" if brand else BASES[guess]
        if brand and guess != "call-of-pripyat":
            raise NotMod(word("find.e_ixray"))
        if brand:
            platform = next((p for p in ("platforms/cop",) if any((a / p).is_dir() for a in getattr(self, "addons", []))), None)
            if platform:
                self.layers["platform"] = platform
                self.files = self.gather(self.layers)
        self.configs = Configs(self.files, "config/" if self.old else "configs/")
        report.base, report.engine, report.known = guess, engine, bool(known) and known.id == guess
        base = self.profiles[guess]
        report.add(word("find.p_base"), FOUND, texts.plain("%s, %s" % (base.name, why)))
        report.add(word("find.p_engine"), FOUND, word("find.engine" if report.known else "find.engine_changed", ENGINES[engine], self.bits), self.short(self.program))
        self.stock_names = self.official(base)

    def official(self, base):
        """Архіви мода, що збігаються з архівами встановленої гри-основи за назвою й розміром."""
        folder = base.locate()
        if folder is None or folder.resolve() == self.folder.resolve():
            return None
        same = {(p.name.lower(), p.stat().st_size) for p in base.archives(folder)}
        return {p for p in self.tables if (p.name.lower(), p.stat().st_size) in same}

    def source(self, name):
        """(стан, звідки файл): свій у мода чи незмінний із гри-основи."""
        entry = self.files.index.get(name)
        if entry is None:
            return NONE, name
        if len(entry) > 1 and self.stock_names and entry[0] in self.stock_names:
            return BASE, self.short(entry[0])
        return FOUND, self.short(entry[0])

    def own(self, name):
        """Чи файл накладено поверх архівів, тобто його приніс мод."""
        return len(self.files.index.get(name, (0, 0))) == 1

    # Крок 2: мови, вікна, карти

    def texts(self):
        report, folder = self.report, self.configs.folder + "text/"
        names = {}
        for name in self.files.index:
            if name.startswith(folder) and name.endswith(".xml") and name.count("/") == 3:
                names.setdefault(name.split("/")[2], []).append(name)
        # Рахувати всі тексти довго, а розмір файлів дає ту саму картину.
        weight = {lang: sum(self.weight(n) for n in group) for lang, group in names.items() if re.fullmatch(r"[a-z]{2,8}", lang)}
        most = max(weight.values(), default=0)
        weight = {lang: size for lang, size in weight.items() if size and size >= LEFTOVERS * most}
        if not weight:
            raise NotMod(word("find.e_texts", folder))
        chosen = None
        if self.configs.exists("localization.ltx"):
            found = re.search(r"^\s*language\s*=\s*(\w+)", self.configs.text("localization.ltx"), re.M)
            chosen = found.group(1).lower() if found else None
        order = sorted(weight, key=lambda lang: (lang != SPOKEN.get(texts.current), lang != chosen, lang not in ("rus", "eng"), -weight[lang]))
        if self.wanted_languages:
            order = [lang for lang in self.wanted_languages if lang in weight] + [lang for lang in order if lang not in self.wanted_languages]
        report.languages = order[:9]
        self.data["languages"] = order[:1] if self.old else order[:3]
        report.add(word("find.p_languages"), FOUND, "%s; %s" % (", ".join("%s %d%%" % (language_name(x), round(100 * weight[x] / most)) for x in order), word("find.shown", language_name(order[0]))
                                                               + (", " + word("find.borrowed", language_name(order[1])) if len(order) > 1 and not self.old else "")), folder.rstrip("/"))

    def weight(self, name):
        entry = self.files.index[name]
        return entry[1] if len(entry) > 1 else os.stat(entry[0]).st_size

    def pages(self):
        base, report, ui = self.profiles[self.report.base]["ui"], self.report, {}
        exists = self.configs.exists
        for key, title in (("maps", "find.p_maps"), ("relations", "find.p_relations"), ("fonts", "find.p_fonts"), ("map_spots", "find.p_spots"), ("items", "find.p_items"),
                           ("localization", "find.p_texts")):
            if key not in base:
                continue
            name = base[key]
            if not exists(name) and key == "map_spots":
                name = next((n for n in ("ui/map_spots.xml", "ui/map_spots_16.xml") if exists(n)), name)
            state, file = self.source(self.configs.folder + name)
            if state == NONE:
                raise NotMod(word("find.e_file", self.configs.folder + name, word(title)))
            if name != base[key]:
                ui[key] = name
            report.add(word(title), state, name, file)
        windows, missing = {}, []
        for key, name in base["windows"].items():
            plain = name.replace("_16.xml", ".xml")
            found = next((n for n in (name, plain) if exists(n)), None)
            if found is None:
                windows[key] = None
                missing.append(name)
            elif found != name:
                windows[key] = found
        if self.report.engine == "ix-ray":
            for key, words in (("encyclopedia", ("encyclopedia",)), ("beacons", ("beacons", "beacon")), ("applications", ("puzzle", "application")), ("orders", ("order",))):
                found = self.window(words)
                if found:
                    windows[key] = found
        files = [n for k, n in dict(base["windows"], **windows).items() if n]
        own = sum(1 for n in files if self.source(self.configs.folder + n)[0] == FOUND)
        report.add(word("find.p_windows"), FOUND if own or self.stock_names is None else BASE,
                   word("find.windows", len(files), own if self.stock_names is not None else sum(self.own(self.configs.folder + n) for n in files)), "%sui/" % self.configs.folder)
        if windows.get("pda", True) is None:
            raise NotMod(word("find.e_file", self.configs.folder + base["windows"]["pda"], word("find.p_look")))
        if missing:
            report.add(word("find.p_no_windows"), NONE, ", ".join(missing))
        if windows:
            ui["windows"] = windows
        if ui:
            self.data["ui"] = ui

    def window(self, words):
        """Вікно PDA, яке додав мод: за назвою файлу, а якщо вона ні про що не каже, за текстами всередині."""
        listed = [n for n in self.configs.listed("ui/", "pda_*_16.xml") + self.configs.listed("ui/", "pda_*.xml") if self.own(self.configs.folder + n)]
        for word in words:  # точніша назва має перевагу: вікно маяків і вікно одного маяка лежать поруч
            for name in listed:
                if word in name:
                    return name
        for name in listed:
            text = self.configs.text(name).lower()
            if any(len(re.findall(r">\s*\w*_%ss?_\w*\s*<" % word, text)) > 1 for word in words):
                return name
        return None

    # Крок 3: наповнення енциклопедії

    def fill(self):
        report, base = self.report, self.profiles[self.report.base]
        if self.old:
            return
        book, self.strings = {}, {}
        for language in self.data["languages"][::-1]:
            self.strings.update(self.configs.strings(language))
        tasks = base["book"]["tasks"]["file"]
        if self.configs.exists(tasks):
            self.part("find.p_tasks", lambda: book.update(tasks=self.tasks(tasks, base["book"]["tasks"])))
        else:
            book["tasks"] = None
            report.add(word("find.p_tasks"), NONE, word("find.no_file"), self.configs.folder + tasks)
        if report.base == "call-of-pripyat" and any(self.own(n) for n in ("configs/misc/achievements.ltx", "scripts/xr_achievements.script", "scripts/_g.script")):
            book["conditions"] = None  # умови досягнень описано для оригіналу
        if report.engine == "ix-ray":
            self.search(book)
        self.data["book"] = book

    def part(self, title, job):
        """Одна зіпсована частина не заважає решті."""
        try:
            return job()
        except FAILURES as error:
            self.report.add(word(title), ERROR, self.explain(error))
            return None

    def levels(self):
        config = self.configs.ltx(self.data.get("ui", {}).get("maps") or self.profiles[self.report.base]["ui"]["maps"])
        return {n for n in config.get(self.profiles[self.report.base]["ui"]["levels_section"], {})}

    def stock_config(self, name):
        """Той самий файл у гри-основи: з її встановленої копії, інакше з архівів мода без накладених файлів."""
        base = self.profiles[self.report.base]
        folder = base.locate()
        if folder is not None and folder.resolve() != self.folder.resolve():
            files = GameFiles(folder, base.archives(folder), base["layers"])
        else:
            files = GameFiles.__new__(GameFiles)
            files.index, files.loose, files.addons = self.archived, None, []
        configs = Configs(files, self.configs.folder)
        return configs.ltx(name) if configs.exists(name) else {}

    def tasks(self, name, base):
        """Які завдання показувати й для яких лишити назви, описані у профілі гри-основи.

        Якщо світу гри-основи в моді вже немає, її завдання теж зайві: лишаємо тільки ті, що додав мод."""
        now, before = self.configs.ltx(name), self.stock_config(name)
        if self.report.base != "call-of-pripyat":
            return {"only": ["*"]}
        if self.levels() & WORLDS[self.report.base]:
            only = base["only"] if now == before else ["*"]
        else:
            masks, own = {}, set(now) - set(before)
            for number in own:
                head = number.split("_")[0] + "_"
                masks.setdefault(head if not any(s.startswith(head) for s in before) else number, []).append(number)
            only = sorted(mask + "*" if mask.endswith("_") and len(group) > 1 else group[0] for mask, group in masks.items())
            only = only + [n for n in base["only"] if "*" not in n and n in now] if only else ["*"]
        shown = lambda number: only == ["*"] or number in only or any(m.endswith("*") and number.startswith(m[:-1]) for m in only)
        lost = {number: None for number in base["titles"] if not shown(number) or now.get(number) != before.get(number)}
        return dict({"only": only}, **({"titles": lost} if lost else {}))

    def search(self, book):
        """Те, що мод тримає у власних скриптах і налаштуваннях. Шукаємо за будовою даних, а не за назвою файлу."""
        from pda_cop import lua, residents
        report = self.report
        scripts = {n: lua(decode(self.files.read(n))) for n in sorted(self.files.index) if n.startswith("scripts/") and n.endswith(".script") and self.own(n)}
        settings = {}
        for name in sorted(self.files.index):
            if name.startswith("configs/") and name.endswith(".ltx") and self.own(name) and self.weight(name) < 1 << 20:
                settings[name[len("configs/"):]] = decode(self.files.read(name))

        def say(part, value, text, file):
            report.add(word(part), FOUND if value else NONE, text if value else word("find.unseen"), file if value else "")

        name = next((n for n, t in settings.items() if re.search(r"^\[encyclopedia_article_titles\]", t, re.M) and re.search(r"^\[encyclopedia\]", t, re.M)), None)
        if name:
            book["articles"] = name
            groups = self.part("find.p_articles", lambda: self.order_of(set(self.configs.ltx(name).get("encyclopedia", {})), scripts))
            if groups:
                book["article_groups"] = groups
        say("find.p_articles", name, word("find.articles"), "configs/%s" % name)
        name = next((n for n, t in settings.items() if re.search(r"^\[lz_orders\]", t, re.M)), None)
        if name:
            script = "scripts/%s.script" % Path(name).stem
            book["orders"] = dict({"file": name}, **({"script": script} if script in scripts else {}))
        say("find.p_orders", name, word("find.orders"), "configs/%s" % name)
        named, places = self.part("find.p_places", lambda: self.named_places(scripts)) or ([], [])
        people = [{"script": n} for n, t in scripts.items() if residents(t)] + named
        people += [{"object": n} for n in self.part("find.p_people", self.standing) or ()]
        book["people"] = people[:199]
        say("find.p_people", people, word("find.people", len(people)), "scripts/")
        stashes = [n for n, t in scripts.items() if "stash" in n and len(STASH.findall(t)) > 2]
        book["stashes"] = [{"script": n, "name": "@data.stash"} for n in stashes]
        say("find.p_stashes", stashes, word("find.stashes", len(stashes)), ", ".join(Path(n).name for n in stashes[:3]))
        if places:
            book["places"] = places
            say("find.p_places", places, word("find.places", len(places)), ", ".join(Path(p["script"]).name for p in places[:3]))
        name = next((n for n, t in scripts.items() if len(re.findall(r'object_name\s*=\s*"\w+"\s*,\s*hint\s*=\s*"\w+"', t)) > 1), None)
        if name:
            book["anomalies"] = name
        say("find.p_anomalies", name, word("find.anomalies"), name)
        hunts = self.part("find.p_hunts", lambda: self.hunts(scripts))
        if hunts:
            book["hunts"] = hunts
            say("find.p_hunts", hunts, word("find.hunts"), hunts["script"])
        name, found = max(((n, list(dict.fromkeys(APPLICATION.findall(t)))) for n, t in scripts.items()), key=lambda pair: len(pair[1]), default=("", []))
        found = [a for a in found if a + "_name" in self.strings]
        if len(found) > 1:
            book["applications"] = found
            say("find.p_applications", found, word("find.applications", len(found)), name)
        counters = self.part("find.p_statistics", self.counters)
        if counters:
            book["statistics"] = counters

    def order_of(self, folders, scripts):
        """Порядок розділів довідки: таблиця «розділ = число» у скрипті."""
        for text in scripts.values():
            for body in re.findall(r"\{([^{}]*)\}", text):
                ranks = {name: int(number) for name, number in re.findall(r"\b(\w+)\s*=\s*(\d+)\b", body) if name in folders}
                if len(ranks) > 1 and len(ranks) == len(folders):
                    return sorted(ranks, key=ranks.get)
        return None

    def named_places(self, scripts):
        """Місця, записані сталими скрипту: X_POSITION поруч із X_SECTION (людина) або X_HINT (позначка)."""
        system, people, places = self.configs.ltx("system.ltx"), [], []
        spots = {n["t"] for n in walk(self.configs.xml(self.data.get("ui", {}).get("map_spots") or self.profiles[self.report.base]["ui"]["map_spots"]))}
        for name, text in scripts.items():
            here = PLACE.findall(text)
            if not here:
                continue
            words = dict(CONSTANT.findall(text))
            persons = {k[:-len("_SECTION")]: v for k, v in words.items() if k.endswith("_SECTION") and system.get(v.lower(), {}).get("character_profile")}
            rest = []
            for key in here:
                mark = "local %s_POSITION" % key
                if key in persons:
                    people.append({"script": name, "section": persons.pop(key), "after": mark})
                elif words.get(key + "_HINT", "").lower() in self.strings:
                    spot = words.get(key + "_MARKER", "")
                    kind = "treasure" if "STASH" in key else "goal"
                    places.append({"script": name, "after": mark, "text": words[key + "_HINT"], "spot": spot if spot in spots else "primary_object", "kind": kind})
                else:
                    rest.append(mark)
            if len(rest) == len(persons) == len(here) == 1:  # одна людина й одне місце: сумніву немає
                people.append({"script": name, "section": next(iter(persons.values())), "after": rest[0]})
        return people, places

    def hunts(self, scripts):
        """Полювання, які скрипт складає з таблиці {kind = "…", reward = …}. Тексти шукаємо за кількістю місць для вставок."""
        for name, text in scripts.items():
            if len([kind for kind in HUNT.findall(text) if kind in self.strings]) < 2:
                continue
            keys = [key for key in dict.fromkeys(re.findall(r'"(\w+)"', text)) if key.lower() in self.strings]
            title = next((k for k in keys if "title" in k and self.strings[k.lower()].count("%s") == 1), None)
            body = next((k for k in keys if self.strings[k.lower()].count("%s") == 2), None)
            if title and body:
                icon = next((v for k, v in CONSTANT.findall(text) if k.endswith("ICON")), None)
                return dict({"script": name, "title": title, "text": body}, **({"icon": icon} if icon else {}))
        return None

    def counters(self):
        """Рядки статистики з вікна рейтингу."""
        name = self.data.get("ui", {}).get("windows", {}).get("ranking") or self.profiles[self.report.base]["ui"]["windows"]["ranking"]
        captions = [child(n, "text") for n in walk(self.configs.xml(name)) if n["t"] == "stat"]
        return list(dict.fromkeys(key for key in (clean(c["x"]) for c in captions if c) if key.lower() in self.strings))

    def standing(self):
        """Люди з файлу спавну, що мають власний опис персонажа."""
        from pda_cop import read_places
        if not self.files.exists("spawns/all.spawn"):
            return []
        system, out = self.configs.ltx("system.ltx"), []
        for name, (section, _x, _z) in read_places(self.files.read("spawns/all.spawn")).items():
            if system.get(section, {}).get("character_profile") and re.fullmatch(r"[\w-]{1,60}", name):
                out.append(name)
        return sorted(out)[:150]

    # Крок 4: справжнє складання PDA

    def describe(self):
        base, report = self.profiles[self.report.base], self.report
        need = [self.short(self.program), "fsgame.ltx"]
        data = {"id": "x-check", "name": report.name, "description": "@data.auto_mod", "type": "mod",
                "extends": report.base, "required": need, "engine": report.engine, "archives": self.data["archives"], "languages": self.data["languages"]}
        if self.layers:
            data["layers"] = dict({"loose": None}, **self.layers) if base["layers"] and "loose" not in self.layers else dict(self.layers)
        home = self.places.get("$app_data_root$", "")
        if home and not self.old:
            data["user_config"] = home + "/user.ltx"
        if report.engine == "ix-ray":
            data.update(process=None, module=None, save_format=None, memory=None)
        else:
            data.update(process=self.program.name, module=self.short(self.library))
        for key in ("ui", "book"):
            if self.data.get(key):
                data[key] = self.data[key]
        return data

    def load(self, data):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "x-check.json").write_text(json.dumps(data, ensure_ascii=False), "utf-8")
            profiles, errors = load_profiles(Path(folder))
        if "x-check" not in profiles:
            raise NotMod(word("find.e_profile", "; ".join(reason for _path, reason in errors)))
        return profiles["x-check"]

    def check(self):
        """Складаємо вигляд і книгу так само, як клієнт, і рахуємо, що вийшло."""
        report, data = self.report, self.describe()
        profile = self.load(data)
        ui = open_ui(self.folder, profile)
        case = self.case(ui)
        if case and not ui.region(case):
            raise NotMod(word("find.e_file", "textures/%s" % case, word("find.p_look")))
        report.add(word("find.p_look"), FOUND, word("find.look"))
        config = ui.configs.ltx(ui.config["maps"]) if hasattr(ui, "configs") else ui.ltx(ui.config["maps"])
        listed = set(config.get(ui.config["levels_section"], {}))
        names = {n for n, m in ui.maps.items() if "global" in m}
        lost = sorted(listed - names)
        if not names:
            raise NotMod(word("find.e_no_maps"))
        report.add(word("find.p_levels"), FOUND if names else NONE, word("find.levels", len(names)) + ("; " + word("find.no_map", ", ".join(lost[:8])) if lost else ""), ui.config["maps"])
        book, profile = self.books(ui, profile, data)
        for key, title in (("tasks", "find.n_tasks"), ("people", "find.n_people"), ("articles", "find.n_articles"), ("locations", "find.n_spots"), ("orders", "find.n_orders"),
                           ("achievements", "find.n_achievements"), ("factions", "find.n_factions"), ("news", "find.n_news")):
            if key in book:
                report.add(word("find.p_book"), FOUND if book[key] else NONE, word(title, len(book[key] or ())))
        self.book, self.ui = book, ui
        report.profile = {k: v for k, v in data.items() if k != "id"}
        self.saves(profile)
        self.live(profile)

    @staticmethod
    def case(ui):
        """Назва текстури корпуса PDA: без неї сторінка не знає свого розміру."""
        pda = json.loads(ui.layout)["windows"].get("pda") or {}
        back = next((n for n in pda.get("c", ()) if n["t"] == "background_static"), {})
        return next((n.get("x") for n in back.get("c", ()) if n["t"] == "texture"), None)

    def books(self, ui, profile, data):
        """Енциклопедія. Якщо вона не складається, шукаємо частину, яка заважає, і обходимося без неї."""
        try:
            return ui.book_data(), profile
        except FAILURES as error:
            first = error
        for key in [k for k in BOOK_PARTS if (data.get("book") or {}).get(k)]:
            less = dict(data, book=dict(data["book"], **{key: None}))
            try:
                again = self.load(less)
                book = open_ui(self.folder, again).book_data()
            except FAILURES + (NotMod,):
                continue
            self.report.add(word(BOOK_PARTS[key]), ERROR, word("find.skipped", self.explain(first)))
            data["book"][key] = None
            return book, again
        raise NotMod(word("find.e_book", self.explain(first))) from first

    def saves(self, profile):
        report = self.report
        if profile.book_only:
            report.add(word("find.p_saves"), NONE, word("find.saves_ixray"))
            return
        try:
            found = sorted(profile.saves_dir(self.folder).glob(profile.save_mask), key=lambda p: p.stat().st_mtime)
        except FAILURES:
            found = []
        if not found:
            report.add(word("find.p_saves"), NONE, word("find.saves_none"))
            return
        try:
            data = profile.read_save(found[-1])
            self.ui.from_save(data)
            report.add(word("find.p_saves"), FOUND, word("find.saves", len(found)))
        except Exception as error:  # чужий формат може зламатися будь-де
            report.add(word("find.p_saves"), ERROR, word("find.saves_bad", self.explain(error)))

    def live(self, profile):
        report = self.report
        if profile.book_only:
            report.add(word("find.p_live"), NONE, word("find.live_ixray"))
        elif report.known:
            report.add(word("find.p_live"), FOUND, word("find.live_known"), self.short(self.library))
        elif self.bits == 64:
            report.add(word("find.p_live"), NONE, word("find.live_64"), self.short(self.library))
        else:
            report.add(word("find.p_live"), NONE, word("find.live_unknown"), self.short(self.library))


def detect(folder, base=None, languages=None, step=lambda text: None):
    return Finder(folder, base, languages, step=step).run()


def candidates(profiles, known=()):
    """Теки в Steam, схожі на S.T.A.L.K.E.R., яких ще немає у списку."""
    taken = {Path(f).resolve() for f in known} | {f.resolve() for p in profiles.values() for f in p.located()}
    out = []
    for library in steam_libraries():
        common = library / "steamapps/common"
        try:
            level = [p for p in sorted(common.iterdir()) if p.is_dir()]
        except OSError:
            continue
        for place in level:
            try:
                near = [place] + [p for p in sorted(place.iterdir()) if p.is_dir()]
            except OSError:
                continue
            for folder in near:
                if is_game(folder) and folder.resolve() not in taken:
                    taken.add(folder.resolve())
                    out.append(folder)
    return out


def main():
    import argparse
    parser = argparse.ArgumentParser(description=word("find.about"))
    parser.add_argument("folder")
    parser.add_argument("--base", choices=sorted(BASES))
    parser.add_argument("--language", action="append")
    parser.add_argument("--speech", default="", help=argparse.SUPPRESS)  # мова підписів, її передає лаунчер
    parser.add_argument("--json", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.speech:
        texts.use(args.speech)
    if not args.json:
        show(detect(args.folder, args.base, args.language).text())
        return
    say = lambda data: (sys.stdout.buffer.write(json.dumps(data, ensure_ascii=False).encode("utf-8") + b"\n"), sys.stdout.buffer.flush())
    report = detect(args.folder, args.base, args.language, lambda text: say({"step": text}))
    say({"report": report.data()})


if __name__ == "__main__":
    main()
