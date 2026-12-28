# Python call regression benchmark

Two complementary checks use the Python sources bundled in pip 21.2.4 and 26.2.2. The scanner reads these files statically. Only the benchmark creates commits, inside temporary repositories. No upstream source files are redistributed here.

## Release changes with controlled calls

One branch upgrades a whole package. The other adds a consumer with hand-labeled calls to distinct functions. Each probe must resolve and bind to its base signature. Each pair runs in both orders and counts once. Skipped files, ambiguous results, unexpected findings and differences between orders fail the run.

| Package | Releases | Python files | Removed | Incompatible | Compatible |
| --- | --- | --- | ---: | ---: | ---: |
| urllib3 | 1.26.6 → 2.7.0 | 39 → 36 | 3 | 0 | 2 |
| packaging | 21.0 → 26.2 | 11 → 20 | 2 | 4 | 3 |
| idna | 3.2 → 3.18 | 8 → 10 | 0 | 1 | 2 |
| requests | 2.26.0 → 2.34.2 | 18 → 19 | 0 | 0 | 3 |

Observed with Python 3.15.0 and Git 2.50.1 on macOS. All 10 breaking probes produced the expected rule. All 10 compatible probes stayed quiet. [Full output](results.txt) · [Labels and runner](releases.py)

For example, `idna.core.valid_string_length` renamed `label` to `domain`. A caller passing `label=` breaks. Adding an optional keyword to `packaging.utils.canonicalize_name` preserves a one-argument call.

## Unmodified client modules

For a separate check, start with one supplier module. One branch replaces it with the newer release. The other adds an entire older client file byte for byte at its original package path. The expected results include exact caller line numbers.

| Older client | Updated module | Observed result |
| --- | --- | --- |
| urllib3/connectionpool.py | urllib3/util/url.py | Removed `get_host` at calls on lines 506 and 1044 |
| packaging/tags.py | packaging/_manylinux.py | Incompatible `platform_tags` call on line 425 |
| packaging/utils.py | packaging/tags.py | No finding |
| idna/codec.py | idna/core.py | No finding |

All four pairs matched in both orders. These cases overlap the probes above. The urllib3 pair also exposed an ambiguity with `@typing.overload` declarations during development.

## Reproduce

From the repository root, supply two unpacked `pip/_vendor` directories with regular files. If needed, download the pinned wheels separately with a recent Python and pip. The scan itself runs offline.

```sh
d=$(mktemp -d)
python3 -m pip download --only-binary=:all: --no-deps -d "$d" pip==21.2.4
python3 -m pip download --only-binary=:all: --no-deps -d "$d" pip==26.2.2
python3 -m zipfile -e "$d"/pip-21.2.4-*.whl "$d/old"
python3 -m zipfile -e "$d"/pip-26.2.2-*.whl "$d/new"
python3 -m benchmarks.releases "$d/old/pip/_vendor" "$d/new/pip/_vendor"
```

These are constructed branch histories with selected examples, including private helpers. They measure argument binding and function removal. They do not establish production accuracy, imply bugs in upstream projects, or test environment keys, HTTP or migrations. The regular test suite covers those rules.
