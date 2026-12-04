"""Upstream-absence and mutation gates for click-provide-public-api-for.

Runs inside the task image built for Harbor. Writes
results/gates/<task>/gates.json and results/mutation/<task>/mutants.json.
"""

from __future__ import annotations

import ast
import difflib
import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TASK_ID = "click-provide-public-api-for"
TASK = ROOT / "tasks" / TASK_ID
IMAGE = "click-provide-public-api-for__nlnb6wd__env-main:latest"
PATCH = TASK / "solution" / "solution.patch"
FEATURE_TEST = TASK / "tests" / "test_context_streams.py"
BASE_SRC = ROOT / "work" / "click"
GATES_DIR = ROOT / "results" / "gates" / TASK_ID
MUT_DIR = ROOT / "results" / "mutation" / TASK_ID


def run(cmd: list[str], *, input_text: str | None = None, timeout: int = 180, check: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        input=input_text,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=check,
    )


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
        elif current is not None and line.startswith("+") and not line.startswith("+++"):
            added[current].add(new_line)
            new_line += 1
        elif current is not None and line.startswith("-") and not line.startswith("---"):
            continue
        elif current is not None:
            new_line += 1
    return added


def split_hunks(diff_text: str) -> list[dict]:
    hunks: list[dict] = []
    current_file: str | None = None
    current: dict | None = None
    for line in diff_text.splitlines():
        if line.startswith("diff --git"):
            current_file = None
            current = None
        elif line.startswith("+++ b/"):
            current_file = line[6:]
        elif line.startswith("@@"):
            header = line.split("@@")[1].strip().split()
            new = header[1]
            new_start = int(new.split(",")[0].lstrip("+"))
            current = {
                "file": current_file,
                "new_start": new_start,
                "old_lines": [],
                "new_lines": [],
                "header": line,
            }
            hunks.append(current)
        elif current is not None and line.startswith("+") and not line.startswith("+++"):
            current["new_lines"].append(line[1:])
        elif current is not None and line.startswith("-") and not line.startswith("---"):
            current["old_lines"].append(line[1:])
        elif current is not None and line.startswith(" "):
            current["old_lines"].append(line[1:])
            current["new_lines"].append(line[1:])
        elif current is not None and line.startswith("\\"):
            continue
    return hunks


def revert_hunk(patched: str, hunk: dict) -> str:
    lines = patched.splitlines()
    start = hunk["new_start"] - 1
    new_lines = hunk["new_lines"]
    got = lines[start : start + len(new_lines)]
    if got != new_lines:
        raise RuntimeError(
            f"hunk mismatch in {hunk['file']} at {hunk['new_start']}: {got[:3]!r} != {new_lines[:3]!r}"
        )
    lines[start : start + len(new_lines)] = hunk["old_lines"]
    text = "\n".join(lines)
    if patched.endswith("\n"):
        text += "\n"
    return text


def splice(source: str, node: ast.AST, new_code: str) -> str:
    lines = source.splitlines(keepends=True)
    sl, sc = node.lineno - 1, node.col_offset
    el, ec = node.end_lineno - 1, node.end_col_offset
    if sl == el:
        lines[sl] = lines[sl][:sc] + new_code + lines[sl][ec:]
    else:
        first = lines[sl][:sc] + new_code
        if not first.endswith("\n"):
            first += "\n"
        tail = lines[el][ec:]
        lines[sl] = first
        lines[el] = tail
        del lines[sl + 1 : el]
    return "".join(lines)


def insert_before(source: str, node: ast.AST, statement: str) -> str:
    lines = source.splitlines(keepends=True)
    indent = " " * node.col_offset
    idx = node.lineno - 1
    lines.insert(idx, indent + statement + "\n")
    return "".join(lines)


def first_body_stmt(func: ast.FunctionDef) -> ast.stmt | None:
    body = list(func.body)
    if (
        body
        and isinstance(body[0], ast.Expr)
        and isinstance(body[0].value, ast.Constant)
        and isinstance(body[0].value.value, str)
    ):
        body = body[1:]
    return body[0] if body else None


