"""Mutation testing, and upstream absence for the prompt task.

Runs inside the Harbor task image. Writes
results/mutation/<task_id>/mutants.json and updates
results/gates/<task_id>/gates.json.
"""

from __future__ import annotations

import ast
import difflib
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPO = ROOT / "work" / "click"
BASE = "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"
MAIN = "08b803cf32ceb2ae6a772c62d5da42757a897d44"

TASKS = {
    "click-customize-prompt-text": {
        "image": "click-customize-prompt-text__t4xbwoq__env-main:latest",
        "test_file": "tests/test_prompt_builder.py",
        "issue": "2875",
        "upstream": True,
        "pins": [
            ("prompt_builder must return a string", "prompt_builder must return a str"),
        ],
    },
    "click-color-exception-messages": {
        "image": "click-color-exception-messages__scludl3__env-main:latest",
        "test_file": "tests/test_color_errors.py",
        "issue": "944",
        "upstream": False,
        "pins": [
            ("color_errors must be a boolean", "color_errors must be a bool"),
            ('fg="red"', 'fg="blue"'),
            ('prefix = _("Error:")', 'prefix = _("Err:")'),
        ],
    },
    "click-completion-without-space": {
        "image": "click-completion-without-space__oxuexfg__env-main:latest",
        "test_file": "tests/test_completion_space.py",
        "issue": "1431",
        "upstream": False,
        "pins": [
            ("add_space must be a boolean", "add_space must be a bool"),
            ("complete_add_space must be a boolean", "complete_add_space must be a bool"),
            ("compopt -o nospace", "compopt -o spaces"),
            ("${type#nospace:}", "${type#space:}"),
            ("compadd -S ''", "compadd -S ' '"),
            ('string match -q "nospace:*"', 'string match -q "space:*"'),
            ("StartsWith('nospace:')", "StartsWith('space:')"),
            ("Substring(8)", "Substring(7)"),
            ("nospace:", "space:"),
        ],
    },
    "click-invoke-parent-options": {
        "image": "click-invoke-parent-options__zmqecig__env-main:latest",
        "test_file": "tests/test_parent_invoke.py",
        "issue": "831",
        "upstream": False,
        "pins": [
            (
                "parent is required when parent_args is set",
                "parent is optional when parent_args is set",
            ),
            ("parent must be a Group", "parent must be a Command"),
            ("is not a command on", "is not registered on"),
        ],
    },
}


def run(cmd: list[str], *, input_text: str | None = None, timeout: int = 180) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        input=input_text,
        text=True,
        capture_output=True,
        timeout=timeout,
        check=False,
    )


def lf(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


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
            f"hunk mismatch in {hunk['file']} at {hunk['new_start']}: {got[:2]!r} != {new_lines[:2]!r}"
        )
    lines[start : start + len(new_lines)] = hunk["old_lines"]
    text = "\n".join(lines)
    if patched.endswith("\n"):
        text += "\n"
    return text


def splice(source: str, node: ast.AST, new_code: str) -> str:
    lines = source.splitlines(keepends=True)
    start_line, start_col = node.lineno - 1, node.col_offset
    end_line, end_col = node.end_lineno - 1, node.end_col_offset
    if start_line == end_line:
        lines[start_line] = lines[start_line][:start_col] + new_code + lines[start_line][end_col:]
    else:
        first = lines[start_line][:start_col] + new_code
        if not first.endswith("\n"):
            first += "\n"
        tail = lines[end_line][end_col:]
        lines[start_line] = first
        lines[end_line] = tail
        del lines[start_line + 1 : end_line]
    return "".join(lines)


def insert_before(source: str, node: ast.AST, statement: str) -> str:
    lines = source.splitlines(keepends=True)
    indent = " " * node.col_offset
    lines.insert(node.lineno - 1, indent + statement + "\n")
    return "".join(lines)


def line_added(node: ast.AST, added: set[int]) -> bool:
    return getattr(node, "lineno", None) in added


def load_patched(patch_text: str) -> dict[str, str]:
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
        return {rel: lf((root / rel).read_text(encoding="utf-8")) for rel in rels}


