import tempfile
import unittest
from pathlib import Path

from mergeblind.repo import blobs, git, merge, resolve, sandbox, sources, worktrees


class RepoTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git("init", "--template=", "-b", "main")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.org")
        self.commit("app.py", "x = 0\n")

    def git(self, *args):
        return git(self.root, *args).stdout

    def commit(self, name, text):
        path = self.root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(text)
        self.git("add", ".")
        self.git("commit", "-m", name)
        return resolve(self.root, "HEAD")

    def test_disjoint(self):
        self.git("switch", "-c", "api")
        left = self.commit("api path.py", "x = 2\n")
        self.git("switch", "main")
        right = self.commit("web.ts", "hello\n")
        self.assertEqual(worktrees(self.root), {"main": right})
        before = self.git("count-objects", "-v")
        with sandbox(self.root) as run:
            tree, paths = merge(run, left, right)
            self.assertFalse(paths)
            files = list(sources(run, tree, ""))
            self.assertEqual(len(files), 3)
            self.assertIn(b"hello\n", dict(blobs(run, [x[1] for x in files])).values())
        self.assertEqual(before, self.git("count-objects", "-v"))

    def test_conflict(self):
        self.git("switch", "-c", "api")
        left = self.commit("app.py", "x = 2\n")
        self.git("switch", "main")
        right = self.commit("app.py", "x = 1\n")
        with sandbox(self.root) as run:
            self.assertEqual(merge(run, left, right), (None, ["app.py"]))

    def test_worktree_scan_preserves_dirty_state(self):
        from mergeblind.engine import scan
        from mergeblind.repo import ScanError
        self.commit("server.py", '@app.get("/v1")\ndef f(): pass')
        self.git("switch", "-c", "client")
        self.commit("client.ts", 'fetch("/v1")')
        other = self.root.parent / (self.root.name + "-main")
        self.git("worktree", "add", str(other), "main")
        self.addCleanup(self.git, "worktree", "remove", str(other))
        (other / "server.py").write_text('@app.get("/v2")\ndef f(): pass')
        git(other, "commit", "-am", "Move route")
        (self.root / "client.ts").write_text('fetch("/v2")')
        self.git("add", ".")
        (self.root / "app.py").write_text("dirty")
        before = self.git("status", "--porcelain")
        refs = worktrees(self.root)
        pair, = scan(self.root, refs)["pairs"]
        self.assertEqual(pair["status"], "risk")
        self.assertEqual(self.git("status", "--porcelain"), before)
        with self.assertRaises(ScanError):
            scan(self.root, refs, "typo/")

    def test_skipped_files(self):
        from mergeblind.engine import scan
        a = resolve(self.root, "HEAD")
        b = self.commit("broken.py", "def broken(")
        report = scan(self.root, {"base": a, "bad": b})
        self.assertEqual(report["skipped"], ["broken.py"])
