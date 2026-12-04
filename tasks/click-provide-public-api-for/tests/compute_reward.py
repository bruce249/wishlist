"""Apply the hackathon reward formula to a pytest JUnit file."""

from __future__ import annotations

import argparse
import json
import xml.etree.ElementTree as ET
from pathlib import Path


def node_id(classname: str, name: str) -> str:
    parts = classname.split(".")
    if len(parts) == 1:
        path = parts[0] + ".py"
    else:
        path = "/".join(parts[:-1] + [parts[-1] + ".py"])
    return f"{path}::{name}"


def outcomes(junit_path: Path) -> dict[str, str]:
    root = ET.parse(junit_path).getroot()
    found: dict[str, str] = {}
    for case in root.iter("testcase"):
        classname = case.get("classname") or ""
        name = case.get("name") or ""
        if not classname or not name:
            continue
        status = "passed"
        if case.find("failure") is not None or case.find("error") is not None:
            status = "failed"
        elif case.find("skipped") is not None:
            status = "skipped"
        found[node_id(classname, name)] = status
    return found


def reward_for(found: dict[str, str], pass_to_pass: list[str], fail_to_pass: list[str]) -> float:
    for node in pass_to_pass:
        if found.get(node) != "passed":
            return 0.0
    if not fail_to_pass:
        return 0.0
    passed = sum(1 for node in fail_to_pass if found.get(node) == "passed")
    return passed / len(fail_to_pass)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--junit", type=Path, required=True)
    parser.add_argument("--reward", type=Path, required=True)
    parser.add_argument("--pass-to-pass", type=Path, default=Path("/tests/pass_to_pass.json"))
    parser.add_argument("--fail-to-pass", type=Path, default=Path("/tests/fail_to_pass.json"))
    args = parser.parse_args()
    value = 0.0
    summary = {"reward": 0.0, "error": None}
    try:
        found = outcomes(args.junit)
        pass_ids = json.loads(args.pass_to_pass.read_text(encoding="utf-8"))
        fail_ids = json.loads(args.fail_to_pass.read_text(encoding="utf-8"))
        value = reward_for(found, pass_ids, fail_ids)
        summary = {
            "reward": value,
            "pass_to_pass": len(pass_ids),
            "fail_to_pass": len(fail_ids),
            "fail_to_pass_passed": sum(1 for node in fail_ids if found.get(node) == "passed"),
        }
    except Exception as exc:
        summary = {"reward": 0.0, "error": str(exc)}
        value = 0.0
    args.reward.write_text(f"{value:.4f}\n", encoding="utf-8")
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