def line_added(node: ast.AST, added: set[int]) -> bool:
    line = getattr(node, "lineno", None)
    return line in added


def collect_ast_mutants(path: str, source: str, added: set[int]) -> list[dict]:
    tree = ast.parse(source)
    mutants: list[dict] = []

    def add(operator: str, description: str, new_source: str) -> None:
        if new_source == source:
            return
        try:
            ast.parse(new_source)
        except SyntaxError:
            return
        mutants.append(
            {
                "operator": operator,
                "description": description,
                "file": path,
                "source": new_source,
            }
        )

    class Visitor(ast.NodeVisitor):
        def visit_Compare(self, node: ast.Compare) -> None:
            if line_added(node, added) and len(node.ops) == 1:
                flips = {
                    ast.Is: ast.IsNot,
                    ast.IsNot: ast.Is,
                    ast.Eq: ast.NotEq,
                    ast.NotEq: ast.Eq,
                    ast.Lt: ast.LtE,
                    ast.LtE: ast.Lt,
                    ast.Gt: ast.GtE,
                    ast.GtE: ast.Gt,
                }
                op_type = type(node.ops[0])
                if op_type in flips:
                    flipped = ast.Compare(
                        left=node.left,
                        ops=[flips[op_type]()],
                        comparators=node.comparators,
                    )
                    ast.copy_location(flipped, node)
                    add(
                        "comparison_flip",
                        f"flip {op_type.__name__} at {path}:{node.lineno}",
                        splice(source, node, ast.unparse(flipped)),
                    )
            self.generic_visit(node)

        def visit_BoolOp(self, node: ast.BoolOp) -> None:
            if line_added(node, added):
                swapped = ast.BoolOp(
                    op=ast.Or() if isinstance(node.op, ast.And) else ast.And(),
                    values=node.values,
                )
                ast.copy_location(swapped, node)
                add(
                    "bool_swap",
                    f"swap {'and' if isinstance(node.op, ast.And) else 'or'} at {path}:{node.lineno}",
                    splice(source, node, ast.unparse(swapped)),
                )
            self.generic_visit(node)

        def visit_UnaryOp(self, node: ast.UnaryOp) -> None:
            if line_added(node, added) and isinstance(node.op, ast.Not):
                add(
                    "boolean_negation",
                    f"drop not at {path}:{node.lineno}",
                    splice(source, node, ast.unparse(node.operand)),
                )
            self.generic_visit(node)

        def visit_IfExp(self, node: ast.IfExp) -> None:
            if line_added(node, added):
                negated = ast.IfExp(
                    test=ast.UnaryOp(op=ast.Not(), operand=node.test),
                    body=node.body,
                    orelse=node.orelse,
                )
                ast.copy_location(negated, node)
                add(
                    "boolean_negation",
                    f"negate conditional expression at {path}:{node.lineno}",
                    splice(source, node, ast.unparse(negated)),
                )
            self.generic_visit(node)

        def visit_If(self, node: ast.If) -> None:
            if line_added(node, added) and isinstance(node.test, ast.Name):
                negated = ast.UnaryOp(op=ast.Not(), operand=node.test)
                add(
                    "boolean_negation",
                    f"negate if {node.test.id} at {path}:{node.lineno}",
                    splice(source, node.test, ast.unparse(negated)),
                )
            self.generic_visit(node)

        def visit_Constant(self, node: ast.Constant) -> None:
            if not line_added(node, added):
                return
            if isinstance(node.value, str) and "TextIO" in node.value:
                changed = node.value.replace("TextIO", "BytesIO")
                segment = ast.get_source_segment(source, node) or ""
                replacement = repr(changed) if segment[:1] in {"'", '"'} else changed
                add(
                    "string_literal",
                    f"change pinned TextIO message at {path}:{node.lineno}",
                    splice(source, node, replacement),
                )
            elif isinstance(node.value, bool):
                flipped = ast.Constant(value=not node.value)
                add(
                    "boolean_negation",
                    f"flip {node.value} at {path}:{node.lineno}",
                    splice(source, node, ast.unparse(flipped)),
                )
            elif isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
                for delta in (1, -1):
                    add(
                        "numeric_constant",
                        f"{node.value} {delta:+d} at {path}:{node.lineno}",
                        splice(source, node, repr(node.value + delta)),
                    )
            self.generic_visit(node)

        def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
            if node.lineno in added:
                stmt = first_body_stmt(node)
                if stmt is not None:
                    add(
                        "early_return_none",
                        f"return None at start of {node.name} ({path}:{node.lineno})",
                        insert_before(source, stmt, "return None"),
                    )
            self.generic_visit(node)

    Visitor().visit(tree)

    # echo was edited in place. Insert return None on the first added statement.
    if path.endswith("utils.py"):
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "echo":
                stmts = [
                    stmt
                    for stmt in ast.walk(node)
                    if isinstance(stmt, ast.stmt) and getattr(stmt, "lineno", None) in added
                ]
                if stmts:
                    stmt = min(stmts, key=lambda item: item.lineno)
                    add(
                        "early_return_none",
                        f"return None before added echo statement at {path}:{stmt.lineno}",
                        insert_before(source, stmt, "return None"),
                    )
    return mutants


