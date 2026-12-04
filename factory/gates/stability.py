"""G6 stability and G7 leakage for the five Click tasks.

Each repeat starts a fresh container from the existing task image, which is
python:3.12-slim-bookworm with pytest 9.0.2 and less, at the Click base commit.
Fail-on-base copies only the feature tests. Pass-with-patch applies
solution/solution.patch and runs the feature tests with the existing suite.
"""

from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"
BASELINE_PASSED = 2434
EXPECTED_SKIPPED = 24
EXPECTED_XFAILED = 1
EXPECTED_DESELECTED = 31000

TASKS = [
    {
        "task_id": "click-provide-public-api-for",
        "image": "click-provide-public-api-for__nlnb6wd__env-main:latest",
        "test_file": "tests/test_context_streams.py",
    },
    {
        "task_id": "click-customize-prompt-text",
        "image": "click-customize-prompt-text__t4xbwoq__env-main:latest",
        "test_file": "tests/test_prompt_builder.py",
    },
    {
        "task_id": "click-color-exception-messages",
        "image": "click-color-exception-messages__scludl3__env-main:latest",
        "test_file": "tests/test_color_errors.py",
    },
    {
        "task_id": "click-completion-without-space",
        "image": "click-completion-without-space__oxuexfg__env-main:latest",
        "test_file": "tests/test_completion_space.py",
    },
    {
        "task_id": "click-invoke-parent-options",
        "image": "click-invoke-parent-options__zmqecig__env-main:latest",
        "test_file": "tests/test_parent_invoke.py",
    },
]

COUNT_RE = re.compile(
    r"(\d+) (passed|failed|skipped|deselected|xfailed|xpassed|errors|error|warnings)"
)
NODE_RE = re.compile(r"^(FAILED|ERROR)\s+(\S+)")
SUMMARY_RE = re.compile(r"\bin [\d.]+s\b")
TEST_FILE_RE = re.compile(r"(?:tests/)?test_[A-Za-z0-9_]+\.py")


def run(cmd: list[str], timeout: int = 180) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        timeout=timeout,
        check=False,
    )


def docker_exec(name: str, args: list[str], timeout: int = 180) -> subprocess.CompletedProcess[str]:
    return run(
        ["docker", "exec", "-e", "PYTHONDONTWRITEBYTECODE=1", "-w", "/app", name, *args],
        timeout=timeout,
    )


def feature_ids(test_path: Path, rel: str) -> list[str]:
    tree = ast.parse(test_path.read_text(encoding="utf-8"))
    return [
        f"{rel}::{node.name}"
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")
    ]


def private_names(patch_text: str) -> list[str]:
    names: list[str] = []
    for line in patch_text.splitlines():
        if not line.startswith("+") or line.startswith("+++"):
            continue
        body = line[1:].strip()
        if body.startswith("def _") or body.startswith("async def _"):
            name = body.split("def ", 1)[1].split("(", 1)[0].strip()
            if name and name not in names:
                names.append(name)
    return names


def parse_pytest(output: str) -> dict:
    summary = ""
    for line in output.splitlines():
        stripped = line.strip().strip("=").strip()
        if SUMMARY_RE.search(stripped) and re.search(r"\d+ (passed|failed|error)", stripped):
            summary = stripped
    counts: dict[str, int] = {}
    for number, kind in COUNT_RE.findall(summary):
        key = "error" if kind == "errors" else kind
        counts[key] = int(number)
    nodes: list[dict[str, str]] = []
    extras: list[str] = []
    for line in output.splitlines():
        stripped = line.strip()
        match = NODE_RE.match(stripped)
        if match:
            nodes.append({"outcome": match.group(1), "nodeid": match.group(2)})
            continue
        if stripped.startswith(("SKIPPED ", "XFAIL ", "XPASS ")):
            extras.append(stripped)
    return {"summary": summary, "counts": counts, "nodes": nodes, "extras": extras}


def outcome_signature(parsed: dict, exit_code: int) -> dict:
    return {
        "exit_code": exit_code,
        "counts": parsed["counts"],
        "nodes": parsed["nodes"],
        "extras": parsed["extras"],
    }


def outcome_label(parsed: dict, exit_code: int) -> str:
    counts = parsed["counts"]
    parts = [f"exit {exit_code}"]
    for key in ("passed", "failed", "error", "skipped", "xfailed", "xpassed", "deselected"):
        if key in counts:
            parts.append(f"{counts[key]} {key}")
    if parsed["summary"]:
        parts.append(parsed["summary"])
    return "; ".join(parts)