def collect_ast_mutants(path: str, source: str, added: set[int], pins: list[tuple[str, str]]) -> list[dict]:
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

        def visit_If(self, node: ast.If) -> None:
            if line_added(node, added) and isinstance(node.test, (ast.Name, ast.Attribute)):
                negated = ast.UnaryOp(op=ast.Not(), operand=node.test)
                add(
                    "boolean_negation",
                    f"negate if-test at {path}:{node.lineno}",
                    splice(source, node.test, ast.unparse(negated)),
                )
            self.generic_visit(node)

        def visit_Constant(self, node: ast.Constant) -> None:
            if not line_added(node, added):
                return
            if isinstance(node.value, bool):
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
            if node.lineno in added or any(
                getattr(stmt, "lineno", None) in added for stmt in ast.walk(node) if isinstance(stmt, ast.stmt)
            ):
                added_stmts = [
                    stmt
                    for stmt in ast.walk(node)
                    if isinstance(stmt, ast.stmt)
                    and getattr(stmt, "lineno", None) in added
                    and stmt is not node
                    and not _docstring_expr(stmt)
                ]
                if added_stmts:
                    stmt = min(added_stmts, key=lambda item: item.lineno)
                    add(
                        "early_return_none",
                        f"return None before added statement in {node.name} ({path}:{stmt.lineno})",
                        insert_before(source, stmt, "return None"),
                    )
            self.generic_visit(node)

        visit_AsyncFunctionDef = visit_FunctionDef

    Visitor().visit(tree)

    lines = source.splitlines(keepends=True)
    for pin, replacement in pins:
        changed = False
        out: list[str] = []
        for index, line in enumerate(lines, start=1):
            if index in added and pin in line:
                out.append(line.replace(pin, replacement))
                changed = True
            else:
                out.append(line)
        if changed:
            add(
                "string_literal",
                f"change pinned {pin!r} in {path}",
                "".join(out),
            )
    return mutants


def _docstring_expr(stmt: ast.stmt) -> bool:
    return (
        isinstance(stmt, ast.Expr)
        and isinstance(stmt.value, ast.Constant)
        and isinstance(stmt.value.value, str)
    )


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


def _strip_non_executable(tree: ast.AST) -> ast.AST:
    class Cleaner(ast.NodeTransformer):
        def visit_Module(self, node: ast.Module) -> ast.AST:
            self.generic_visit(node)
            node.body = _drop_doc_and_bare(node.body)
            return node

        def visit_ClassDef(self, node: ast.ClassDef) -> ast.AST:
            self.generic_visit(node)
            node.body = _drop_doc_and_bare(node.body)
            return node

        def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.AST:
            self.generic_visit(node)
            node.body = _drop_doc_and_bare(node.body)
            return node

        visit_AsyncFunctionDef = visit_FunctionDef

    return Cleaner().visit(tree)


def _drop_doc_and_bare(body: list[ast.stmt]) -> list[ast.stmt]:
    kept: list[ast.stmt] = []
    for index, stmt in enumerate(body):
        if index == 0 and _docstring_expr(stmt):
            continue
        if isinstance(stmt, ast.AnnAssign) and stmt.value is None:
            continue
        kept.append(stmt)
    return kept or [ast.Pass()]


def executable_same(old: str, new: str) -> bool:
    try:
        left = ast.dump(_strip_non_executable(ast.parse(old)), include_attributes=False)
        right = ast.dump(_strip_non_executable(ast.parse(new)), include_attributes=False)
    except SyntaxError:
        return False
    return left == right


def killing_test(output: str) -> str | None:
    for line in output.splitlines():
        if "FAILED " in line:
            return line.split("FAILED ", 1)[1].split(" - ", 1)[0].strip()
        if line.startswith("ERROR ") and "::" in line:
            return line.split("ERROR ", 1)[1].split(" - ", 1)[0].strip()
    for line in output.splitlines():
        if line.startswith("ERROR "):
            return line.split("ERROR ", 1)[1].split(" - ", 1)[0].strip()
    return None


