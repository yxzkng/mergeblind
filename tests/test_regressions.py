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


class BrowserRegressions(unittest.TestCase):
    def test_optional_environment_access(self):
        for code in ["process.env?.PORT", "process.env?.['PORT']", "process?.env?.PORT",
                     "import.meta.env?.PORT", 'import.meta.env?.["PORT"]']:
            with self.subTest(code=code):
                issue, = changes("PORT=", "OTHER=", code, source=".env.example", client="web.ts")
                self.assertEqual(issue["rule"], "removed-env-key")
        for code in ["process.env?.[key]", "delete process.env?.PORT", "process.env ? PORT : 0"]:
            self.assertFalse(changes("PORT=", "OTHER=", code, source=".env.example", client="web.ts"))

    def http(self, code):
        return changes('@app.get("/orders")\ndef f(): pass', "", code, client="web.ts")

    def test_user_fetch_is_not_http(self):
        for code in ['const fetch = key => key; fetch("/orders")',
                     'function fetch(x) {return x} fetch("/orders")',
                     'function cache(fetch) {return fetch("/orders")}',
                     'const cache = (fetch) => fetch("/orders");',
                     'import {read as fetch} from "./cache"; fetch("/orders")']:
            with self.subTest(code=code):
                self.assertFalse(self.http(code))

    def test_browser_fetch_outside_shadow(self):
        for code in ['function cache(fetch){fetch("/orders")}\nfetch("/orders")',
                     'const fetch = x => x;\nwindow.fetch("/orders")',
                     'const cache = fetch => fetch("/orders");\nglobalThis.fetch("/orders")',
                     'const cache = fetch => fetch("/orders")\nfetch("/orders")',
                     'if (ok) {const fetch = fn; fetch("/orders")}\nfetch("/orders")']:
            with self.subTest(code=code):
                issue, = self.http(code)
                self.assertEqual([e["line"] for e in issue["evidence"] if e["role"] == "New caller"], [2])

    def test_fetch_with_explicit_undefined(self):
        issue, = self.http('fetch("/orders", undefined)')
        self.assertEqual(issue["key"], "GET /orders")
