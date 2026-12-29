# MergeBlind

[![Tests](https://github.com/yxzkng/mergeblind/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/yxzkng/mergeblind/actions/workflows/test.yml)

**Your AI agents write code in parallel. Who checks if their changes work together?**

Catch breaking changes across branches before you merge. No LLM. No API keys. No setup.

**[Try the interactive demo](https://yxzkng.github.io/mergeblind/)** · [GitHub Marketplace](https://github.com/marketplace/actions/mergeblind) · [Check open PRs](#review-pull-requests)

The browser demo replays four real Git scenarios with no installation. To scan your own repository, use the GitHub Action or local CLI below.

One branch moves an API. Another adds a caller to the old path. Neither branch is broken on its own. Git sees edits to different files. MergeBlind shows you the request that loses its handler when those branches meet.

[한국어](README.ko.md) · [GitHub Action](#review-pull-requests) · [How it works](#how-it-works) · [Supported patterns](#supported-patterns) · [Contribute](CONTRIBUTING.md)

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

### Try JavaScript and TypeScript

```sh
python3 -m mergeblind demo --web
```

The cart imports `total` as `price` and calls `price(2500)`. Another branch adds a required exchange rate. Git merges both files, but the TSX call now needs two arguments. The demo also catches a deleted label function and a JavaScript formatter that receives no unit. Try `--html web.html` for a clickable report. No Node or TypeScript installation is needed for a scan.

### Try the Python and environment checks

```sh
python3 -m mergeblind demo --contracts
```

The email branch calls `receipt(order)`, calls `total(order)` and reads `MAIL_HOST`. The refactor branch removes the first function, makes `currency` mandatory on the second and renames the environment key. All three Git merges are clean. Only the email and refactor pair raises warnings.

## Review pull requests

[See the three findings from PR #1](docs/pull-request.md) · [Live bot comment](https://github.com/yxzkng/mergeblind/pull/1#issuecomment-8157798975)

**New in v0.6.0 · Compare open PRs.** PR #12 retires a route. PR #15 starts calling it. Both look fine against main. When #15 opens, MergeBlind compares it with main and with #12, then links the exact commits and lines in one report.

Copy [the full workflow](.github/workflows/mergeblind.yml) to your repository, or add this step after checkout with `fetch-depth: 0`.

```yaml
- uses: yxzkng/mergeblind@80c3bf366ffac3152287e4d20963bfb0c688e172
  with:
    open-pr-limit: 10
    comment: findings
    fail-on: never
```

- **Selection** · `open-pr-limit` accepts 0–50. The default 0 keeps base-only behavior. A positive value selects the most recently updated open PRs targeting the same branch, including drafts. Each peer is compared with the triggering head once. Peers are never compared with one another in this run.
- **Permissions** · Use `pull_request`, full history, `contents: read` and `pull-requests: read` for summary only. To update one comment on the triggering PR, grant `pull-requests: write`. MergeBlind never comments on peers.
- **Coverage** · The Action reads the GitHub list API and scans exact commits available in the checkout. Missing heads (often forks), failed lookups and peers beyond the limit are reported as gaps. Before posting or editing a comment, the pinned workflow rechecks the triggering PR and each compared PR. If a PR closed, changed heads, changed target branches or cannot be verified, the comment is skipped. The summary and exit status still describe the scanned commits. Peer updates do not refresh old comments on other PRs.
- **Outputs** · `peers` counts other PRs compared. `findings` sums issues across comparisons. Combined `status` uses the first applicable value in `risk`, `conflict`, `partial`, `unknown`, `clear` order. A gap counts as partial coverage.

- **Comment policy** · The default `findings` avoids a first comment on clear scans and updates prior warnings when resolved. Use `never` for summary only.
- **Merge policy** · The default `fail-on: never` is advisory. Use `risk` for findings and conflicts or `non-clear` to also fail on incomplete or unknown coverage. Require the check in your branch rules to block merges.
- **Access** · Use `pull_request`, full history and the built-in token. Fork and Dependabot PRs use the job summary. No personal token or external service is required.

This checks interactions between branches. When the PR already contains the target tip, there are no independent target changes to compare, but peer checks can still find risks. A push to the target alone does not trigger this workflow. GitHub may skip `pull_request` workflows when there is a Git conflict.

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
          Merged tree · 3 files · 1 route · 1 request · 1 migration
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
| `orphan-request` | A route existed in the common base. One branch adds a call and the other removes the route. The new call survives the merge without its handler. This includes a new mobile caller when the existing web caller was migrated. | Python HTTP decorators and local FastAPI router prefixes, Spring class prefixes, verb annotations with or without paths, Express `app`/`router` routes. Clients include multiline `fetch`, `window.fetch`, `globalThis.fetch` and typed Axios methods with root-relative paths. |
| `removed-function` | One branch adds a call to a Python function or a local JS/TS export that the other removes. | Unique top-level Python definitions or statically recognized local exports. |
| `incompatible-call` | A new Python call fails to bind or a TypeScript call falls outside the new positional argument range. | Python checks positional and keyword binding. TS checks counts, defaults, optional and simple rest parameters. |
| `js-arity-change` | A JavaScript call now omits a parameter without a default. | A review signal counted as a risk. The missing argument may be intentionally handled as `undefined`. Extra JS arguments alone stay quiet. |
| `removed-env-key` | One branch adds a literal read of a key the other removes from all scanned templates. | Only `.env.example`, `.env.sample` and `.env.template` supply names. Template values are omitted. |
| `flyway-version` | Two distinct `V…__description.sql` names in the same directory normalize to one version, e.g. `V042` and `V42_0`. | Default naming, one directory per version namespace. SQL bodies are ignored. |
| `alembic-fork` | Two new sibling revisions in the same `versions/` directory share a literal `down_revision`. | A fork may be intentional. Check the heads. Tuple parents and full graph reconciliation are outside this rule. |

Local functions and parameters named `fetch` are excluded from bare browser calls. Explicit `window.fetch` and `globalThis.fetch` remain visible. A literal `fetch` options object with only headers or a signal defaults to GET. A nested `headers.method` is ignored. Unknown options, dynamic methods and spreads that might override the verb are not guessed. Comments and quoted examples are skipped.

Path parameters such as `:id`, `{orderId}` and template interpolations match as a single placeholder. Query strings are removed. A possible replacement is a newly observed route with the same verb in the same file. Verify it before changing a caller.

**Web modules.** The scanner follows relative ES imports (named, default, namespace and aliased) and common `require` forms. It recognizes exported functions, async functions and simple const arrows, including TSX and JSX consumers. It checks extensionless paths, directory indexes and emitted extensions such as `./pricing.js` pointing to `pricing.ts`. Ambiguous local paths generate a review note. Keys look like `src/pricing.ts#total`.

No type inference, full overload resolution, `tsconfig` paths, package lookup, dynamic imports, spread arguments, JSX component props or general re-export traversal. A symbol with complex typing or shadowing can be missed. Keep running your type checker. The [TypeScript handbook](https://www.typescriptlang.org/docs/handbook/2/functions.html#optional-parameters) and [JS default parameter reference](https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference/Functions/Default_parameters) describe the argument rules.

Python module paths are relative to the repository root or a top-level `src/`. The scanner uses the implementation behind typing overloads. Direct imports inside functions are tracked after the import if the name is unambiguous. Conditional imports and complex rebinding may be skipped. It skips methods, dynamic imports and unpacked arguments. Decorators and re-exports can make the callable ambiguous. Default expressions are never executed. Type and return-value changes are outside this check.

Environment readers include Python `os.environ["KEY"]`, `os.getenv("KEY")` and `os.environ.get("KEY")` without explicit defaults, JS/TS `process.env` and `import.meta.env` properties or literal brackets (including `process.env?.PORT`), and JVM `System.getenv("KEY")`. A template change is a review signal. Deployment settings, JS fallback expressions and service-specific namespaces can affect the outcome. Use `--scope` to isolate a service. The scanner does not read local environment values or parse a real `.env` file.

## Benchmark

[Compare with TypeScript 5.9.3](benchmarks/typescript.md). Both branches compiled independently. After merging, the compiler reported 5 missing exports and 7 argument count errors across 20 constructed cases. MergeBlind matched all 12 errors by file and rule, with no findings in the 8 controls. This measures selected patterns only.

[Reproduce the Python benchmark](benchmarks/) with four open-source package upgrades. On 20 hand-labeled calls, MergeBlind flagged all 5 removals and 5 incompatible calls and left 10 compatible calls alone. Four additional pairs using unmodified client modules matched the expected findings and lines. The branch histories are constructed. Results apply to the selected cases only.

## How it works

1. Resolve the refs to commits once. For each pair, use [Git merge-tree](https://git-scm.com/docs/git-merge-tree) in a temporary bare repository with the original objects as a read-only source. No checkout, stash, commit, or index update in your repository.
2. For a clean merge, read the common base, both parents and the resulting tree. Batch blob reads and cache facts by object ID and path. Python uses its AST. JS, TypeScript and JVM extractors tokenize strings, comments and nested delimiters before inspecting calls and annotations.
3. Compare calls by file and contract, including Python argument shape and JS/TS positional counts. Require a net addition from base to caller branch and from the other branch to the merge. Use Git diff hunks to locate additions among existing calls in a file. Report paths and line numbers at the named commits.
4. With `n` refs there are `n(n−1)/2` pairs. Select a few related branches in large repositories.

### Reading results

| Status | Meaning |
| --- | --- |
| `clear` | At least one supported contract was recognized across the snapshots. No cross-branch finding or recorded gap. |
| `risk` | A rule fired. Inspect any additional skips or notes before acting. |
| `conflict` | Git could not merge. No contract analysis for this pair. |
| `partial` | Files were skipped or a handler or function binding was ambiguous. Try `--scope` on the service containing both ends. |
| `unknown` | No supported contracts found in any of the four snapshots. |

- **0.6 JSON** keeps schema 2. Each pair has `notes`, `skipped` across four snapshots and `coverage` for the merged tree (`null` for conflicts). Counters include `functions`, `calls`, `env_keys` and `env_reads`. Python and web calls count only when a corresponding function was seen in at least one snapshot. The top-level `skipped` combines all pairs.
- Exit `0` means the scan finished. With `--fail`, any pair other than `clear` returns `1`. Invalid input or execution failure returns `2`.
- `--html` creates a new offline file. It refuses to overwrite an existing path. Review branch names, routes and paths before sharing reports.

### Limits

Committed snapshots only. No working-copy changes, custom merge drivers, repository-specific Git configuration or multi-way merge simulation. Use a complete local clone. `--scope` filters contracts while Git conflicts remain repository-wide.

A clear result covers only the patterns above. Dynamic URLs, custom HTTP wrappers, mounted routers, nested template expressions, JSX text and unrelated services sharing paths can produce misses or false alarms. Unrecognized syntax is not always reported as a skip. Moving calls between files or replacing a call with another to the same endpoint in the same file can confuse count-based attribution. Non-SQL sources over 512 KiB, decoding errors, unbalanced token groups and unparseable Python are reported as skips. Submodules, symlinks and generated directories such as `vendor` and `node_modules` are excluded. Use normal integration tests before shipping.

## Development

```sh
python3 -m unittest discover -v
```

[MIT](LICENSE) · Contributions with a small reproducing branch pair are welcome.