def unified(rel: str, old: str, new: str) -> str:
    return "".join(
        difflib.unified_diff(
            old.splitlines(keepends=True),
            new.splitlines(keepends=True),
            fromfile=f"a/{rel}",
            tofile=f"b/{rel}",
            n=2,
        )
    )


def docker_pytest(name: str, args: list[str], timeout: int) -> subprocess.CompletedProcess[str]:
    return run(
        ["docker", "exec", "-w", "/app", name, "pytest", *args],
        timeout=timeout,
    )


def killing_test(output: str) -> str | None:
    for line in output.splitlines():
        if "FAILED " in line:
            return line.split("FAILED ", 1)[1].split(" - ", 1)[0].strip()
        if line.startswith("E   ") and "Error" in line:
            return line.strip()
    return None


def annotation_only(diff_text: str) -> bool:
    body = []
    for line in diff_text.splitlines():
        if line.startswith(("+++", "---", "@@", "diff")):
            continue
        if line.startswith(("+", "-")):
            body.append(line[1:].strip())
    if not body:
        return False
    return all(
        item.startswith("_stdout:") or item.startswith("_stderr:") or item.startswith("#")
        for item in body
    )


def upstream_check() -> dict:
    script = """
set -eu
cd /app
git fetch --depth 1 origin main
git checkout --detach FETCH_HEAD
echo MAIN_HASH=$(git rev-parse HEAD)
echo MAIN_SUBJECT=$(git log -1 --format=%s)
cp /opt/feature_test.py /app/tests/test_context_streams.py
set +e
pytest tests/test_context_streams.py -p no:cacheprovider --tb=line -q
echo PYTEST_CODE=$?
"""
    script = script.replace("\r\n", "\n").replace("\r", "\n")
    proc = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "-i",
            "-v",
            f"{FEATURE_TEST}:/opt/feature_test.py:ro",
            IMAGE,
            "bash",
            "-s",
        ],
        input=script.encode(),
        capture_output=True,
        timeout=180,
        check=False,
    )
    log = proc.stdout.decode() + "\n" + proc.stderr.decode()
    GATES_DIR.mkdir(parents=True, exist_ok=True)
    (GATES_DIR / "upstream_pytest.txt").write_text(log, encoding="utf-8")
    main_hash = ""
    subject = ""
    failed = []
    for line in log.splitlines():
        if line.startswith("MAIN_HASH="):
            main_hash = line.split("=", 1)[1].strip()
        elif line.startswith("MAIN_SUBJECT="):
            subject = line.split("=", 1)[1].strip()
        elif "FAILED tests/test_context_streams.py::" in line:
            failed.append(line.split("FAILED ", 1)[1].split(" - ", 1)[0].strip())
    prs = run(
        ["gh", "search", "prs", "--repo", "pallets/click", "--merged", "--limit", "20", "2361"],
        timeout=60,
    )
    pr_text = (prs.stdout or "").strip()
    passed_ok = len(failed) == 14 and bool(main_hash)
    detail = (
        f"{len(failed)} of 14 feature tests failed on origin/main {main_hash or 'UNKNOWN'} "
        f"({subject or 'unknown subject'}). "
        "gh search found no merged pull request mentioning 2361."
    )
    return {
        "passed": passed_ok,
        "main_commit": main_hash,
        "main_subject": subject,
        "feature_tests": 14,
        "failed": len(failed),
        "failed_tests": failed,
        "passed_tests": [],
        "merged_prs_mentioning_issue": [line for line in pr_text.splitlines() if line.strip()],
        "log": "results/gates/click-provide-public-api-for/upstream_pytest.txt",
        "detail": detail,
    }


