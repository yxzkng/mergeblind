import json
import unittest

from mergeblind.engine import compare
from mergeblind.extract import extract
from tests.test_contracts import index
from tests import test_accuracy


def changes(old, new, use, previous="", source="api.py", client="consumer.py"):
    base = {source: old, client: previous}
    editor = {source: new, client: previous}
    return list(compare("editor", "caller", index(**editor), index(**{**base, client: use}),
                        index(**{**editor, client: use}), index(**base)))


class PythonCalls(unittest.TestCase):
    def test_binding(self):
        old = "def f(a, b=2): pass"
        for new, expr, breaks in [
            ("a, b", "f(1)", True),
            ("a, b=2, c=None", "f(1)", False),
            ("a, b=2, *, c", "f(1, 2)", True),
            ("a, *, b=2", "f(1, 2)", True),
            ("a, *, b=2", "f(1, b=2)", False),
            ("a, /, b=2", "f(a=1)", True),
            ("a, c=2", "f(1, b=2)", True),
            ("a, *args, **kwargs", "f(1, b=2)", False),
            ("a, b, c", "f()", False),  # already invalid
            ("a, b, c", "f(*args)", False),
            ("a, b, c", "f(**kw)", False),
        ]:
            with self.subTest(new=new, expr=expr):
                issues = changes(old, f"def f({new}): pass", "from api import f\n" + expr)
                self.assertEqual([i["rule"] for i in issues],
                                 ["incompatible-call"] if breaks else [])

    def test_prior_use_and_changed_call_shape(self):
        previous = "from api import f\nf(1)"
        issue, = changes("def f(a,b=0): pass", "def f(a): pass",
                         previous + "\nf(1,2)", previous)
        self.assertEqual(issue["evidence"][0]["line"], 3)

    def test_relative_alias_and_src(self):
        for use in ["from .api import f as run\nrun()", "from . import api\napi.f()",
                    "import pkg.api as m\nm.f()", "import pkg.api\npkg.api.f()"]:
            issue, = changes("async def f(): pass", "", use, source="src/pkg/api.py",
                             client="src/pkg/ui.py")
            self.assertEqual(issue["key"], "pkg.api.f")
            self.assertEqual(issue["rule"], "removed-function")

    def test_local_shadow_and_unrelated_names(self):
        for use in ["from api import f\ndef wrapper(f): f()",
                    "from api import f\nf = other\nf()",
                    "from other import f\nf()", "x.f()", "f()"]:
            self.assertFalse(changes("def f(): pass", "", use))

    def test_no_false_deletion_on_reexport_or_decoration(self):
        for new in ["from impl import f", "@wrapped\ndef f(): pass", "f = replacement"]:
            self.assertFalse(changes("def f(): pass", new, "from api import f\nf()"))

    def test_overloads_use_the_runtime_definition(self):
        for header, deco in [("import typing", "typing.overload"),
                             ("from typing_extensions import overload as ov", "ov")]:
            stub = f"{header}\n@{deco}\ndef f(x: int): ...\n@{deco}\ndef f(x: str): ...\n"
            use = "from api import f\nf(1)"
            self.assertFalse(changes("def f(x): pass", stub + "def f(x): pass", use))
            issue, = changes("def f(x): pass", stub + "def f(x, y): pass", use)
            self.assertEqual(issue["rule"], "incompatible-call")
            self.assertFalse(changes("def f(x): pass", stub, use))

    def test_default_arguments_never_evaluated_or_printed(self):
        issue, = changes("def f(x=boom('SENTINEL')): pass", "def f(x): pass",
                         "from api import f\nf()")
        self.assertNotIn("SENTINEL", json.dumps(issue))


class Environment(unittest.TestCase):
    def test_supported_reads(self):
        for path, code in [
            ("a.py", "from os import getenv as env\nenv('PORT')"),
            ("a.py", "import os as o\no.environ['PORT']"),
            ("a.py", "from os import environ\nenviron.get('PORT')"),
            ("a.ts", "process.env.PORT"), ("a.js", "process.env['PORT']"),
            ("a.jsx", "import.meta.env.PORT"), ("A.java", 'System.getenv("PORT")'),
            ("A.kt", 'System.getenv("PORT")'),
        ]:
            with self.subTest(path=path, code=code):
                issue, = changes("export PORT=SENTINEL", "APP_PORT=", code,
                                 source=".env.example", client=path)
                self.assertEqual(issue["rule"], "removed-env-key")
                self.assertNotIn("SENTINEL", json.dumps(issue))

    def test_writes_comments_and_defaults(self):
        for path, code in [
            ("a.py", "import os\nos.environ['PORT'] = '80'"),
            ("a.py", "import os\nos.getenv('PORT', '80')"),
            ("a.js", "process.env.PORT = '80'"), ("a.ts", "// process.env.PORT"),
            ("a.js", "delete process.env.PORT"), ("a.kt", 'System.getenv(key)'),
        ]:
            self.assertFalse(changes("PORT=", "", code, source=".env.sample", client=path))

    def test_only_template_key_names_are_extracted(self):
        facts = list(extract(".env.template", "# OFF=xyz\nexport NAME=secret"))
        self.assertEqual([f.key for f in facts], ["NAME"])
        self.assertNotIn("secret", repr(facts))
        self.assertFalse(list(extract(".env", "NAME=secret")))


class Integration(unittest.TestCase):
    branches = test_accuracy.Accuracy.branches
    check = test_accuracy.Accuracy.check

    def test_three_rules_both_orders(self):
        self.branches({"src/app/helpers.py": "def one(): pass\ndef two(a): pass",
                       ".env.example": "EMAIL_HOST=placeholder", ".env": "HIDDEN=sentinel"},
                      {"src/app/helpers.py": "def two(a, b): pass", ".env.example": "MAIL_HOST="},
                      {"src/app/send.py": "from .helpers import one, two\none()\ntwo(1)",
                       "web.ts": "process.env.EMAIL_HOST; process.env.HIDDEN"})
        for refs in [("server", "client"), ("client", "server")]:
            pair = self.check("risk", *refs)
            self.assertEqual({i["rule"] for i in pair["issues"]},
                             {"removed-function", "incompatible-call", "removed-env-key"})
            self.assertEqual(pair["coverage"]["files"], 4)
            self.assertNotIn("placeholder", json.dumps(pair))
            self.assertNotIn("sentinel", json.dumps(pair))

    def test_unparseable_change(self):
        self.branches({"m.py": "def f(): pass"}, {"m.py": "def f("},
                      {"use.py": "from m import f\nf()"})
        self.check("partial")

    def test_template_retained_in_merge(self):
        self.branches({".env.sample": "KEY="}, {".env.sample": "OTHER=", ".env.template": "KEY="},
                      {"web.ts": "process.env.KEY"})
        self.check("clear")

    def test_unparseable_prior_caller_is_not_a_new_call(self):
        self.branches({"m.py": "def f(): pass", "use.py": "from m import f\nf( "},
                      {"m.py": ""}, {"use.py": "from m import f\nf()"})
        self.check("partial")

    def test_external_imports_do_not_claim_function_coverage(self):
        self.branches({"m.py": "import math"}, {"m.py": "import math\nmath.sqrt(9)"},
                      {"use.py": "from sys import exit\nexit()"})
        pair = self.check("unknown")
        self.assertEqual(pair["coverage"]["calls"], 0)
