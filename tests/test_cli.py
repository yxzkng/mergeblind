import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from mergeblind.__main__ import main
from mergeblind.demo import demo
from mergeblind.report import render


class CliTest(unittest.TestCase):
    def invoke(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = main(args)
        return status, out.getvalue(), err.getvalue()

    def test_demo_gate(self):
        status, data, err = self.invoke("demo", "--json", "--fail")
        self.assertEqual(status, 1, err)
        pairs = json.loads(data)["pairs"]
        self.assertEqual([p["status"] for p in pairs],
                         ["risk", "risk", "conflict", "clear", "clear", "clear"])
        self.assertEqual(pairs[0]["issues"][0]["evidence"][-1]["ref"], "api-v2")
        self.assertEqual(pairs[1]["issues"][0]["rule"], "flyway-version")

    def test_contract_demo(self):
        status, data, err = self.invoke("demo", "--contracts", "--json")
        self.assertEqual(status, 0, err)
        risk, first, second = json.loads(data)["pairs"]
        self.assertEqual([risk["status"], first["status"], second["status"]],
                         ["risk", "clear", "clear"])
        self.assertEqual({i["rule"] for i in risk["issues"]},
                         {"removed-function", "incompatible-call", "removed-env-key"})

    def test_web_demo(self):
        status, data, err = self.invoke("demo", "--web", "--json", "--fail")
        self.assertEqual(status, 1, err)
        risk, first, second = json.loads(data)["pairs"]
        self.assertEqual([risk["status"], first["status"], second["status"]],
                         ["risk", "clear", "clear"])
        self.assertEqual({i["rule"] for i in risk["issues"]},
                         {"removed-function", "incompatible-call", "js-arity-change"})

    def test_report(self):
        data = demo()
        data["pairs"][0]["issues"][0]["key"] = "<script>alert(1)</script>"
        page = render(data)
        self.assertNotIn("<script>", page)
        self.assertIn("&lt;script&gt;", page)
        for i in range(1, 7):
            self.assertEqual(page.count(f'href="#pair-{i}"'), 2)
            self.assertEqual(page.count(f'id="pair-{i}"'), 1)

    def test_no_clobber(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "custom.html"
            report.write_text("keep")
            status, _, _ = self.invoke("demo", "--html", str(report))
            self.assertEqual(status, 2)
            self.assertEqual(report.read_text(), "keep")

    def test_missing_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            status, _, err = self.invoke("scan", "a", "b", "--repo", tmp)
            self.assertEqual(status, 2)
            self.assertIn("mergeblind:", err)
