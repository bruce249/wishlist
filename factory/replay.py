"""Replay from cache/llm with no API keys.

Hand-written task files cannot be rebuilt from the cache. This command
checks the packaged tasks/ tree against results/manifest.json and records
that cache-only bytes do not match. It does not invent a match.
"""

from __future__ import annotations

import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

from factory.manifest import MANIFEST_PATH, build_manifest, read_manifest, write_manifest

ROOT = Path(__file__).resolve().parents[1]
CACHE_DIR = ROOT / "cache" / "llm"
REPORT_PATH = ROOT / "results" / "replay_report.json"
KEY_NAMES = (
    "HF_TOKEN",
    "HUGGING_FACE_HUB_TOKEN",
    "OPENROUTER_API_KEY",
    "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY",
    "GITHUB_TOKEN",
)
SECRET_RE = re.compile(r"(hf_[A-Za-z0-9]{8,}|sk-[A-Za-z0-9]{8,}|Bearer )")

# Reasons are the logged manual fixes. These files are the packaged result of
# the cache plus those edits. The cache does not store the final file bytes.
HAND_WRITTEN = {
    "click-provide-public-api-for": (
        "MANUAL_FIXES.md: instruction.md was edited, solution/solution.patch was "
        "written by hand after generated diffs failed git apply, and a test that "
        "already passed on the base commit was removed."
    ),
    "click-customize-prompt-text": (
        "MANUAL_FIXES.md: instruction.md, tests/test_prompt_builder.py, and "
        "solution/solution.patch were written by hand. No model diff was applied."
    ),
    "click-color-exception-messages": (
        "MANUAL_FIXES.md: instruction.md, tests/test_color_errors.py, and "
        "solution/solution.patch were written by hand from a local git diff."
    ),
    "click-completion-without-space": (
        "MANUAL_FIXES.md: instruction.md, tests, and solution.patch were written "
        "by hand. After v1-valid, S7 applied 2 clarity edits to instruction.md."
    ),
    "click-invoke-parent-options": (
        "MANUAL_FIXES.md: instruction.md, tests, and solution.patch were written "
        "by hand. After v1-valid, S7 applied 4 clarity edits to instruction.md."
    ),
}


def _strip_keys() -> None:
    os.environ["FACTORY_LLM_MODE"] = "replay"
    for name in KEY_NAMES:
        os.environ.pop(name, None)


def _cache_summary() -> tuple[dict, list[str]]:
    problems: list[str] = []
    roles: Counter[str] = Counter()
    parameters: set[str] = set()
    models: set[str] = set()
    secret_files = 0
    if not CACHE_DIR.is_dir():
        problems.append("cache/llm is missing")
        return {
            "files": 0,
            "roles": {},
            "models": [],
            "parameters": [],
            "secret_files": 0,
        }, problems
    paths = sorted(CACHE_DIR.glob("*.json"))
    for path in paths:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            problems.append(f"cache file {path.name} is not JSON: {exc}")
            continue
        if not isinstance(payload, dict) or "content" not in payload:
            problems.append(f"cache file {path.name} has no content field")
            continue
        roles[str(payload.get("role") or "")] += 1
        if payload.get("model"):
            models.add(str(payload["model"]))
        if "parameters" in payload:
            parameters.add(json.dumps(payload["parameters"], sort_keys=True))
        blob = json.dumps(payload)
        if SECRET_RE.search(blob):
            secret_files += 1
    if secret_files:
        problems.append(f"{secret_files} cache files matched a token pattern")
    summary = {
        "files": len(paths),
        "roles": dict(sorted(roles.items())),
        "models": sorted(models),
        "parameters": sorted(parameters),
        "secret_files": secret_files,
    }
    return summary, problems


def _file_notes(rel: str) -> dict:
    parts = rel.split("/")
    task_id = parts[1] if len(parts) > 1 else ""
    if task_id in HAND_WRITTEN:
        reason = HAND_WRITTEN[task_id]
    else:
        reason = (
            "Packaging file produced while building the Harbor task. "
            "cache/llm stores model replies, not this file."
        )
    return {
        "cache_byte_match": False,
        "reason": reason,
    }


def main() -> None:
    _strip_keys()
    cache, problems = _cache_summary()
    current = build_manifest()
    stored = read_manifest()
    created = False
    if stored is None:
        write_manifest(current)
        stored = current
        created = True
    stored_files = stored.get("files") or {}
    current_files = current["files"]
    missing = sorted(set(stored_files) - set(current_files))
    extra = sorted(set(current_files) - set(stored_files))
    changed = sorted(
        rel
        for rel in set(stored_files) & set(current_files)
        if stored_files[rel] != current_files[rel]
    )
    manifest_match = not missing and not extra and not changed
    notes = {}
    for rel in sorted(current_files):
        note = _file_notes(rel)
        note["sha256"] = current_files[rel]
        note["manifest_match"] = stored_files.get(rel) == current_files[rel]
        notes[rel] = note
    report = {
        "api_keys_used": False,
        "cache": cache,
        "cache_byte_match": False,
        "cache_byte_match_reason": (
            "cache/llm does not contain the final task-file bytes. "
            "MANUAL_FIXES.md records the hand-written instruction, test, and patch "
            "files. The committed tasks/ tree is what that cache plus those logged "
            "fixes produced. Replay checks that tree against the manifest and does "
            "not claim a cache-only byte match."
        ),
        "manifest_created": created,
        "manifest_diff": {"changed": changed, "extra": extra, "missing": missing},
        "manifest_matches_tasks": manifest_match,
        "manifest_path": "results/manifest.json",
        "mismatch_count": len(notes),
        "mode": "replay",
        "network_calls": 0,
        "task_files": notes,
    }
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"mode replay")
    print(f"cache files {cache['files']}")
    print(f"cache roles {json.dumps(cache['roles'], sort_keys=True)}")
    print(f"manifest {MANIFEST_PATH.relative_to(ROOT).as_posix()} count {current['count']}")
    print(f"manifest_matches_tasks {manifest_match}")
    print("cache_byte_match false")
    print(report["cache_byte_match_reason"])
    print(f"wrote {REPORT_PATH.relative_to(ROOT).as_posix()}")
    if problems or not manifest_match:
        for item in problems:
            print(f"FAIL {item}", file=sys.stderr)
        if missing:
            print(f"FAIL manifest missing files {missing}", file=sys.stderr)
        if extra:
            print(f"FAIL manifest extra files {extra}", file=sys.stderr)
        if changed:
            print(f"FAIL manifest hash mismatch {changed}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
