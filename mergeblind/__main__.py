"""Command line entry point."""
import argparse
import json
import sys
from pathlib import Path

from .demo import demo
from .engine import scan
from .report import coverage_text, render
from .repo import ScanError, resolve, worktrees


def plain(report):
    lines = []
    for pair in report["pairs"]:
        label = pair["status"].upper()
        lines.append(f'{label:8}  {pair["left"]} + {pair["right"]}')
        if pair["coverage"]:
            lines.append("          " + coverage_text(pair))
        lines.extend("          " + note for note in pair["notes"])
        if pair["skipped"]:
            lines.append("          Skipped in at least one snapshot: " + ", ".join(pair["skipped"]))
        for path in pair["conflicts"]:
            lines.append("          Git conflict in " + path)
        for issue in pair["issues"]:
            lines.append(f'          {issue["rule"]}  {issue["key"]}')
            lines.append("          " + issue["summary"])
            for site in issue["evidence"]:
                lines.append(f'          {site["ref"]}  {site["path"]}:{site["line"]}  {site["role"]}')
            lines.append("          " + issue["fix"])
    lines.append(f'{len(report["pairs"])} pairs checked · committed snapshots only')
    return "\n".join(lines)


def clean(text):
    return "".join(c if c.isprintable() or c == "\n" else repr(c)[1:-1] for c in text)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Catch broken contracts in clean Git merges.")
    sub = parser.add_subparsers(dest="mode", required=True)
    check = sub.add_parser("scan", help="Compare committed refs pairwise")
    check.add_argument("refs", nargs="*", help="Two or more local refs, tags or commit IDs")
    check.add_argument("--repo", type=Path, default=Path.cwd(), help="Path to Git repository")
    check.add_argument("--scope", default="", help="Limit contract checks to a repository directory")
    check.add_argument("--worktrees", action="store_true", help="Use all checked-out HEADs")
    example = sub.add_parser("demo", help="Create and scan disposable branches")
    scenarios = example.add_mutually_exclusive_group()
    scenarios.add_argument("--web", action="store_true",
                           help="Show TypeScript, TSX and JavaScript module changes")
    scenarios.add_argument("--contracts", action="store_true",
                           help="Show Python call and environment template conflicts")
    for command in (check, example):
        command.add_argument("--html", type=Path, help="Create a new offline HTML report")
        command.add_argument("--json", action="store_true", help="Write JSON to stdout")
        command.add_argument("--fail", action="store_true", help="Exit 1 for any non-clear result")
    args = parser.parse_args(argv)
    try:
        if args.mode == "demo":
            result = demo(args.contracts, args.web)
        else:
            if args.worktrees and args.refs:
                parser.error("Choose explicit refs or --worktrees.")
            refs = (worktrees(args.repo) if args.worktrees else
                    {name: resolve(args.repo, name) for name in args.refs})
            scope = args.scope.strip("/")
            if ".." in scope.split("/") or args.scope.startswith("/"):
                parser.error("Use a repository-relative directory.")
            result = scan(args.repo, refs, scope + "/" if scope else "")
        if args.html:
            with args.html.open("x", encoding="utf-8") as output:
                output.write(render(result))
        print(json.dumps(result, indent=2) if args.json else clean(plain(result)))
        blocked = result["skipped"] or any(p["status"] != "clear" for p in result["pairs"])
        return int(args.fail and bool(blocked))
    except (ScanError, OSError) as err:
        print("mergeblind: " + clean(str(err)), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
