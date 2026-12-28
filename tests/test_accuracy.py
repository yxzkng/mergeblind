"""Real diverged Git tips. Each scenario checks the public CLI, including --fail."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from mergeblind.__main__ import main
from mergeblind.repo import git
from mergeblind.report import render


V1 = {"api.py": '@app.get("/v1/orders")\ndef orders(): pass'}
V2 = {"api.py": V1["api.py"].replace("v1", "v2")}
CALL = {"mobile.ts": 'fetch("/v1/orders")'}


class Accuracy(unittest.TestCase):
    def branches(self, base=V1, server=V2, client=CALL):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        git(self.root, "init", "-b", "main", "--template=")
        git(self.root, "config", "user.name", "Fixture")
        git(self.root, "config", "user.email", "fixture@example.org")
        for branch, files in [("main", base), ("server", server), ("client", client)]:
            if branch != "main":
                git(self.root, "switch", "-qc", branch, "main")
            for path, source in files.items():
                target = self.root / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(source + "\n", encoding="utf-8")
            git(self.root, "add", ".")
            git(self.root, "commit", "-qm", branch)

    def check(self, expected, *refs, scope=None):
        args = ["scan", "--repo", str(self.root), "--json", "--fail"]
        if scope:
            args.extend(["--scope", scope])
        out = io.StringIO()
        with redirect_stdout(out):
            rc = main(args + list(refs or ("server", "client")))
        report = json.loads(out.getvalue())
        pair, = report["pairs"]
        self.assertEqual(pair["status"], expected, pair)
        self.assertEqual(rc, int(expected != "clear"))
        self.assertIn('class="' + expected + '"', render(report))
        return pair

    def test_first_caller(self):
        self.branches()
        self.check("risk")

    def test_migrated_existing_caller_and_new_mobile(self):
        self.branches({**V1, "web.ts": 'fetch("/v1/orders")'},
                      {**V2, "web.ts": 'fetch("/v2/orders")'})
        for refs in [("server", "client"), ("client", "server")]:
            issue, = self.check("risk", *refs)["issues"]
            self.assertEqual(issue["evidence"][0]["path"], "mobile.ts")

    def test_comment(self):
        self.branches(client={"mobile.ts": 'const n = 1; // fetch("/v1/orders")'})
        self.check("clear")

    def test_header_only(self):
        self.branches(client={"mobile.ts": 'fetch("/v1/orders", {headers: {Accept: "application/json"}})'})
        self.check("risk")

    def test_multiline(self):
        self.branches(client={"mobile.ts": 'const data =\n  fetch(\n    "/v1/orders"\n  )'})
        issue, = self.check("risk")["issues"]
        self.assertEqual(issue["evidence"][0]["line"], 2)

    def test_spring_default_mapping(self):
        java = '@RequestMapping("/v1/orders")\nclass Orders { @GetMapping public String get() {return "ok";} }'
        self.branches({"A.java": java}, {"A.java": java.replace("v1", "v2")})
        self.check("risk")

    def test_string(self):
        self.branches(client={"mobile.ts": """const s = 'fetch("/v1/orders")'"""})
        self.check("clear")

    def test_no_supported_files(self):
        self.branches({"m.go": "package main"}, {"a.go": "package main"}, {"b.go": "package main"})
        self.check("unknown")

    def test_invalid_python(self):
        self.branches(server={"api.py": "def broken("})
        pair = self.check("partial")
        self.assertFalse(pair["issues"])
        self.assertEqual(pair["skipped"], ["api.py"])

    def test_shared_route(self):
        self.branches({"shop/api.py": V1["api.py"], "admin/api.py": V1["api.py"]},
                      {"shop/api.py": V2["api.py"]}, {"shop/mobile.ts": CALL["mobile.ts"]})
        self.check("partial")
        self.check("risk", scope="shop")

    def test_new_call_in_existing_file_has_exact_evidence(self):
        old = 'function old() { return fetch("/v1/orders"); }'
        new = 'function added() { return fetch("/v1/orders"); }'
        for text, line in [(old + "\n" + new, 2), (new + "\n" + old, 1)]:
            with self.subTest(line=line):
                self.branches({**V1, "web.ts": old}, V2, {"web.ts": text})
                issue, = self.check("risk")["issues"]
                self.assertEqual(issue["evidence"][0]["line"], line)

    def test_line_shift_alone_is_not_new(self):
        self.branches({**V1, **CALL}, V2, {"mobile.ts": "// moved\n\n" + CALL["mobile.ts"]})
        self.check("clear")

    def test_one_skip_does_not_taint_unrelated_pairs(self):
        self.branches(client={"unparsed.py": "def bad("})
        args = ["scan", "main", "client", "server", "--repo", str(self.root), "--json"]
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(args), 0)
        data = json.loads(out.getvalue())
        self.assertEqual([p["status"] for p in data["pairs"]], ["partial", "clear", "partial"])
        self.assertEqual(data["pairs"][1]["skipped"], [])

    def test_migration_risk_survives_unrelated_skip(self):
        self.branches(server={"db/V2__one.sql": "", "bad.ts": "fetch("},
                      client={"db/V2__two.sql": ""})
        pair = self.check("risk")
        self.assertEqual(pair["skipped"], ["bad.ts"])
        self.assertEqual(pair["coverage"]["migrations"], 2)

    def test_unsupported_language_does_not_hide_known_conflict(self):
        self.branches({"file.go": "package a"}, {"file.go": "package b"}, {"file.go": "package c"})
        pair = self.check("conflict")
        self.assertIsNone(pair["coverage"])

    def test_existing_caller_alone_is_not_a_cross_branch_issue(self):
        self.branches({**V1, **CALL}, V2, {"new.ts": "console.log(2)"})
        self.check("clear")
