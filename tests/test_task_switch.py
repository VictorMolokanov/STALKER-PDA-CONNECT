import http.client
import io
import struct
import threading
import unittest
import zlib
from unittest import mock

import pc_client
import task_switch
from live_reader import LiveError
from profiles import load_profiles
from task_switch import Refused, plan, switch
from texts import plain

GAME, SIZE = 0x1000000, 0x10C
VERSION = next(iter(load_profiles()[0]["soc"].memory.values()))
ID_AT, STEP_AT = (GAME + VERSION["addresses"][n] for n in ("active_task", "active_objective"))


class FakeGame:
    """Пам'ять гри з двома завданнями: «one» має 4 цілі (3-тя закрита), «two» має 2."""

    def __init__(self, references=100000, kind=1):
        self.pid, self.game = 0, GAME
        self.offsets, self.addresses = VERSION["offsets"], VERSION["addresses"]
        self.cells, self.keys, self.records = {}, [], {}
        self.put(0x100 + self.offsets["level.game"], "I", 0x9000)
        self.put(0x9000 + self.offsets["game.type"], "I", kind)
        for i, (name, states) in enumerate((("one", (1, 1, 2, 1)), ("two", (1, 1)))):
            record, task, key, steps = (0x10000 * (i + 1) + n for n in (0, 0x100, 0x200, 0x1000))
            raw = name.encode()
            self.put(record, "III", references, len(raw), zlib.crc32(raw))
            self.put(record + 12, "%ds" % (len(raw) + 1), raw + b"\0")
            self.put(task, "I", record)
            self.put(task + self.offsets["task.objectives"], "II", steps, steps + SIZE * len(states))
            for n, state in enumerate(states):
                self.put(steps + n * SIZE + self.offsets["objective.state"], "I", state)
            self.put(key + self.offsets["task_key.id"], "I", record)
            self.put(key + self.offsets["task_key.task"], "I", task)
            self.keys.append(key)
            self.records[name] = record
        self.put(ID_AT, "I", self.records["one"])
        self.put(STEP_AT, "H", 3)

    def put(self, address, fmt, *values):
        for i, byte in enumerate(struct.pack("<" + fmt, *values)):
            self.cells[address + i] = byte

    def take(self, address, fmt):
        return struct.unpack("<" + fmt, bytes(self.cells[address + i] for i in range(struct.calcsize("<" + fmt))))

    def u32(self, address):
        return self.take(address, "I")[0]

    def cstring(self, address):
        out = b""
        while self.cells[address]:
            out += bytes([self.cells[address]])
            address += 1
        return out.decode()

    def vector(self, address, item, limit):
        return list(range(*self.take(address, "II"), item))

    def simulator(self):
        return 1

    def level(self):
        return 0x100

    def registry(self, name, key):
        return self.keys

    def active_objective(self):
        return self.cstring(self.u32(ID_AT) + 12), self.take(STEP_AT, "H")[0]


class Memory(io.RawIOBase):
    def __init__(self, game):
        self.game, self.at, self.log = game, 0, []

    def seek(self, address):
        self.at = address

    def write(self, data):
        self.log.append((self.at, data))
        self.game.put(self.at, "%ds" % len(data), data)
        return len(data)


