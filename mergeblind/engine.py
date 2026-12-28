"""Compare each merged contract with both parents. No baseline lint noise."""
from collections import Counter, defaultdict
from itertools import combinations

from . import javascript
from .extract import extract
from .repo import ScanError, blobs, merge, sandbox, sources


def evidence(ref, path, fact, role):
    return dict(ref=ref, path=path, line=fact.line, role=role)


class Snapshot(defaultdict):
    def __init__(self, run):
        super().__init__(list)
        self.run = run
        self.file_count = 0
        self.paths = set()
        self.caller_blobs = {}
        self.skipped = set()

    def record(self, path, oid, facts):
        self.paths.add(path)
        if facts is None:
            self.skipped.add(path)
            return
        for fact in facts:
            self[fact.kind, fact.key].append((path, fact))
            if fact.kind in {"request", "call", "env-read"}:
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
        return Counter((p, f.detail) for p, f in snapshot.get(request, ()))

    previous = counts(base)
    surviving = counts(merged) - counts(remover)
    by_path = defaultdict(list)
    for path, fact in caller.get(request, ()):
        by_path[path, fact.detail].append(fact)
    for identity, sites in by_path.items():
        path, _ = identity
        if any(path in getattr(snapshot, "skipped", ()) for snapshot in (base, remover)):
            continue
        added = min(len(sites) - previous[identity], surviving[identity])
        if added <= 0:
            continue
        if previous[identity] and isinstance(caller, Snapshot):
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


def function_issue(a, b, left, right, merged, base, key, notes):
    if base is None:
        return None
    calls = ("call", key)
    definition = ("function", key)
    if definition not in base:
        return None
    original = base[definition]
    after = merged.get(definition, ())
    if len(original) != 1 or len(after) > 1:
        return None
    source, old = original[0]
    if after and after[0][1].detail == old.detail:
        return None
    for x, y, caller, editor in [(a, b, left, right), (b, a, right, left)]:
        before = caller.get(definition, ())
        changed = editor.get(definition, ())
        if len(before) != 1 or before[0][1].detail != old.detail:
            continue
        if [f.detail for _, f in changed] != [f.detail for _, f in after]:
            continue
        if any(source in getattr(s, "skipped", ()) for s in (merged, editor)):
            continue
        affected = [(p, f) for p, f in new_calls(calls, base, caller, editor, merged)
                    if f.detail.binds(old.detail) and
                    (not after or not f.detail.binds(after[0][1].detail))]
        if not affected:
            continue
        if any(("binding", key) in s or (not after and key != source + "#default"
                                        and ("binding", source + "#*") in s)
               for s in (editor, merged)):
            notes.add(f"{key} has an unresolved binding. Verify its callable interface.")
            continue
        sites = [evidence(x, p, f, "New call") for p, f in affected]
        sites.append(evidence(x, *before[0], "Previous function " + str(old.detail)))
        if after:
            sites.append(evidence(y, *changed[0], "New function " + str(after[0][1].detail)))
            current = after[0][1].detail
            if isinstance(current, javascript.Signature) and (
                    not current.typed or not any(f.detail.typed for _, f in affected)):
                return dict(rule="js-arity-change", key=key, evidence=sites,
                            summary=f"A call on {x} leaves a parameter without a default on {y} unfilled.",
                            fix="JavaScript supplies undefined. Check whether the function handles it "
                                "or pass the missing argument.")
            return dict(rule="incompatible-call", key=key, evidence=sites,
                        summary=f"The call added on {x} cannot bind to the parameters on {y}.",
                        fix="Update the arguments or keep a compatible function signature.")
        return dict(rule="removed-function", key=key, evidence=sites,
                    summary=f"{x} adds a call to a function removed on {y}.",
                    fix="Migrate the caller or retain a compatibility wrapper.")


