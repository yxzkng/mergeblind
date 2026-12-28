"""Read commits through a throwaway Git object database, without checking out code."""
import os
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path


class ScanError(Exception):
    pass


def git(root, *args, alternate=None, conflicts=False, data=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0", LC_ALL="C")
    if alternate:
        env["GIT_ALTERNATE_OBJECT_DIRECTORIES"] = alternate
    proc = subprocess.run(["git", "-C", str(root), *args], capture_output=True, env=env, input=data)
    if proc.returncode and not (conflicts and proc.returncode == 1):
        raise ScanError(proc.stderr.decode(errors="replace").strip() or "Git command failed")
    return proc


def resolve(root, ref):
    return git(root, "rev-parse", "--verify", "--end-of-options",
               ref + "^{commit}").stdout.decode().strip()


def worktrees(root):
    refs = {}
    for block in git(root, "worktree", "list", "--porcelain", "-z").stdout.split(b"\0\0"):
        fields = dict(field.split(b" ", 1) for field in block.split(b"\0") if b" " in field)
        if b"HEAD" not in fields or b"prunable" in fields:
            continue
        oid = fields[b"HEAD"].decode()
        name = fields.get(b"branch", b"").decode(errors="replace").removeprefix("refs/heads/")
        if int(oid, 16):
            refs[name or ("@" + oid[:12])] = oid
    return refs


@contextmanager
def sandbox(root):
    objects = git(root, "rev-parse", "--path-format=absolute", "--git-path",
                  "objects").stdout.rstrip(b"\n")
    fmt = git(root, "rev-parse", "--show-object-format").stdout.decode().strip()
    with tempfile.TemporaryDirectory(prefix="mergeblind-") as tmp:
        git(tmp, "init", "--bare", "--template=", "--object-format=" + fmt)

        def run(*args, **kwargs):
            return git(tmp, *args, alternate=os.fsdecode(objects), **kwargs)

        yield run


def merge(run, left, right):
    proc = run("merge-tree", "--write-tree", "--name-only", "--no-messages",
               "-z", left, right, conflicts=True)
    tree, *paths = proc.stdout.decode(errors="replace").split("\0")
    if not tree:
        raise ScanError("Missing merge result. Check Git version and repository history.")
    if proc.returncode:
        return None, [path for path in paths if path]
    return tree, []


ENV_TEMPLATES = {".env.example", ".env.sample", ".env.template"}


def sources(run, tree, scope):
    """Ignore submodules, symlinks, generated folders and unrelated file types."""
    ignored = {"node_modules", "vendor", ".venv", "dist", "build", "__pycache__"}
    entries = run("ls-tree", "-rlz", tree).stdout.split(b"\0")
    for entry in entries:
        if not entry:
            continue
        meta, raw = entry.split(b"\t", 1)
        mode, _, oid, size = meta.split()
        path = raw.decode(errors="replace")
        if not mode.startswith(b"100") or not path.startswith(scope):
            continue
        if ignored.intersection(path.split("/")[:-1]):
            continue
        if Path(path).name in ENV_TEMPLATES or Path(path).suffix in {".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts",
                                 ".java", ".kt", ".sql"}:
            yield path, oid.decode(), int(size)


def blobs(run, ids):
    """Read bounded batches. Use reported byte lengths, as files can contain newlines."""
    ids = list(ids)
    for start in range(0, len(ids), 32):
        batch = ids[start:start + 32]
        buf = run("cat-file", "--batch", data="".join(x + "\n" for x in batch).encode()).stdout
        pos = 0
        for oid in batch:
            end = buf.index(b"\n", pos)
            meta = buf[pos:end].split()
            if meta[:2] != [oid.encode(), b"blob"]:
                raise ScanError("Missing blob " + oid)
            pos = end + 1
            size = int(meta[2])
            yield oid, buf[pos:pos + size]
            pos += size + 1
