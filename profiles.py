"""Профілі ігор і модів.

Профіль це JSON: де лежить гра, як зветься процес, яка розмітка PDA, які
адреси пам'яті. Мод успадковує профіль гри ("extends") і перекриває відмінне.
Вбудовані профілі лежать у profiles/, свої у ~/.local/share/stalker-pda/profiles.
Свої профілі завжди лише дані: код із них не виконується.
"""
import json
import os
import re
from pathlib import Path, PurePosixPath

import save_cop
import save_cs
import windows_paths
from live_reader import module_hash
from save_reader import read_save
from texts import linked, msg

BUILTIN_DIR = Path(__file__).resolve().parent / "profiles"
DATA_DIR = Path(os.environ.get("XDG_DATA_HOME") or os.name == "nt" and os.environ.get("LOCALAPPDATA")
                or Path.home() / ".local/share") / "stalker-pda"
USER_DIR = DATA_DIR / "profiles"

# Те, що вміє код. Профіль лише обирає з цього списку.
ENGINES = {"xray-1.0", "xray-1.5", "xray-1.6", "ix-ray"}
LIVE_ENGINES = {"xray-1.0", "xray-1.5", "xray-1.6"}  # лише тут адреси пам'яті перевірено з запущеною грою; для решти пам'ять не читаємо
SWITCH_ENGINES = {"xray-1.0", "xray-1.5", "xray-1.6"}  # лише тут дозволено перемикати завдання, тобто писати в пам'ять гри
BOOK_ENGINES = {"ix-ray"}  # поки лише енциклопедія: живих даних, збережень і зміни завдань немає
SAVE_FORMATS = {"soc-3": (read_save, "*.sav"), "cs-5": (save_cs.read_save, "*.sav"), "cop-6": (save_cop.read_save, "*.scop")}

# Не успадковується: інакше кнопка «Грати» мода запускала б звичайну гру.
OWN_KEYS = ("id", "name", "description", "type", "extends", "steam_appid", "locate", "icon")
MAX_FILE = 1 << 20


class ProfileError(Exception):
    """Профіль не можна використати; текст пояснює чому."""


def _need(condition, message):
    if not condition:
        raise ProfileError(message)


def _text(value, key, empty=False):
    _need(isinstance(value, str) and (empty or value.strip()) and len(value) < 500, msg("pc.p_text", key))


def _path(value, key):
    """Лише відносний шлях усередині теки: без «..», дисків і кореня."""
    _text(value, key)
    _need("\\" not in value and ":" not in value and "\0" not in value, msg("pc.p_relative", key, value))
    path = PurePosixPath(value)
    _need(not path.is_absolute() and not value.startswith("~") and ".." not in path.parts and path.parts,
          msg("pc.p_outside", key, value))


def _paths(value, key):
    _need(isinstance(value, list) and len(value) < 50, msg("pc.p_list", key))
    for item in value:
        _path(item, key)


def _file_name(value, key):
    _path(value, key)
    _need("/" not in value, msg("pc.p_file", key))


def _choice(options):
    def check(value, key):
        _need(isinstance(value, str) and value in options,
              msg("pc.p_choice", key, value, ", ".join(sorted(options))))
    return check


def _optional(check):
    return lambda value, key: value is None or check(value, key)


def _appid(value, key):
    _need(isinstance(value, int) and not isinstance(value, bool) and 0 < value < 1 << 32, msg("pc.p_appid", key))


UI_FIELDS = {"xray-1.0": ("maps", "levels_section", "relations", "localization", "fonts", "map_spots", "terrain", "items", "windows"),
             "ix-ray": ("maps", "levels_section", "relations", "fonts", "map_spots", "items", "windows")}
UI_FIELDS["xray-1.5"] = UI_FIELDS["xray-1.6"] = UI_FIELDS["ix-ray"]


