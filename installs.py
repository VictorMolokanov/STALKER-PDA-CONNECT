"""Встановлені ігри й моди: які є, що з ними працює і як їх запустити."""
import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

from live_reader import find_process
from profiles import ProfileError
from save_reader import SaveError
from texts import msg, plain

OK, BAD, UNKNOWN = "ok", "bad", "unknown"


class PlayError(Exception):
    pass


def describe(profile, folder):
    """Що працює для цієї гри на цьому комп'ютері: [(стан, назва, пояснення)]."""
    if folder is None:
        text = msg("pc.not_in_steam") if profile["locate"] else msg("pc.choose_folder")
        return [(BAD, msg("pc.part_game"), text)]
    missing = profile.missing(folder)
    if missing:
        return [(BAD, msg("pc.part_game"), msg("pc.folder_lacks", folder, missing))]
    rows, sure = [(OK, msg("pc.part_game"), str(folder))], profile.builtin
    if profile.book_only:
        return rows + [(OK, msg("pc.part_book"), msg("pc.book_from_files")), (UNKNOWN, msg("pc.part_live"), msg("pc.live_not_done"))]
    try:
        version, digest = profile.version(folder)
    except (OSError, ProfileError) as error:
        return rows + [(BAD, msg("pc.part_version"), str(error))]
    if version:
        rows.append((OK, msg("pc.part_version"), version))
        live = (OK, msg("pc.live_works")) if sure else (UNKNOWN, msg("pc.live_mod_unsure"))
        if not profile.live:
            live = (UNKNOWN, msg("pc.live_unchecked"))
        elif not sys.platform.startswith("linux"):
            live = (BAD, msg("pc.live_linux"))
    else:
        rows.append((UNKNOWN, msg("pc.part_version"), msg("pc.version_unknown", digest)))
        live = (BAD, msg("pc.live_no_addresses"))
    rows.append((live[0], msg("pc.part_live"), live[1]))
    try:
        saves = sorted(profile.saves_dir(folder).glob(profile.save_mask), key=lambda p: p.stat().st_mtime)
        if saves:
            profile.read_save(saves[-1])
            rows.append((OK, msg("pc.part_saves"), msg("pc.saves_read", saves[-1].stem)))
        else:
            rows.append((UNKNOWN, msg("pc.part_saves"), msg("pc.saves_none")))
    except (OSError, ProfileError, SaveError) as error:
        rows.append((BAD, msg("pc.part_saves"), msg("pc.saves_bad", error)))
    rows.append((OK, msg("pc.part_look"), msg("pc.look_files")) if sure else (UNKNOWN, msg("pc.part_look"), msg("pc.look_mod")))
    return rows


def ordered(profiles):
    """Спершу офіційні ігри, далі моди."""
    return sorted(profiles.values(), key=lambda p: (p.mod, not p.builtin, p.book_only, plain(p.name).lower()))


def abilities(profile):
    """Що цей профіль уміє, коротко."""
    return [msg("data.can_book")] if profile.book_only else [msg("data.can_live")] * profile.live + [msg("data.can_saves"), msg("data.can_book")]


def folders(profile, config):
    """Теки з цією грою: зі Steam, додані вручну й вибрана, без повторів."""
    found = list(profile.located()) + [Path(f) for f in config["installs"].get(profile.id, [])]
    if config["folders"].get(profile.id):
        found.append(Path(config["folders"][profile.id]))
    unique = {}
    for folder in found:
        unique.setdefault(str(folder.resolve()), folder)
    return list(unique.values())


def install_id(profile, folder):
    return "%s-%s" % (profile.id, hashlib.md5(str(Path(folder).resolve()).encode()).hexdigest()[:8])


def playable(profile, folder):
    """Steam запускає лише власне встановлення, тому для іншої теки команда невідома."""
    own = profile.locate() if profile["steam_appid"] and not profile.book_only else None
    return own is not None and folder is not None and own.resolve() == Path(folder).resolve()


def running(profile, folder):
    pid = None if profile.book_only else find_process(profile["process"])
    if pid is None:
        return False
    try:
        maps = Path("/proc/%d/maps" % pid).read_text("utf-8", "replace")
    except OSError:
        return False
    return str(Path(folder).resolve() / profile["module"]) in maps


def play(profile, folder):
    """Запускає гру через Steam."""
    if not playable(profile, folder):
        raise PlayError(msg("pc.play_unknown"))
    if find_process(profile["process"]) is not None:
        raise PlayError(msg("pc.play_running"))
    opener = shutil.which("xdg-open")
    if not opener:
        raise PlayError(msg("pc.no_xdg"))
    command = [opener, "steam://rungameid/%d" % profile["steam_appid"]]
    if shutil.which("systemd-run"):
        # Окрема група процесів: інакше перезапуск служби закрив би Steam разом із грою.
        command = ["systemd-run", "--user", "--scope", "--collect", "--quiet"] + command
    try:
        subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    except OSError as error:
        raise PlayError(msg("pc.steam_failed", error)) from error


def listing(profiles, config, current):
    """Усі встановлення для апки. Непідтримуване показано разом із причиною."""
    out = []
    for profile in ordered(profiles):
        for folder in folders(profile, config):
            rows = describe(profile, folder)
            if profile.book_only:  # тут це не вада, а режим, і апка показує його окремою позначкою
                rows = [r for r in rows if r[0] == BAD]
            worst = next((r for level in (BAD, UNKNOWN) for r in rows if r[0] == level), None)
            number = install_id(profile, folder)
            out.append({"id": number, "name": profile.name, "folder": str(folder), "state": worst[0] if worst else OK,
                        "note": "%s: %s" % worst[1:] if worst else "", "current": number == current, "book_only": profile.book_only,
                        "mod": profile.mod, "base": profiles[profile.base].name if profile.base in profiles else "", "can": abilities(profile),
                        "playable": playable(profile, folder), "running": running(profile, folder)})
    return out