class SwitchTest(unittest.TestCase):
    def run_switch(self, game, task, step):
        memory = Memory(game)
        with mock.patch.object(task_switch, "writable", return_value=True):
            return switch(game, task, step, memory, 0), memory.log

    def test_other_task_goes_through_valid_step(self):
        game = FakeGame()
        done, log = self.run_switch(game, "two", 1)
        self.assertTrue(done)
        self.assertEqual(log, [(STEP_AT, b"\1\0"), (ID_AT, struct.pack("<I", game.records["two"]))])
        done, log = self.run_switch(game, "one", 3)
        self.assertEqual([a for a, _ in log], [ID_AT, STEP_AT])
        self.assertEqual(game.active_objective(), ("one", 3))

    def test_same_task_changes_only_step(self):
        self.assertEqual(self.run_switch(FakeGame(), "one", 1), (True, [(STEP_AT, b"\1\0")]))
        self.assertEqual(self.run_switch(FakeGame(), "one", 3), (True, []))

    def test_refusals(self):
        broken = FakeGame()
        broken.put(broken.records["two"] + 8, "I", 1)
        strange = FakeGame()
        strange.put(STEP_AT, "H", 9)
        for game, task, step in ((FakeGame(), "none", 1), (FakeGame(), "one", 0), (FakeGame(), "one", 2),
                                 (FakeGame(), "one", 4), (FakeGame(references=50), "two", 1),
                                 (FakeGame(kind=2), "two", 1), (broken, "two", 1), (strange, "two", 1)):
            with self.subTest(task=task, step=step), self.assertRaises(Refused):
                plan(game, task, step)

    def test_change_between_checks_writes_nothing(self):
        game, memory = FakeGame(), None
        memory = Memory(game)
        real = [plan(game, "two", 1), []]
        with mock.patch.object(task_switch, "writable", return_value=True), \
                mock.patch.object(task_switch, "plan", side_effect=real), self.assertRaises(Refused):
            switch(game, "two", 1, memory, 0)
        self.assertEqual(memory.log, [])


class CommandTest(unittest.TestCase):
    def setUp(self):
        self.asked = []
        handler = pc_client.make_handler(pc_client.State(), None, None, lambda *a: self.asked.append(a), None)
        self.server = pc_client.Server(("127.0.0.1", 0), handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.host = "127.0.0.1:%d" % self.server.server_address[1]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def post(self, body=b'{"task": "one", "step": 1}', path="/active", **changes):
        headers = {"Host": self.host, "Origin": "http://" + self.host, "X-Stalker-PDA": "1",
                   "Content-Type": "application/json", "Content-Length": str(len(body))}
        headers.update({k.replace("_", "-"): v for k, v in changes.items()})
        link = http.client.HTTPConnection(self.host, timeout=5)
        link.putrequest("POST", path, skip_host=True, skip_accept_encoding=True)
        for name, value in headers.items():
            if value is not None:
                link.putheader(name, value)
        link.endheaders(body)
        status = link.getresponse().status
        link.close()
        return status

    def test_good(self):
        self.assertEqual(self.post(), 200)
        self.assertEqual(self.asked, [("one", 1)])

    def test_bad(self):
        cases = [(403, {"Origin": "http://evil.example"}), (403, {"Origin": None}), (403, {"Host": "evil.example"}),
                 (403, {"X_Stalker_PDA": None}), (415, {"Content_Type": "text/plain"}), (413, {"Content_Length": "99999"}),
                 (413, {"Content_Length": "-1"}), (404, {"path": "/other"})]
        cases += [(400, {"body": body}) for body in (
            b"{", b"[]", b'{"task": "one"}', b'{"task": "one", "step": true}', b'{"task": "one", "step": 0}',
            b'{"task": "a b", "step": 1}', b'{"task": 5, "step": 1}', b'{"task": "one", "step": 1, "x": 1}')]
        for status, change in cases:
            with self.subTest(change=change):
                self.assertEqual(self.post(**change), status)
        self.assertEqual(self.asked, [])


class WatcherTest(unittest.TestCase):
    def test_disabled(self):
        watcher = pc_client.Watcher(pc_client.State(), None, None, mock.Mock(), None)
        watcher.live = mock.Mock()
        with mock.patch.object(pc_client, "switch") as change:
            self.assertIn("вимкнено", plain(watcher.obey("one", 1)))
            watcher.allowed = lambda: True
            self.assertIn("не відповідає", plain(watcher.obey("one", 1)))
            change.assert_not_called()
            watcher.state.update(status={"source": "live"})
            change.side_effect = LiveError("ні")
            self.assertEqual(watcher.obey("one", 1), "ні")
