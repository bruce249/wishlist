"""S7 clarity gate.

Blind implementers see instruction.md, relevant base source, and the existing-suite
summary. They never see hidden tests, solution.patch, or solve.sh. One repair round
uses existing-suite failures only. The analyst then classifies hidden-test failures.
"""

from __future__ import annotations

import ast
import difflib
import json
import re
import subprocess
import textwrap
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path

from factory.gates.stability import (
    BASELINE_PASSED,
    EXPECTED_DESELECTED,
    EXPECTED_SKIPPED,
    EXPECTED_XFAILED,
    TASKS,
    copy_tests,
    docker_exec,
    feature_ids,
    leakage_report,
    parse_pytest,
    run,
    stop_container,
)
from factory.llm import BudgetExceeded, _spent, budget_usd, complete

ROOT = Path(__file__).resolve().parents[1]
CLICK = ROOT / "work" / "click"
TAG_COMMIT = "f6b2fc9b70117eedfd84439ddd4527c081639f19"
TAG_OBJECT = "15f7587636679e7a95699bc31927f4c08c0f9843"
MIN_REMAINING_FOR_TASK = 0.75

# Line ranges are the base commit's relevant functions, not the reference diff.
EXCERPTS: dict[str, list[tuple[str, int, int]]] = {
    "click-provide-public-api-for": [
        ("src/click/core.py", 345, 520),
        ("src/click/core.py", 573, 610),
        ("src/click/utils.py", 240, 379),
        ("src/click/termui.py", 780, 811),
        ("src/click/globals.py", 1, 68),
    ],
    "click-customize-prompt-text": [
        ("src/click/termui.py", 139, 345),
        ("src/click/core.py", 2983, 3060),
        ("src/click/core.py", 3506, 3554),
    ],
    "click-color-exception-messages": [
        ("src/click/exceptions.py", 35, 223),
        ("src/click/core.py", 345, 520),
        ("src/click/core.py", 845, 912),
        ("src/click/core.py", 1330, 1415),
    ],
    "click-completion-without-space": [
        ("src/click/shell_completion.py", 67, 270),
        ("src/click/shell_completion.py", 367, 376),
        ("src/click/shell_completion.py", 443, 559),
        ("src/click/shell_completion.py", 752, 797),
        ("src/click/core.py", 2867, 2890),
        ("src/click/core.py", 2983, 3060),
    ],
    "click-invoke-parent-options": [
        ("src/click/testing.py", 317, 740),
    ],
}


def _git(args: list[str]) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or proc.stdout.strip())
    return proc.stdout.strip()


def require_tag_untouched() -> None:
    peel = _git(["rev-parse", "v1-valid^{commit}"])
    tag = _git(["rev-parse", "v1-valid"])
    if peel != TAG_COMMIT or tag != TAG_OBJECT:
        raise SystemExit(
            f"refusing S7: v1-valid is {tag} -> {peel}, expected {TAG_OBJECT} -> {TAG_COMMIT}"
        )


def load_models() -> dict[str, str]:
    data = tomllib.loads((ROOT / "configs" / "click.toml").read_text(encoding="utf-8"))
    models = data["models"]
    roles = ("blind_a", "blind_b", "blind_c", "analyst")
    found = {role: models[role] for role in roles}
    if any(not value for value in found.values()):
        raise SystemExit("blind and analyst model ids are empty in configs/click.toml")
    families = {value.split("/", 1)[0] for value in (found["blind_a"], found["blind_b"], found["blind_c"])}
    if len(families) < 2:
        raise SystemExit(f"blind implementers must span two families, got {sorted(families)}")
    return found


def remaining() -> float:
    return budget_usd() - _spent()


def excerpt_block(rel: str, start: int, end: int) -> str:
    lines = (CLICK / rel).read_text(encoding="utf-8").splitlines()
    body = "\n".join(f"{index}|{line}" for index, line in enumerate(lines[start - 1 : end], start=start))
    return f'<file path="{rel}" lines="{start}-{end}">\n{body}\n</file>'


def suite_summary() -> str:
    log = (ROOT / "results" / "baseline" / "run.log").read_text(encoding="utf-8")
    for line in log.splitlines():
        if "passed" in line and "skipped" in line:
            return line.strip()
    return "2434 passed, 24 skipped, 31000 deselected, 1 xfailed"


