"""Compare a real Git scan to TypeScript diagnostics on controlled source pairs."""
import argparse
import re
import subprocess
import tempfile
from collections import Counter
from pathlib import Path

from mergeblind.engine import scan
from mergeblind.repo import git, resolve

ONE = "export function f(x: number) { return x }"
TWO = "export function f(x: number, y: number) { return x + y }"
OPTIONAL = "export const f = (x: number, y?: number) => x"
DEFAULT = "export const f = (x: number, y = 1) => x + y"
REST = "export function f(x: number, ...values: number[]) { return values }"
GONE = "export const other = 0"
CALL = "import {f} from './api'; f(1)"
PAIR = "import {f} from './api'; f(1, 2)"
VARIANTS = [
    ("named removal", ONE, GONE, CALL),
    ("alias removal", ONE, GONE, "import {f as run} from './api.js'; run(1)"),
    ("namespace removal", ONE, GONE, "import * as api from './api'; api.f(1)"),
    ("default removal", "export default (x: number) => x", GONE, "import f from './api'; f(1)"),
    ("export list removal", "function work(x: number) {} export {work as f}", GONE, CALL),
    ("required addition", ONE, TWO, CALL),
    ("parameter removed", TWO, ONE, PAIR),
    ("optional made required", OPTIONAL, TWO, CALL),
    ("default removed", DEFAULT, TWO, CALL),
    ("rest removed", REST, ONE, PAIR),
    ("generic call", "export function f<T,U>(x:T){return x}",
     "export function f<T,U>(x:T, y:U){return x}",
     "import {f} from './api'; f<number, string>(1)"),
    ("nested argument", ONE, TWO, "import {f} from './api'; f(Math.max(1,2),)"),
    ("optional addition", ONE, OPTIONAL, CALL),
    ("default addition", ONE, DEFAULT, CALL),
    ("rest addition", ONE, REST, CALL),
    ("optional supplied", OPTIONAL, TWO, PAIR),
    ("rest compatible", TWO, REST, PAIR),
    ("rename parameter", ONE, "export const f = (value: number) => value", CALL),
    ("local shadow", ONE, GONE, "import * as api from './api'; "
     "function run(api: {f(x: number): void}) { api.f(1) }"),
    ("comment only", ONE, GONE, "// import {f} from './api'; f(1)"),
]


def compile_cases(root, tsc):
    files = sorted(str(path.relative_to(root)) for path in root.glob("case*/*.ts*"))
    proc = subprocess.run([tsc, "--noEmit", "--strict", "--skipLibCheck", "--pretty", "false",
                           "--module", "commonjs", "--target", "es2020", "--jsx", "preserve",
                           *files], cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, timeout=60)
    errors = {}
    for line in proc.stdout.splitlines():
        match = re.fullmatch(r"(case\d+)[/\\]ui.tsx\(\d+,\d+\): error TS(\d+): .*", line)
        if not match or match[2] not in {"2305", "2339", "1192", "2554"}:
            raise RuntimeError("Unexpected diagnostic: " + line)
        errors[match[1]] = "incompatible-call" if match[2] == "2554" else "removed-function"
    if bool(proc.returncode) != bool(errors):
        raise RuntimeError("Compiler status disagrees with its diagnostics")
    return errors


def commit(root, title):
    git(root, "add", ".")
    git(root, "commit", "-qm", title)
    return resolve(root, "HEAD")


def replay(root, tsc):
    git(root, "init", "-b", "main", "--template=")
    git(root, "config", "user.name", "MergeBlind benchmark")
    git(root, "config", "user.email", "benchmark@example.org")
    for i, (_, old, _, _) in enumerate(VARIANTS):
        directory = root / f"case{i}"
        directory.mkdir()
        (directory / "api.ts").write_text(old + "\n", encoding="utf-8")
    commit(root, "Original suppliers")
    git(root, "switch", "-qc", "supplier")
    for i, (_, _, new, _) in enumerate(VARIANTS):
        (root / f"case{i}/api.ts").write_text(new + "\n", encoding="utf-8")
    supplier = commit(root, "Change exports")
    if compile_cases(root, tsc):
        raise RuntimeError("Supplier must compile independently")
    git(root, "switch", "-qc", "client", "main")
    for i, (_, _, _, use) in enumerate(VARIANTS):
        (root / f"case{i}/ui.tsx").write_text(use + "\n", encoding="utf-8")
    client = commit(root, "New callers")
    if compile_cases(root, tsc):
        raise RuntimeError("Client must compile against original suppliers")
    git(root, "merge", "--no-edit", "supplier")
    expected = compile_cases(root, tsc)
    refs = {"supplier": supplier, "client": client}
    for order in (refs, dict(reversed(list(refs.items())))):
        pair, = scan(root, order)["pairs"]
        if pair["skipped"] or pair["notes"] or pair["conflicts"]:
            raise RuntimeError("Incomplete merge analysis")
        actual = {}
        for issue in pair["issues"]:
            path = issue["evidence"][0]["path"]
            case = path.split("/")[0]
            if case in actual or path != f"{case}/ui.tsx":
                raise RuntimeError(f"Unexpected finding in {path}")
            actual[case] = issue["rule"]
        if actual != expected:
            raise RuntimeError(f"Expected {expected}, found {actual}")
    for i, (name, *_) in enumerate(VARIANTS):
        print(name, expected.get(f"case{i}", "compatible"), sep=" · ")
    print(f"Matched {len(VARIANTS)} cases in both orders. "
          f"{dict(Counter(expected.values()))}, compatible={len(VARIANTS) - len(expected)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tsc", default="tsc", help="TypeScript 5.9.3 executable on PATH or absolute path")
    args = parser.parse_args()
    print(subprocess.check_output([args.tsc, "--version"], text=True).strip(), flush=True)
    with tempfile.TemporaryDirectory(prefix="mergeblind-ts-") as tmp:
        replay(Path(tmp), args.tsc)


if __name__ == "__main__":
    main()
