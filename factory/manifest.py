"""SHA256 manifest of every file under tasks/."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TASKS = ROOT / "tasks"
MANIFEST_PATH = ROOT / "results" / "manifest.json"
SKIP_PARTS = {"__pycache__", ".pytest_cache"}


def iter_task_files() -> list[Path]:
    files: list[Path] = []
    for path in TASKS.rglob("*"):
        if not path.is_file():
            continue
        if SKIP_PARTS.intersection(path.parts):
            continue
        if path.suffix == ".pyc":
            continue
        files.append(path)
    return sorted(files, key=lambda item: item.relative_to(ROOT).as_posix())


def file_hashes() -> dict[str, str]:
    hashes: dict[str, str] = {}
    for path in iter_task_files():
        rel = path.relative_to(ROOT).as_posix()
        hashes[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashes


def build_manifest() -> dict:
    files = file_hashes()
    return {
        "algorithm": "sha256",
        "count": len(files),
        "files": files,
        "root": "tasks",
    }


def write_manifest(manifest: dict | None = None) -> dict:
    payload = manifest or build_manifest()
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    MANIFEST_PATH.write_text(text, encoding="utf-8", newline="\n")
    return payload


def read_manifest() -> dict | None:
    if not MANIFEST_PATH.exists():
        return None
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
