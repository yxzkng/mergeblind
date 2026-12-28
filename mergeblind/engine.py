"""Compare each merged contract with both parents. No baseline lint noise."""
from collections import Counter, defaultdict
from itertools import combinations

from .extract import extract
from .repo import ScanError, blobs, merge, sandbox, sources


def evidence(ref, path, fact, role):
    return dict(ref=ref, path=path, line=fact.line, role=role)


class Snapshot(defaultdict):
    def __init__(self, run):
        super().__init__(list)
        self.run = run
        self.file_count = 0
        self.caller_blobs = {}
        self.skipped = set()

    def record(self, path, oid, facts):
        if facts is None:
            self.skipped.add(path)
            return
        for fact in facts:
            self[fact.kind, fact.key].append((path, fact))
            if fact.kind == "request":
                self.caller_blobs[path] = oid

    def added_ranges(self, before, path):
        """Use Git's zero-context hunks to disambiguate multiple calls in one file."""
        diff = self.run("diff", "--no-ext-diff", "--no-textconv", "--unified=0",
                        before.caller_blobs[path], self.caller_blobs[path]).stdout
        for line in diff.splitlines():
            if line.startswith(b"@@ "):
                start, _, count = line.split()[2][1:].partition(b",")
                yield range(int(start), int(start) + int(count or 1))


def new_calls(request, base, caller, remover, merged):
    """Pair net additions by file on both sides of the merge, ignoring line shifts."""
    def counts(snapshot):
        return Counter(path for path, _ in snapshot.get(request, ()))

    previous = counts(base)
    surviving = counts(merged) - counts(remover)
    by_path = defaultdict(list)
    for path, fact in caller.get(request, ()):
        by_path[path].append(fact)
    for path, sites in by_path.items():
        added = min(len(sites) - previous[path], surviving[path])
        if added <= 0:
            continue
        if previous[path] and isinstance(caller, Snapshot):
            ranges = list(caller.added_ranges(base, path))
            sites = sorted(sites, key=lambda site: not any(site.line in r for r in ranges))
        for site in sites[:added]:
            yield path, site


def request_issue(a, b, left, right, merged, base, key, notes):
    route, request = ("route", key), ("request", key)
    if base is not None and route not in base:
        return None
    if route in merged and (base is None or len(base[route]) < 2):
        return None

    for x, y, caller, remover in [(a, b, left, right), (b, a, right, left)]:
        if request not in caller or route not in caller:
            continue
        original = base if base is not None else caller
        before = {p for p, _ in original[route]}
        remaining = {p for p, _ in remover.get(route, ())}
        if not before - remaining:
            continue
        calls = list(new_calls(request, base or {}, caller, remover, merged))
        if not calls:
            continue
        if route in merged or remaining:
            if len(before) > 1 and route in merged and 0 < len(remaining) < len(before):
                notes.add(f"{key} has multiple handlers and one disappeared. Narrow with --scope.")
            continue

        # A parser failure is not proof that a handler was deleted.
        if any(before.intersection(getattr(snapshot, "skipped", ()))
               for snapshot in (remover, merged)):
            continue
        old, handler = caller[route][0]
        sites = [evidence(x, p, f, "New caller") for p, f in calls]
        sites.append(evidence(x, old, handler, "Previous handler"))
        candidates = [(p, f) for (kind, endpoint), entries in remover.items()
                      if kind == "route" and endpoint.split()[0] == key.split()[0]
                      and (kind, endpoint) not in caller
                      for p, f in entries if p == old]
        if len(candidates) == 1:
            p, f = candidates[0]
            sites.append(evidence(y, p, f, "Possible replacement · " + f.key))
        return dict(rule="orphan-request", key=key,
                    summary=f"{x} calls an endpoint missing from {y} and the merge.",
                    evidence=sites,
                    fix="Align the caller with the new route or restore a compatible handler.")


