import unittest

from pda_ui import PdaUi


class RouteTest(unittest.TestCase):
    def setUp(self):
        self.ui = PdaUi.__new__(PdaUi)
        self.ui.graph_edges = [[(1, 1.0), (2, 5.0)], [(3, 1.0)], [(3, 1.0)], [], []]
        self.ui.graph_closed = set()

    def test_shortest(self):
        self.assertEqual(self.ui.route(0, 3), [0, 1, 3])
        self.assertEqual(self.ui.route(0, 4), [])

    def test_closed(self):
        self.ui.graph_closed = {1}
        self.assertEqual(self.ui.route(0, 3), [0, 2, 3])


if __name__ == "__main__":
    unittest.main()
