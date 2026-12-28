"""Replay release changes against manually labeled consumer calls in temporary Git repos."""
import argparse
import tempfile
from collections import Counter
from pathlib import Path

from mergeblind.engine import scan
from mergeblind.extract import extract
from mergeblind.repo import git, resolve

REMOVED = "removed-function"
CHANGED = "incompatible-call"
OK = "compatible"

# The labels are fixed inputs. They describe Python argument binding, not return values.
CASES = {
    "urllib3": [
        ("util.url.split_first", '"a:b", ":"', REMOVED),
        ("util.url.get_host", '"https://example.org"', REMOVED),
        ("filepost.iter_fields", "{}", REMOVED),
        ("util.url.parse_url", '"https://example.org"', OK),
        ("filepost.iter_field_objects", "{}", OK),
    ],
    "packaging": [
        ("markers.format_full_version", "info", REMOVED),
        ("markers._get_env", 'environment, "os_name"', REMOVED),
        ("_manylinux._is_linux_armhf", "", CHANGED),
        ("markers._eval_op", "lhs, op, rhs", CHANGED),
        ("tags._abi3_applies", "(3, 10)", CHANGED),
        ("_manylinux.platform_tags", '"linux", "x86_64"', CHANGED),
        ("tags.parse_tag", '"py3-none-any"', OK),
        ("utils.canonicalize_name", '"My-Pkg"', OK),
        ("utils.canonicalize_version", '"1.0"', OK),
    ],
    "idna": [
        ("core.valid_string_length", 'label=b"example", trailing_dot=False', CHANGED),
        ("core.encode", '"example"', OK),
        ("core.decode", 'b"example"', OK),
    ],
    "requests": [
        ("api.request", '"GET", url, timeout=1', OK),
        ("api.get", "url, params={}", OK),
        ("api.post", "url, json={}", OK),
    ],
}


def version(vendor, package):
    for line in (vendor / "vendor.txt").read_text(encoding="utf-8").splitlines():
        if line.strip().startswith(package + "=="):
            return line.strip().split("==")[1].split()[0]
    raise ValueError(f"Missing version for {package}")


def snapshot(root, vendor, package):
    files = []
    for src in sorted((vendor / package).rglob("*.py")):
        if not src.is_file() or src.is_symlink():
            continue
        dst = root / src.relative_to(vendor)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(src.read_bytes())
        files.append(dst)
    if not files:
        raise ValueError(f"Missing source for {package}")
    return files


def commit(root, message):
    git(root, "add", "-Af", ".")
    git(root, "commit", "-qm", message)
    return resolve(root, "HEAD")


def consumer(root, package):
    lines = []
    labels = {}
    for i, (symbol, args, expected) in enumerate(CASES[package]):
        key = f"{package}.{symbol}"
        module, name = key.rsplit(".", 1)
        lines.extend([f"from {module} import {name} as probe{i}", f"probe{i}({args})"])
        labels[key] = expected
    source = "\n".join(lines) + "\n"
    # A silent parser failure must not earn credit for a compatible call.
    calls = {f.key: f.detail for f in extract("consumer.py", source) if f.kind == "call"}
    for key in labels:
        path = key.rsplit(".", 1)[0].replace(".", "/") + ".py"
        facts = extract(path, (root / path).read_text(encoding="utf-8"))
        definitions = [f.detail for f in facts if f.kind == "function" and f.key == key]
        if len(definitions) != 1 or key not in calls or not calls[key].binds(definitions[0]):
            raise ValueError(f"Invalid or unresolved base probe for {key}")
    (root / "consumer.py").write_text(source, encoding="utf-8")
    return labels


def initialize(root):
    git(root, "init", "-b", "main", "--template=")
    git(root, "config", "user.name", "MergeBlind benchmark")
    git(root, "config", "user.email", "benchmark@example.org")


