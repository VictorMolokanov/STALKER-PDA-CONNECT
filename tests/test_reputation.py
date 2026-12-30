import unittest

import pda_ui

MARKUP = """<w><!-- старе --><!--
<part id="reputation"><text>r</text></part>
--><part id="foo"/><!-- <part id="artefacts"/> --></w>"""


class Reputation(unittest.TestCase):
    def test_only_hidden_reputation_returns(self):
        tree = pda_ui.parse_xml(pda_ui.reveal(MARKUP, "reputation"))
        self.assertEqual([n["a"]["id"] for n in tree["c"][0]["c"]], ["reputation", "foo"])
        plain = '<w><part id="reputation"/></w>'
        self.assertEqual(pda_ui.reveal(plain, "reputation"), plain)

    def test_attitudes_follow_the_game(self):
        ui = pda_ui.PdaUi.__new__(pda_ui.PdaUi)
        ui.tr = str
        ui.groups = ["dolg", "bandit", "missing"]
        ui.relations = {
            "reputation": [("bad", -50.0), ("neutral", 50.0), ("good", float("inf"))],
            "reputations": {"bad": [0, -10, 0], "neutral": [0, 0, 0]},
            "communities": {"actor": [0, 400, -5000]},
            "goodwill": [("enemy", -400.0), ("indifferent", 500.0), ("friendly", float("inf"))],
            "order": ["actor", "dolg", "bandit"],
        }
        got = ui.attitudes(-60, 0, {1: 700, 2: 0}.get)
        self.assertEqual([(d["name"], d["text"], d["points"], d["color"]) for d in got],
                         [("dolg", "friendly", 1090, "#00ff00"), ("bandit", "enemy", -5010, "#ff0000")])
        self.assertEqual(ui.attitudes(0, 0, {1: 0, 2: 0}.get)[0]["text"], "indifferent")

    def test_colours_change_past_the_limit(self):
        self.assertEqual([pda_ui.sign_color(v, 50) for v in (-51, -50, 0, 50, 51)],
                         ["#ff0000", "#c0c0c0", "#c0c0c0", "#c0c0c0", "#00ff00"])
