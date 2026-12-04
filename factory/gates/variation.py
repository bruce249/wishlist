"""Cross-task variation evidence for the five Click tasks.

Writes results/variation.json. File and function Jaccard are computed from
the reference patches on Click 8.5.1. The cross-task matrix applies task i's
patch in a clean task image and runs task j's feature tests.
"""

from __future__ import annotations

import ast
import json
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPO = ROOT / "work" / "click"
BASE = "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"
IMAGE = "click-provide-public-api-for__nlnb6wd__env-main:latest"

TASKS = [
    "click-provide-public-api-for",
    "click-customize-prompt-text",
    "click-color-exception-messages",
    "click-completion-without-space",
    "click-invoke-parent-options",
]

TEST_FILES = {
    "click-provide-public-api-for": "tests/test_context_streams.py",
    "click-customize-prompt-text": "tests/test_prompt_builder.py",
    "click-color-exception-messages": "tests/test_color_errors.py",
    "click-completion-without-space": "tests/test_completion_space.py",
    "click-invoke-parent-options": "tests/test_parent_invoke.py",
}

# One type per requirement, taken from what that requirement checks.
REQUIREMENTS = {
    "click-provide-public-api-for": {
        "R1": "output",
        "R2": "output",
        "R3": "interaction",
        "R4": "interaction",
        "R5": "validation",
        "R6": "interaction",
        "R7": "interaction",
    },
    "click-customize-prompt-text": {
        "R1": "output",
        "R2": "interaction",
        "R3": "interaction",
        "R4": "interaction",
        "R5": "validation",
        "R6": "interaction",
        "R7": "output",
    },
    "click-color-exception-messages": {
        "R1": "output",
        "R2": "output",
        "R3": "output",
        "R4": "interaction",
        "R5": "interaction",
        "R6": "validation",
    },
    "click-completion-without-space": {
        "R1": "output",
        "R2": "output",
        "R3": "interaction",
        "R4": "interaction",
        "R5": "parsing",
        "R6": "validation",
    },
    "click-invoke-parent-options": {
        "R1": "interaction",
        "R2": "parsing",
        "R3": "interaction",
        "R4": "error",
        "R5": "validation",
        "R6": "error",
    },
}


def run(cmd: list[str], *, timeout: int = 180) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, text=True, capture_output=True, timeout=timeout, check=False)


def lf_bytes(text: str) -> bytes:
    return text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")


def read_patch(task_id: str) -> str:
    path = ROOT / "tasks" / task_id / "solution" / "solution.patch"
    return path.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\r", "\n")


def files_in_patch(diff_text: str) -> list[str]:
    found: list[str] = []
    for line in diff_text.splitlines():
        if line.startswith("+++ b/"):
            rel = line[6:]
            if rel not in found:
                found.append(rel)
    return found


def added_line_map(diff_text: str) -> dict[str, set[int]]:
    current: str | None = None
    new_line = 0
    added: dict[str, set[int]] = {}
    for line in diff_text.splitlines():
        if line.startswith("diff --git"):
            current = None
        elif line.startswith("+++ b/"):
            current = line[6:]
            added.setdefault(current, set())
        elif line.startswith("@@"):
            header = line.split("@@")[1]
            plus = header.strip().split()[1]
            new_line = int(plus.split(",")[0].lstrip("+"))
        elif line.startswith("\\"):
            continue
        elif current is not None and line.startswith("+") and not line.startswith("+++"):
            added[current].add(new_line)
            new_line += 1
        elif current is not None and line.startswith("-") and not line.startswith("---"):
            continue
        elif current is not None:
            new_line += 1
    return added


def apply_patch(patch_text: str) -> dict[str, str]:
    rels = files_in_patch(patch_text)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for rel in rels:
            blob = subprocess.check_output(["git", "-C", str(REPO), "show", f"{BASE}:{rel}"])
            dest = root / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(blob)
        patch_path = root / "solution.patch"
        patch_path.write_bytes(patch_text.encode("utf-8"))
        applied = subprocess.run(
            ["git", "apply", "--whitespace=nowarn", str(patch_path)],
            cwd=root,
            text=True,
            capture_output=True,
            check=False,
        )
        if applied.returncode != 0:
            raise RuntimeError(applied.stderr or applied.stdout)
        return {rel: (root / rel).read_text(encoding="utf-8") for rel in rels}