def strip_diff(text: str) -> str:
    cleaned = text.strip()
    if "```" in cleaned:
        match = re.search(r"```(?:diff)?\s*(.*?)```", cleaned, re.DOTALL)
        if match:
            cleaned = match.group(1).strip()
    start = cleaned.find("diff --git")
    if start < 0:
        start = cleaned.find("--- ")
    if start > 0:
        cleaned = cleaned[start:]
    return cleaned.strip() + "\n"


def forbidden_in_prompt(prompt: str) -> str | None:
    for needle in ("solution.patch", "solve.sh", "def test_", "fail_to_pass"):
        if needle in prompt:
            return needle
    return None


def implement_prompt(task_id: str, instruction: str, extra: str = "") -> str:
    excerpts = "\n\n".join(excerpt_block(*item) for item in EXCERPTS[task_id])
    prompt = f"""Implement the requirement document by editing the Click source shown below.
Change library source only. Do not modify tests. Do not add tests. Do not add docs.
Keep every existing behaviour that the requirements do not change.
The existing suite at this commit reports: {suite_summary()}.
That result must stay the same.

Return only replacement blocks. Do not return a unified diff.
Copy OLD from the source exactly and do not include the leading line-number prefix.
Each OLD block must occur once in its file.

PATH: src/click/core.py
OLD:
```
exact existing lines
```
NEW:
```
replacement lines
```

<requirements>
{instruction}
</requirements>

{excerpts}
{extra}
"""
    leaked = forbidden_in_prompt(prompt)
    if leaked:
        raise RuntimeError(f"blind prompt for {task_id} contains {leaked}")
    return prompt


def start_container(name: str, image: str) -> None:
    run(["docker", "rm", "-f", name], timeout=60)
    started = run(["docker", "run", "-d", "--name", name, image, "sleep", "2400"], timeout=90)
    if started.returncode != 0:
        raise RuntimeError(started.stderr or started.stdout)


def reset_container(name: str) -> None:
    checkout = docker_exec(name, ["git", "checkout", "--", "."], timeout=60)
    if checkout.returncode != 0:
        raise RuntimeError(checkout.stderr or checkout.stdout)
    docker_exec(name, ["git", "clean", "-fd", "--", "src/click", "tests"], timeout=60)


def apply_diff(name: str, diff_text: str, host_path: Path) -> tuple[bool, str]:
    host_path.parent.mkdir(parents=True, exist_ok=True)
    host_path.write_bytes(diff_text.replace("\r\n", "\n").encode("utf-8"))
    copied = run(["docker", "cp", str(host_path), f"{name}:/tmp/blind.patch"], timeout=60)
    if copied.returncode != 0:
        return False, copied.stderr or copied.stdout
    checked = docker_exec(name, ["git", "apply", "--check", "/tmp/blind.patch"], timeout=60)
    if checked.returncode != 0:
        return False, (checked.stderr or checked.stdout)[:2000]
    applied = docker_exec(name, ["git", "apply", "/tmp/blind.patch"], timeout=60)
    if applied.returncode != 0:
        return False, (applied.stderr or applied.stdout)[:2000]
    return True, ""


def pytest_text(name: str, args: list[str], timeout: int = 240) -> tuple[int, str]:
    proc = docker_exec(
        name,
        ["pytest", *args, "-p", "no:cacheprovider", "-q", "--tb=line"],
        timeout=timeout,
    )
    return proc.returncode, proc.stdout + "\n" + proc.stderr


def suite_ok(output: str, exit_code: int) -> tuple[bool, str]:
    parsed = parse_pytest(output)
    counts = parsed["counts"]
    problems = []
    if exit_code != 0:
        problems.append(f"exit {exit_code}")
    if counts.get("passed") != BASELINE_PASSED:
        problems.append(f"passed {counts.get('passed')} != {BASELINE_PASSED}")
    if counts.get("failed", 0) or counts.get("error", 0):
        problems.append(f"failures {counts}")
    if counts.get("skipped") != EXPECTED_SKIPPED:
        problems.append(f"skipped {counts.get('skipped')} != {EXPECTED_SKIPPED}")
    if counts.get("xfailed") != EXPECTED_XFAILED:
        problems.append(f"xfailed {counts.get('xfailed')} != {EXPECTED_XFAILED}")
    if counts.get("deselected") != EXPECTED_DESELECTED:
        problems.append(f"deselected {counts.get('deselected')} != {EXPECTED_DESELECTED}")
    detail = parsed["summary"] or output[-1500:]
    return (not problems), "; ".join(problems) + " | " + detail


