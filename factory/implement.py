"""S4. Ask for a unified diff and apply it on a clean worktree of the base commit."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

from factory.llm import complete
from factory.spec import ROOT

SPEC_MODEL = "Qwen/Qwen3-Coder-480B-A35B-Instruct"
CLICK = ROOT / "work" / "click"
TASK = ROOT / "tasks" / "click-provide-public-api-for"


def _excerpt(path: Path, start: int, end: int) -> str:
    lines = path.read_text(encoding="utf-8").splitlines()
    body = "\n".join(f"{index + start}|{line}" for index, line in enumerate(lines[start - 1 : end]))
    rel = path.relative_to(CLICK).as_posix()
    return f"<file path=\"{rel}\" lines=\"{start}-{end}\">\n{body}\n</file>"


def _strip_diff(text: str) -> str:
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


def _prompt(instruction: str, extra: str = "") -> str:
    core = CLICK / "src" / "click" / "core.py"
    utils = CLICK / "src" / "click" / "utils.py"
    excerpts = "\n\n".join(
        [
            _excerpt(core, 320, 380),
            _excerpt(core, 553, 610),
            _excerpt(utils, 1, 25),
            _excerpt(utils, 240, 295),
        ]
    )
    return f"""Write a unified diff that implements the requirement document in the Click repo at the paths shown.
Change library source only. Do not modify tests. Do not add docs.
The diff must apply with `git apply` from the repository root. Use paths like src/click/core.py.
Keep every existing behaviour that the requirements do not change. In click.echo, when the context does not override the stream, still call _default_text_stdout() or _default_text_stderr() exactly as today.
Use isinstance(stream, io.TextIOBase) for the TextIO check. StringIO must pass. None means unset, not an error.
Context.scope must keep the positional cleanup argument. Add stdout and stderr as keyword-only.
Set Context.stdout and Context.stderr in Context.__init__, default None.
click.echo should use get_current_context(silent=True) from click.globals. If that context has stdout or stderr set, use it when file is None. err=True selects stderr. An explicit file argument wins.
Return only the diff.

<requirements>
{instruction}
</requirements>

{excerpts}
{extra}
"""


def main() -> None:
    instruction = (TASK / "instruction.md").read_text(encoding="utf-8")
    extra = ""
    patch_path = TASK / "solution" / "solution.patch"
    patch_path.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(3):
        diff = _strip_diff(complete("reference_implementer", SPEC_MODEL, _prompt(instruction, extra), max_tokens=4000))
        patch_path.write_text(diff, encoding="utf-8", newline="\n")
        check = subprocess.run(
            ["git", "apply", "--check", str(patch_path)],
            cwd=CLICK,
            capture_output=True,
            text=True,
        )
        if check.returncode == 0:
            print(f"apply check ok {patch_path}")
            return
        extra = (
            "\nThe previous diff failed `git apply --check`:\n"
            + (check.stderr or check.stdout)[:1500]
            + "\nReply with a corrected unified diff only.\n"
        )
        print(f"attempt {attempt + 1} failed to apply", flush=True)
    raise SystemExit("reference diff did not apply")


if __name__ == "__main__":
    main()