def docker_pytest(name: str, args: list[str], timeout: int) -> subprocess.CompletedProcess[str]:
    return run(
        [
            "docker",
            "exec",
            "-e",
            "PYTHONDONTWRITEBYTECODE=1",
            "-w",
            "/app",
            name,
            "pytest",
            *args,
        ],
        timeout=timeout,
    )


def copy_text(name: str, rel: str, text: str, directory: Path) -> None:
    host = directory / rel
    host.parent.mkdir(parents=True, exist_ok=True)
    host.write_text(text, encoding="utf-8", newline="\n")
    copied = run(["docker", "cp", str(host), f"{name}:/app/{rel}"], timeout=60)
    if copied.returncode != 0:
        raise RuntimeError(copied.stderr or copied.stdout)


def feature_count(test_path: Path) -> int:
    tree = ast.parse(test_path.read_text(encoding="utf-8"))
    return sum(isinstance(node, ast.FunctionDef) and node.name.startswith("test_") for node in tree.body)


def upstream_check(task_id: str, cfg: dict, container: str) -> dict:
    test_path = ROOT / "tasks" / task_id / cfg["test_file"]
    expected = feature_count(test_path)
    script = f"""
set -eu
cd /app
if ! git cat-file -t {MAIN} >/dev/null 2>&1; then
  git fetch --depth 1 origin {MAIN}
fi
git checkout --detach {MAIN}
echo MAIN_HASH=$(git rev-parse HEAD)
echo MAIN_SUBJECT=$(git log -1 --format=%s)
cp /opt/feature_test.py /app/{cfg["test_file"]}
set +e
pytest {cfg["test_file"]} -p no:cacheprovider --tb=line -q
echo PYTEST_CODE=$?
"""
    script = lf(script)
    proc = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "-i",
            "-v",
            f"{test_path}:/opt/feature_test.py:ro",
            cfg["image"],
            "bash",
            "-s",
        ],
        input=script.encode(),
        capture_output=True,
        timeout=300,
        check=False,
    )
    log = proc.stdout.decode(errors="replace") + "\n" + proc.stderr.decode(errors="replace")
    gates_dir = ROOT / "results" / "gates" / task_id
    gates_dir.mkdir(parents=True, exist_ok=True)
    log_path = gates_dir / "upstream_pytest.txt"
    log_path.write_text(log, encoding="utf-8", newline="\n")
    main_hash = ""
    subject = ""
    failed: list[str] = []
    summary_has_passes = False
    for line in log.splitlines():
        if line.startswith("MAIN_HASH="):
            main_hash = line.split("=", 1)[1].strip()
        elif line.startswith("MAIN_SUBJECT="):
            subject = line.split("=", 1)[1].strip()
        elif "FAILED " in line and cfg["test_file"] in line:
            failed.append(line.split("FAILED ", 1)[1].split(" - ", 1)[0].strip())
        elif line[:1].isdigit() and " passed" in line:
            summary_has_passes = True
    failed = list(dict.fromkeys(failed))
    prs = run(
        ["gh", "search", "prs", "--repo", "pallets/click", "--merged", "--limit", "20", cfg["issue"]],
        timeout=60,
    )
    pr_lines = [line for line in (prs.stdout or "").splitlines() if line.strip()]
    passed_ok = len(failed) == expected and main_hash == MAIN and not summary_has_passes
    detail = (
        f"{len(failed)} of {expected} feature tests failed on {main_hash or 'UNKNOWN'} "
        f"({subject or 'unknown subject'})."
    )
    if pr_lines:
        detail += " gh search returned: " + " | ".join(pr_lines)
    else:
        detail += f" gh search found no merged pull request mentioning {cfg['issue']}."
    if prs.returncode != 0:
        detail += " gh search error: " + (prs.stderr or "").strip()
    return {
        "passed": passed_ok,
        "main_commit": main_hash,
        "main_subject": subject,
        "feature_tests": expected,
        "failed": len(failed),
        "failed_tests": failed,
        "passed_tests": [],
        "merged_prs_mentioning_issue": pr_lines,
        "log": f"results/gates/{task_id}/upstream_pytest.txt",
        "detail": detail,
        "container_note": container,
    }


