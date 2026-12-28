# Compare MergeBlind with TypeScript

The [runner](typescript.py) creates a temporary Git repository with 20 small, independent modules. One branch changes exports and signatures. The other adds TSX callers. Each branch must compile independently. The runner merges the two branches with Git, invokes TypeScript on the result, then checks MergeBlind's findings in both branch orders.

| Merged client outcome | Compiler diagnostic | Cases | Matched |
| --- | --- | ---: | ---: |
| Missing named, namespace or default export | TS2305, TS2339, TS1192 | 5 | 5 |
| Wrong number of arguments | TS2554 | 7 | 7 |
| Compatible call or no call | None | 8 | 8 |

[Recorded output](typescript-results.txt) uses TypeScript 5.9.3 with `--strict --noEmit`. The comparison checks the client file and rule for each case. Unexpected diagnostics and incomplete scans fail the run. Each pair counts once.

## Reproduce

From a MergeBlind checkout, use an existing TypeScript 5.9.3 installation or install it in a temporary folder.

```sh
d=$(mktemp -d)
npm install --ignore-scripts --no-save --prefix "$d" typescript@5.9.3
python3 -m benchmarks.typescript --tsc "$d/node_modules/.bin/tsc"
```

Only the benchmark needs Node and TypeScript. These synthetic cases test argument counts and export removal. They do not measure accuracy on arbitrary PRs, JS behavior at runtime or TypeScript's full type system. See the [Python release benchmark](README.md) for a separate experiment.