def failure_excerpt(output: str) -> str:
    lines = [line for line in output.splitlines() if line.startswith("FAILED") or line.startswith("E ")]
    text = "\n".join(lines[:40])
    return text[:4000] or output[-2000:]


def junit_results(name: str, xml_host: Path) -> list[dict]:
    xml_host.parent.mkdir(parents=True, exist_ok=True)
    copied = run(["docker", "cp", f"{name}:/tmp/feature-junit.xml", str(xml_host)], timeout=60)
    if copied.returncode != 0:
        return []
    root = ET.parse(xml_host).getroot()
    rows = []
    for case in root.iter("testcase"):
        classname = case.get("classname") or ""
        name = case.get("name") or ""
        file_part = classname.replace(".", "/")
        if not file_part.endswith(".py"):
            file_part += ".py"
        nodeid = f"{file_part}::{name}" if name else file_part
        failure = case.find("failure")
        error = case.find("error")
        node = failure if failure is not None else error
        message = ""
        if node is not None:
            message = ((node.get("message") or "") + "\n" + (node.text or "")).strip()[:800]
        rows.append({"nodeid": nodeid, "passed": node is None, "message": message})
    return rows


def hidden_results(name: str, test_rel: str, xml_host: Path) -> tuple[list[dict], str]:
    code, output = pytest_text(
        name,
        [test_rel, f"--junitxml=/tmp/feature-junit.xml"],
        timeout=180,
    )
    rows = junit_results(name, xml_host)
    if not rows:
        parsed = parse_pytest(output)
        rows = [
            {"nodeid": node["nodeid"], "passed": False, "message": output[-500:]}
            for node in parsed["nodes"]
        ]
    return rows, output if code else output


def test_function_source(path: Path, nodeid: str) -> str:
    name = nodeid.split("::")[-1]
    tree = ast.parse(path.read_text(encoding="utf-8"))
    lines = path.read_text(encoding="utf-8").splitlines()
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return "\n".join(lines[node.lineno - 1 : node.end_lineno])
    return ""


def ask(role: str, model: str, prompt: str, max_tokens: int) -> str:
    if remaining() < 0.05:
        raise BudgetExceeded(
            f"FACTORY_BUDGET_USD {budget_usd():.2f} reached (spent {_spent():.4f}). Stopping before another model call."
        )
    return complete(role, model, prompt, max_tokens=max_tokens)


def _strip_line_numbers(text: str) -> str:
    lines = []
    for line in text.splitlines():
        match = re.match(r"^\s*\d+\|(.*)$", line)
        lines.append(match.group(1) if match else line)
    return "\n".join(lines)


def parse_replacements(reply: str) -> list[tuple[str, str, str]]:
    pattern = re.compile(
        r"PATH:\s*(\S+)\s*\r?\nOLD:\s*\r?\n```[^\n]*\r?\n(.*?)```\s*\r?\nNEW:\s*\r?\n```[^\n]*\r?\n(.*?)```",
        re.S,
    )
    blocks = []
    for path, old, new in pattern.findall(reply):
        if path.startswith("src/click/") and path.endswith(".py"):
            blocks.append((path, old.strip("\n"), new.strip("\n")))
    return blocks


def replacements_to_diff(reply: str) -> tuple[str, str]:
    blocks = parse_replacements(reply)
    if not blocks:
        return "", "no PATH/OLD/NEW blocks found"
    originals: dict[str, str] = {}
    files: dict[str, str] = {}
    errors: list[str] = []
    for rel, old, new in blocks:
        source_path = CLICK / rel
        if not source_path.is_file():
            errors.append(f"{rel} is not in the repo")
            continue
        if rel not in files:
            text = source_path.read_text(encoding="utf-8")
            originals[rel] = text
            files[rel] = text
        current = files[rel]
        old_text = old if old in current else _strip_line_numbers(old)
        new_text = new if old in current else _strip_line_numbers(new)
        count = current.count(old_text)
        if count != 1:
            errors.append(f"OLD count in {rel} is {count}: {old_text[:80]!r}")
            continue
        files[rel] = current.replace(old_text, new_text, 1)
    if errors:
        return "", "; ".join(errors)
    chunks: list[str] = []
    for rel, updated in files.items():
        if updated == originals[rel]:
            continue
        chunks.extend(
            difflib.unified_diff(
                originals[rel].splitlines(keepends=True),
                updated.splitlines(keepends=True),
                fromfile=f"a/{rel}",
                tofile=f"b/{rel}",
            )
        )
    diff = "".join(chunks)
    if diff and not diff.endswith("\n"):
        diff += "\n"
    if not diff.strip():
        return "", "replacements did not change any file"
    return diff, ""