def mutation_check(task_id: str, cfg: dict, patched: dict[str, str], patch_text: str) -> dict:
    added = added_line_map(patch_text)
    candidates: list[dict] = []
    for index, hunk in enumerate(split_hunks(patch_text), start=1):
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
        for mutant in collect_ast_mutants(rel, source, added.get(rel, set()), cfg["pins"]):
            files = dict(patched)
            files[rel] = mutant["source"]
            mutant["files"] = files
            candidates.append(mutant)

    selected = []
    seen: set[str] = set()
    for mutant in candidates:
        digest = hashlib.sha256()
        for rel in sorted(mutant["files"]):
            digest.update(rel.encode())
            digest.update(mutant["files"][rel].encode())
        key = digest.hexdigest()
        if key in seen:
            continue
        seen.add(key)
        selected.append(mutant)
        if len(selected) >= 30:
            break

    name = "wish-mut-" + task_id.replace("click-", "")[:24]
    mut_dir = ROOT / "results" / "mutation" / task_id
    mut_dir.mkdir(parents=True, exist_ok=True)
    run(["docker", "rm", "-f", name], timeout=60)
    started = run(["docker", "run", "-d", "--name", name, cfg["image"], "sleep", "7200"], timeout=90)
    if started.returncode != 0:
        raise RuntimeError(started.stderr or started.stdout)
    test_path = ROOT / "tasks" / task_id / cfg["test_file"]
    try:
        head = run(["docker", "exec", "-w", "/app", name, "git", "rev-parse", "HEAD"], timeout=60)
        if head.stdout.strip() != BASE:
            raise RuntimeError(f"{name} HEAD is {head.stdout.strip()}, expected {BASE}")
        copied = run(
            ["docker", "cp", str(test_path), f"{name}:/app/{cfg['test_file']}"],
            timeout=60,
        )
        if copied.returncode != 0:
            raise RuntimeError(copied.stderr or copied.stdout)
        staged = mut_dir / "_patched"
        for rel, text in patched.items():
            copy_text(name, rel, text, staged)

        baseline = docker_pytest(
            name,
            [cfg["test_file"], "-p", "no:cacheprovider", "--tb=line", "-q"],
            timeout=180,
        )
        if baseline.returncode != 0:
            raise RuntimeError(
                "patched feature tests failed before mutation\n" + baseline.stdout + baseline.stderr
            )

        records = []
        print(f"{task_id} mutants {len(selected)}", flush=True)
        for index, mutant in enumerate(selected, start=1):
            print(f"{task_id} {index}/{len(selected)} {mutant['operator']}", flush=True)
            changed_rels = [rel for rel in mutant["files"] if mutant["files"][rel] != patched[rel]]
            for rel in changed_rels:
                copy_text(name, rel, mutant["files"][rel], mut_dir / "_tmp")
            feature = docker_pytest(
                name,
                [cfg["test_file"], "-p", "no:cacheprovider", "--tb=line", "-q"],
                timeout=180,
            )
            killed = feature.returncode != 0
            output = feature.stdout + "\n" + feature.stderr
            killer = killing_test(output) if killed else None
            note = ""
            same = False
            if not killed:
                diff_preview = ""
                for rel in changed_rels:
                    diff_preview += mutant["files"][rel]
                same = all(executable_same(patched[rel], mutant["files"][rel]) for rel in changed_rels)
                if same:
                    note = "feature tests passed; executable statements match the patched file"
                else:
                    try:
                        suite = docker_pytest(
                            name,
                            ["tests", "-p", "no:cacheprovider", "--tb=line", "-q"],
                            timeout=420,
                        )
                    except subprocess.TimeoutExpired:
                        suite = None
                    if suite is None:
                        note = "TIMEOUT running the regression suite"
                    elif suite.returncode != 0:
                        killed = True
                        killer = killing_test(suite.stdout + "\n" + suite.stderr)
                        note = "killed by regression suite"
                    else:
                        note = "feature and regression suites passed"
            diff = ""
            for rel in changed_rels:
                diff += unified(rel, patched[rel], mutant["files"][rel])
            equivalent = (not killed) and same
            justification = ""
            if equivalent:
                changed_lines = [
                    line
                    for line in diff.splitlines()
                    if line.startswith(("+", "-")) and not line.startswith(("+++", "---"))
                ]
                preview = " ".join(item.strip() for item in changed_lines[:6])
                justification = (
                    "Equivalent: the mutant only removes or rewrites docstrings or "
                    "annotation-only assignments. Those lines are not executed. "
                    "Feature tests passed, and the AST of executable statements matches "
                    f"the patched file. Changed lines: {preview}"
                )
                note = justification
            records.append(
                {
                    "id": f"m{index:02d}",
                    "operator": mutant["operator"],
                    "description": mutant["description"],
                    "file": mutant["file"],
                    "killed": killed and not equivalent,
                    "equivalent": equivalent,
                    "killing_test": None if equivalent else killer,
                    "note": note,
                    "diff": diff,
                    **({"equivalent_justification": justification} if equivalent else {}),
                }
            )
            for rel in changed_rels:
                copy_text(name, rel, patched[rel], staged)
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


