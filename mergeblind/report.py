"""A portable single-file report. All repository-derived values are text."""
from html import escape as esc

LABELS = {"risk": "Review", "conflict": "Git conflict", "partial": "Partial",
          "unknown": "Unknown", "clear": "Clear"}
SYMBOLS = {"risk": "!", "clear": "✓", "conflict": "×", "partial": "~", "unknown": "?"}


def coverage_text(pair):
    info = pair.get("coverage")
    if not info:
        return ""
    return "Merged tree · " + " · ".join(
        f"{count} {(key[:-1] if count == 1 else key).replace('_', ' ')}" for key, count in info.items()
        if count or key == "files"
    )


def render_pair(pair, number):
    state = pair["status"]
    title = f'{esc(pair["left"])} <span>+</span> {esc(pair["right"])}'
    body = []
    if pair.get("coverage"):
        body.append(f"<small>{esc(coverage_text(pair))}</small>")
    body.extend(f"<p>{esc(note)}</p>" for note in pair.get("notes", []))
    if pair.get("skipped"):
        paths = ", ".join(map(esc, pair["skipped"]))
        body.append(f"<p>Skipped in at least one snapshot · {paths}</p>")
    for issue in pair["issues"]:
        rows = "".join(
            f'<tr><td>{esc(s["ref"])}</td><td><code>{esc(s["path"])}:{s["line"]}</code>'
            f'<small>{esc(s["role"])}</small></td></tr>'
            for s in issue["evidence"])
        body.append(f'''<section><div class="tag">{esc(issue["rule"])}</div>
        <h3>{esc(issue["key"])}</h3><p>{esc(issue["summary"])}</p>
        <table><thead><tr><th>Ref</th><th>Source</th></tr></thead><tbody>{rows}</tbody></table>
        <p class="fix"><b>Next step</b> {esc(issue["fix"])}</p></section>''')
    if state == "conflict":
        body.append("<p>Resolve the Git conflict before checking contracts.</p>")
        body.extend(f"<code>{esc(path)}</code><br>" for path in pair["conflicts"])
    if state == "clear":
        body.append("<p>Git merged these commits cleanly. No supported cross-branch risks detected.</p>")
    return f'''<article id="pair-{number}" class="{state}">
    <header><span class="flag">{LABELS[state]}</span><span class="sequence">PAIR {number:02}</span></header>
    <h2>{title}</h2>{"".join(body)}</article>'''


def render(report):
    pairs = report["pairs"]
    refs = list(report["refs"])
    ids = {name: i for i, name in enumerate(refs)}
    lookup = {(ids[p["left"]], ids[p["right"]]): (i, p) for i, p in enumerate(pairs, 1)}
    cells = ['<span></span>'] + [f'<span>{i:02}</span>' for i in range(1, len(refs) + 1)]
    for i, name in enumerate(refs):
        cells.append(f'<div><small>{i+1:02}</small>{esc(name)}</div>')
        for j, other in enumerate(refs):
            if i == j:
                cells.append('<span class="self">·</span>')
                continue
            n, pair = lookup[min(i, j), max(i, j)]
            state = pair["status"]
            label = f'{esc(name)} + {esc(other)} / {LABELS[state]}'
            symbol = SYMBOLS[state]
            cells.append(f'<a class="{state}" title="{label}" aria-label="{label}" href="#pair-{n}">{symbol}</a>')
    notes = ""
    if report["skipped"]:
        notes = "<details><summary>Incomplete coverage · skipped files</summary>" + \
                "<br>".join(map(esc, report["skipped"])) + "</details>"
    counters = "".join(f'<span class="{key} flag">{sum(p["status"] == key for p in pairs)} {label}</span>'
                       for key, label in LABELS.items() if any(p["status"] == key for p in pairs))
    cards = "".join(render_pair(p, n) for n, p in sorted(enumerate(pairs, 1),
                    key=lambda row: list(LABELS).index(row[1]["status"])))
    commits = "".join(f'<li>{esc(k)} <code>{esc(v[:10])}</code></li>' for k, v in report["refs"].items())
    return f'''<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
    <title>MergeBlind · Integration report</title><style>{STYLE}</style>
    <main><header class="mast"><b>⤨ &nbsp;MergeBlind</b><span>COMMITTED SNAPSHOTS</span></header>
    <h1>Merge report<span>.</span></h1><div class="layout"><aside>
    <header class="key">{counters}</header><div class="scroll">
    <div class="matrix" style="grid-template-columns:minmax(136px,1fr) repeat({len(refs)},40px)">
    {"".join(cells)}</div></div>
    <p>Choose a cell to jump to a branch pair.</p>
    <details><summary>{len(refs)} commits · {len(pairs)} pairs</summary><ul>{commits}</ul></details>
    {notes}<p>Contract scope · {esc(report["scope"] or "entire repository")}</p>
    <p>Heuristic checks only. Uncommitted edits are excluded.</p></aside>
    <div class="list">{cards}</div></div></main></html>'''