def requirement_quote(instruction: str, nodeid: str) -> str:
    match = re.search(r"test_r(\d+)_", nodeid)
    if not match:
        return ""
    prefix = f"R{int(match.group(1))}."
    for line in instruction.splitlines():
        if line.startswith(prefix):
            return line.strip()
    return ""


def unapplied_classifications(instruction: str, implementations: list[dict], test_rel: str, task_id: str) -> list[dict]:
    rows = []
    expected = feature_ids(ROOT / "tasks" / task_id / test_rel, test_rel)
    failed_by = [impl["role"] for impl in implementations]
    for nodeid in expected:
        quote = requirement_quote(instruction, nodeid)
        rows.append(
            {
                "test": nodeid,
                "label": "A" if quote and quote in instruction else "unclassified",
                "code": "implementation_error" if quote and quote in instruction else "unclassified",
                "quoted_sentence": quote if quote in instruction else "",
                "quote_in_spec": bool(quote) and quote in instruction,
                "spec_sentence": "",
                "relax_old": "",
                "relax_new": "",
                "detail": "no blind patch applied, so the hidden test never ran",
                "failed_by": failed_by,
                "observed": [
                    {"role": impl["role"], "model": impl["model"], "message": "patch did not apply"}
                    for impl in implementations
                ],
            }
        )
    return rows


def one_implementation(
    task_id: str,
    role: str,
    model: str,
    instruction: str,
    container: str,
    test_rel: str,
    out_dir: Path,
    round_no: int,
) -> dict:
    reset_container(container)
    patch_path = out_dir / f"round{round_no}_{role}.patch"

    def from_model(extra: str) -> tuple[bool, str]:
        reply = ask(role, model, implement_prompt(task_id, instruction, extra), 6000)
        (out_dir / f"round{round_no}_{role}.txt").write_text(reply, encoding="utf-8", newline="\n")
        diff, build_error = replacements_to_diff(reply)
        if not diff:
            return False, build_error
        ok, apply_error = apply_diff(container, diff, patch_path)
        return ok, apply_error or build_error

    applied, error = from_model("")
    apply_repairs = 0
    if not applied and remaining() >= 0.05:
        apply_repairs = 1
        reset_container(container)
        applied, error = from_model(
            "\nThe previous edit did not apply:\n" + error + "\nReply with corrected PATH/OLD/NEW blocks only.\n"
        )
    suite_repair = False
    suite_passed = False
    suite_detail = error
    if applied:
        code, output = pytest_text(container, [], timeout=240)
        suite_passed, suite_detail = suite_ok(output, code)
        if not suite_passed and remaining() >= 0.05:
            suite_repair = True
            reset_container(container)
            applied, error = from_model(
                "\nThe edit applied, but the existing suite failed. "
                "Do not add feature tests. Fix the library code only.\n"
                "Existing-suite failures:\n"
                + failure_excerpt(output)
                + "\nReply with PATH/OLD/NEW blocks only. Include every edit, not only the repair.\n"
            )
            if applied:
                code, output = pytest_text(container, [], timeout=240)
                suite_passed, suite_detail = suite_ok(output, code)
            else:
                suite_detail = "repair edit did not apply: " + error
    hidden: list[dict] = []
    if applied:
        copy_tests(container, ROOT / "tasks" / task_id / test_rel, test_rel)
        hidden, _output = hidden_results(container, test_rel, out_dir / f"round{round_no}_{role}.xml")
    else:
        expected = feature_ids(ROOT / "tasks" / task_id / test_rel, test_rel)
        hidden = [
            {"nodeid": nodeid, "passed": False, "message": "patch did not apply: " + error[:400]}
            for nodeid in expected
        ]
    passed = sum(1 for row in hidden if row["passed"])
    total = len(hidden)
    return {
        "role": role,
        "model": model,
        "family": model.split("/", 1)[0],
        "patch_applied": applied,
        "apply_repairs": apply_repairs,
        "suite_repair": suite_repair,
        "suite_passed": suite_passed,
        "suite_detail": suite_detail[:500],
        "hidden_passed": passed,
        "hidden_total": total,
        "pass_rate": (passed / total) if total else 0.0,
        "tests": hidden,
    }


