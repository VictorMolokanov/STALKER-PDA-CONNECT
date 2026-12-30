"""Налаштування лаунчера, спільні для вікна і служби."""
import json
from pathlib import Path

from profiles import DATA_DIR, write_json

CONFIG = DATA_DIR / "config.json"
PORT = 8765


def load():
    """Пошкоджений файл або чужі типи не мають зупиняти програму."""
    try:
        raw = json.loads(CONFIG.read_text("utf-8"))
    except (OSError, ValueError):
        raw = {}
    raw = raw if isinstance(raw, dict) else {}
    port, folders, installs = raw.get("port"), raw.get("folders"), raw.get("installs")
    installs, spoken = installs if isinstance(installs, dict) else {}, raw.get("game_languages")
    return {
        "profile": raw["profile"] if isinstance(raw.get("profile"), str) else "soc",
        "port": port if type(port) is int and 1024 <= port <= 65535 else PORT,
        "control": raw.get("control") is True,
        "language": raw["language"] if isinstance(raw.get("language"), str) else "",  # порожня: мова системи
        "game_languages": {k: v for k, v in spoken.items() if isinstance(v, str)} if isinstance(spoken, dict) else {},
        "folders": {k: v for k, v in folders.items() if isinstance(v, str)} if isinstance(folders, dict) else {},
        # Усі теки, які людина додавала, щоб між ними можна було перемикатися
        "installs": {k: [f for f in v if isinstance(f, str)] for k, v in installs.items() if isinstance(v, list)},
    }


def save(config):
    write_json(CONFIG, config)


def change(**fields):
    """Міняє лише назване: вікно й служба пишуть той самий файл."""
    config = dict(load(), **fields)
    save(config)
    return config


def pick_folder(profile_id, folder, **fields):
    """Робить теку вибраною для профілю. Попередні лишаються у списку."""
    config, folder = load(), str(folder)
    known = config["installs"].get(profile_id, [])
    return change(folders=dict(config["folders"], **{profile_id: folder}),
                  installs=dict(config["installs"], **{profile_id: known + [folder] * (folder not in known)}), **fields)


def forget_folder(profile_id, everything=False, **fields):
    """Прибирає вибрану теку зі списку, а з everything усі теки профілю."""
    config = load()
    chosen, installs = config["folders"].pop(profile_id, None), config["installs"]
    installs[profile_id] = [] if everything else [f for f in installs.get(profile_id, []) if f != chosen]
    return change(folders=config["folders"], installs={k: v for k, v in installs.items() if v}, **fields)


def pick_language(profile_id, language):
    """Мова текстів гри. Без назви: як у самій грі."""
    config = load()
    chosen = {k: v for k, v in config["game_languages"].items() if k != profile_id}
    return change(game_languages=dict(chosen, **{profile_id: language}) if language else chosen)


def game_folder(profile, config):
    """Тека, вибрана вручну, інакше знайдена у Steam, інакше None."""
    chosen = config["folders"].get(profile.id)
    return Path(chosen) if chosen else profile.locate()
