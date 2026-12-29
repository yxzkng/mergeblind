"""Run the action against real commits with a stubbed GitHub API."""
import unittest
from unittest.mock import Mock, patch

from mergeblind.github import ApiError, run
from mergeblind.peers import discover, peer_limit
from mergeblind.repo import ScanError, resolve
from tests import test_github


class OpenPulls(unittest.TestCase):
    branches = test_github.Action.branches
    result = test_github.Action.result
    write_event = test_github.Action.write_event

    def setUp(self):
        test_github.Action.setUp(self)
        self.env.update(MB_OPEN_PR_LIMIT="10", MB_FAIL_ON="risk")
        self.peer = {"state": "open", "number": 12,
                     "head": {"sha": self.pr["base"]["sha"]}, "base": {"ref": "release/v2"}}
        self.pr["base"].update(ref="release/v2", sha=resolve(self.root, "main"))
        self.write_event()

    def test_independent_prs_break_together_and_post_one_comment(self):
        api = Mock(side_effect=[[self.peer], [], self.peer, {**self.pr, "state": "open"}, {}])
        with patch("mergeblind.github.github_api", return_value=api):
            self.assertEqual(run(self.env, "test"), 1)
        self.assertEqual(api.call_args_list[0].args, ("GET",
            "pulls?state=open&base=release%2Fv2&sort=updated&direction=desc&per_page=12"))
        body = self.result("GITHUB_STEP_SUMMARY")
        self.assertIn("Target branch", body)
        self.assertIn("| clear | 0 |", body)
        self.assertIn("/pull/12", body)
        self.assertIn("orphan-request", body)
        self.assertIn("/blob/" + self.peer["head"]["sha"] + "/api.py", body)
        self.assertEqual(self.result("GITHUB_OUTPUT"), "status=risk\nfindings=1\npeers=1\n")
        api.assert_called_with("POST", "issues/17/comments", body)

    def test_current_head_only_and_no_peer_to_peer_comparisons(self):
        rows = [self.peer, dict(self.peer, number=20, head=self.pr["base"])]
        api = Mock(return_value=rows)
        with patch("mergeblind.github.github_api", return_value=api):
            self.assertEqual(run(dict(self.env, MB_COMMENT="never"), "test"), 1)
        self.assertEqual(api.call_count, 1)
        self.assertIn("3 comparisons", self.result("GITHUB_STEP_SUMMARY"))
        self.assertIn("peers=2", self.result("GITHUB_OUTPUT"))

    def test_missing_or_malformed_commit_does_not_silently_pass(self):
        rows = [dict(self.peer, number=n, head={"sha": sha})
                for n, sha in enumerate(["a" * 40, "--help", None], 1)]
        with patch("mergeblind.github.github_api", return_value=Mock(return_value=rows)):
            rc = run(dict(self.env, MB_COMMENT="never", MB_FAIL_ON="non-clear"), "test")
        self.assertEqual(rc, 1)
        self.assertIn("status=partial", self.result("GITHUB_OUTPUT"))
        self.assertEqual(self.result("GITHUB_STEP_SUMMARY").count("head unavailable"), 3)

    def test_filters_and_reports_truncation(self):
        rows = [dict(self.peer, number=17), dict(self.peer, number=1, state="closed"),
                dict(self.peer, number=2, base={"ref": "other"}), self.peer,
                dict(self.peer, number=19)]
        refs, gaps = discover(Mock(return_value=rows), self.root, 17, "release/v2", 1)
        self.assertEqual(refs, {"PR-12": self.peer["head"]["sha"]})
        self.assertIn("open-pr-limit", gaps[0])

    def test_read_failure_preserves_base_and_is_visible(self):
        with patch("mergeblind.github.github_api", return_value=Mock(side_effect=ApiError(403))):
            self.assertEqual(run(dict(self.env, MB_COMMENT="never"), "test"), 0)
        self.assertIn("Cannot list open PRs", self.result("GITHUB_STEP_SUMMARY"))
        self.assertIn("status=partial", self.result("GITHUB_OUTPUT"))

    def test_limit(self):
        for value in ["-1", "51", "no", "1.0", ""]:
            with self.assertRaises(ScanError):
                peer_limit(value)
        self.assertEqual(peer_limit("50"), 50)

    def test_peer_change_before_publication_suppresses_post_and_patch(self):
        from mergeblind.review import MARKER
        existing = [{"id": 7, "user": test_github.BOT, "body": MARKER + "\nold"}]
        for change in [dict(self.peer, state="closed"), dict(self.peer, base={"ref": "other"}),
                       dict(self.peer, head={"sha": "c" * 40}), ApiError(404)]:
            for comments in [[], existing]:
                with self.subTest(change=change, update=bool(comments)):
                    def request(method, path, body=None):
                        if path.startswith("pulls?"):
                            return [self.peer]
                        if path.startswith("issues/17/comments?"):
                            return comments
                        if path == "pulls/12":
                            if isinstance(change, Exception):
                                raise change
                            return change
                        if path == "pulls/17":
                            return dict(self.pr, state="open")
                        self.fail(f"Unexpected request {method} {path}")
                    with patch("mergeblind.github.github_api", return_value=request):
                        self.assertEqual(run(self.env, "test"), 1)
