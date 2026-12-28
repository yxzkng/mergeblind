"""Read a bounded snapshot of other open PRs targeting the same branch."""
import re
from urllib.parse import urlencode

from .repo import ScanError, resolve
from .review import MARKER, markdown


def peer_limit(value):
    if not re.fullmatch(r"0|[1-9][0-9]?", value) or int(value) > 50:
        raise ScanError("open-pr-limit must be an integer from 0 to 50.")
    return int(value)


def discover(api, root, number, base, limit):
    # Request one extra record for the triggering PR and one to detect truncation.
    query = urlencode(dict(state="open", base=base, sort="updated", direction="desc",
                           per_page=limit + 2))
    rows = api("GET", "pulls?" + query)
    refs, gaps = {}, []
    seen = {number}
    for row in rows:
        other = row["number"]
        if other in seen or row["state"] != "open" or row["base"]["ref"] != base:
            continue
        if type(other) is not int or other <= 0:
            raise ScanError("Invalid pull request number.")
        if len(seen) > limit:
            gaps.append("More open PRs exist. Increase open-pr-limit to check more.")
            break
        seen.add(other)
        sha = row["head"]["sha"]
        try:
            if re.fullmatch("[a-f0-9]{40}", sha or "") and resolve(root, sha) == sha:
                refs[f"PR-{other}"] = sha
                continue
        except ScanError:
            pass
        gaps.append(f"PR #{other} head unavailable locally. Check fetch depth and fork refs.")
    return refs, gaps


def combined(report, url, number, gaps):
    """Keep a short index for every comparison even if detail blocks overflow."""
    pairs, refs = report["pairs"], report["refs"]
    statuses = {p["status"] for p in pairs}
    if gaps:
        statuses.add("partial")
    status = next(s for s in ("risk", "conflict", "partial", "unknown", "clear") if s in statuses)
    total = sum(len(p["issues"]) for p in pairs)
    lines = [MARKER, "", f"### MergeBlind · PR #{number} · {status}", "",
             f"{len(pairs)} comparisons · {total} findings · head `{refs['head'][:8]}`", "",
             "| Compared with | Commit | Status | Findings |", "|---|---|---|---:|"]
    for pair in pairs:
        name = pair["left"]
        label = "Target branch" if name == "base" else f"[#{name[3:]}]({url}/pull/{name[3:]})"
        sha = refs[name]
        lines.append(f"| {label} | [`{sha[:8]}`]({url}/commit/{sha}) | "
                     f"{pair['status']} | {len(pair['issues'])} |")
    if gaps:
        lines.extend(["", "**Incomplete PR coverage**", *("- " + gap for gap in gaps)])
    # Only include detailed evidence for non-clear comparisons, risks first.
    order = ("risk", "conflict", "partial", "unknown")
    for pair in sorted((p for p in pairs if p["status"] != "clear"),
                       key=lambda p: order.index(p["status"])):
        name = pair["left"]
        subset = dict(report, refs={k: refs[k] for k in (name, "head")}, pairs=[pair])
        block = markdown(subset, url).removeprefix(MARKER).strip()
        detail = f"\n<details open><summary>{name} + head</summary>\n\n{block}\n\n</details>"
        if len("\n".join(lines)) + len(detail) > 59000:
            lines.append("\nSome evidence omitted. Run `mergeblind scan <commit> <head>` locally.")
            break
        lines.append(detail)
    return status, total, "\n".join(lines) + "\n"