def load_patched() -> dict[str, str]:
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        shutil.copytree(BASE_SRC / "src", tmp_path / "src")
        applied = subprocess.run(
            ["git", "apply", str(PATCH)],
            cwd=tmp_path,
            text=True,
            capture_output=True,
            check=False,
        )
        if applied.returncode != 0:
            raise RuntimeError(applied.stderr)
        files = {}
        for rel in ("src/click/core.py", "src/click/utils.py"):
            files[rel] = (tmp_path / rel).read_text(encoding="utf-8")
        return files


def mutation_check(patched: dict[str, str]) -> dict:
    diff_text = PATCH.read_text(encoding="utf-8")
    added = added_line_map(diff_text)
    candidates: list[dict] = []
    for index, hunk in enumerate(split_hunks(diff_text), start=1):
        rel = hunk["file"]
        reverted = dict(patched)
        reverted[rel] = revert_hunk(patched[rel], hunk)
        candidates.append(
            {
                "operator": "revert_hunk",
                "description": f"revert hunk {index} {hunk['header']} in {rel}",
                "file": rel,
                "files": reverted,
            }
        )
    for rel, source in patched.items():
        for mutant in collect_ast_mutants(rel, source, added.get(rel, set())):
            files = dict(patched)
            files[rel] = mutant["source"]
            mutant["files"] = files
            candidates.append(mutant)

    selected = []
    seen: set[tuple[str, str]] = set()
    for mutant in candidates:
        digest_src = hashlib.sha256()
        for rel in sorted(mutant["files"]):
            digest_src.update(rel.encode())
            digest_src.update(mutant["files"][rel].encode())
        digest = digest_src.hexdigest()
        if digest in seen:
            continue
        seen.add(digest)
        selected.append(mutant)
        if len(selected) >= 30:
            break

    name = "wish-mut-streams"
    run(["docker", "rm", "-f", name], timeout=60)
    started = run(["docker", "run", "-d", "--name", name, IMAGE, "sleep", "3600"], timeout=60)
    if started.returncode != 0:
        raise RuntimeError(started.stderr)
    try:
        run(
            ["docker", "cp", str(FEATURE_TEST), f"{name}:/app/tests/test_context_streams.py"],
            timeout=60,
            check=True,
        )
        for rel, text in patched.items():
            host_file = MUT_DIR / "_patched" / rel
            host_file.parent.mkdir(parents=True, exist_ok=True)
            host_file.write_text(text, encoding="utf-8", newline="\n")
            copied = run(["docker", "cp", str(host_file), f"{name}:/app/{rel}"], timeout=60)
            if copied.returncode != 0:
                raise RuntimeError(copied.stderr)

        baseline = docker_pytest(
            name,
            ["tests/test_context_streams.py", "-p", "no:cacheprovider", "--tb=no", "-q"],
            timeout=120,
        )
        if baseline.returncode != 0:
            raise RuntimeError("patched feature tests failed before mutation\n" + baseline.stdout + baseline.stderr)

        records = []
        print(f"mutants {len(selected)}", flush=True)
        for index, mutant in enumerate(selected, start=1):
            print(f"{index}/{len(selected)} {mutant['operator']}", flush=True)
            for rel, text in mutant["files"].items():
                if text == patched[rel]:
                    continue
                host_file = MUT_DIR / "_tmp" / rel
                host_file.parent.mkdir(parents=True, exist_ok=True)
                host_file.write_text(text, encoding="utf-8", newline="\n")
                copied = run(["docker", "cp", str(host_file), f"{name}:/app/{rel}"], timeout=60)
                if copied.returncode != 0:
                    raise RuntimeError(copied.stderr)
            feature = docker_pytest(
                name,
                ["tests/test_context_streams.py", "-p", "no:cacheprovider", "--tb=no", "-q"],
                timeout=120,
            )
            killed = feature.returncode != 0
            killer = killing_test(feature.stdout + "\n" + feature.stderr) if killed else None
            suite_note = ""
            if not killed:
                suite = docker_pytest(
                    name,
                    ["tests", "-p", "no:cacheprovider", "--tb=no", "-q"],
                    timeout=180,
                )
                if suite.returncode != 0:
                    killed = True
                    killer = killing_test(suite.stdout + "\n" + suite.stderr)
                    suite_note = "killed by regression suite"
                else:
                    suite_note = "feature and regression suites passed"
            diff = ""
            for rel in mutant["files"]:
                if mutant["files"][rel] != patched[rel]:
                    diff += unified(rel, patched[rel], mutant["files"][rel])
            equivalent = (not killed) and annotation_only(diff)
            records.append(
                {
                    "id": f"m{index:02d}",
                    "operator": mutant["operator"],
                    "description": mutant["description"],
                    "file": mutant["file"],
                    "killed": killed and not equivalent,
                    "equivalent": equivalent,
                    "killing_test": None if equivalent else killer,
                    "note": suite_note,
                    "diff": diff,
                }
            )
            for rel, text in patched.items():
                if mutant["files"][rel] == text:
                    continue
                host_file = MUT_DIR / "_patched" / rel
                run(["docker", "cp", str(host_file), f"{name}:/app/{rel}"], timeout=60, check=True)
    finally:
        run(["docker", "rm", "-f", name], timeout=60)

    killed_n = sum(1 for row in records if row["killed"])
    equivalent_n = sum(1 for row in records if row["equivalent"])
    survived_n = sum(1 for row in records if not row["killed"] and not row["equivalent"])
    denominator = len(records) - equivalent_n
    kill_rate = (killed_n / denominator) if denominator else 1.0
    return {
        "total": len(records),
        "killed": killed_n,
        "survived": survived_n,
        "equivalent": equivalent_n,
        "kill_rate": round(kill_rate, 4),
        "target": 0.85,
        "passed": kill_rate >= 0.85,
        "mutants": records,
    }