def _ui(value, key, engine="xray-1.0"):
    _need(isinstance(value, dict), msg("pc.p_object", key))
    names = UI_FIELDS[engine]
    for name in value:
        _need(name in names, msg("pc.p_field", key, name))
    for name in names:
        _need(name in value, msg("pc.p_no_field", key, name))
        if name == "levels_section":
            _text(value[name], "%s.%s" % (key, name))
        elif name == "terrain":
            _need(isinstance(value[name], list) and len(value[name]) == 2, msg("pc.p_terrain", key, name))
            _path(value[name][0], "%s.%s" % (key, name))
            _text(value[name][1], "%s.%s" % (key, name))
        elif name != "windows":
            _path(value[name], "%s.%s" % (key, name))
    _need(isinstance(value["windows"], dict), msg("pc.p_windows", key))
    for name, path in value["windows"].items():
        _path(path, "%s.windows.%s" % (key, name))


def _layers(value, key):
    _need(isinstance(value, dict) and value, msg("pc.p_object", key))
    for name, path in value.items():
        _need(name in ("loose", "addons", "platform"), msg("pc.p_field", key, name))
        _path(path, "%s.%s" % (key, name))


def _languages(value, key):
    _need(isinstance(value, list) and 0 < len(value) < 10, msg("pc.p_languages", key))
    for item in value:
        _need(isinstance(item, str) and re.fullmatch(r"[a-z]{2,8}", item), msg("pc.p_language", key))


# Що кожне поле книги має містити: назву файлу, список назв чи список описів місць.
PLACE_KEYS = {"script", "after", "section", "object", "text", "name", "spot", "kind", "note", "task"}


def _book(value, key):
    _need(isinstance(value, dict), msg("pc.p_object", key))
    for name, part in value.items():
        where = "%s.%s" % (key, name)
        if name in ("articles", "anomalies"):
            _path(part, where)
        elif name == "stash_spot":
            _text(part, where)
        elif name in ("orders", "hunts"):
            needed, extra = {"orders": ({"file"}, {"script"}), "hunts": ({"script", "title", "text"}, {"icon"})}[name]
            _need(isinstance(part, dict) and needed <= set(part) <= needed | extra, msg("pc.p_fields", where, ", ".join(sorted(needed))))
            for field, value_ in part.items():
                (_path if field in ("file", "script") else _text)(value_, where)
        elif name in ("statistics", "applications", "article_groups"):
            _need(isinstance(part, list) and len(part) < 100, msg("pc.p_list", where))
            for item in part:
                _text(item, where)
        elif name == "conditions":
            _need(isinstance(part, dict) and len(part) < 200, msg("pc.p_object", where))
            for item in part.values():
                _text(item, where)
        elif name in ("people", "stashes", "places"):
            _need(isinstance(part, list) and len(part) < 200, msg("pc.p_list", where))
            needed = {"people": (), "stashes": ("script", "name"), "places": ("script", "after", "text", "spot", "kind")}[name]
            for item in part:
                _need(isinstance(item, dict) and item and set(item) <= PLACE_KEYS and set(needed) <= set(item),
                      msg("pc.p_fields", where, ", ".join(needed) or msg("pc.p_or")))
                for word in item.values():
                    _text(word, where)
                if "script" in item:
                    _path(item["script"], where)
            if name == "people":
                _need(all({"script", "section", "object"} & set(item) for item in part), msg("pc.p_person", where))
        elif name == "tasks":
            _need(isinstance(part, dict) and set(part) <= {"file", "only", "titles", "targets"} and {"file", "only"} <= set(part),
                  msg("pc.p_tasks", where))
            _path(part["file"], where)
            titles = part.get("titles", {})
            _need(isinstance(part["only"], list) and isinstance(titles, dict)
                  and all(isinstance(t, list) and len(t) > 1 for t in titles.values()), msg("pc.p_titles", where))
            targets = part.get("targets", {})
            _need(isinstance(targets, dict) and all(isinstance(t, list) for t in targets.values()), msg("pc.p_targets", where))
            for item in part["only"] + [t for people in targets.values() for t in people] + [text for texts in titles.values() for text in texts]:
                _text(item, where)
        else:
            _need(False, msg("pc.p_field", key, name))