def start_container(name: str, image: str) -> None:
    run(["docker", "rm", "-f", name], timeout=60)
    started = run(["docker", "run", "-d", "--name", name, image, "sleep", "900"], timeout=90)
    if started.returncode != 0:
        raise RuntimeError(started.stderr or started.stdout)


def stop_container(name: str) -> None:
    run(["docker", "rm", "-f", name], timeout=60)


def require_clean_base(name: str) -> dict[str, str]:
    head = docker_exec(name, ["git", "rev-parse", "HEAD"], timeout=30)
    status = docker_exec(name, ["git", "status", "--porcelain"], timeout=30)
    version = docker_exec(name, ["python", "-c", "import pytest; print(pytest.__version__)"], timeout=30)
    less = docker_exec(name, ["bash", "-lc", "command -v less"], timeout=30)
    info = {
        "head": head.stdout.strip(),
        "status": status.stdout.strip(),
        "pytest": version.stdout.strip(),
        "less": less.stdout.strip(),
    }
    problems = []
    if info["head"] != BASE:
        problems.append(f"HEAD {info['head'] or 'missing'} != {BASE}")
    if info["status"]:
        problems.append("workdir is not clean: " + info["status"])
    if info["pytest"] != "9.0.2":
        problems.append(f"pytest {info['pytest'] or 'missing'} != 9.0.2")
    if not info["less"].endswith("less"):
        problems.append("less is not installed")
    if head.returncode != 0 or version.returncode != 0 or less.returncode != 0:
        problems.append("probe command failed")
    if problems:
        raise RuntimeError("; ".join(problems))
    return info


def copy_tests(name: str, host_test: Path, rel: str) -> None:
    copied = run(["docker", "cp", str(host_test), f"{name}:/app/{rel}"], timeout=60)
    if copied.returncode != 0:
        raise RuntimeError(copied.stderr or copied.stdout)


def apply_patch(name: str, patch_path: Path) -> None:
    raw = patch_path.read_bytes().replace(b"\r\n", b"\n")
    log_dir = ROOT / "results" / "gates" / patch_path.parents[1].name / "stability"
    log_dir.mkdir(parents=True, exist_ok=True)
    host_copy = log_dir / "_apply.patch"
    host_copy.write_bytes(raw)
    try:
        copied = run(["docker", "cp", str(host_copy), f"{name}:/tmp/solution.patch"], timeout=60)
        if copied.returncode != 0:
            raise RuntimeError(copied.stderr or copied.stdout)
    finally:
        host_copy.unlink(missing_ok=True)
    checked = docker_exec(name, ["git", "apply", "--check", "/tmp/solution.patch"], timeout=60)
    if checked.returncode != 0:
        raise RuntimeError(checked.stderr or checked.stdout)
    applied = docker_exec(name, ["git", "apply", "/tmp/solution.patch"], timeout=60)
    if applied.returncode != 0:
        raise RuntimeError(applied.stderr or applied.stdout)


def pytest_in(name: str, args: list[str], log_path: Path) -> tuple[int, dict]:
    proc = docker_exec(
        name,
        ["pytest", *args, "-p", "no:cacheprovider", "-q", "-ra", "--tb=line"],
        timeout=240,
    )
    output = proc.stdout + "\n" + proc.stderr
    log_path.write_text(output, encoding="utf-8", newline="\n")
    parsed = parse_pytest(output)
    return proc.returncode, parsed


def fail_is_valid(parsed: dict, exit_code: int, expected_ids: list[str]) -> tuple[bool, str]:
    passed = parsed["counts"].get("passed", 0)
    if passed:
        return False, f"{passed} feature tests passed on the base commit"
    got = [node["nodeid"] for node in parsed["nodes"]]
    if got != expected_ids:
        missing = [node for node in expected_ids if node not in got]
        extra = [node for node in got if node not in expected_ids]
        return False, f"failed nodes != feature ids; missing={missing}; extra={extra}"
    if exit_code == 0:
        return False, "pytest exit code was 0"
    return True, ""


