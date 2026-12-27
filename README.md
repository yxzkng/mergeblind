# MergeBlind

[![Tests](https://github.com/yxzkng/mergeblind/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/yxzkng/mergeblind/actions/workflows/test.yml)

**Git merged it cleanly. Does the endpoint still exist?**

One branch moves an API. Another adds a caller to the old path. Neither branch is broken on its own. Git sees edits to different files. MergeBlind shows you the request that loses its handler when those branches meet.

[한국어](README.ko.md) · [How it works](#how-it-works) · [Supported patterns](#supported-patterns) · [Contribute](CONTRIBUTING.md)

![The API moves to v2 while a mobile client adds a call to v1. The merged tree has no matching handler.](docs/clean-merge.svg)

## Try it in 30 seconds

Requires **Git 2.38+** and **Python 3.9+**. No API key, service, or third-party Python runtime package.

```sh
git clone https://github.com/yxzkng/mergeblind.git
cd mergeblind
python3 -m mergeblind demo --html mergeblind.html
```

Open `mergeblind.html` locally and choose a cell in the branch matrix. The demo creates four branches in a temporary Git repository, runs six real pairwise merges, and discards the repository. [Sample HTML source](docs/demo.html)

| Pair | Git | MergeBlind |
| --- | --- | --- |
| api-v2 + mobile | Clean | New caller loses `GET /v1/orders/{}` |
| api-v2 + ledger | Clean | Two Flyway migrations claim `V42` |
| api-v2 + route-fix | Conflict | Shows the conflicting path and skips contract checks |
| Three remaining pairs | Clean | No supported finding |

## Check your own branches

From the clone, use `python3 -m mergeblind scan --repo /path/to/project main feature`. For a standalone command, install with `pipx install .` or `python3 -m pip install .` in a virtual environment. Run these commands in the repository you want to check.

```sh
# Compare two commits or branches
mergeblind scan main feature/orders

# Review every pair of checked-out worktree HEADs, including detached ones
mergeblind scan --worktrees --html review.html

# Compare a specific set of local refs, scoped to one service
mergeblind scan api-v2 mobile ledger --scope apps/shop --json

# Use a non-zero exit status in a merge queue
mergeblind scan origin/main HEAD --fail
```

Use two **diverged tips**. Comparing a branch to its own ancestor normally finds nothing. In CI, fetch enough history for a merge base and compare the actual PR head with the current target tip. A prebuilt merge commit already contains the target.

```text
RISK      api-v2 + mobile
          orphan-request  GET /v1/orders/{}
          mobile calls an endpoint missing from api-v2 and the merge.
          mobile  web/order.ts:2  New caller
          mobile  api/orders.py:4  Previous handler
          api-v2  api/orders.py:4  Possible replacement · GET /v2/orders/{}
          Align the caller with the new route or restore a compatible handler.
```

## Supported patterns

| Rule | Trigger | Boundaries |
| --- | --- | --- |
| `orphan-request` | A route existed in the common base without a recognized caller. One branch adds a caller, the other removes the route. The merged tree keeps the call without the handler. | Python HTTP decorators and local FastAPI router prefixes, simple Spring mappings, Express `app`/`router` routes. Clients use same-line `fetch` or `axios.get` and similar methods with root-relative paths. |
| `flyway-version` | Two distinct `V…__description.sql` names in the same directory normalize to one version, e.g. `V042` and `V42_0`. | Default naming, one directory per version namespace. SQL bodies are ignored. |
| `alembic-fork` | Two new sibling revisions in the same `versions/` directory share a literal `down_revision`. | A fork may be intentional. Check the heads. Tuple parents and full graph reconciliation are outside this rule. |

Path parameters such as `:id`, `{orderId}` and template interpolations match as a single placeholder. Query strings are removed. A possible replacement is a newly observed route with the same verb in the same file. Verify it before changing a caller.

## How it works

1. Resolve the refs to commits once. For each pair, use [Git merge-tree](https://git-scm.com/docs/git-merge-tree) in a temporary bare repository with the original objects as a read-only source. No checkout, stash, commit, or index update in your repository.
2. For a clean merge, read the common base, both parents and the resulting tree. Batch blob reads and cache facts by object ID and path. Python uses its AST. JS, TypeScript and JVM patterns use lightweight matching.
3. Compare the contract sets across snapshots. Existing duplicates and previously unhandled requests are filtered out. Report paths and line numbers at the named commits.
4. With `n` refs there are `n(n−1)/2` pairs. Select a few related branches in large repositories.

### Reading results

- `--json` emits schema 1 with `refs`, `scope`, `pairs` and `skipped`. Each pair has a `clear`, `risk` or `conflict` status, file conflicts and structured issues.
- Exit `0` means the scan finished. With `--fail`, any risk, Git conflict or reported skip returns `1`. Invalid input or execution failure returns `2`.
- `--html` creates a new offline file. It refuses to overwrite an existing path. Review branch names, routes and paths before sharing reports.

### Limits

Committed snapshots only. No working-copy changes, custom merge drivers, repository-specific Git configuration or multi-way merge simulation. Use a complete local clone. `--scope` filters contracts while Git conflicts remain repository-wide.

A clear result covers only the patterns above. Dynamic URLs, mounted routers, proxies, multiline JS calls, comments and unrelated services sharing paths can produce misses or false alarms. Non-SQL sources over 512 KiB, decoding errors and unparseable Python are reported as skips. Submodules, symlinks and generated directories such as `vendor` and `node_modules` are excluded. Use normal integration tests before shipping.

## Development

```sh
python3 -m unittest discover -v
```

[MIT](LICENSE) · Contributions with a small reproducing branch pair are welcome.
