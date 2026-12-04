"""Hugging Face router client with a record/replay cache and a cost ledger.

The token is read from HF_TOKEN or the local Hugging Face login. It is never
written to the cache, the ledger, or logs.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE_DIR = ROOT / "cache" / "llm"
LEDGER_PATH = ROOT / "results" / "cost_ledger.jsonl"
ROUTER_URL = "https://router.huggingface.co/v1/chat/completions"

_lock = threading.Lock()


class BudgetExceeded(RuntimeError):
    pass


def _token() -> str:
    token = os.environ.get("HF_TOKEN") or os.environ.get("HUGGING_FACE_HUB_TOKEN")
    if token:
        return token
    from huggingface_hub import get_token

    token = get_token()
    if not token:
        raise RuntimeError("No Hugging Face token. Run `hf auth login` or set HF_TOKEN.")
    return token


def budget_usd() -> float:
    raw = os.environ.get("FACTORY_BUDGET_USD", "8")
    return float(raw)


def _spent() -> float:
    if not LEDGER_PATH.exists():
        return 0.0
    total = 0.0
    for line in LEDGER_PATH.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        total += float(row.get("cost") or 0)
    return total


def _cache_key(model: str, role: str, prompt: str, parameters: dict) -> str:
    payload = json.dumps(
        {
            "provider": "huggingface",
            "model": model,
            "role": role,
            "prompt": prompt,
            "parameters": parameters,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def complete(role: str, model: str, prompt: str, max_tokens: int = 900) -> str:
    parameters = {"temperature": 0, "max_tokens": max_tokens}
    key = _cache_key(model, role, prompt, parameters)
    cache_path = CACHE_DIR / f"{key}.json"
    mode = os.environ.get("FACTORY_LLM_MODE", "record")
    if cache_path.exists() and mode != "off":
        cached = json.loads(cache_path.read_text(encoding="utf-8"))
        return cached["content"]
    if mode == "replay":
        raise FileNotFoundError(f"LLM cache miss for role {role}: {cache_path.name}")

    with _lock:
        spent = _spent()
        if spent >= budget_usd():
            raise BudgetExceeded(
                f"FACTORY_BUDGET_USD {budget_usd():.2f} reached "
                f"(spent {spent:.4f}). Stopping before another model call."
            )

    body = json.dumps(
        {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0,
            "max_tokens": max_tokens,
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        ROUTER_URL,
        data=body,
        headers={
            "Authorization": f"Bearer {_token()}",
            "Content-Type": "application/json",
            "User-Agent": "wishlist-factory",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:500]
        raise RuntimeError(f"Hugging Face HTTP {exc.code}: {detail}") from exc

    content = payload["choices"][0]["message"].get("content") or ""
    usage = payload.get("usage") or {}
    cost = float(usage.get("cost") or 0)
    record = {
        "provider": "huggingface",
        "model": payload.get("model") or model,
        "role": role,
        "parameters": parameters,
        "content": content,
        "usage": {
            "prompt_tokens": usage.get("prompt_tokens"),
            "completion_tokens": usage.get("completion_tokens"),
            "cost": cost,
        },
    }
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    LEDGER_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _lock:
        with LEDGER_PATH.open("a", encoding="utf-8") as handle:
            handle.write(
                json.dumps(
                    {
                        "model": record["model"],
                        "role": role,
                        "prompt_tokens": usage.get("prompt_tokens"),
                        "completion_tokens": usage.get("completion_tokens"),
                        "cost": cost,
                    }
                )
                + "\n"
            )
        if _spent() >= budget_usd():
            raise BudgetExceeded(
                f"FACTORY_BUDGET_USD {budget_usd():.2f} reached after this call."
            )
    return content