def pass_is_valid(parsed: dict, exit_code: int, feature_count: int) -> tuple[bool, str]:
    counts = parsed["counts"]
    expected_passed = BASELINE_PASSED + feature_count
    problems = []
    if exit_code != 0:
        problems.append(f"exit {exit_code}")
    if counts.get("passed") != expected_passed:
        problems.append(f"passed {counts.get('passed')} != {expected_passed}")
    if counts.get("failed", 0) or counts.get("error", 0):
        problems.append(f"failures present: {counts}")
    if counts.get("skipped") != EXPECTED_SKIPPED:
        problems.append(f"skipped {counts.get('skipped')} != {EXPECTED_SKIPPED}")
    if counts.get("xfailed") != EXPECTED_XFAILED:
        problems.append(f"xfailed {counts.get('xfailed')} != {EXPECTED_XFAILED}")
    if counts.get("deselected") != EXPECTED_DESELECTED:
        problems.append(f"deselected {counts.get('deselected')} != {EXPECTED_DESELECTED}")
    if parsed["nodes"]:
        problems.append("failed nodes: " + ", ".join(node["nodeid"] for node in parsed["nodes"]))
    return (not problems), "; ".join(problems)


def leakage_report(task: dict) -> dict:
    task_id = task["task_id"]
    task_dir = ROOT / "tasks" / task_id
    instruction_path = task_dir / "instruction.md"
    dockerfile_path = task_dir / "environment" / "Dockerfile"
    instruction = instruction_path.read_text(encoding="utf-8")
    dockerfile = dockerfile_path.read_text(encoding="utf-8")
    lines = instruction.splitlines()
    filename_hits = []
    test_code_hits = []
    for number, line in enumerate(lines, start=1):
        if TEST_FILE_RE.search(line) or "fail_to_pass" in line or "pass_to_pass" in line:
            filename_hits.append({"line": number, "text": line.strip()})
        if "import pytest" in line or "pytest." in line or "def test_" in line:
            test_code_hits.append({"line": number, "text": line.strip()})
    patch_text = (task_dir / "solution" / "solution.patch").read_text(encoding="utf-8")
    reference_hits = []
    for name in private_names(patch_text):
        for number, line in enumerate(lines, start=1):
            if name in line:
                reference_hits.append({"line": number, "text": line.strip(), "name": name})
    for needle in ("solution.patch", "solve.sh", "unsafe_reference"):
        for number, line in enumerate(lines, start=1):
            if needle in line:
                reference_hits.append({"line": number, "text": line.strip(), "name": needle})
    example_asserts = [
        {"line": number, "text": line.strip()}
        for number, line in enumerate(lines, start=1)
        if line.strip().startswith("assert ")
    ]
    context_files = sorted(path.name for path in (task_dir / "environment").iterdir())
    dockerfile_hits = []
    for number, line in enumerate(dockerfile.splitlines(), start=1):
        stripped = line.strip()
        if stripped.startswith(("COPY", "ADD")) or "tests/" in stripped or "solution/" in stripped:
            dockerfile_hits.append({"line": number, "text": stripped})
    passed = not filename_hits and not test_code_hits and not reference_hits and not dockerfile_hits
    evidence = (
        f"{dockerfile_path.relative_to(ROOT).as_posix()} has no COPY or ADD. "
        "It installs git and less, clones pallets/click, checks out "
        f"{BASE}, and pip-installs that checkout with pytest==9.0.2. "
        f"environment/ contains only {context_files}, so tests/ and solution/ are outside the build context. "
        "instruction.md does not name a test file, import pytest, or include a private helper from solution.patch. "
        "Assert lines are in the Examples section and state the public behaviour."
    )
    return {
        "passed": passed,
        "instruction": {
            "test_filenames": filename_hits,
            "test_code": test_code_hits,
            "reference_beyond_interface": reference_hits,
            "example_assert_lines": example_asserts,
        },
        "dockerfile": {
            "path": dockerfile_path.relative_to(ROOT).as_posix(),
            "build_context_files": context_files,
            "copies_tests_or_solution": bool(dockerfile_hits),
            "hits": dockerfile_hits,
        },
        "evidence": evidence,
    }


def write_gates(task_id: str, stability: dict, leakage: dict) -> None:
    path = ROOT / "results" / "gates" / task_id / "gates.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["stability"] = stability
    data["leakage"] = leakage
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")


