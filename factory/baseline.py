"""Check the committed S0 baseline. Does not clone Click or start Docker."""

from __future__ import annotations

import json
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUMMARY_RE = re.compile(r"(\d+) passed")
FAILED_RE = re.compile(r"(?<![A-Za-z])(\d+) failed")


def summary_line(log_text: str) -> str:
    for line in reversed(log_text.splitlines()):
        if "passed" in line and " in " in line:
            return line.strip()
    return ""


def main() -> None:
    log_path = ROOT / "results" / "baseline" / "run.log"
    collected_path = ROOT / "results" / "baseline" / "collected.json"
    config = tomllib.loads((ROOT / "configs" / "click.toml").read_text(encoding="utf-8"))
    problems: list[str] = []
    if not log_path.is_file():
        problems.append("results/baseline/run.log is missing")
        log_text = ""
    else:
        log_text = log_path.read_text(encoding="utf-8", errors="replace")
    if not collected_path.is_file() or collected_path.stat().st_size == 0:
        problems.append("results/baseline/collected.json is missing or empty")
    else:
        json.loads(collected_path.read_text(encoding="utf-8"))
    summary = summary_line(log_text)
    print(f"base_tag {config['base_tag']}")
    print(f"base_commit {config['base_commit']}")
    print(f"python {config['python']}")
    print(f"pytest {config['pytest']}")
    print(summary or "no pytest summary in results/baseline/run.log")
    print(
        "This target checks the committed baseline log. "
        "It does not clone Click and it does not build an image."
    )
    if not summary or not SUMMARY_RE.search(summary):
        problems.append("baseline log has no passed-count summary")
    elif FAILED_RE.search(summary):
        problems.append(f"baseline summary reports failures: {summary}")
    if problems:
        for item in problems:
            print(f"FAIL {item}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
