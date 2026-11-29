"""Validate the commits introduced by a push.

Every non-merge commit must follow Conventional Commits and, unless its type is
exempt, reference an issue as ``(#N)`` that exists in this repository. The
check reads the pushed range from the GitHub event and resolves issues through
the GitHub API, so ``(#999)`` fails when issue 999 does not exist.

Usage (in GitHub Actions):
    python .github/scripts/check_commits.py

Environment:
    GITHUB_EVENT_PATH, GITHUB_REPOSITORY, GITHUB_REF, GITHUB_API_URL,
    GITHUB_TOKEN (optional; raises the API rate limit).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request

TYPES = ("feat", "fix", "docs", "style", "refactor", "perf", "test", "build", "ci", "chore", "revert")
# Types for repository maintenance that are not tied to a planned work item.
ISSUE_EXEMPT_TYPES = {"build", "ci", "chore"}

HEADER_RE = re.compile(rf"^(?P<type>{'|'.join(TYPES)})(\([\w./-]+\))?!?: .+")
ISSUE_RE = re.compile(r"#(\d+)\b")
ZERO_SHA = "0" * 40


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout.strip()


def pushed_commits(event: dict, ref: str) -> list[str]:
    """Return the non-merge commits added by this push, oldest first."""
    after = event.get("after") or git("rev-parse", "HEAD")
    before = event.get("before") or ZERO_SHA
    if after == ZERO_SHA:  # branch deletion
        return []
    branch = ref.removeprefix("refs/heads/")
    # Commits that no other remote branch already contains.
    new_on_branch = [after, "--not", f"--exclude=origin/{branch}", "--remotes=origin"]
    if before == ZERO_SHA:  # new branch
        rev_range = new_on_branch
    else:
        try:
            git("cat-file", "-e", f"{before}^{{commit}}")
            rev_range = [f"{before}..{after}"]
        except subprocess.CalledProcessError:  # force push over a base we cannot see
            rev_range = new_on_branch
    out = git("rev-list", "--reverse", "--no-merges", *rev_range)
    return out.splitlines() if out else []


def issue_exists(number: str, cache: dict[str, bool]) -> bool:
    if number in cache:
        return cache[number]
    api = os.environ.get("GITHUB_API_URL", "https://api.github.com")
    repo = os.environ["GITHUB_REPOSITORY"]
    request = urllib.request.Request(f"{api}/repos/{repo}/issues/{number}")
    request.add_header("Accept", "application/vnd.github+json")
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            cache[number] = response.status == 200
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise
        cache[number] = False
    return cache[number]


def check(sha: str, cache: dict[str, bool]) -> list[str]:
    message = git("log", "-1", "--format=%B", sha)
    header = message.splitlines()[0] if message else ""
    errors = []
    match = HEADER_RE.match(header)
    if not match:
        errors.append(f"header does not follow Conventional Commits ({', '.join(TYPES)})")
    elif match["type"] not in ISSUE_EXEMPT_TYPES:
        issues = ISSUE_RE.findall(message)
        if not issues:
            errors.append("missing issue reference, e.g. '(#12)'")
        missing = [f"#{n}" for n in dict.fromkeys(issues) if not issue_exists(n, cache)]
        if missing:
            errors.append(f"referenced issue does not exist: {', '.join(missing)}")
    return [f"{sha[:7]} {header!r}: {error}" for error in errors]


def main() -> int:
    with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as handle:
        event = json.load(handle)
    commits = pushed_commits(event, os.environ.get("GITHUB_REF", ""))
    print(f"Checking {len(commits)} commit(s)")
    cache: dict[str, bool] = {}
    failures = [error for sha in commits for error in check(sha, cache)]
    for line in failures:
        print(f"::error::{line}")
    if failures:
        print(
            f"\n{len(failures)} problem(s). Use '<type>: <description> (#N)' with an existing issue; "
            f"{', '.join(sorted(ISSUE_EXEMPT_TYPES))} commits may omit it."
        )
        return 1
    print("All commits are valid")
    return 0


if __name__ == "__main__":
    sys.exit(main())
