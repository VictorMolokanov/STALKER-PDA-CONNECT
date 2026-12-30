"""Єдина дія, яка щось міняє в запущеній грі: вибір активного завдання.

Код у гру не додається. Після перевірок записуються лише дві змінні, ті самі, які міняє гра,
коли гравець натискає ціль у PDA: вказівник на номер завдання й номер цілі.
Мітку й стрілку на карті гра кожного кадру виставляє за ними сама.

Рядок номера завдання має лічильник посилань. Гра збільшує його щокадру, тому він сягає тисяч за
кілька секунд, і запис вказівника без зміни лічильника нічого не псує. Доки лічильник малий, запис заборонено.
"""
import struct
import time
import zlib

from live_reader import ACTOR_KEY, LiveError
from save_reader import ACTOR_ID
from texts import msg

SINGLE, ACTIVE = 1, 1
REFERENCES = 5000
SPARE = 1000  # запас лічильника посилань для Поклику Прип'яті


class Refused(Exception):
    """Перевірка не пройшла, у гру нічого не записано."""


def plan(live, task_id, step):
    """Перевіряє все наново й повертає [(адреса, байти), ...]. Нічого не пише."""
    at = live.offsets
    live.simulator()  # є лише в одиночній грі
    if live.u32(live.u32(live.level() + at["level.game"]) + at["game.type"]) != SINGLE:
        raise Refused(msg("data.sw_not_single"))
    found, counts = None, {}
    for key in live.registry("tasks", ACTOR_KEY):
        record, task = live.u32(key + at["task_key.id"]), live.u32(key + at["task_key.task"])
        if not record or record != live.u32(task):
            raise Refused(msg("data.sw_list"))
        steps = live.vector(task + at["task.objectives"], at["objective.size"], 100)
        counts[record] = len(steps)
        if live.cstring(record + 12) == task_id:
            found = record, steps
    if found is None:
        raise Refused(msg("data.sw_no_task"))
    record, steps = found
    references, length, checksum = live.take(record, "III")
    raw = task_id.encode("cp1251")
    if length != len(raw) or checksum != zlib.crc32(raw):
        raise Refused(msg("data.sw_checksum"))
    if references < REFERENCES:
        raise Refused(msg("data.sw_early"))
    if not 1 <= step < len(steps):
        raise Refused(msg("data.sw_no_step"))
    if any(live.u32(steps[i] + at["objective.state"]) != ACTIVE for i in (0, step)):
        raise Refused(msg("data.sw_step_closed"))
    id_at, step_at = (live.game + live.addresses[n] for n in ("active_task", "active_objective"))
    if id_at % 4 or step_at % 2:
        raise Refused(msg("data.sw_address"))
    old, now = live.u32(id_at), live.take(step_at, "H")[0]
    # Старе значення теж має бути зрозумілим, інакше адреси не ті: завдання зі списку, порожній рядок або нічого.
    if old in counts:
        if not 0 <= now < counts[old]:
            raise Refused(msg("data.sw_step_value"))
    elif old and live.u32(old + 4):
        raise Refused(msg("data.sw_task_value"))
    writes = []
    if old == record:
        if now != step:
            writes.append((step_at, struct.pack("<H", step)))
        return writes
    # Між записами номер цілі має існувати і в старому, і в новому завданні. Ціль 1 є в обох.
    if now != 1:
        writes.append((step_at, struct.pack("<H", 1)))
    writes.append((id_at, struct.pack("<I", record)))
    if step != 1:
        writes.append((step_at, struct.pack("<H", step)))
    return writes


def writable(live, writes):
    """Чи лежать адреси в пам'яті, куди гра сама може писати."""
    with open("/proc/%d/maps" % live.pid, encoding="utf-8", errors="replace") as maps:
        areas = [line.split(None, 2)[:2] for line in maps]
    areas = [[int(v, 16) for v in area.split("-")] for area, rights in areas if rights.startswith("rw")]
    return all(any(low <= address and address + len(data) <= high for low, high in areas) for address, data in writes)