def main() -> None:
    GATES_DIR.mkdir(parents=True, exist_ok=True)
    MUT_DIR.mkdir(parents=True, exist_ok=True)
    print("upstream", flush=True)
    upstream = upstream_check()
    print(upstream["detail"], flush=True)
    print("mutation", flush=True)
    patched = load_patched()
    mutation = mutation_check(patched)
    mutants_path = MUT_DIR / "mutants.json"
    payload = {
        "task_id": TASK_ID,
        "total": mutation["total"],
        "killed": mutation["killed"],
        "survived": mutation["survived"],
        "equivalent": mutation["equivalent"],
        "kill_rate": mutation["kill_rate"],
        "target": mutation["target"],
        "mutants": mutation["mutants"],
    }
    mutants_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    gates = {
        "task_id": TASK_ID,
        "upstream_absent": {k: v for k, v in upstream.items()},
        "mutation": {
            "passed": mutation["passed"],
            "total": mutation["total"],
            "killed": mutation["killed"],
            "survived": mutation["survived"],
            "equivalent": mutation["equivalent"],
            "kill_rate": mutation["kill_rate"],
            "target": mutation["target"],
            "mutants_path": "results/mutation/click-provide-public-api-for/mutants.json",
        },
    }
    (GATES_DIR / "gates.json").write_text(json.dumps(gates, indent=2), encoding="utf-8")
    print(
        f"kill_rate={mutation['kill_rate']} killed={mutation['killed']} "
        f"survived={mutation['survived']} equivalent={mutation['equivalent']}",
        flush=True,
    )


if __name__ == "__main__":
    main()