def functions_touched(source: str, added: set[int]) -> set[str]:
    tree = ast.parse(source)
    ranges: list[tuple[str, int, int]] = []

    class Visitor(ast.NodeVisitor):
        def __init__(self) -> None:
            self.stack: list[str] = []

        def visit_ClassDef(self, node: ast.ClassDef) -> None:
            self.stack.append(node.name)
            self.generic_visit(node)
            self.stack.pop()

        def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
            name = ".".join([*self.stack, node.name])
            ranges.append((name, node.lineno, node.end_lineno or node.lineno))
            self.stack.append(node.name)
            self.generic_visit(node)
            self.stack.pop()

        visit_AsyncFunctionDef = visit_FunctionDef

    Visitor().visit(tree)
    found: set[str] = set()
    for line in added:
        containing = [item for item in ranges if item[1] <= line <= item[2]]
        if not containing:
            continue
        name, start, end = min(containing, key=lambda item: item[2] - item[1])
        found.add(name)
    return found


def jaccard(left: set[str], right: set[str]) -> float:
    union = left | right
    if not union:
        return 0.0
    return len(left & right) / len(union)


def pairwise(sets: dict[str, set[str]]) -> list[dict]:
    rows = []
    names = list(sets)
    for index, left_name in enumerate(names):
        for right_name in names[index + 1 :]:
            left = sets[left_name]
            right = sets[right_name]
            rows.append(
                {
                    "a": left_name,
                    "b": right_name,
                    "jaccard": round(jaccard(left, right), 4),
                    "intersection": sorted(left & right),
                    "a_only": sorted(left - right),
                    "b_only": sorted(right - left),
                }
            )
    return rows


def copy_text(name: str, rel: str, text: str, directory: Path) -> None:
    host = directory / rel
    host.parent.mkdir(parents=True, exist_ok=True)
    host.write_bytes(lf_bytes(text if text.endswith("\n") else text + "\n"))
    copied = run(["docker", "cp", str(host), f"{name}:/app/{rel}"], timeout=60)
    if copied.returncode != 0:
        raise RuntimeError(copied.stderr or copied.stdout)


def cell_score(output: str, returncode: int) -> dict:
    passed = []
    failed = []
    errors = []
    for line in output.splitlines():
        match = re.match(r"^(?:tests/)?(\S+::\S+) (PASSED|FAILED|ERROR)\b", line.strip())
        if not match:
            if line.startswith("ERROR ") and "::" not in line:
                errors.append(line.split("ERROR ", 1)[1].strip())
            continue
        node, status = match.group(1), match.group(2)
        if status == "PASSED":
            passed.append(node)
        elif status == "FAILED":
            failed.append(node)
        else:
            errors.append(node)
    total = len(passed) + len(failed) + len(errors)
    if total == 0 and returncode != 0:
        score = 0.0
    elif total == 0:
        score = 0.0
    else:
        score = len(passed) / total
    return {
        "score": round(score, 4),
        "passed": len(passed),
        "failed": len(failed),
        "errors": len(errors),
        "passed_tests": passed,
        "returncode": returncode,
    }