def compare(a, b, left, right, merged, base=None, notes=None):
    if notes is None:
        notes = set()
    for (kind, key), items in sorted(merged.items()):
        if kind == "request":
            issue = request_issue(a, b, left, right, merged, base, key, notes)
            if issue:
                yield issue
        elif kind in {"flyway", "alembic"}:
            one, two = left.get((kind, key), []), right.get((kind, key), [])
            if len(one) != 1 or len(two) != 1:
                continue
            p, f = one[0]
            q, g = two[0]
            details = {fact.detail for _, fact in items}
            if f.detail == g.detail or not {f.detail, g.detail} <= details:
                continue
            flyway = kind == "flyway"
            yield dict(rule="flyway-version" if flyway else "alembic-fork", key=key,
                       summary=("Two different migrations claim the same Flyway version."
                                if flyway else "Two revisions share one Alembic parent. Check for multiple heads."),
                       evidence=[evidence(a, p, f, "Migration" if flyway else f.detail),
                                 evidence(b, q, g, "Migration" if flyway else g.detail)],
                       fix=("Give one unpublished migration a free version. Preserve applied migrations."
                            if flyway else "Check alembic heads and reconcile unintended forks with a merge revision."))


class Index:
    def __init__(self, run, scope):
        self.run = run
        self.scope = scope
        self.cache = {}
        self.trees = {}

    def snapshot(self, tree):
        if tree in self.trees:
            return self.trees[tree]
        index = Snapshot(self.run)
        pending = defaultdict(list)
        for path, oid, size in sources(self.run, tree, self.scope):
            index.file_count += 1
            if path.endswith(".sql"):
                index.record(path, oid, extract(path, ""))
            elif size > 512 * 1024:
                index.skipped.add(path)
            elif (oid, path) not in self.cache:
                pending[oid].append(path)
            else:
                index.record(path, oid, self.cache[oid, path])
        for oid, raw in blobs(self.run, pending):
            for path in pending[oid]:
                try:
                    facts = tuple(extract(path, raw.decode("utf-8-sig")))
                except (SyntaxError, UnicodeError, RecursionError, ValueError):
                    facts = None
                self.cache[oid, path] = facts
                index.record(path, oid, facts)
        for items in index.values():
            items.sort()
        self.trees[tree] = index
        return index


def scan(root, refs, scope=""):
    if len(refs) < 2:
        raise ScanError("Need two distinct ref names or at least two checked-out worktrees.")
    pairs = []
    all_skipped = set()
    with sandbox(root) as run:
        if scope and not any(next(sources(run, ref, scope), None) for ref in refs.values()):
            raise ScanError("No supported files under " + scope)
        index = Index(run, scope)
        for a, b in combinations(refs, 2):
            x, y = refs[a], refs[b]
            tree, conflicts = merge(run, x, y)
            issues, notes, skipped = [], set(), set()
            coverage = None
            status = "conflict"
            if tree:
                base = run("merge-base", x, y).stdout.decode().strip()
                snapshots = [index.snapshot(t) for t in (x, y, tree, base)]
                merged = snapshots[2]
                skipped = set().union(*(s.skipped for s in snapshots))
                all_skipped.update(skipped)
                counts = Counter()
                for (kind, _), facts in merged.items():
                    counts[kind] += len(facts)
                coverage = dict(files=merged.file_count - len(merged.skipped),
                                routes=counts["route"], requests=counts["request"],
                                migrations=counts["flyway"] + counts["alembic"])
                issues = list(compare(a, b, *snapshots, notes=notes))
                if issues:
                    status = "risk"
                elif skipped or notes:
                    status = "partial"
                elif not any(snapshots):
                    status = "unknown"
                    notes.add("No supported contracts found in the four snapshots.")
                else:
                    status = "clear"
            pairs.append(dict(left=a, right=b, status=status, conflicts=conflicts, issues=issues,
                              skipped=sorted(skipped), notes=sorted(notes), coverage=coverage))
    return dict(schema=2, refs=refs, scope=scope, pairs=pairs, skipped=sorted(all_skipped))