FIELDS = {
    "id": _text, "name": _text, "extends": _text,
    "description": lambda v, k: _text(v, k, empty=True),
    "type": _choice({"official", "mod"}), "steam_appid": _optional(_appid), "icon": _optional(_path),
    "locate": _paths, "required": _paths, "process": _file_name, "module": _path,
    "engine": _choice(ENGINES), "save_format": _choice(SAVE_FORMATS), "saves": _optional(_path), "user_config": _optional(_path),
    "archives": _paths, "ui": None, "memory": None, "layers": _layers, "languages": _languages, "book": _book,
}
REQUIRED = ("id", "name", "process", "module", "engine", "save_format", "archives", "required", "ui")
BOOK_REQUIRED = ("id", "name", "engine", "archives", "required", "ui", "languages")


def _number(value, key):
    if isinstance(value, str) and re.fullmatch(r"0x[0-9A-Fa-f]{1,8}", value):
        value = int(value, 16)
    _need(isinstance(value, int) and not isinstance(value, bool) and 0 <= value < 1 << 32,
          msg("pc.p_number", key))
    return value


def _memory(versions, sample):
    """Розгортає версії з "base" і перевіряє, що жодного потрібного зміщення не бракує."""
    _need(isinstance(versions, dict) and len(versions) < 200, msg("pc.p_m_object"))

    def resolve(digest, chain):
        _need(digest in versions, msg("pc.p_m_base", digest))
        _need(digest not in chain, msg("pc.p_m_loop"))
        entry = versions[digest]
        _need(isinstance(entry, dict), msg("pc.p_m_entry", digest))
        for name in entry:
            _need(name in ("name", "base", "addresses", "offsets"), msg("pc.p_m_field", digest, name))
        parent = resolve(entry["base"], chain + (digest,)) if "base" in entry else {"addresses": {}, "offsets": {}}
        out = {"name": entry.get("name", digest[:8])}
        _text(out["name"], "memory.%s.name" % digest)
        for part in ("addresses", "offsets"):
            own = entry.get(part, {})
            _need(isinstance(own, dict), msg("pc.p_m_part", digest, part))
            out[part] = dict(parent[part])
            for name, value in own.items():
                out[part][name] = _number(value, "memory.%s.%s.%s" % (digest, part, name))
        return out

    result = {}
    for digest in versions:
        _need(re.fullmatch(r"[0-9a-f]{32}", digest), msg("pc.p_m_md5", digest))
        entry = result[digest] = resolve(digest, ())
        for part in ("addresses", "offsets"):
            names = set(sample.get(part, {})) if sample else set(entry[part])
            missing, extra = names - set(entry[part]), set(entry[part]) - names
            _need(not missing, msg("pc.p_m_lack", digest, part, ", ".join(sorted(missing)[:5])))
            _need(not extra, msg("pc.p_m_extra", digest, part, ", ".join(sorted(extra)[:5])))
    return result


def _merge(parent, child):
    """Дитина перекриває батьківське, а null прибирає його."""
    out = dict(parent)
    for key, value in child.items():
        if value is None and key in out:
            del out[key]
            continue
        out[key] = _merge(out[key], value) if isinstance(value, dict) and isinstance(out.get(key), dict) else value
    return out


def inside(root, relative):
    """Шлях усередині root. Символічне посилання назовні теж вважається виходом за межі."""
    root = Path(root).resolve()
    path = (root / relative).resolve()
    _need(path == root or root in path.parents, msg("pc.p_leaves", relative))
    return path