def cross_task(patched: dict[str, dict[str, str]]) -> list[list[dict]]:
    name = "wish-matrix"
    run(["docker", "rm", "-f", name], timeout=60)
    started = run(["docker", "run", "-d", "--name", name, IMAGE, "sleep", "7200"], timeout=90)
    if started.returncode != 0:
        raise RuntimeError(started.stderr or started.stdout)
    stage = ROOT / "results" / "_matrix_stage"
    matrix: list[list[dict]] = []
    try:
        head = run(["docker", "exec", "-w", "/app", name, "git", "rev-parse", "HEAD"], timeout=60)
        if head.stdout.strip() != BASE:
            raise RuntimeError(f"matrix image HEAD is {head.stdout.strip()}")
        for row_task in TASKS:
            row = []
            reset = run(["docker", "exec", "-w", "/app", name, "git", "checkout", "--", "src"], timeout=60)
            if reset.returncode != 0:
                raise RuntimeError(reset.stderr or reset.stdout)
            for rel, text in patched[row_task].items():
                copy_text(name, rel, text, stage / row_task)
            for col_task in TASKS:
                test_rel = TEST_FILES[col_task]
                for other in TEST_FILES.values():
                    run(["docker", "exec", name, "rm", "-f", f"/app/{other}"], timeout=30)
                host_test = ROOT / "tasks" / col_task / test_rel
                copied = run(["docker", "cp", str(host_test), f"{name}:/app/{test_rel}"], timeout=60)
                if copied.returncode != 0:
                    raise RuntimeError(copied.stderr or copied.stdout)
                print(f"matrix {row_task} x {col_task}", flush=True)
                proc = run(
                    [
                        "docker",
                        "exec",
                        "-e",
                        "PYTHONDONTWRITEBYTECODE=1",
                        "-w",
                        "/app",
                        name,
                        "pytest",
                        test_rel,
                        "-p",
                        "no:cacheprovider",
                        "--tb=line",
                        "-v",
                    ],
                    timeout=180,
                )
                outcome = cell_score(proc.stdout + "\n" + proc.stderr, proc.returncode)
                outcome["patch"] = row_task
                outcome["tests"] = col_task
                row.append(outcome)
            matrix.append(row)
    finally:
        run(["docker", "rm", "-f", name], timeout=60)
    return matrix


def requirement_mix() -> dict:
    counts = {"parsing": 0, "validation": 0, "output": 0, "interaction": 0, "error": 0}
    for mapping in REQUIREMENTS.values():
        for kind in mapping.values():
            counts[kind] += 1
    return {"by_task": REQUIREMENTS, "counts": counts}


def main() -> None:
    file_sets: dict[str, set[str]] = {}
    function_sets: dict[str, set[str]] = {}
    patched: dict[str, dict[str, str]] = {}
    for task_id in TASKS:
        patch = read_patch(task_id)
        files = files_in_patch(patch)
        file_sets[task_id] = set(files)
        added = added_line_map(patch)
        sources = apply_patch(patch)
        patched[task_id] = sources
        names: set[str] = set()
        for rel, source in sources.items():
            for function in functions_touched(source, added.get(rel, set())):
                names.add(f"{rel}:{function}")
        function_sets[task_id] = names
        print(f"{task_id} files={sorted(files)} functions={sorted(names)}", flush=True)

    file_rows = pairwise(file_sets)
    function_rows = pairwise(function_sets)
    matrix = cross_task(patched)
    nonzero = []
    scores = []
    for row in matrix:
        scores.append([cell["score"] for cell in row])
        for cell in row:
            if cell["patch"] != cell["tests"] and cell["score"] != 0.0:
                nonzero.append(
                    {
                        "patch": cell["patch"],
                        "tests": cell["tests"],
                        "score": cell["score"],
                        "passed_tests": cell["passed_tests"],
                    }
                )
    payload = {
        "base_commit": BASE,
        "image": IMAGE,
        "tasks": TASKS,
        "file_jaccard": file_rows,
        "function_jaccard": function_rows,
        "file_overlap_above_0_3": [row for row in file_rows if row["jaccard"] > 0.3],
        "function_overlap_above_0_3": [row for row in function_rows if row["jaccard"] > 0.3],
        "requirement_mix": requirement_mix(),
        "cross_task_matrix": {
            "rows": TASKS,
            "columns": TASKS,
            "scores": scores,
            "cells": [
                {
                    "patch": cell["patch"],
                    "tests": cell["tests"],
                    "score": cell["score"],
                    "passed": cell["passed"],
                    "failed": cell["failed"],
                    "errors": cell["errors"],
                    "passed_tests": cell["passed_tests"],
                }
                for row in matrix
                for cell in row
            ],
        },
        "off_diagonal_nonzero": nonzero,
        "targets": {
            "file_jaccard_below": 0.3,
            "function_jaccard_below": 0.3,
            "off_diagonal_score": 0.0,
        },
    }
    out = ROOT / "results" / "variation.json"
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {out}", flush=True)
    print(f"file overlaps above 0.3: {len(payload['file_overlap_above_0_3'])}", flush=True)
    print(f"function overlaps above 0.3: {len(payload['function_overlap_above_0_3'])}", flush=True)
    print(f"off-diagonal nonzero: {len(nonzero)}", flush=True)
    if nonzero:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