def replay(root, old, new, package):
    initialize(root)
    files = snapshot(root, old, package)
    commit(root, "Base")
    git(root, "switch", "-qc", "upgrade")
    for path in files:
        path.unlink()
    upgraded = snapshot(root, new, package)
    upgrade = commit(root, "Upgrade")
    git(root, "switch", "-qc", "client", "main")
    labels = consumer(root, package)
    client = commit(root, "Add probes")
    print(f"{package} {version(old, package)} -> {version(new, package)} "
          f"({len(files)} -> {len(upgraded)} Python files)")
    refs = {"client": client, "upgrade": upgrade}
    findings = check_pair(root, refs)
    if findings.keys() - labels.keys():
        raise ValueError(f"Unexpected finding: {findings.keys() - labels.keys()}")
    found = {k: rule for k, (rule, _) in findings.items()}
    counts = Counter()
    for key, expected in labels.items():
        actual = found.get(key, OK)
        if expected == actual:
            counts["TN" if actual == OK else "TP"] += 1
        elif expected == OK:
            counts["FP"] += 1
        elif actual == OK:
            counts["FN"] += 1
        else:
            counts["wrong_rule"] += 1
        print(f"  {key}: {actual}" + (f" (expected {expected})" if actual != expected else ""))
    return counts


def check_pair(root, refs):
    results = []
    for order in (refs, dict(reversed(list(refs.items())))):
        pair, = scan(root, order)["pairs"]
        if pair["status"] not in {"clear", "risk"} or pair["notes"] or pair["skipped"]:
            raise ValueError(f"Incomplete scan: {pair['status']} {pair['notes']} {pair['skipped']}")
        found = {}
        for issue in pair["issues"]:
            if issue["key"] in found:
                raise ValueError(f"Unexpected finding: {issue['key']}")
            found[issue["key"]] = (issue["rule"], sorted(
                e["line"] for e in issue["evidence"] if e["role"] == "New call"))
        results.append(found)
    if results[0] != results[1]:
        raise ValueError("Branch order changed the findings")
    return results[0]


# (supplier module, unchanged client from the older release, expected call sites)
MODULES = [
    ("urllib3/util/url.py", "urllib3/connectionpool.py",
     {"urllib3.util.url.get_host": (REMOVED, [506, 1044])}),
    ("packaging/_manylinux.py", "packaging/tags.py",
     {"packaging._manylinux.platform_tags": (CHANGED, [425])}),
    ("packaging/tags.py", "packaging/utils.py", {}),
    ("idna/core.py", "idna/codec.py", {}),
]


def modules(root, old, new, supplier, client, expected):
    initialize(root)

    def put(vendor, path):
        dest = root / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes((vendor / path).read_bytes())

    put(old, supplier)
    commit(root, "Original module")
    put(new, supplier)
    upgrade = commit(root, "Replace module")
    git(root, "switch", "-qc", "client", "HEAD~1")
    put(old, client)
    consumer_tip = commit(root, "Add unchanged client module")
    actual = check_pair(root, {"upgrade": upgrade, "client": consumer_tip})
    print(f"{client} + {supplier}: {actual}")
    return actual == expected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old", type=Path, help="Older pip/_vendor directory")
    parser.add_argument("new", type=Path, help="Newer pip/_vendor directory")
    args = parser.parse_args()
    totals = Counter()
    for package in CASES:
        with tempfile.TemporaryDirectory(prefix="mergeblind-bench-") as tmp:
            totals.update(replay(Path(tmp), args.old, args.new, package))
    print(" ".join(f"{k}={totals[k]}" for k in ("TP", "TN", "FP", "FN", "wrong_rule")))
    matched = 0
    for case in MODULES:
        with tempfile.TemporaryDirectory(prefix="mergeblind-bench-") as tmp:
            matched += modules(Path(tmp), args.old, args.new, *case)
    print(f"Module pairs matched: {matched}/{len(MODULES)}")
    return int(bool(matched != len(MODULES) or totals["FP"] or totals["FN"] or totals["wrong_rule"]))


if __name__ == "__main__":
    raise SystemExit(main())