def plan_cop(live, task_id):
    """Для Поклику й Чистого неба: (запис обраного завдання, його лічильник, чи воно вже активне, номер місця). Нічого не пише.

    Тут активне завдання це один вказівник без номера цілі, мітку гра теж переставляє сама щокадру."""
    at = live.offsets
    live.simulator()  # є лише в одиночній грі
    found, records = None, set()
    for key in live.registry("tasks", ACTOR_ID):
        record, task = live.u32(key + at["task_key.id"]), live.u32(key + at["task_key.task"])
        if not record or record != live.u32(task + at["task.id"]):
            raise Refused(msg("data.sw_list"))
        records.add(record)
        if live.cstring(record + 16) == task_id:
            found = record, task
    if found is None:
        raise Refused(msg("data.sw_no_task"))
    record, task = found
    references, length, checksum = live.take(record, "III")
    raw = task_id.encode("cp1251")
    if length != len(raw) or checksum != zlib.crc32(raw):
        raise Refused(msg("data.sw_checksum"))
    if not 0 < references < 1 << 30:
        raise Refused(msg("data.sw_counter"))
    if live.u32(task + at["task.state"]) != ACTIVE:
        raise Refused(msg("data.sw_closed"))
    slot = live.slot(task)
    if not 0 <= slot < live.SLOTS:
        raise Refused(msg("data.sw_kind"))
    old = live.u32(live.game + live.addresses["active_task"] + 4 * slot)
    if old and old not in records and live.u32(old + 4):
        raise Refused(msg("data.sw_task_value"))
    return record, references, old == record, slot


def switch_cop(live, task_id, memory=None, pause=0.3):
    """Робить завдання активним у Поклику Прип'яті або Чистому небі. True, якщо гра тримає новий вибір.

    Лічильник посилань тут справжній. Гра зменшить його, коли зніме вибір, тому спершу він дістає запас:
    зайве число лише лишає короткий рядок у пам'яті до виходу з гри, а от замале звільнило б рядок завчасно."""
    record, references, same, slot = plan_cop(live, task_id)
    if same:
        return True
    target_at = live.game + live.addresses["active_task"] + 4 * slot
    if target_at % 4 or record % 4 or not writable(live, [(target_at, b"0000"), (record, b"0000")]):
        raise Refused(msg("data.sw_address"))

    def write(target, address, value):
        target.seek(address)
        if target.write(struct.pack("<I", value)) != 4:
            raise LiveError(msg("data.sw_write"))
    try:
        with memory or open("/proc/%d/mem" % live.pid, "r+b", buffering=0) as target:
            if references < SPARE:
                write(target, record, references + SPARE)
                time.sleep(pause / 6)
            now, references, same, place = plan_cop(live, task_id)
            if now != record or place != slot or references < SPARE // 2:
                raise Refused(msg("data.sw_changed"))
            if not same:
                write(target, target_at, record)
    except OSError as error:
        raise LiveError(msg("data.sw_denied")) from error
    time.sleep(pause)
    return live.shared(target_at) == task_id


def switch(live, task_id, step, memory=None, pause=0.3):
    """Робить ціль активною. True, якщо через pause секунд гра тримає новий вибір."""
    writes = plan(live, task_id, step)
    if not writes:
        return True
    if not writable(live, writes):
        raise Refused(msg("data.sw_address"))
    try:
        with memory or open("/proc/%d/mem" % live.pid, "r+b", buffering=0) as target:
            if plan(live, task_id, step) != writes:
                raise Refused(msg("data.sw_changed"))
            for address, data in writes:
                target.seek(address)
                if target.write(data) != len(data):
                    raise LiveError(msg("data.sw_write"))
    except OSError as error:
        raise LiveError(msg("data.sw_denied")) from error
    time.sleep(pause)
    return live.active_objective() == (task_id, step)
