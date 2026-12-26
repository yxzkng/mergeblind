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
