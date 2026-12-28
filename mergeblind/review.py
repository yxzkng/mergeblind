"""Bounded GitHub Markdown for a single pair of committed snapshots."""
from urllib.parse import quote

from .report import coverage_text

MARKER = "<!-- mergeblind:review:v1 -->"
TITLES = {
    "clear": "No supported cross-branch risks found",
    "conflict": "Git conflict · contract checks skipped",
    "partial": "Incomplete coverage · manual review needed",
    "unknown": "No supported contracts recognized",
}


def code(value):
    # Keep source-derived text inside one code span, even in hostile filenames.
    clean = "".join(c if c.isprintable() else " " for c in value[:240])
    return "`" + clean.replace("`", "ˋ") + ("…" if len(value) > 240 else "") + "`"


def location(site, refs, repo_url):
    path, line, ref = site["path"], site["line"], site["ref"]
    link = quote(path, safe="/")
    label = code(f"{path}:{line}")
    if len(link) <= 1200:
        label = f"[{label}]({repo_url}/blob/{refs[ref]}/{link}#L{line})"
    return f"- {ref} · {label} · {code(site['role'])}"


def finding(issue, refs, repo_url):
    lines = [f"#### {code(issue['rule'])} · {code(issue['key'])}", "",
             issue["summary"], ""]
    sites = issue["evidence"]
    if len(sites) > 5:
        # Keep the previous definition and potential replacement visible.
        lines.extend(location(s, refs, repo_url) for s in sites[:3])
        lines.append(f"- {len(sites) - 5} more locations omitted")
        sites = sites[-2:]
    lines.extend(location(s, refs, repo_url) for s in sites)
    lines.extend(["", issue["fix"]])
    return "\n".join(lines)


def markdown(report, repo_url):
    pair, = report["pairs"]
    refs = report["refs"]
    count = len(pair["issues"])
    title = (f"{count} integration risk{'s' if count != 1 else ''}"
             if count else TITLES[pair["status"]])
    commits = " · ".join(f"{name} [`{sha[:8]}`]({repo_url}/commit/{sha})"
                         for name, sha in refs.items())
    sections = [MARKER, "### MergeBlind · " + title, commits]
    if report["scope"]:
        sections.append("Scope · " + code(report["scope"]))
    if pair["coverage"]:
        sections.append(coverage_text(pair))
    for field, label in [("conflicts", "Conflicting paths"), ("skipped", "Skipped paths"),
                         ("notes", "Review notes")]:
        items = pair[field]
        if items:
            sections.append(f"**{label} ({len(items)})**\n" +
                            "\n".join("- " + code(item) for item in items[:5]))
    size = sum(len(s) for s in sections)
    for i, issue in enumerate(pair["issues"]):
        block = finding(issue, refs, repo_url)
        if i >= 15 or size + len(block) > 48000:
            sections.append(f"**{count - i} more findings.** Run the command below for all locations.")
            break
        sections.append(block)
        size += len(block) + 2
    # Commit IDs are validated by the action. Keep repository input out of commands.
    sections.append("Reproduce from a full clone with both commits available\n\n"
                    "```sh\nmergeblind scan " + " ".join(refs.values()) + "\n```" +
                    ("\n\nApply the scope above with `--scope`." if report["scope"] else ""))
    return "\n\n".join(sections) + "\n"
