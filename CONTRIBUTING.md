# Contributing

Start with a small example of two branches that work alone and fail together. Include the common base, both changes and the expected result. Replace private paths and sample data with fictional ones.

For a new rule, add a positive case and a similar case that **must stay quiet**. State which formats are supported and list likely false positives. Keep analysis offline and avoid importing or executing any code from the repository being analyzed.

- `mergeblind/repo.py` isolates Git operations.
- `mergeblind/extract.py` converts source into facts.
- `mergeblind/symbols.py` resolves Python imports and reconstructs call signatures.
- `mergeblind/syntax.py` tokenizes JS, TypeScript and JVM sources.
- `mergeblind/javascript.py` reads local module exports, calls and positional argument counts.
- `mergeblind/engine.py` compares facts across snapshots.
- `mergeblind/report.py` renders a static report.

Run `python3 -m unittest discover -v` and `python3 -m mergeblind demo` before submitting. The test suite uses temporary Git repositories. Run `python3 -m mergeblind demo --contracts` to review the function and environment checks. The [release benchmark](benchmarks/) is a separate, optional check using unpacked source snapshots.

For JS and TypeScript changes, run `python3 -m mergeblind demo --web` and the [compiler comparison](benchmarks/typescript.md). Add a matching negative control for each supported syntax form.

## Open PRs and the browser demo

Run `python3 -m unittest tests.test_peers` to exercise the GitHub adapter with local branches and a simulated pull request list. The adapter never checks out other PRs.

Run `python3 -m tools.build_demo` from the repository root to rebuild the four scenarios. Each case compares both heads with the common base, then tests the original and corrected merge. Open `docs/index.html` directly in a browser. The page replays the generated evidence without connecting to a server. Commit `docs/play/scenarios.js` with fixture changes. The test suite checks for drift.