class Profile:
    guessed = False  # чи взято якісь адреси пам'яті з власного профілю, а не з перевірених
    language = None  # мова текстів гри, яку людина вибрала в лаунчері; None: як у самій грі

    def __init__(self, data, builtin, path):
        self.data, self.builtin, self.path = data, builtin, path
        self.id, self.name = data["id"], data["name"]
        self.memory = data["memory"]

    def __getitem__(self, key):
        return self.data.get(key)

    @property
    def mod(self):
        """Чи це мод. Коли профіль не каже сам, модом вважається той, що стоїть на іншому профілі."""
        return (self["type"] or ("mod" if self["extends"] else "official")) == "mod"

    @property
    def base(self):
        """Профіль гри, на якій стоїть цей мод, або None."""
        return self["extends"]

    @property
    def book_only(self):
        return self["engine"] in BOOK_ENGINES

    @property
    def live(self):
        """Чи можна читати пам'ять цієї гри."""
        return self["engine"] in LIVE_ENGINES

    @property
    def switchable(self):
        """Чи можна перемикати активне завдання цієї гри з телефона. Запис лише у версії, які ми перевірили самі."""
        return self["engine"] in SWITCH_ENGINES and not self.guessed

    def missing(self, game_dir):
        """Перший обов'язковий файл, якого немає в теці, або None."""
        for name in self["required"] + ([self["module"]] if self["module"] else []):
            try:
                if not inside(game_dir, name).is_file():
                    return name
            except (OSError, ProfileError):
                return name
        return None

    def locate(self):
        return next(self.located(), None)

    def located(self):
        """Усі встановлення цієї гри в бібліотеках Steam."""
        for library in steam_libraries():
            for place in self["locate"] or []:
                folder = library / place
                if folder.is_dir() and self.missing(folder) is None:
                    yield folder

    def version(self, game_dir):
        """(назва відомої версії або None, md5 бібліотеки гри)."""
        digest = module_hash(inside(game_dir, self["module"]))
        entry = self.memory.get(digest)
        return (entry["name"] if entry else None), digest

    def saves_dir(self, game_dir):
        if self["saves"]:
            return inside(game_dir, self["saves"])
        root = "_appdata_"
        config = Path(game_dir) / "fsgame.ltx"
        if config.is_file():
            for line in config.read_text("cp1251", "replace").splitlines():
                if re.match(r"\s*\$app_data_root\$", line):
                    root = line.split("|")[-1].strip().replace("\\", "/") or root
        if os.name == "nt" and Path(root).is_absolute():
            return Path(root) / "savedgames"  # видання з диска тримає збереження у спільних документах
        return inside(game_dir, root + "/savedgames")

    def read_save(self, path):
        return SAVE_FORMATS[self["save_format"]][0](path)

    @property
    def save_mask(self):
        return SAVE_FORMATS[self["save_format"]][1]

    def archives(self, game_dir):
        """Архіви за порядком накладання: спершу за місцем маски у профілі, далі за назвою."""
        found = {}
        for pattern in self["archives"]:
            for path in sorted(Path(game_dir).glob(pattern)):
                inside(game_dir, path.relative_to(game_dir))
                found.setdefault(path)
        return list(found)


def steam_libraries():
    roots = [Path.home() / ".local/share/Steam", Path.home() / ".steam/steam",
             Path.home() / ".var/app/com.valvesoftware.Steam/.local/share/Steam",
             *windows_paths.steam_roots()]
    found = []
    for root in roots:
        if not root.is_dir():
            continue
        found.append(root)
        try:
            text = (root / "steamapps/libraryfolders.vdf").read_text("utf-8", "replace")
        except OSError:
            continue
        found += [Path(p.replace("\\\\", "/")) for p in re.findall(r'"path"\s+"([^"]+)"', text)]
    return list(dict.fromkeys(found))


def _read(path):
    try:
        _need(path.stat().st_size <= MAX_FILE, msg("pc.p_big"))
        data = json.loads(path.read_text("utf-8"))
    except (OSError, UnicodeDecodeError) as error:
        raise ProfileError(msg("pc.p_unread", error)) from error
    except (ValueError, RecursionError) as error:
        raise ProfileError(msg("pc.p_json", error)) from error
    _need(isinstance(data, dict), msg("pc.p_root"))
    for key in data:
        _need(key in FIELDS, msg("pc.p_unknown", key))
    _need("id" in data and "name" in data, msg("pc.p_need"))
    _need(isinstance(data["id"], str) and re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", data["id"]),
          msg("pc.p_id"))
    return data


