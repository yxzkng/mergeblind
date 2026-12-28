import unittest
from copy import deepcopy

from mergeblind.demo import demo
from mergeblind.review import MARKER, markdown


class Review(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = demo(contracts=True)
        cls.url = "https://github.com/example/shop"

    def setUp(self):
        self.data = deepcopy(self.report)
        self.data["pairs"] = self.data["pairs"][:1]
        self.pair = self.data["pairs"][0]
        self.data["refs"].pop("audit")

    def render(self):
        return markdown(self.data, self.url)

    def test_evidence_links_to_its_own_parent(self):
        text = self.render()
        refs = self.data["refs"]
        self.assertTrue(text.startswith(MARKER))
        self.assertIn("3 integration risks", text)
        self.assertIn(f"/blob/{refs['email']}/send.py#L6", text)
        self.assertIn(f"/blob/{refs['refactor']}/billing.py#L1", text)
        self.assertIn("New function (order, *, currency)", text)
        self.assertIn("removed-env-key", text)
        self.assertIn("mergeblind scan " + " ".join(refs.values()), text)

    def test_coverage_states_are_distinct(self):
        self.pair["issues"] = []
        for state, title in [("clear", "No supported cross-branch risks"),
                             ("partial", "Incomplete coverage"),
                             ("conflict", "Git conflict"),
                             ("unknown", "No supported contracts")]:
            self.pair["status"] = state
            self.assertIn(title, self.render())

    def test_untrusted_text_stays_in_code_and_links_are_encoded(self):
        self.pair["issues"][0]["evidence"][0]["path"] = "a )#file.py"
        self.pair["notes"] = ["`\n# forged heading"]
        self.pair["skipped"] = ["`\r\n![image](https://example.org)"]
        text = self.render()
        self.assertIn("/a%20%29%23file.py#L6", text)
        self.assertNotIn("\n# forged", text)
        self.assertNotIn("\n![", text)
        self.assertIn("Skipped paths (1)", text)

    def test_large_reports_keep_the_fix_and_remain_bounded(self):
        issue = self.pair["issues"][0]
        issue["evidence"] = issue["evidence"][:1] * 100 + issue["evidence"][1:]
        self.pair["issues"] = [issue] * 500
        text = self.render()
        self.assertLess(len(text), 60000)
        self.assertIn("Previous function", text)
        self.assertIn("more findings", text)
        self.assertIn("more locations omitted", text)
