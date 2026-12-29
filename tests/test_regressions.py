"""Public 0.6.0 audit cases, with controls for local shadowing."""
import unittest

from tests.test_symbols import changes


class BindingRegressions(unittest.TestCase):
    def test_nested_bindings_do_not_hide_outer_calls(self):
        for nested in ["def label(pay): return pay(1)", "label = lambda pay: pay(1)",
                       "async def inner():\n        from other import pay\n        pay(1)"]:
            with self.subTest(nested=nested):
                body = f"from api import pay\ndef checkout():\n    {nested}\n    return pay(5)"
                issue, = changes("def pay(n): pass", "def pay(n, currency): pass", body)
                self.assertEqual(issue["rule"], "incompatible-call")
                self.assertEqual([e["line"] for e in issue["evidence"] if e["role"] == "New call"],
                                 [len(body.splitlines())])

    def test_function_imports(self):
        for use in ["from .api import pay as send\n    send(1)",
                    "import pkg.api as billing\n    billing.pay(1)",
                    "from pkg.api import pay\n    pay(1)"]:
            with self.subTest(use=use):
                issue, = changes("def pay(n): pass", "", "async def checkout():\n    " + use,
                                 source="pkg/api.py", client="pkg/cart.py")
                self.assertEqual(issue["key"], "pkg.api.pay")

    def test_local_alias_lifetime(self):
        for code in ["def f():\n    from api import pay\n    pay = other\n    pay(1)",
                     "def f():\n    from api import pay\npay(1)",
                     "from api import pay\ndef f():\n    from other import pay\n    pay(1)",
                     "def f():\n    pay(1)\n    from api import pay"]:
            self.assertFalse(changes("def pay(n): pass", "", code))
