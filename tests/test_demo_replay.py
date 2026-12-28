import unittest

from tools.build_demo import OUTPUT, build


class DemoReplay(unittest.TestCase):
    def test_published_evidence_matches_the_scanner(self):
        self.assertEqual(build(), OUTPUT.read_text(encoding="utf-8"),
                         "Refresh the browser demo with python3 -m tools.build_demo")