def classify_failures(
    task_id: str,
    instruction: str,
    test_path: Path,
    implementations: list[dict],
    analyst_model: str,
) -> list[dict]:
    by_test: dict[str, list[dict]] = {}
    for impl in implementations:
        for row in impl["tests"]:
            if row["passed"]:
                continue
            by_test.setdefault(row["nodeid"], []).append(
                {"role": impl["role"], "model": impl["model"], "message": row["message"]}
            )
    if not by_test:
        return []
    items = []
    for nodeid, observed in by_test.items():
        items.append(
            {
                "test": nodeid,
                "requirement": nodeid.split("::")[-1],
                "test_source": test_function_source(test_path, nodeid),
                "observed": observed,
                "reference": "The reference patch passes this hidden test. Do not assume the reference source.",
            }
        )
    classifications: list[dict] = []
    for start in range(0, len(items), 4):
        batch = items[start : start + 4]
        prompt = textwrap.dedent(
            f"""
            You classify hidden-test failures for one Click feature. The spec is the only authority.
            For each test return one object:
            - label "A" implementation_error: the spec states the behaviour and the implementation is wrong. quoted_sentence must be an exact sentence copied from the spec. If you cannot quote one, you must not use A.
            - label "B" spec_gap: the spec does not determine the behaviour the test checks. spec_sentence is one sentence to add. Do not dictate an implementation. Do not name a test file.
            - label "C" over_specified_test: the test checks wording, ordering, or formatting the spec never pinned. Either set spec_sentence to pin that detail, or set relax_old to an exact line from the test source and relax_new to the relaxed line.
            Return JSON only: {{"classifications":[{{"test":"","label":"A","quoted_sentence":"","spec_sentence":"","relax_old":"","relax_new":""}}]}}

            <spec>
            {instruction}
            </spec>

            <failures>
            {json.dumps(batch, ensure_ascii=False)}
            </failures>
            """
        ).strip()
        parsed = None
        last_error = ""
        for _attempt in range(3):
            raw = ask("analyst", analyst_model, prompt, 4000)
            try:
                match = re.search(r"\{.*\}", raw, re.DOTALL)
                parsed = json.loads(match.group(0) if match else raw)
                if "classifications" not in parsed:
                    raise ValueError("missing classifications")
                break
            except (json.JSONDecodeError, ValueError, AttributeError) as exc:
                last_error = str(exc)
                prompt += "\nThe previous reply was not valid JSON. Return the JSON object only.\n"
                parsed = None
        if not parsed:
            for item in batch:
                classifications.append(
                    {
                        "test": item["test"],
                        "label": "unclassified",
                        "code": "unclassified",
                        "quoted_sentence": "",
                        "quote_in_spec": False,
                        "detail": f"analyst JSON failed: {last_error}",
                        "failed_by": [row["role"] for row in item["observed"]],
                    }
                )
            continue
        returned = {row.get("test"): row for row in parsed["classifications"]}
        for item in batch:
            row = returned.get(item["test"]) or {}
            label = str(row.get("label") or "").upper()
            quote = str(row.get("quoted_sentence") or "").strip()
            quote_ok = bool(quote) and quote in instruction
            if label == "A" and not quote_ok:
                label = "B"
                row["downgraded_from"] = "A"
            code = {"A": "implementation_error", "B": "spec_gap", "C": "over_specified_test"}.get(
                label, "unclassified"
            )
            classifications.append(
                {
                    "test": item["test"],
                    "label": label,
                    "code": code,
                    "quoted_sentence": quote if label == "A" and quote_ok else "",
                    "quote_in_spec": quote_ok if label == "A" else False,
                    "spec_sentence": str(row.get("spec_sentence") or "").strip(),
                    "relax_old": str(row.get("relax_old") or ""),
                    "relax_new": str(row.get("relax_new") or ""),
                    "downgraded_from": row.get("downgraded_from", ""),
                    "failed_by": [obs["role"] for obs in item["observed"]],
                    "observed": item["observed"],
                }
            )
    return classifications


def _insert_requirement(instruction: str, sentence: str) -> str:
    marker = "\n## Public interface"
    if marker in instruction:
        return instruction.replace(marker, "\n" + sentence + "\n" + marker, 1)
    return instruction.rstrip() + "\n" + sentence + "\n"


