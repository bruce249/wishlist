"""S1. Fetch Click issues and apply a deterministic feature prefilter.

Label names were checked against the live repo on 2026-12-04. Click does not
use an enhancement label. The labels that exist are docs, help output,
invalid, parsing, prompt, rejected AI, shell completion, test runner, tests,
typing, and windows.
"""

from __future__ import annotations

import json
import os
import subprocess
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT_PATH = ROOT / "data" / "issues_snapshot.json"
QUERY = "repos/pallets/click/issues?state=all&per_page=100"
PULLS_QUERY = "repos/pallets/click/pulls?state=all&per_page=100"

# Drop these labels outright. "windows" is Click's Windows-console bucket.
# "docs" marks documentation-only issues. "rejected AI" is a closed class.
DROP_LABELS = {"windows", "docs", "rejected AI", "invalid"}

FEATURE_PHRASES = (
    "add ",
    "adds ",
    "adding ",
    "support ",
    "supports ",
    "allow ",
    "allows ",
    "option to",
    "would be nice",
    "feature",
    "ability to",
    "please add",
    "wish ",
    "it would be",
)

BUG_PHRASES = (
    "bug",
    "crash",
    "regression",
    "traceback",
    "broken",
    "does not work",
    "doesn't work",
    "incorrect",
    "fix ",
)

PACKAGING_PHRASES = (
    "pypi",
    "setup.py",
    "setuptools",
    "wheel",
    "pip install",
    "packaging",
)

QUESTION_PREFIXES = (
    "how do i",
    "how to",
    "how can i",
    "why does",
    "why is",
    "what is",
    "is there a way",
)

NETWORK_PHRASES = (
    "api key",
    "oauth",
    "password",
    "credential",
    "secret token",
)


def _http_pages(endpoint: str, token: str) -> list[dict]:
    items: list[dict] = []
    url = f"https://api.github.com/{endpoint}"
    while url:
        request = urllib.request.Request(
            url,
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {token}",
                "User-Agent": "wishlist-factory",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        with urllib.request.urlopen(request, timeout=60) as response:
            payload = json.loads(response.read().decode("utf-8"))
            link = response.headers.get("Link") or ""
        if not isinstance(payload, list):
            raise TypeError(f"unexpected payload from {endpoint}: {type(payload)}")
        items.extend(payload)
        url = ""
        for part in link.split(","):
            if 'rel="next"' in part:
                url = part.split(";")[0].strip().lstrip("<").rstrip(">")
                break
    return items


def _gh_pages(endpoint: str) -> list[dict]:
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        return _http_pages(endpoint, token)
    completed = subprocess.run(
        ["gh", "api", "--paginate", "--slurp", endpoint],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    pages = json.loads(completed.stdout)
    items: list[dict] = []
    for page in pages:
        if isinstance(page, list):
            items.extend(page)
        else:
            raise TypeError(f"unexpected page type from {endpoint}: {type(page)}")
    return items


def _labels(item: dict) -> list[str]:
    return [label["name"] for label in item.get("labels") or []]


def _slim_issue(item: dict) -> dict:
    reactions = item.get("reactions") or {}
    user = item.get("user") or {}
    return {
        "number": item["number"],
        "title": item.get("title") or "",
        "body": item.get("body") or "",
        "state": item.get("state"),
        "labels": _labels(item),
        "comments": item.get("comments") or 0,
        "reactions": reactions.get("total_count") or 0,
        "created_at": item.get("created_at"),
        "updated_at": item.get("updated_at"),
        "closed_at": item.get("closed_at"),
        "html_url": item.get("html_url"),
        "user": user.get("login"),
    }


def _slim_pr(item: dict) -> dict:
    user = item.get("user") or {}
    return {
        "number": item["number"],
        "title": item.get("title") or "",
        "body": item.get("body") or "",
        "state": item.get("state"),
        "merged_at": item.get("merged_at"),
        "html_url": item.get("html_url"),
        "labels": _labels(item),
        "user": user.get("login"),
    }


def _text(issue: dict) -> str:
    return f"{issue['title']}\n{issue['body']}".lower()


def _has_any(text: str, phrases: tuple[str, ...]) -> bool:
    return any(phrase in text for phrase in phrases)


def prefilter_reason(issue: dict) -> str | None:
    """Return a drop reason, or None when the issue stays as a candidate."""
    labels = set(issue["labels"])
    dropped = labels & DROP_LABELS
    if dropped:
        return "label:" + ",".join(sorted(dropped))
    text = _text(issue)
    title = issue["title"].lower().strip()
    if _has_any(text, PACKAGING_PHRASES):
        return "packaging"
    if _has_any(text, NETWORK_PHRASES):
        return "network_or_credentials"
    feature = _has_any(text, FEATURE_PHRASES)
    if _has_any(text, BUG_PHRASES) and not feature:
        return "bug_report"
    if title.startswith(QUESTION_PREFIXES) and not feature:
        return "question"
    if title.endswith("?") and not feature:
        return "question"
    if not feature:
        return "not_a_feature_request"
    return None


def demand_score(issue: dict) -> int:
    return int(issue["reactions"]) + int(issue["comments"])


def build_snapshot(issues_and_prs: list[dict], pulls: list[dict]) -> dict:
    issues = []
    embedded_prs = []
    for item in issues_and_prs:
        if "pull_request" in item:
            embedded_prs.append(item["number"])
            continue
        issues.append(_slim_issue(item))

    pr_by_number = {item["number"]: _slim_pr(item) for item in pulls}
    # The issues listing also contains PRs. Prefer the pulls payload because
    # it carries merged_at, which the absence check needs.
    for number in embedded_prs:
        pr_by_number.setdefault(number, {"number": number})

    label_counts: dict[str, int] = {}
    for issue in issues:
        for name in issue["labels"]:
            label_counts[name] = label_counts.get(name, 0) + 1

    candidates = []
    drop_counts: dict[str, int] = {}
    for issue in issues:
        reason = prefilter_reason(issue)
        if reason is None:
            row = dict(issue)
            row["demand_score"] = demand_score(issue)
            candidates.append(row)
        else:
            drop_counts[reason] = drop_counts.get(reason, 0) + 1
    candidates.sort(key=lambda row: (-row["demand_score"], row["number"]))

    return {
        "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "query": QUERY,
        "pulls_query": PULLS_QUERY,
        "issue_count": len(issues),
        "pull_request_count": len(pr_by_number),
        "candidate_count": len(candidates),
        "label_counts": dict(sorted(label_counts.items())),
        "drop_counts": dict(sorted(drop_counts.items())),
        "issues": issues,
        "pull_requests": [pr_by_number[number] for number in sorted(pr_by_number)],
        "candidates": candidates,
    }


def main() -> None:
    print("fetching issues", flush=True)
    issues_and_prs = _gh_pages(QUERY)
    print(f"fetched {len(issues_and_prs)} issue-listing rows", flush=True)
    print("fetching pull requests", flush=True)
    pulls = _gh_pages(PULLS_QUERY)
    print(f"fetched {len(pulls)} pull requests", flush=True)
    snapshot = build_snapshot(issues_and_prs, pulls)
    SNAPSHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
    SNAPSHOT_PATH.write_text(
        json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(
        f"wrote {SNAPSHOT_PATH} issues={snapshot['issue_count']} "
        f"prs={snapshot['pull_request_count']} candidates={snapshot['candidate_count']}",
        flush=True,
    )


if __name__ == "__main__":
    main()
