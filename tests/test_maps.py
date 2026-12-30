"""Форма рівнів на загальній карті."""
import collections
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pda_ui import level_rect


class LevelRectTest(unittest.TestCase):
    def shape(self, r):
        return (r[2] - r[0]) / (r[3] - r[1])

    def test_square_place_of_a_long_level_becomes_long(self):
        bound, rect = [-147.0, -41.5, 153.0, 21.8], [172.0, 1612.0, 174.0, 1614.0]
        out = level_rect(bound, rect)
        self.assertAlmostEqual(self.shape(out), self.shape(bound), delta=0.01)
        self.assertAlmostEqual((out[1] + out[3]) / 2, 1613)
        self.assertEqual((out[0], out[2]), (172, 174))

    def test_tall_level_stays_inside_its_place(self):
        out = level_rect([0, 0, 10, 40], [100, 100, 120, 110])
        self.assertAlmostEqual(self.shape(out), 0.25)
        self.assertEqual((out[1], out[3]), (100, 110))

    def test_right_place_is_not_touched(self):
        rect = [369.0, 1776.0, 573.0, 1980.0]
        self.assertIs(level_rect([-314, -319, 314, 317], rect), rect)
        self.assertIs(level_rect([0, 0, 0, 0], rect), rect)

    def test_page_functions_have_their_own_names(self):
        # Дві функції з однією назвою в одному файлі: працює лише остання, а перша мовчки зникає.
        for path in sorted((Path(__file__).resolve().parent.parent / "phone").glob("*.js")):
            names = collections.Counter(re.findall(r"^  function (\w+)", path.read_text(encoding="utf-8"), re.M))
            self.assertEqual([name for name, times in names.items() if times > 1], [], path.name)


if __name__ == "__main__":
    unittest.main()
