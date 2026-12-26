# Contributing

Start with a small example of two branches that work alone and fail together. Include the common base, both changes and the expected result. Replace private paths and sample data with fictional ones.

For a new rule, add a positive case and a similar case that **must stay quiet**. State which formats are supported and list likely false positives. Keep analysis offline and avoid importing or executing any code from the repository being analyzed.

- `mergeblind/repo.py` isolates Git operations.
- `mergeblind/extract.py` converts source into facts.
- `mergeblind/engine.py` compares facts across snapshots.
- `mergeblind/report.py` renders a static report.

Run `python3 -m unittest discover -v` and `python3 -m mergeblind demo` before submitting. The test suite uses temporary Git repositories.
