"""Web module contracts, from direct extraction to real four-tree Git scans."""
import json
import unittest

from mergeblind.extract import extract
from mergeblind.repo import git
from tests import test_accuracy
from tests.test_symbols import changes


def web(old, new, use, source="src/api.ts", client="src/ui.tsx", previous=""):
    return changes(old, new, use, previous, source, client)


ONE = "export function f(x: number) { return x }"
TWO = "export function f(x: number, y: number) { return x + y }"
CALL = "import { f } from './api';\nf(1)"


class WebModules(unittest.TestCase):
    def test_named_namespace_index_and_output_extensions(self):
        for module, expression in [
            ("./api", "import { f as run } from SPEC; run(1)"),
            ("./api.js", "import * as api from SPEC; api.f(1)"),
            ("./api.ts", "import { type Row, f } from SPEC; f(1)"),
            ("../src/./api", "import other, { f } from SPEC; f(1)"),
        ]:
            with self.subTest(module=module):
                issue, = web(ONE, TWO, expression.replace("SPEC", repr(module)))
                self.assertEqual(issue["key"], "src/api.ts#f")
                self.assertEqual(issue["rule"], "incompatible-call")
        issue, = web(ONE, "", CALL, source="src/api/index.ts")
        self.assertEqual(issue["key"], "src/api/index.ts#f")

    def test_default_named_anonymous_and_alias_exports(self):
        for provider in [
            "export default function f(x) {}",
            "export default async function (x) {}",
            "export default (x) => x",
            "export default async x => x",
            "const local = x => x; export default local",
            "function local(x){} export {local as default}",
        ]:
            with self.subTest(provider=provider):
                issue, = web(provider, "", "import cost from './api'; cost(1)")
                self.assertEqual(issue["rule"], "removed-function")
                self.assertEqual(issue["key"], "src/api.ts#default")

    def test_commonjs(self):
        for provider, use in [
            ("exports.f = x => x", "const {f: g} = require('./api'); g(1)"),
            ("module.exports = function(x) {}", "const fn = require('./api'); fn(1)"),
            ("function f(x) {} module.exports = {f}", "const lib = require('./api'); lib.f(1)"),
            ("module.exports = {f(x) {}}", "const g = require('./api').f; g(1)"),
            ("module.exports.f = (x) => x", "const {f} = require('./api.cjs'); f(1)"),
        ]:
            with self.subTest(provider=provider):
                issue, = web(provider, "", use, "src/api.cjs", "src/ui.cjs")
                self.assertEqual(issue["rule"], "removed-function")

    def test_type_arguments_nested_commas_and_tsx(self):
        old = "export const f = async <T, U>(x: Record<T, U>): Promise<T> => read(x)"
        use = """import {f as get} from './api.js'
                 export function Row() {
                   return <div>{get<Key, Value>({a: fn(1, 2), b: [3, 4]},)}</div>
                 }"""
        issue, = web(old, TWO, use)
        self.assertEqual(issue["evidence"][0]["line"], 3)

    def test_arity(self):
        for old, new, expr, expected in [
            ("x", "x, y", "1", True),
            ("x, y?", "x, y", "1", True),
            ("x, y", "x", "1, 2", True),
            ("x", "x, y?: string", "1", False),
            ("x", "x, y = fn(1, 2)", "1", False),
            ("x", "x, ...args: unknown[]", "1", False),
            ("x, ...args: number[]", "x", "1, 2, 3", True),
            ("x", "x = 1, y: number", "1", True),
            ("x", "this: void, x", "1", False),
            ("{a,b}: Row", "{a,b}: Row, id: string", "{a: 1, b: 2}", True),
            ("x", "renamed: string", "1", False),
            ("x", "x, y", "", False),
            ("x", "x, y", "...args", False),
            ("x", "x, y", "1, ...args", False),
        ]:
            with self.subTest(old=old, new=new, expr=expr):
                issues = web(f"export function f({old}) {{}}", f"export function f({new}) {{}}",
                             f"import {{f}} from './api'; f({expr})")
                self.assertEqual([i["rule"] for i in issues], ["incompatible-call"] if expected else [])

    def test_javascript_missing_is_advisory_and_extra_arguments_are_legal(self):
        one, two = "export const f = x => x", "export const f = (x, y) => x + y"
        issue, = web(one, two, CALL, "src/api.js", "src/ui.jsx")
        self.assertEqual(issue["rule"], "js-arity-change")
        self.assertIn("undefined", issue["fix"])
        self.assertFalse(web(two, one, CALL.replace("f(1)", "f(1,2)"), "src/api.js", "src/ui.js"))
        self.assertFalse(web(one, one.replace("x =>", "(x, y = 0) =>"), CALL, "src/api.js"))

    def test_no_guessing_dynamic_calls_external_imports_or_local_shadowing(self):
        for expr in [
            "import type {f} from './api'; f(1)",
            "import {f} from 'api'; f(1)",
            "import {f} from '@/api'; f(1)",
            "import {f} from './other'; f(1)",
            "import {f} from './api'; obj.f(1); new f(1)",
            "import {f} from './api'; function inner(f) { f(1) }",
            "import {f} from './api'; function inner(f: Fn): number { return f(1) }",
            "import {f} from './api'; const inner = (f: Fn): number => f(1)",
            "import {f} from './api'; function inner({f}: Props) { f(1) }",
            "import {f} from './api'; const call = (f) => f(1)",
            "import {f} from './api'; { const f = () => 1; f(1) }",
            "import {f} from './api'; const msg = 'f(1)'; /* f(1) */ // f(1)",
            "import {f} from './api'; const re = /f(1)/",
        ]:
            with self.subTest(expr=expr):
                self.assertFalse(web(ONE, "", expr))

    def test_overloads_reexports_and_dynamic_replacements_are_opaque(self):
        for new in ["export {f} from './other'", "export * from './other'",
                    "export const f = wrap(impl)", "export declare function f(x: number): void;",
                    "export function f(x: number): number;\n" + TWO]:
            with self.subTest(new=new):
                self.assertFalse(web(ONE, new, CALL))

    def test_unchanged_caller(self):
        self.assertFalse(web(ONE, "", "\n" + CALL, previous=CALL))

    def test_equivalent_import_paths_do_not_create_new_calls(self):
        self.assertFalse(web(ONE, "", CALL.replace("./api", "./api.js"), previous=CALL))

    def test_no_argument_values_in_facts(self):
        facts = list(extract("api.ts", "export const f = (x = 'SENTINEL') => x"))
        self.assertNotIn("SENTINEL", repr(facts))


