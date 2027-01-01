"""Підказка вкладки: моди малюють її смужкою, рамкою або зовсім без неї."""

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

PAGE = Path(__file__).resolve().parent.parent / "phone/pda.js"

STAGE = """
var calls = [], skin = null, hintBox = null, view = { w: 1024 };
var stage = { appendChild: function () {}, removeChild: function () {} };
function num(x) { return parseFloat(x) || 0; }
function find(node, path) {
  return path.split('/').reduce(function (n, name) {
    return n && (n.c || []).filter(function (c) { return c.t === name; })[0];
  }, node);
}
function origin() { return { x: 100, y: 200 }; }
function box(p, x, y, w, h) { return { h: h, style: {}, offsetWidth: 150, appendChild: function () {} }; }
function fontOf() {} function color() {} function fill() {}
function frameLine(p, n) { calls.push(['line', n.a.width]); }
function frame(p, n) { calls.push(['frame', n.a.width]); }
"""


@unittest.skipUnless(shutil.which("node"), "немає node")
class HintTest(unittest.TestCase):
    def show(self, *edge):
        page = PAGE.read_text(encoding="utf-8")
        code = re.search(r"  function hideHint\(\).*?(?=\n  function tap\()", page, re.S).group(0)
        words = {"t": "description", "a": {"x": "10", "y": "8"}, "c": [{"t": "text", "a": {}}]}
        hint = {"t": "button_hint", "a": {"width": "100", "height": "100"}, "c": [*edge, words]}
        tree = {"hint_item": {"t": "window", "a": {}, "c": [hint]}}
        script = STAGE + "var windows = %s;\n%s\nshowHint({}, 'Карта');" % (json.dumps(tree), code)
        script += "\nconsole.log(JSON.stringify([calls, hintBox.h]));"
        done = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_strip(self):
        edge = {"t": "frame_line", "a": {"width": "200", "height": "30"}, "c": []}
        self.assertEqual(self.show(edge), [[["line", 170]], 100])

    def test_frame(self):
        edge = {"t": "frame_window", "a": {"width": "240", "height": "50"}, "c": []}
        self.assertEqual(self.show(edge), [[["frame", 170]], 50])

    def test_bare(self):
        self.assertEqual(self.show(), [[], 100])


if __name__ == "__main__":
    unittest.main()