def apply_fixes(task_id: str, classifications: list[dict]) -> dict:
    task_dir = ROOT / "tasks" / task_id
    instruction_path = task_dir / "instruction.md"
    test_path = next((task_dir / "tests").glob("test_*.py"))
    original_instruction = instruction_path.read_text(encoding="utf-8")
    original_test = test_path.read_text(encoding="utf-8")
    instruction = original_instruction
    test_text = original_test
    applied = []
    for row in classifications:
        if row["label"] == "B" and row.get("spec_sentence"):
            sentence = row["spec_sentence"].strip()
            if sentence in instruction or "def test_" in sentence or "solution.patch" in sentence:
                continue
            if not sentence.endswith("."):
                sentence += "."
            instruction = _insert_requirement(instruction, sentence)
            applied.append({"test": row["test"], "kind": "spec_gap", "sentence": sentence})
        elif row["label"] == "C":
            if row.get("spec_sentence"):
                sentence = row["spec_sentence"].strip()
                if sentence and sentence not in instruction and "def test_" not in sentence:
                    if not sentence.endswith("."):
                        sentence += "."
                    instruction = _insert_requirement(instruction, sentence)
                    applied.append({"test": row["test"], "kind": "over_specified_test", "sentence": sentence})
            old = row.get("relax_old") or ""
            new = row.get("relax_new") or ""
            if old and new and test_text.count(old) == 1:
                test_text = test_text.replace(old, new, 1)
                applied.append({"test": row["test"], "kind": "over_specified_test", "relaxed": old})
    if instruction != original_instruction:
        instruction_path.write_text(instruction, encoding="utf-8", newline="\n")
    if test_text != original_test:
        test_path.write_text(test_text, encoding="utf-8", newline="\n")
    spec_diff = _diff_text(original_instruction, instruction, f"tasks/{task_id}/instruction.md")
    test_diff = _diff_text(original_test, test_text, f"tasks/{task_id}/tests/{test_path.name}")
    return {
        "applied": applied,
        "spec_diff": spec_diff,
        "test_diff": test_diff,
        "instruction_changed": instruction != original_instruction,
        "tests_changed": test_text != original_test,
        "original_instruction": original_instruction,
        "original_test": original_test,
        "instruction_path": instruction_path,
        "test_path": test_path,
    }


def _diff_text(old: str, new: str, rel: str) -> str:
    import difflib

    return "".join(
        difflib.unified_diff(
            old.splitlines(keepends=True),
            new.splitlines(keepends=True),
            fromfile=f"a/{rel}",
            tofile=f"b/{rel}",
        )
    )


def log_manual_fix(task_id: str, summary: str) -> None:
    path = ROOT / "MANUAL_FIXES.md"
    line = f"\n2026-12-04: After tag v1-valid, S7 edited tasks/{task_id}. {summary}\n"
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(line)


def rerun_touched_s6(task: dict, fixes: dict) -> list[dict]:
    """Re-run only the S6 gates the edit can change. Do not move v1-valid."""
    reports = []
    task_id = task["task_id"]
    if fixes["instruction_changed"]:
        leakage = leakage_report(task)
        reports.append({"gate": "G7_leakage", "passed": leakage["passed"], "evidence": leakage["evidence"]})
        if not leakage["passed"]:
            fixes["instruction_path"].write_text(fixes["original_instruction"], encoding="utf-8", newline="\n")
            fixes["instruction_changed"] = False
            reports.append({"gate": "G7_leakage", "passed": False, "evidence": "reverted instruction edit"})
    if not fixes["tests_changed"]:
        return reports
    name = f"wl-s6-{task_id[-12:]}"
    start_container(name, task["image"])
    try:
        for repeat in range(1, 4):
            reset_container(name)
            copy_tests(name, fixes["test_path"], task["test_file"])
            code, output = pytest_text(name, [task["test_file"]], timeout=180)
            parsed = parse_pytest(output)
            expected = feature_ids(fixes["test_path"], task["test_file"])
            from factory.gates.stability import fail_is_valid

            ok, detail = fail_is_valid(parsed, code, expected)
            reports.append({"gate": "G2_fail_on_base", "repeat": repeat, "passed": ok, "detail": detail})
            if not ok:
                fixes["test_path"].write_text(fixes["original_test"], encoding="utf-8", newline="\n")
                fixes["tests_changed"] = False
                reports.append({"gate": "G2_fail_on_base", "passed": False, "evidence": "reverted test edit"})
                return reports
        for repeat in range(1, 4):
            reset_container(name)
            patch = ROOT / "tasks" / task_id / "solution" / "solution.patch"
            host = ROOT / "results" / "clarity" / task_id / "_reference.patch"
            ok_apply, err = apply_diff(name, patch.read_text(encoding="utf-8"), host)
            if not ok_apply:
                reports.append({"gate": "G3_pass_with_reference", "passed": False, "detail": err})
                fixes["test_path"].write_text(fixes["original_test"], encoding="utf-8", newline="\n")
                fixes["tests_changed"] = False
                return reports
            copy_tests(name, fixes["test_path"], task["test_file"])
            code, output = pytest_text(name, [], timeout=240)
            passed, detail = suite_ok(output, code)
            # The reference run includes the new feature tests, so the passed count is higher.
            parsed = parse_pytest(output)
            feature_count = len(feature_ids(fixes["test_path"], task["test_file"]))
            g3_ok = (
                code == 0
                and parsed["counts"].get("passed") == BASELINE_PASSED + feature_count
                and not parsed["counts"].get("failed", 0)
            )
            reports.append(
                {
                    "gate": "G3_pass_with_reference",
                    "repeat": repeat,
                    "passed": g3_ok,
                    "detail": detail if not g3_ok else parsed["summary"],
                }
            )
            if not g3_ok:
                fixes["test_path"].write_text(fixes["original_test"], encoding="utf-8", newline="\n")
                fixes["tests_changed"] = False
                reports.append({"gate": "G3_pass_with_reference", "passed": False, "evidence": "reverted test edit"})
                return reports
    finally:
        stop_container(name)
    return reports