class WebIntegration(unittest.TestCase):
    branches = test_accuracy.Accuracy.branches
    check = test_accuracy.Accuracy.check

    def test_new_call_in_same_file_has_correct_evidence(self):
        self.branches({"api.ts": ONE, "ui.ts": CALL}, {"api.ts": ""},
                      {"ui.ts": CALL + "\nf(2)"})
        issue, = self.check("risk")["issues"]
        self.assertEqual(issue["evidence"][0]["line"], 3)

    def test_three_changes_survive_both_orders(self):
        old = ONE + "\nexport const g = () => 1"
        self.branches({"src/api.ts": old, "src/lib.js": "export default x => x"},
                      {"src/api.ts": TWO, "src/lib.js": "export default (x, y) => x + y"},
                      {"src/ui.tsx": CALL + "\nimport {g} from './api'; g()",
                       "src/run.js": "import run from './lib.js'; run('SENTINEL')"})
        for refs in [("server", "client"), ("client", "server")]:
            pair = self.check("risk", *refs, scope="src")
            self.assertEqual([i["rule"] for i in pair["issues"]],
                             ["incompatible-call", "removed-function", "js-arity-change"])
            self.assertEqual(pair["coverage"]["functions"], 2)
            self.assertEqual(pair["coverage"]["calls"], 3)
            self.assertNotIn("SENTINEL", json.dumps(pair))

    def test_ambiguous_files_do_not_claim_deletion(self):
        self.branches({"src/api.ts": ONE, "src/api/index.ts": "export const value = 1"},
                      {"src/api.ts": ""}, {"src/ui.tsx": CALL})
        pair = self.check("partial")
        self.assertIn("Multiple local files", pair["notes"][0])
        self.assertFalse(pair["issues"])

    def test_deleted_module_and_two_spellings_share_one_finding(self):
        self.branches({"api.ts": ONE}, {"server.md": "retire API"},
                      {"ui.ts": CALL, "app.ts": CALL.replace("./api", "./api.js")})
        git(self.root, "switch", "server")
        git(self.root, "rm", "api.ts")
        git(self.root, "commit", "-m", "Remove the entire module")
        issue, = self.check("risk")["issues"]
        self.assertEqual(issue["key"], "api.ts#f")
        self.assertEqual({e["path"] for e in issue["evidence"] if e["role"] == "New call"},
                         {"ui.ts", "app.ts"})

    def test_commonjs_forwarding_stays_ambiguous(self):
        self.branches({"lib.js": "exports.f = x => x"},
                      {"lib.js": "module.exports = require('./other')"},
                      {"app.js": "const { f } = require('./lib'); f(1)"})
        self.check("partial")

    def test_bad_syntax_and_reexports(self):
        for changed in ["export function f(", "export * from './lib'"]:
            self.branches({"api.ts": ONE}, {"api.ts": changed}, {"ui.ts": CALL})
            self.check("partial")
