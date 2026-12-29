"""GitHub.com pull_request adapter. Local scans never import this module."""
import http.client
import json
import os
import re
import sys
from pathlib import Path

from .engine import scan
from .peers import combined, discover, peer_limit
from .repo import ScanError, resolve
from .review import MARKER, markdown


class ApiError(Exception):
    def __init__(self, status):
        self.status = status
        super().__init__(f"GitHub returned HTTP {status}")


def github_api(repo, token):
    def request(method, path, body=None):
        conn = http.client.HTTPSConnection("api.github.com", timeout=20)
        try:
            headers = {"Authorization": "Bearer " + token, "User-Agent": "MergeBlind",
                       "Accept": "application/vnd.github+json", "Content-Type": "application/json"}
            data = json.dumps({"body": body}).encode() if body is not None else None
            conn.request(method, f"/repos/{repo}/{path}", data, headers)
            response = conn.getresponse()
            if not 200 <= response.status < 300:
                raise ApiError(response.status)
            return json.load(response)
        finally:
            conn.close()
    return request


def previous_comment(api, number):
    page = 1
    while True:
        comments = api("GET", f"issues/{number}/comments?per_page=100&page={page}")
        for comment in comments:
            author = comment.get("user") or {}
            if (author.get("login") == "github-actions[bot]" and author.get("type") == "Bot"
                    and (comment.get("body") or "").startswith(MARKER + "\n")):
                return comment
        if len(comments) < 100:
            return None
        page += 1


def peers_current(api, peers, base_ref):
    """Recheck each reported head before writing. Do not post unverifiable results."""
    for name, sha in peers.items():
        try:
            live = api("GET", "pulls/" + name.removeprefix("PR-"))
            if (live["state"] != "open" or live["base"]["ref"] != base_ref
                    or live["head"]["sha"] != sha):
                return False
        except (ApiError, OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
            return False
    return True


def publish(api, number, refs, body, mode, status, *, peers=None, base_ref=None):
    existing = previous_comment(api, number)
    if existing and existing["body"] == body:
        return "unchanged"
    if not existing and mode == "findings" and status == "clear":
        return "quiet"
    # A late run or manual rerun should not overwrite a newer result.
    if peers and not peers_current(api, peers, base_ref):
        return "stale"
    live = api("GET", f"pulls/{number}")
    if base_ref and live["base"]["ref"] != base_ref:
        return "stale"
    if live["state"] != "open" or any(live[key]["sha"] != sha for key, sha in refs.items()):
        return "stale"
    if existing:
        api("PATCH", f"issues/comments/{int(existing['id'])}", body)
        return "updated"
    api("POST", f"issues/{number}/comments", body)
    return "created"


def option(env, name, choices):
    value = env[name]
    if value not in choices:
        raise ScanError(f"Invalid {name}. Expected one of {', '.join(choices)}.")
    return value


def run(env, token):
    if env["GITHUB_EVENT_NAME"] != "pull_request" or env["GITHUB_SERVER_URL"] != "https://github.com":
        raise ScanError("Use this action on GitHub.com pull_request events only.")
    event = json.loads(Path(env["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    pr = event["pull_request"]
    repo = env["GITHUB_REPOSITORY"]
    number = int(event["number"])
    if (not re.fullmatch(r"[\w.-]+/[\w.-]+", repo, re.ASCII) or number <= 0
            or pr["base"]["repo"]["full_name"] != repo):
        raise ScanError("Pull request does not match this repository.")
    mode = option(env, "MB_COMMENT", ("findings", "always", "never"))
    gate = option(env, "MB_FAIL_ON", ("never", "risk", "non-clear"))
    scope = env.get("MB_SCOPE", "")
    if scope.startswith("/") or ".." in scope.split("/"):
        raise ScanError("Use a repository-relative directory.")
    root = Path(env["GITHUB_WORKSPACE"])
    refs = {key: pr[key]["sha"] for key in ("base", "head")}
    limit = peer_limit(env.get("MB_OPEN_PR_LIMIT", "0"))
    peers, gaps = {}, []
    if limit:
        if token:
            try:
                peers, gaps = discover(github_api(repo, token), root, number, pr["base"]["ref"], limit)
            except (ApiError, OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
                gaps.append("Cannot list open PRs. Check pull-requests: read and API availability.")
        else:
            gaps.append("Cannot list open PRs without a GitHub token.")
    try:
        if not all(re.fullmatch("[0-9a-f]{40}", sha) and resolve(root, sha) == sha
                   for sha in refs.values()):
            raise ScanError("Invalid commit.")
        prefix = scope.rstrip("/") + "/" if scope else ""
        try:
            report = scan(root, {**refs, **peers}, prefix, against="head")
        except ScanError:
            if not peers:
                raise
            # A disconnected or incomplete peer must not erase the main result.
            report = scan(root, dict(refs), prefix)
            for name, sha in peers.items():
                try:
                    extra = scan(root, {name: sha, "head": refs["head"]}, prefix)
                except ScanError:
                    gaps.append(f"Could not compare {name}. Check for shared Git history.")
                else:
                    report["refs"][name] = sha
                    report["pairs"].extend(extra["pairs"])
    except ScanError as err:
        # Git diagnostics can contain untrusted paths. Do not emit them as workflow commands.
        raise ScanError("Scan failed. Check scope, Git version and checkout with fetch-depth 0.") from err
    url = f"https://github.com/{repo}"
    if limit:
        status, count, body = combined(report, url, number, gaps)
    else:
        pair, = report["pairs"]
        status = pair["status"]
        count = len(pair["issues"])
        body = markdown(report, url)
    with open(env["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
        summary.write(body)
    with open(env["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.write(f"status={status}\nfindings={count}\n")
        output.write(f"peers={len(report['pairs']) - 1}\n")
    print(f"MergeBlind · {status} · findings {count}")
    same_repo = (pr["head"].get("repo") or {}).get("full_name") == repo
    if (mode != "never" and same_repo and token
            and pr["user"]["login"] != "dependabot[bot]"):
        try:
            compared = {k: v for k, v in report["refs"].items() if k not in refs}
            result = publish(github_api(repo, token), number, refs, body, mode, status,
                             peers=compared, base_ref=pr["base"].get("ref"))
            if result == "stale":
                print("::warning::Comment skipped. PR state changed or could not be verified. "
                      "The summary and gate describe the scanned commits.")
            print("PR comment · " + result)
        except ApiError as err:
            if err.status != 403:
                raise
            print("::warning::Comment unavailable (HTTP 403). See the job summary and check permissions.")
    else:
        print("Summary only · commenting disabled or unavailable for this pull request.")
    return int((gate == "risk" and status in {"risk", "conflict"})
               or (gate == "non-clear" and status != "clear"))


def main():
    token = os.environ.pop("MB_TOKEN", "")
    try:
        return run(os.environ, token)
    except (ScanError, ApiError) as err:
        print(f"::error::{err}", file=sys.stderr)
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
        print("::error::Check the pull request event, workspace and GitHub API connectivity.",
              file=sys.stderr)
    return 2