def load_profiles(user_dir=USER_DIR, builtin_dir=BUILTIN_DIR):
    """Повертає ({id: Profile}, [(шлях, пояснення)]). Поганий профіль не заважає решті."""
    raw, errors = {}, []
    for folder, builtin in ((builtin_dir, True), (user_dir, False)):
        for path in sorted(list(folder.glob("*.json")) + list(folder.glob("*/profile.json"))):
            try:
                data = _read(path)
                _need(data["id"] not in raw, msg("pc.p_id_taken", data["id"]))
                raw[data["id"]] = (data, builtin, path)
            except ProfileError as error:
                errors.append((path, str(error)))

    def resolve(name, chain):
        _need(name in raw, msg("pc.p_e_none", name))
        _need(name not in chain, msg("pc.p_e_loop", " → ".join(chain + (name,))))
        _need(len(chain) < 8, msg("pc.p_e_long"))
        data = raw[name][0]
        if "extends" not in data:
            return dict(data)
        _need(isinstance(data["extends"], str), msg("pc.p_e_text"))
        parent = resolve(data["extends"], chain + (name,))
        return _merge({k: v for k, v in parent.items() if k not in OWN_KEYS}, data)

    def guessed(name):
        """Чи додає щось до пам'яті цей власний профіль або той, на якому він стоїть."""
        while name in raw:
            data, builtin, _where = raw[name]
            if not builtin and data.get("memory"):
                return True
            name = data.get("extends")
        return False

    # Перелік зміщень, потрібних рушію, задає вбудований профіль.
    samples = {}
    for data, builtin, _path_ in raw.values():
        if builtin and data.get("memory") and data.get("engine"):
            samples[data["engine"]] = next(iter(data["memory"].values()))
    profiles = {}
    for name, (own, builtin, path) in raw.items():
        try:
            data = resolve(name, ())
            data.setdefault("memory", {})
            engine = data.get("engine")
            engine = engine if isinstance(engine, str) else None
            for key in BOOK_REQUIRED if engine in BOOK_ENGINES else REQUIRED:
                _need(key in data, msg("pc.p_e_field", key))
            for key, value in data.items():
                if FIELDS[key]:
                    FIELDS[key](value, key)
            _ui(data["ui"], "ui", engine)
            data["memory"] = _memory(data["memory"], samples.get(data["engine"]))
            profiles[name] = Profile(linked(data), builtin, path)
            profiles[name].guessed = guessed(name)
        except ProfileError as error:
            errors.append((path, str(error)))
    return profiles, errors


LATIN = dict(zip("абвгґдеєжзиіїйклмнопрстуфхцчшщьюяыэъё",
                 "a b v h g d e ie zh z y i i i k l m n o p r s t u f kh ts ch sh shch  iu ia y e  e".split(" ")))


def create_mod(name, data=None, user_dir=USER_DIR):
    """Створює профіль мода з того, що про нього з'ясовано."""
    name = name.strip()
    _text(name, msg("pc.p_name"))
    slug = re.sub(r"[^a-z0-9]+", "-", "".join(LATIN.get(c, c) for c in name.lower())).strip("-")[:40] or "mod"
    user_dir.mkdir(parents=True, exist_ok=True)
    taken = {p.id for p in load_profiles(user_dir)[0].values()}
    unique, number = slug, 2
    while unique in taken or (user_dir / (unique + ".json")).exists():
        unique, number = "%s-%d" % (slug, number), number + 1
    path = user_dir / (unique + ".json")
    write_json(path, dict(data or {"extends": "soc"}, id=unique, name=name))
    return unique


def write_json(path, data, mode=0o644):
    """Запис через тимчасовий файл: збій живлення не лишить обрізаного."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.unlink(missing_ok=True)
    with open(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    part.replace(path)