STYLE = """
*{box-sizing:border-box}body{margin:0;background:#f4f3ed;color:#192721;font:16px/1.5 system-ui,sans-serif}
main{max-width:1160px;padding:24px 5vw 80px;margin:auto}
header{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
.mast{border-bottom:2px solid;padding-bottom:16px;font-size:21px;letter-spacing:-.8px}
.mast span,.sequence,.tag,th,aside,code{font:13px/1.5 ui-monospace,monospace}
.mast span,.sequence,.tag,th{font-size:11px;letter-spacing:1.4px;text-transform:uppercase}
h1{font-size:clamp(44px,7vw,88px);line-height:1.06;letter-spacing:-.07em;margin:36px 0}
h1 span{color:#e94929}.layout{display:grid;grid-template-columns:39% 57%;gap:4%;align-items:start}
aside{position:sticky;top:22px}.scroll{overflow:auto;margin-top:20px}.matrix{display:grid;gap:4px;align-items:center}
.matrix>*{display:grid;place-items:center}.matrix div{display:flex;gap:10px;overflow-wrap:anywhere}
.matrix a,.self{height:40px;background:var(--tint,#eae9e1);color:var(--ink,#737b72);text-decoration:none;font:bold 20px monospace}
.matrix a:hover,.matrix a:focus{box-shadow:inset 0 0 0 2px currentColor}
.risk{--ink:#ae3218;--tint:#ffdaca}.conflict{--ink:#f8f7ef;--tint:#26302e}
.unknown{--ink:#3b4558;--tint:#e1e7ee}.partial{--ink:#744504;--tint:#ffedb5}
.clear{--ink:#12624b;--tint:#cdeade}.flag{background:var(--tint);color:var(--ink);font:bold 12px monospace;padding:6px 10px}
article{padding:clamp(14px,3vw,28px);background:#fffefa;border-top:2px solid #21332b;margin-bottom:24px;scroll-margin-top:18px;overflow-wrap:anywhere}
article:target{outline:3px solid #dc512f}h2,h3{letter-spacing:-.04em;line-height:1.15}
h2{font-size:28px;margin:22px 0}h2 span,small,.sequence,aside p{color:#56665e}
section{border-top:1px dashed #bac1b7;padding-top:18px}h3{margin:4px 0;font:600 20px monospace}
table{width:100%;text-align:left;border-collapse:collapse;table-layout:fixed}
td,th{padding:9px 4px;border-bottom:1px solid #dedfd6;font-size:13px}th:first-child{width:30%}
small{display:block;font-size:12px}.fix{font-size:14px;background:#f4f3ed;padding:14px;margin:18px 0 0}
.fix b{display:block}details{padding:12px 0;border-block:1px solid #ccc;overflow-wrap:anywhere}
summary{cursor:pointer}ul{padding:0;list-style:none}li{display:flex;justify-content:space-between}
@media(max-width:840px){.layout{display:block}aside{position:static;margin-bottom:32px}}
@media print{aside{position:static}article{break-inside:avoid}.layout{display:block}}
"""