def pass_rate(implementations: list[dict]) -> float:
    if not implementations:
        return 0.0
    return sum(item["pass_rate"] for item in implementations) / len(implementations)


def run_task(task: dict, models: dict[str, str], roles: list[str]) -> dict:
    task_id = task["task_id"]
    out_dir = ROOT / "results" / "clarity" / task_id
    out_dir.mkdir(parents=True, exist_ok=True)
    instruction_path = ROOT / "tasks" / task_id / "instruction.md"
    test_path = ROOT / "tasks" / task_id / task["test_file"]
    container = f"wl-s7-{task_id.replace('click-', '')[:20]}"
    record: dict = {
        "task_id": task_id,
        "k": len(roles),
        "models": {role: models[role] for role in roles},
        "analyst": models["analyst"],
        "rounds": [],
        "spec_diffs": "",
        "test_diffs": "",
        "spec_gaps_fixed": 0,
        "over_specified_fixed": 0,
        "s6_rerun": [],
    }
    start_container(container, task["image"])
    try:
        try:
            _run_rounds(task, models, roles, instruction_path, test_path, container, out_dir, record)
        except BudgetExceeded:
            if record["rounds"]:
                record["stopped"] = "budget"
                record["blind_pass_rate_before"] = record["rounds"][0]["blind_pass_rate"]
                record["blind_pass_rate_after"] = record["rounds"][-1]["blind_pass_rate"]
                (out_dir / "clarity.json").write_text(
                    json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n"
                )
            raise
    finally:
        stop_container(container)
    return record


