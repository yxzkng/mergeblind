import json
import os
import subprocess
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from mergeblind.github import ApiError, publish, run
from mergeblind.repo import ScanError, resolve
from mergeblind.review import MARKER
from tests import test_accuracy


BOT = {"login": "github-actions[bot]", "type": "Bot"}
BODY = MARKER + "\n\n### MergeBlind"
REFS = {"base": "a" * 40, "head": "b" * 40}
LIVE = {"state": "open", **{k: {"sha": v} for k, v in REFS.items()}}


class Comments(unittest.TestCase):
    def test_paginate_skip_spoofs_and_resolve_existing_warning(self):
        spoof = {"user": {"login": "someone"}, "body": BODY}
        other = {"user": BOT, "body": "unrelated"}
        previous = {"id": 55, "user": BOT, "body": BODY + " old"}
        api = Mock(side_effect=[[spoof, other] * 50, [previous], LIVE, {}])
        self.assertEqual(publish(api, 4, REFS, BODY, "findings", "clear"), "updated")
        self.assertEqual(api.call_args_list[1].args[1], "issues/4/comments?per_page=100&page=2")
        api.assert_called_with("PATCH", "issues/comments/55", BODY)

    def test_no_duplicate_or_first_clear(self):
        for comments, status, result in [([], "clear", "quiet"),
                                         ([{"user": BOT, "body": BODY}], "risk", "unchanged")]:
            api = Mock(return_value=comments)
            self.assertEqual(publish(api, 4, REFS, BODY, "findings", status), result)
            self.assertEqual(api.call_count, 1)

    def test_stale_and_closed_runs_never_publish(self):
        for field in [{"state": "closed"}, {"head": {"sha": "new"}}, {"base": {"sha": "new"}}]:
            api = Mock(side_effect=[[], {**LIVE, **field}])
            self.assertEqual(publish(api, 4, REFS, BODY, "always", "risk"), "stale")
            self.assertEqual(api.call_count, 2)

    def test_create_first_comment(self):
        for mode, status in [("always", "clear"), ("findings", "risk"), ("findings", "partial")]:
            api = Mock(side_effect=[[], LIVE, {}])
            self.assertEqual(publish(api, 4, REFS, BODY, mode, status), "created")
            api.assert_called_with("POST", "issues/4/comments", BODY)


class Action(unittest.TestCase):
    branches = test_accuracy.Accuracy.branches

    def setUp(self):
        stdout = patch("sys.stdout")
        stdout.start()
        self.addCleanup(stdout.stop)
        self.branches()
        self.env = dict(GITHUB_EVENT_NAME="pull_request", GITHUB_REPOSITORY="example/shop",
                        GITHUB_SERVER_URL="https://github.com", GITHUB_WORKSPACE=str(self.root),
                        GITHUB_EVENT_PATH=str(self.root / "event.json"),
                        GITHUB_STEP_SUMMARY=str(self.root / "summary.md"),
                        GITHUB_OUTPUT=str(self.root / "outputs"),
                        MB_COMMENT="findings", MB_FAIL_ON="never")
        self.pr = {"user": {"login": "owner"}}
        for role, branch in [("base", "server"), ("head", "client")]:
            self.pr[role] = {"repo": {"full_name": "example/shop"}, "sha": resolve(self.root, branch)}
        self.write_event()

    def write_event(self):
        event = {"number": 17, "pull_request": self.pr}
        Path(self.env["GITHUB_EVENT_PATH"]).write_text(json.dumps(event))

    def result(self, field):
        return Path(self.env[field]).read_text(encoding="utf-8")

    def test_real_git_scan_and_post_before_failing_gate(self):
        api = Mock(side_effect=[[], {**self.pr, "state": "open"}, {}])
        with patch("mergeblind.github.github_api", return_value=api):
            self.assertEqual(run(dict(self.env, MB_FAIL_ON="risk"), "test"), 1)
        body = self.result("GITHUB_STEP_SUMMARY")
        self.assertIn("orphan-request", body)
        self.assertIn(f"/blob/{self.pr['head']['sha']}/mobile.ts#L1", body)
        api.assert_called_with("POST", "issues/17/comments", body)
        self.assertEqual(self.result("GITHUB_OUTPUT"), "status=risk\nfindings=1\npeers=0\n")

    def test_web_review_links_to_tsx_caller_and_updated_export(self):
        self.branches({"price.ts": "export const total = (n: number) => n"},
                      {"price.ts": "export const total = (n: number, scale: number) => n * scale"},
                      {"Cart.tsx": "import { total } from './price.js'\nconst cart = <p>{total(5)}</p>"})
        for field, branch in [("base", "server"), ("head", "client")]:
            self.pr[field]["sha"] = resolve(self.root, branch)
        self.write_event()
        self.env["GITHUB_WORKSPACE"] = str(self.root)
        self.assertEqual(run(dict(self.env, MB_COMMENT="never"), ""), 0)
        body = self.result("GITHUB_STEP_SUMMARY")
        self.assertIn("incompatible-call", body)
        self.assertIn("price.ts#total", body)
        self.assertIn(f"/blob/{self.pr['head']['sha']}/Cart.tsx#L2", body)
        self.assertIn(f"/blob/{self.pr['base']['sha']}/price.ts#L1", body)

    def test_read_only_modes_and_permissions(self):
        with patch("mergeblind.github.github_api") as factory:
            self.assertEqual(run(dict(self.env, MB_COMMENT="never"), "test"), 0)
            self.assertEqual(run(self.env, ""), 0)
            self.pr["user"]["login"] = "dependabot[bot]"
            self.write_event()
            self.assertEqual(run(self.env, "test"), 0)
            factory.assert_not_called()
            self.pr["user"]["login"] = "owner"
            self.write_event()
            factory.return_value.side_effect = ApiError(403)
            self.assertEqual(run(dict(self.env, MB_FAIL_ON="non-clear"), "test"), 1)
            self.assertIn("orphan-request", self.result("GITHUB_STEP_SUMMARY"))
            factory.return_value.side_effect = ApiError(500)
            with self.assertRaises(ApiError):
                run(self.env, "test")

    def test_fork_is_summary_only_with_exact_composite_entrypoint(self):
        self.pr["head"]["repo"]["full_name"] = "fork/shop"
        self.write_event()
        # A module in the working tree must never replace the action's imports.
        (self.root / "mergeblind.py").write_text("raise RuntimeError('untrusted')\n")
        action = Path(__file__).resolve().parents[1]
        steps = (action / "action.yml").read_text().split("      run: |\n")[1]
        script = "\n".join(line[8:] for line in steps.splitlines()) + "\n"
        env = dict(os.environ, **self.env, GITHUB_ACTION_PATH=str(action),
                   MB_TOKEN="dummy", PYTHONPATH=str(self.root))
        result = subprocess.run(["bash", "-e"], cwd=self.root, env=env, input=script,
                                capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Summary only", result.stdout)
        self.assertIn("1 integration risk", self.result("GITHUB_STEP_SUMMARY"))

    def test_refuse_unexpected_events_and_bad_inputs(self):
        for env in [{"GITHUB_EVENT_NAME": "pull_request_target"}, {"GITHUB_REPOSITORY": "other/app"},
                    {"MB_SCOPE": "../other"}, {"MB_FAIL_ON": "typo"}]:
            with self.assertRaises(ScanError):
                run(dict(self.env, **env), "")
        self.pr["head"]["sha"] = "HEAD"
        self.write_event()
        with self.assertRaises(ScanError):
            run(self.env, "")
