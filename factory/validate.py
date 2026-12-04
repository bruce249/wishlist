"""Check the recorded G1-G7 and Harbor nop/oracle results. No keys, no Harbor rerun."""

from __future__ import annotations

import json
import re
import sys
import tomllib
from pathlib import Path

from factory.baseline import FAILED_RE, summary_line

ROOT = Path(__file__).resolve().parents[1]
ISSUE_RE = re.compile(r"/issues/(\d+)")


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _issue(source: str) -> str:
    match = ISSUE_RE.search(source or "")
    return match.group(1) if match else ""


def _job_results(task_id: str, agent: str) -> list[dict]:
    base = ROOT / "results" / "harbor" / task_id / agent
    rows = []
    if not base.is_dir():
        return rows
    for path in sorted(base.glob("*/result.json")):
        payload = _load(path)
        evals = payload.get("stats", {}).get("evals", {})
        if not evals:
            rows.append({"path": path.relative_to(ROOT).as_posix(), "reward": "", "n_errors": None})
            continue
        evaluation = next(iter(evals.values()))
        rewards = list((evaluation.get("reward_stats") or {}).get("reward", {}))
        reward = rewards[0] if len(rewards) == 1 else ",".join(rewards)
        rows.append(
            {
                "path": path.relative_to(ROOT).as_posix(),
                "reward": reward,
                "n_errors": evaluation.get("n_errors"),
            }
        )
    return rows


def _toml(path: Path) -> dict:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def main() -> None:
    problems: list[str] = []
    config = _toml(ROOT / "configs" / "click.toml")
    base_commit = config["base_commit"]
    log_path = ROOT / "results" / "baseline" / "run.log"
    summary = summary_line(log_path.read_text(encoding="utf-8", errors="replace")) if log_path.is_file() else ""
    print(f"G1 baseline {summary or 'MISSING'}")
    if not summary or FAILED_RE.search(summary):
        problems.append(f"G1 baseline summary is not a clean pass: {summary!r}")

    variation_path = ROOT / "results" / "variation.json"
    if not variation_path.is_file():
        problems.append("results/variation.json is missing")
        off_diagonal = ["missing"]
    else:
        variation = _load(variation_path)
        off_diagonal = variation.get("off_diagonal_nonzero") or []
        print(f"variation off_diagonal_nonzero {len(off_diagonal)}")
        if off_diagonal:
            problems.append(f"variation off-diagonal cells are non-zero: {off_diagonal}")

    task_dirs = sorted(path for path in (ROOT / "tasks").iterdir() if path.is_dir())
    if len(task_dirs) != 5:
        problems.append(f"expected 5 task directories, found {len(task_dirs)}")

    for task_dir in task_dirs:
        task_id = task_dir.name
        meta = _toml(task_dir / "task.toml").get("metadata") or {}
        if meta.get("base_commit") != base_commit:
            problems.append(f"{task_id} base_commit {meta.get('base_commit')} != config {base_commit}")
        gates_path = ROOT / "results" / "gates" / task_id / "gates.json"
        if not gates_path.is_file():
            problems.append(f"{task_id} gates.json is missing")
            continue
        gates = _load(gates_path)
        stability = gates.get("stability") or {}
        fail_on_base = stability.get("fail_on_base") or {}
        pass_with = stability.get("pass_with_patch") or {}
        checks = {
            "G2 fail_on_base": bool(fail_on_base.get("passed") and fail_on_base.get("identical")),
            "G3 pass_with_reference": bool(pass_with.get("passed") and pass_with.get("identical")),
            "G4 upstream_absent": bool((gates.get("upstream_absent") or {}).get("passed")),
            "G5 mutation": bool((gates.get("mutation") or {}).get("passed")),
            "G6 stability": bool(stability.get("passed")),
            "G7 leakage": bool((gates.get("leakage") or {}).get("passed")),
        }
        kill_rate = (gates.get("mutation") or {}).get("kill_rate")
        target = (gates.get("mutation") or {}).get("target", 0.85)
        print(
            f"{task_id} issue {_issue(str(meta.get('source')))} "
            + " ".join(f"{name}={'pass' if ok else 'FAIL'}" for name, ok in checks.items())
            + f" kill_rate {kill_rate}"
        )
        for name, ok in checks.items():
            if not ok:
                problems.append(f"{task_id} {name} did not pass in the recorded gates")
        if kill_rate is None or float(kill_rate) < float(target):
            problems.append(f"{task_id} kill rate {kill_rate} is below {target}")

        for agent, expected in (("nop", "0.0"), ("oracle", "1.0")):
            rows = _job_results(task_id, agent)
            good = [row for row in rows if row["reward"] == expected and row["n_errors"] == 0]
            print(
                f"  {agent} rewards {', '.join(row['reward'] or '?' for row in rows) or 'none'} "
                f"conforming {len(good)}"
            )
            if len(good) < 2:
                problems.append(
                    f"{task_id} {agent} has {len(good)} recorded {expected} runs; need 2"
                )

        clarity_path = ROOT / "results" / "clarity" / task_id / "clarity.json"
        if not clarity_path.is_file():
            problems.append(f"{task_id} clarity.json is missing")
            continue
        clarity = _load(clarity_path)
        rounds = clarity.get("rounds") or []
        if not rounds:
            problems.append(f"{task_id} clarity report has no rounds")
            continue
        last = rounds[-1]
        for item in last.get("classifications") or []:
            code = item.get("code")
            if code == "spec_gap":
                problems.append(f"{task_id} last clarity round still has spec_gap for {item.get('test')}")
            if code == "implementation_error" and not (item.get("quote_in_spec") and item.get("quoted_sentence")):
                problems.append(
                    f"{task_id} implementation_error lacks a quoted spec sentence: {item.get('test')}"
                )
        print(
            f"  clarity before {clarity.get('blind_pass_rate_before')} "
            f"after {clarity.get('blind_pass_rate_after')} "
            f"gaps {clarity.get('spec_gaps_fixed')}"
        )

    if problems:
        for item in problems:
            print(f"FAIL {item}", file=sys.stderr)
        sys.exit(1)
    print("validate passed on recorded gates and Harbor rewards")


if __name__ == "__main__":
    main()