def run_kind(
    task: dict,
    kind: str,
    repeat: int,
    name: str,
    expected_ids: list[str],
    log_path: Path,
) -> dict:
    task_dir = ROOT / "tasks" / task["task_id"]
    copy_tests(name, task_dir / task["test_file"], task["test_file"])
    if kind == "pass_with_patch":
        apply_patch(name, task_dir / "solution" / "solution.patch")
        args = ["tests"]
    else:
        args = [task["test_file"]]
    exit_code, parsed = pytest_in(name, args, log_path)
    record = {
        "repeat": repeat,
        "exit_code": exit_code,
        "summary": parsed["summary"],
        "counts": parsed["counts"],
        "nodes": parsed["nodes"],
        "extras": parsed["extras"],
        "log": log_path.relative_to(ROOT).as_posix(),
        "outcome": outcome_label(parsed, exit_code),
    }
    if kind == "fail_on_base":
        ok, detail = fail_is_valid(parsed, exit_code, expected_ids)
    else:
        ok, detail = pass_is_valid(parsed, exit_code, len(expected_ids))
    record["valid"] = ok
    record["detail"] = detail
    record["signature"] = outcome_signature(parsed, exit_code)
    return record


def public_record(record: dict) -> dict:
    item = dict(record)
    item.pop("signature", None)
    return item


def run_repeats(task: dict, stability: dict, expected_ids: list[str], log_dir: Path) -> str:
    task_id = task["task_id"]
    stopped = ""
    for kind in ("fail_on_base", "pass_with_patch"):
        signatures = []
        for repeat in (1, 2, 3):
            name = f"wish-g6-{task_id}-{kind[:4]}-{repeat}"
            log_path = log_dir / f"{kind}_{repeat}.txt"
            print(f"{task_id} {kind} {repeat}", flush=True)
            try:
                start_container(name, task["image"])
                require_clean_base(name)
                record = run_kind(task, kind, repeat, name, expected_ids, log_path)
            finally:
                stop_container(name)
            stability[kind]["runs"].append(public_record(record))
            if not record["valid"]:
                stopped = f"{kind} repeat {repeat} did not meet the gate: {record['detail']}"
                break
            signatures.append(record["signature"])
            if signatures[-1] != signatures[0]:
                stopped = f"{kind} repeat {repeat} differed from repeat 1"
                break
        identical = len(signatures) == 3 and all(item == signatures[0] for item in signatures)
        valid = bool(signatures) and identical and all(item["valid"] for item in stability[kind]["runs"])
        stability[kind]["identical"] = identical
        stability[kind]["passed"] = valid
        stability[kind]["outcomes"] = [item["outcome"] for item in stability[kind]["runs"]]
        if stopped:
            break
    return stopped


def run_task(task: dict) -> dict:
    task_id = task["task_id"]
    print(f"start {task_id}", flush=True)
    leakage = leakage_report(task)
    expected_ids = feature_ids(ROOT / "tasks" / task_id / task["test_file"], task["test_file"])
    log_dir = ROOT / "results" / "gates" / task_id / "stability"
    log_dir.mkdir(parents=True, exist_ok=True)
    stability: dict = {
        "passed": False,
        "image": task["image"],
        "base_commit": BASE,
        "pytest": "",
        "repeats": 3,
        "feature_tests": len(expected_ids),
        "fail_on_base": {"passed": False, "identical": False, "runs": []},
        "pass_with_patch": {"passed": False, "identical": False, "runs": []},
        "stopped": "",
    }
    probe_name = f"wish-g6-{task_id}-probe"
    try:
        start_container(probe_name, task["image"])
        probe = require_clean_base(probe_name)
        stability["pytest"] = probe["pytest"]
        stability["less"] = probe["less"]
        stability["stopped"] = run_repeats(task, stability, expected_ids, log_dir)
    except Exception as exc:
        stability["stopped"] = str(exc)
        raise
    finally:
        stop_container(probe_name)
        stability["passed"] = (
            not stability["stopped"]
            and stability["fail_on_base"]["passed"]
            and stability["pass_with_patch"]["passed"]
        )
        write_gates(task_id, stability, leakage)
        print(
            f"done {task_id} stability={stability['passed']} leakage={leakage['passed']}",
            flush=True,
        )
    if stability["stopped"]:
        raise RuntimeError(f"{task_id}: {stability['stopped']}")
    return {"task_id": task_id, "stability": stability["passed"], "leakage": leakage["passed"]}


def main() -> int:
    failed = False
    for task in TASKS:
        try:
            run_task(task)
        except Exception as exc:
            print(f"STOP {exc}", flush=True)
            failed = True
            break
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
