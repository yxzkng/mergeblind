"""Compare each merged contract with both parents. No baseline lint noise."""
from collections import defaultdict
from itertools import combinations

from .extract import extract
from .repo import ScanError, blobs, merge, sandbox, sources


def evidence(ref, path, fact, role):
    return dict(ref=ref, path=path, line=fact.line, role=role)


def compare(a, b, left, right, merged, base=None):
    for (kind, key), items in sorted(merged.items()):
        if kind == "request" and ("route", key) not in merged:
            if base is not None and (("route", key) not in base or ("request", key) in base):
                continue
            for x, y, provider, consumer in [(a, b, left, right), (b, a, right, left)]:
                # x still provides a route and adds its first caller. y removes the route.
                if (("route", key) not in provider or ("request", key) not in provider
                        or ("route", key) in consumer or ("request", key) in consumer):
                    continue
                path, fact = provider[("request", key)][0]
                old, route = provider[("route", key)][0]
                sites = [evidence(x, path, fact, "New caller"),
                         evidence(x, old, route, "Previous handler")]
                candidates = [(p, f) for (k, endpoint), entries in consumer.items()
                              if k == "route" and endpoint.split()[0] == key.split()[0]
                              and (k, endpoint) not in provider
                              for p, f in entries if p == old]
                if len(candidates) == 1:
                    p, f = candidates[0]
                    sites.append(evidence(y, p, f, "Possible replacement · " + f.key))
                yield dict(rule="orphan-request", key=key,
                           summary=f"{x} calls an endpoint missing from {y} and the merge.",
                           evidence=sites,
                           fix="Align the caller with the new route or restore a compatible handler.")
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
        self.skipped = set()

    def snapshot(self, tree):
        if tree in self.trees:
            return self.trees[tree]
        index = defaultdict(list)
        pending = defaultdict(list)
        for path, oid, size in sources(self.run, tree, self.scope):
            if path.endswith(".sql"):
                for fact in extract(path, ""):
                    index[fact.kind, fact.key].append((path, fact))
            elif size > 512 * 1024:
                self.skipped.add(path)
            elif (oid, path) not in self.cache:
                pending[oid].append(path)
            else:
                for fact in self.cache[oid, path]:
                    index[fact.kind, fact.key].append((path, fact))
        for oid, raw in blobs(self.run, pending):
            for path in pending[oid]:
                try:
                    facts = tuple(extract(path, raw.decode("utf-8-sig")))
                except (SyntaxError, UnicodeError, RecursionError, ValueError):
                    self.skipped.add(path)
                    facts = ()
                self.cache[oid, path] = facts
                for fact in facts:
                    index[fact.kind, fact.key].append((path, fact))
        for items in index.values():
            items.sort()
        self.trees[tree] = index
        return index


def scan(root, refs, scope=""):
    if len(refs) < 2:
        raise ScanError("Need two distinct ref names or at least two checked-out worktrees.")
    pairs = []
    with sandbox(root) as run:
        if scope and not any(next(sources(run, ref, scope), None) for ref in refs.values()):
            raise ScanError("No supported files under " + scope)
        index = Index(run, scope)
        for a, b in combinations(refs, 2):
            x, y = refs[a], refs[b]
            tree, conflicts = merge(run, x, y)
            issues = []
            if tree:
                base = run("merge-base", x, y).stdout.decode().strip()
                issues = list(compare(a, b, index.snapshot(x), index.snapshot(y),
                                      index.snapshot(tree), index.snapshot(base)))
            status = "conflict" if not tree else "risk" if issues else "clear"
            pairs.append(dict(left=a, right=b, status=status, conflicts=conflicts, issues=issues))
    return dict(schema=1, refs=refs, scope=scope, pairs=pairs, skipped=sorted(index.skipped))