def environment_issue(a, b, left, right, merged, base, key):
    declaration = ("env-key", key)
    if not base or declaration not in base or declaration in merged:
        return None
    for x, y, caller, editor in [(a, b, left, right), (b, a, right, left)]:
        if declaration not in caller or declaration in editor:
            continue
        if any(p in getattr(s, "skipped", ()) for p, _ in base[declaration]
               for s in (editor, merged)):
            continue
        calls = list(new_calls(("env-read", key), base, caller, editor, merged))
        if calls:
            sites = [evidence(x, p, f, "New environment read") for p, f in calls]
            sites.append(evidence(x, *caller[declaration][0], "Previous template key"))
            return dict(rule="removed-env-key", key=key, evidence=sites,
                        summary=f"{x} reads a key removed from the environment template on {y}.",
                        fix="Check the deployment configuration and update the reader or template.")


def link_calls(snapshots, notes):
    """Normalize import spellings per pair without mutating cached snapshots."""
    active = [s for s in snapshots if s is not None]
    keys = {key for s in active for kind, key in s if kind == "call" and "#" in key}
    if not keys:
        return snapshots
    targets = {key: javascript.resolve_key(key, active, notes) for key in keys}
    result = []
    for snapshot in snapshots:
        if snapshot is None:
            result.append(None)
            continue
        if isinstance(snapshot, Snapshot):
            view = Snapshot(snapshot.run)
            view.caller_blobs = snapshot.caller_blobs
            view.skipped = snapshot.skipped
        else:
            view = defaultdict(list)
        for (kind, key), sites in snapshot.items():
            if kind == "call" and key in targets:
                if targets[key]:
                    view[kind, targets[key]].extend(sites)
            else:
                view[kind, key] = sites
        result.append(view)
    return result


def compare(a, b, left, right, merged, base=None, notes=None):
    if notes is None:
        notes = set()
    left, right, merged, base = link_calls((left, right, merged, base), notes)
    for (kind, key), items in sorted(merged.items()):
        if kind in {"request", "call", "env-read"}:
            args = (a, b, left, right, merged, base, key)
            if kind == "call":
                issue = function_issue(*args, notes)
            elif kind == "env-read":
                issue = environment_issue(*args)
            else:
                issue = request_issue(*args, notes)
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


def scan(root, refs, scope="", *, against=None):
    """Share one index across all pairs, or compare each ref to one named tip."""
    if against is not None and against not in refs:
        raise ScanError("Missing comparison tip.")
    if len(refs) < 2:
        raise ScanError("Need two distinct ref names or at least two checked-out worktrees.")
    pairs = []
    all_skipped = set()
    with sandbox(root) as run:
        if scope and not any(next(sources(run, ref, scope), None) for ref in refs.values()):
            raise ScanError("No supported files under " + scope)
        index = Index(run, scope)
        comparisons = (combinations(refs, 2) if against is None else
                       ((name, against) for name in refs if name != against))
        for a, b in comparisons:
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
                for (kind, key), facts in merged.items():
                    if kind == "call":
                        target = javascript.resolve_key(key, snapshots)
                        if not any(("function", target) in s for s in snapshots):
                            continue
                    counts[kind] += len(facts)
                coverage = dict(files=merged.file_count - len(merged.skipped),
                                routes=counts["route"], requests=counts["request"],
                                migrations=counts["flyway"] + counts["alembic"],
                                functions=counts["function"], calls=counts["call"],
                                env_keys=counts["env-key"], env_reads=counts["env-read"])
                issues = list(compare(a, b, *snapshots, notes=notes))
                if issues:
                    status = "risk"
                elif skipped or notes:
                    status = "partial"
                elif not any(k not in {"binding", "call"} for s in snapshots for k, _ in s):
                    status = "unknown"
                    notes.add("No supported contracts found in the four snapshots.")
                else:
                    status = "clear"
            pairs.append(dict(left=a, right=b, status=status, conflicts=conflicts, issues=issues,
                              skipped=sorted(skipped), notes=sorted(notes), coverage=coverage))
    return dict(schema=2, refs=refs, scope=scope, pairs=pairs, skipped=sorted(all_skipped))
