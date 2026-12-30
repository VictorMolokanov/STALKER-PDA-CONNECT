"""Звірка живих даних для незнайомої версії гри. Пам'ять тут лише читається.

Адреси відомої версії пробуємо на зміненій бібліотеці мода й порівнюємо прочитане зі щойно зробленим збереженням.
Збіглося все: у власний профіль записується, що ця версія читається так само. Інакше живі дані лишаються вимкненими.
Міняти активне завдання в такій версії не можна, про це дбає Profile.switchable.
"""
import json
import math
import time
from datetime import datetime, timedelta
from pathlib import Path

from live_cop import LiveCop
from live_cs import LiveCs
from live_reader import LiveError, LiveGame, find_process, module_hash
from profiles import ProfileError, inside, write_json
from save_reader import SaveError
from texts import msg

READERS = {"xray-1.0": LiveGame, "xray-1.5": LiveCs, "xray-1.6": LiveCop}
FRESH = 600                   # збереження має бути зроблене щойно, у секундах
NEAR = 3.0                    # скільки метрів гравець міг пройти відтоді
PASSED = timedelta(hours=4)   # скільки ігрового часу могло минути
SAVED_TIME = "%d.%m.%Y %H:%M"


class CheckError(Exception):
    """Перевірити не вийшло; текст пояснює чому."""


def facts(live):
    """Те, що є і в пам'яті, і у збереженні."""
    if isinstance(live, LiveCop):
        data = live.state()
        return {"position": data["position"], "money": live.money(), "time": live.now(), "items": data["items"], "tasks": data["tasks"]}
    player, _contacts = live.player()
    return {"position": live.motion()["position"], "money": player["money"], "time": live.now(), "items": player["items"]}


def compare(now, saved):
    """[(назва, чи збіглося)]. Порожній список речей чи завдань нічого не доводить, тож він теж не збіг."""
    passed = now["time"] - datetime.strptime(saved["game_time"], SAVED_TIME)
    count = lambda items: {i["id"]: i["count"] for i in items if i["id"] != "bolt"}
    rows = [(msg("find.c_place"), math.dist(now["position"], saved["position"]) <= NEAR),
            (msg("find.c_time"), timedelta(minutes=-1) <= passed <= PASSED),
            (msg("find.c_money"), now["money"] == saved["money"]),
            (msg("find.c_items"), bool(now["items"]) and count(now["items"]) == count(saved["items"]))]
    if "tasks" in now:
        states = lambda tasks: {t["id"]: t["state"] for t in tasks}
        rows.append((msg("find.c_tasks"), bool(now["tasks"]) and states(now["tasks"]) == states(saved["tasks"])))
    return rows


def unknown(profile, folder):
    """md5 бібліотеки, якщо цю версію є сенс перевіряти, інакше None."""
    if profile.builtin or not profile.live or not profile.memory:
        return None
    digest = module_hash(inside(folder, profile["module"]))
    return None if digest in profile.memory else digest


def fresh_save(profile, folder):
    found = sorted(profile.saves_dir(folder).glob(profile.save_mask), key=lambda p: p.stat().st_mtime)
    if not found or not 0 <= time.time() - found[-1].stat().st_mtime + 5 <= FRESH:
        raise CheckError(msg("find.c_no_save"))
    return profile.read_save(found[-1])


def probe(profile, folder, readers=READERS):
    """Пробує адреси кожної відомої версії. Повертає (md5 відомої версії або None, рядки найкращої спроби)."""
    digest = unknown(profile, folder)
    if digest is None:
        raise CheckError(msg("find.c_known"))
    pid = find_process(profile["process"])
    if pid is None:
        raise CheckError(msg("find.c_not_running"))
    try:
        saved = fresh_save(profile, folder)
    except (SaveError, OSError, ProfileError) as error:
        raise CheckError(msg("find.saves_bad", error)) from error
    best, reason = [], None
    for known, version in profile.memory.items():
        live = None
        try:
            live = readers[profile["engine"]](pid, profile["process"], Path(profile["module"]).name, {digest: version}, folder)
            rows = compare(facts(live), saved)
        except LiveError as error:
            reason = error
            continue
        except Exception as error:  # за чужими адресами може лежати що завгодно
            reason = LiveError(msg("find.c_garbage", type(error).__name__))
            continue
        finally:
            if live is not None:
                live.close()
        if all(good for _name, good in rows):
            return known, rows
        best = max(best, rows, key=lambda r: sum(good for _name, good in r))
    if not best:
        raise CheckError(msg("find.c_other", reason))
    return None, best


def remember(profile, folder, known):
    """Записує у власний профіль, що ця версія читається як відома."""
    digest = unknown(profile, folder)
    if digest is None or known not in profile.memory:
        raise CheckError(msg("find.c_known"))
    data = json.loads(profile.path.read_text("utf-8"))
    data["memory"] = dict(data.get("memory") or {}, **{digest: {"name": "%s, %s" % (data["name"][:80], time.strftime("%d.%m.%Y")), "base": known}})
    write_json(profile.path, data)