def _run_rounds(task, models, roles, instruction_path, test_path, container, out_dir, record) -> None:
    task_id = task["task_id"]
    try:
        instruction = instruction_path.read_text(encoding="utf-8")
        round1 = []
        for role in roles:
            print(f"{task_id} {role} remaining ${remaining():.4f}", flush=True)
            if remaining() < 0.05:
                raise BudgetExceeded(f"stopping {task_id} before {role}; spent {_spent():.4f}")
            round1.append(
                one_implementation(
                    task_id, role, models[role], instruction, container, task["test_file"], out_dir, 1
                )
            )
        applied_impls = [impl for impl in round1 if impl["patch_applied"]]
        if applied_impls:
            classifications = classify_failures(task_id, instruction, test_path, applied_impls, models["analyst"])
        else:
            classifications = unapplied_classifications(instruction, round1, task["test_file"], task_id)
        before = pass_rate(round1)
        record["rounds"].append(
            {
                "round": 1,
                "implementations": round1,
                "blind_pass_rate": before,
                "classifications": classifications,
            }
        )
        fixes = apply_fixes(task_id, classifications)
        gaps = sum(1 for item in fixes["applied"] if item["kind"] == "spec_gap")
        overs = sum(1 for item in fixes["applied"] if item["kind"] == "over_specified_test")
        if fixes["applied"]:
            record["s6_rerun"] = rerun_touched_s6(task, fixes)
            kept = []
            if fixes["instruction_changed"] or fixes["tests_changed"]:
                kept = fixes["applied"]
                log_manual_fix(
                    task_id,
                    f"Applied {len(kept)} clarity edit(s). Spec gaps {gaps}, over-specified {overs}. Tag v1-valid was not moved.",
                )
            else:
                gaps = 0
                overs = 0
            record["spec_diffs"] = fixes["spec_diff"] if fixes["instruction_changed"] else ""
            record["test_diffs"] = fixes["test_diff"] if fixes["tests_changed"] else ""
            record["spec_gaps_fixed"] = sum(1 for item in kept if item["kind"] == "spec_gap")
            record["over_specified_fixed"] = sum(1 for item in kept if item["kind"] == "over_specified_test")
            if kept and remaining() >= MIN_REMAINING_FOR_TASK:
                instruction = instruction_path.read_text(encoding="utf-8")
                round2 = []
                for role in roles:
                    print(f"{task_id} round2 {role} remaining ${remaining():.4f}", flush=True)
                    if remaining() < 0.05:
                        break
                    round2.append(
                        one_implementation(
                            task_id,
                            role,
                            models[role],
                            instruction,
                            container,
                            task["test_file"],
                            out_dir,
                            2,
                        )
                    )
                if len(round2) >= 2:
                    applied2 = [impl for impl in round2 if impl["patch_applied"]]
                    if applied2:
                        classifications2 = classify_failures(
                            task_id, instruction, test_path, applied2, models["analyst"]
                        )
                    else:
                        classifications2 = unapplied_classifications(
                            instruction, round2, task["test_file"], task_id
                        )
                    record["rounds"].append(
                        {
                            "round": 2,
                            "implementations": round2,
                            "blind_pass_rate": pass_rate(round2),
                            "classifications": classifications2,
                        }
                    )
        record["blind_pass_rate_before"] = before
        record["blind_pass_rate_after"] = record["rounds"][-1]["blind_pass_rate"]
    finally:
        if record["rounds"]:
            record.setdefault("blind_pass_rate_before", record["rounds"][0]["blind_pass_rate"])
            record.setdefault("blind_pass_rate_after", record["rounds"][-1]["blind_pass_rate"])
            (out_dir / "clarity.json").write_text(
                json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n"
            )
    print(
        f"{task_id} before {record.get('blind_pass_rate_before', 0):.3f} "
        f"after {record.get('blind_pass_rate_after', 0):.3f} "
        f"gaps {record['spec_gaps_fixed']} over {record['over_specified_fixed']}",
        flush=True,
    )


def main() -> None:
    require_tag_untouched()
    head = _git(["status", "--porcelain", "--", "work/click"])
    if head:
        raise SystemExit("refusing S7: work/click is dirty in the factory repo index")
    click_status = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=CLICK,
        text=True,
        capture_output=True,
        check=False,
    )
    if click_status.stdout.strip():
        raise SystemExit("refusing S7: work/click has uncommitted changes")
    if _git(["-C", str(CLICK), "rev-parse", "HEAD"]) != "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1":
        raise SystemExit("refusing S7: work/click is not the Click base commit")
    models = load_models()
    roles = ["blind_a", "blind_b", "blind_c"]
    summaries = []
    for task in TASKS:
        if remaining() < MIN_REMAINING_FOR_TASK:
            print(
                f"stopping before {task['task_id']}: remaining ${remaining():.4f} "
                f"is below ${MIN_REMAINING_FOR_TASK:.2f}",
                flush=True,
            )
            break
        use_roles = roles
        if remaining() < 2.0:
            use_roles = roles[:2]
            print(f"{task['task_id']} budget is close, using K=2", flush=True)
        try:
            summaries.append(run_task(task, models, use_roles))
        except BudgetExceeded as exc:
            print(str(exc), flush=True)
            break
    spent = _spent()
    line = (
        f"2026-12-04: S7 clarity after v1-valid {TAG_COMMIT}. "
        f"Tasks recorded: {len(summaries)}. Spent ${spent:.4f} of ${budget_usd():.2f}. "
        + " ".join(
            f"{item['task_id']} before {item['blind_pass_rate_before']:.3f} "
            f"after {item['blind_pass_rate_after']:.3f} "
            f"gaps {item['spec_gaps_fixed']} over {item['over_specified_fixed']}"
            for item in summaries
        )
    )
    with (ROOT / "docs" / "DECISIONS.md").open("a", encoding="utf-8", newline="\n") as handle:
        handle.write("\n" + line + "\n")
    require_tag_untouched()
    click_after = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=CLICK,
        text=True,
        capture_output=True,
        check=False,
    )
    if click_after.stdout.strip():
        raise SystemExit("S7 left work/click dirty")
    print(f"remaining ${budget_usd() - spent:.4f}", flush=True)


if __name__ == "__main__":
    main()