def write_gates(task_id: str, mutation: dict, upstream: dict | None) -> None:
    gates_path = ROOT / "results" / "gates" / task_id / "gates.json"
    gates_path.parent.mkdir(parents=True, exist_ok=True)
    if gates_path.exists():
        gates = json.loads(gates_path.read_text(encoding="utf-8"))
    else:
        gates = {"task_id": task_id}
    if upstream is not None:
        gates["upstream_absent"] = {key: value for key, value in upstream.items() if key != "container_note"}
    gates["mutation"] = {
        "passed": mutation["passed"],
        "total": mutation["total"],
        "killed": mutation["killed"],
        "survived": mutation["survived"],
        "equivalent": mutation["equivalent"],
        "kill_rate": mutation["kill_rate"],
        "target": mutation["target"],
        "mutants_path": f"results/mutation/{task_id}/mutants.json",
    }
    gates_path.write_text(json.dumps(gates, indent=2) + "\n", encoding="utf-8", newline="\n")


def main(argv: list[str]) -> int:
    requested = argv[1:] or list(TASKS)
    unknown = [item for item in requested if item not in TASKS]
    if unknown:
        raise SystemExit(f"unknown task: {unknown}")
    exit_code = 0
    for task_id in requested:
        cfg = TASKS[task_id]
        print(f"start {task_id}", flush=True)
        patch_path = ROOT / "tasks" / task_id / "solution" / "solution.patch"
        patch_text = lf(patch_path.read_text(encoding="utf-8"))
        patched = load_patched(patch_text)
        upstream = None
        if cfg["upstream"]:
            print(f"{task_id} upstream", flush=True)
            upstream = upstream_check(task_id, cfg, cfg["image"])
            print(upstream["detail"], flush=True)
            if not upstream["passed"]:
                exit_code = 2
        print(f"{task_id} mutation", flush=True)
        mutation = mutation_check(task_id, cfg, patched, patch_text)
        mut_dir = ROOT / "results" / "mutation" / task_id
        payload = {
            "task_id": task_id,
            "total": mutation["total"],
            "killed": mutation["killed"],
            "survived": mutation["survived"],
            "equivalent": mutation["equivalent"],
            "kill_rate": mutation["kill_rate"],
            "target": mutation["target"],
            "mutants": mutation["mutants"],
        }
        (mut_dir / "mutants.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n")
        write_gates(task_id, mutation, upstream)
        print(
            f"{task_id} kill_rate={mutation['kill_rate']} killed={mutation['killed']} "
            f"survived={mutation['survived']} equivalent={mutation['equivalent']} total={mutation['total']}",
            flush=True,
        )
        if not mutation["passed"]:
            exit_code = 2
    return exit_code


if __name__ == "__main__":
    sys.exit(main(sys.argv))
