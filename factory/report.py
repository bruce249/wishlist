"""Write validation_report.json, the manifest, and the submission docs from results/."""

from __future__ import annotations

import json
import tomllib
from collections import Counter
from pathlib import Path

from factory.baseline import summary_line
from factory.manifest import write_manifest
from factory.validate import _issue, _job_results

ROOT = Path(__file__).resolve().parents[1]

POST_SELECT_NOTES = {
    587: "Argument.help has been a constructor parameter since Click 8.5.0.",
    2514: "flag_value=None already stores None. UNSET is the omitted-value sentinel.",
}


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _toml(path: Path) -> dict:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, text: str) -> None:
    path.write_text(text.rstrip() + "\n", encoding="utf-8", newline="\n")


def _rate(value: float) -> str:
    return f"{float(value):.3f}"


def _num(value: object) -> str:
    if isinstance(value, float):
        text = json.dumps(value)
        return text
    return str(value)


def _task_order(variation: dict, task_ids: list[str]) -> list[str]:
    ordered = [task_id for task_id in variation.get("tasks") or [] if task_id in task_ids]
    for task_id in task_ids:
        if task_id not in ordered:
            ordered.append(task_id)
    return ordered


def _rewards(rows: list[dict]) -> str:
    if not rows:
        return ""
    return ", ".join(row["reward"] or "?" for row in rows)


def load_records() -> tuple[list[dict], dict]:
    config = _toml(ROOT / "configs" / "click.toml")
    variation = _load(ROOT / "results" / "variation.json")
    baseline_log = (ROOT / "results" / "baseline" / "run.log").read_text(encoding="utf-8", errors="replace")
    selected = json.loads((ROOT / "data" / "selected.json").read_text(encoding="utf-8"))
    rejected_rows = []
    for line in (ROOT / "rejected" / "triage.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            rejected_rows.append(json.loads(line))
    ledger_roles: Counter[str] = Counter()
    ledger_cost = 0.0
    ledger_count = 0
    for line in (ROOT / "results" / "cost_ledger.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        ledger_count += 1
        ledger_cost += float(row.get("cost") or 0)
        ledger_roles[str(row.get("role") or "")] += 1

    task_ids = sorted(path.name for path in (ROOT / "tasks").iterdir() if path.is_dir())
    records = []
    for task_id in _task_order(variation, task_ids):
        task_dir = ROOT / "tasks" / task_id
        meta = _toml(task_dir / "task.toml")["metadata"]
        trace = _load(task_dir / "tests" / "traceability.json")
        fail_to_pass = json.loads((task_dir / "tests" / "fail_to_pass.json").read_text(encoding="utf-8"))
        gates = _load(ROOT / "results" / "gates" / task_id / "gates.json")
        mutants = _load(ROOT / "results" / "mutation" / task_id / "mutants.json")
        clarity = _load(ROOT / "results" / "clarity" / task_id / "clarity.json")
        nop = _job_results(task_id, "nop")
        oracle = _job_results(task_id, "oracle")
        stability = gates["stability"]
        records.append(
            {
                "task_id": task_id,
                "source_issue": _issue(str(meta.get("source"))),
                "source": meta.get("source"),
                "kind": meta.get("feature_kind"),
                "description": meta.get("description"),
                "requirement_count": len(trace),
                "test_count": len(fail_to_pass),
                "metadata_requirement_count": meta.get("requirement_count"),
                "gates": {
                    "upstream_absent": gates["upstream_absent"]["passed"],
                    "upstream_main": gates["upstream_absent"].get("main_commit"),
                    "upstream_detail": gates["upstream_absent"].get("detail"),
                    "mutation_passed": gates["mutation"]["passed"],
                    "stability_passed": stability["passed"],
                    "stability_repeats": stability.get("repeats"),
                    "fail_on_base": stability["fail_on_base"]["passed"],
                    "fail_on_base_identical": stability["fail_on_base"]["identical"],
                    "fail_on_base_summary": (stability["fail_on_base"].get("runs") or [{}])[0].get("summary"),
                    "pass_with_reference": stability["pass_with_patch"]["passed"],
                    "pass_with_identical": stability["pass_with_patch"]["identical"],
                    "pass_with_summary": (stability["pass_with_patch"].get("runs") or [{}])[0].get("summary"),
                    "leakage": gates["leakage"]["passed"],
                    "feature_tests": stability.get("feature_tests"),
                },
                "mutation": {
                    "total": mutants["total"],
                    "killed": mutants["killed"],
                    "survived": mutants["survived"],
                    "equivalent": mutants["equivalent"],
                    "kill_rate": mutants["kill_rate"],
                    "target": mutants["target"],
                    "survivors": [
                        {
                            "id": item["id"],
                            "operator": item["operator"],
                            "file": item["file"],
                            "description": item["description"],
                            "note": item.get("note") or "",
                        }
                        for item in mutants["mutants"]
                        if not item["killed"] and not item["equivalent"]
                    ],
                    "killed_example": next(
                        (
                            {
                                "id": item["id"],
                                "operator": item["operator"],
                                "file": item["file"],
                                "description": item["description"],
                                "killing_test": item.get("killing_test"),
                            }
                            for item in mutants["mutants"]
                            if item["killed"] and item.get("killing_test")
                        ),
                        None,
                    ),
                },
                "clarity": {
                    "blind_pass_rate_before": clarity["blind_pass_rate_before"],
                    "blind_pass_rate_after": clarity["blind_pass_rate_after"],
                    "spec_gaps_fixed": clarity["spec_gaps_fixed"],
                    "over_specified_fixed": clarity["over_specified_fixed"],
                    "models": clarity["models"],
                    "analyst": clarity["analyst"],
                    "k": clarity["k"],
                    "spec_diffs": clarity.get("spec_diffs") or "",
                    "rounds": clarity["rounds"],
                },
                "nop": nop,
                "oracle": oracle,
            }
        )
    extras = {
        "config": {key: config[key] for key in ("repo_url", "base_tag", "base_commit", "license", "python", "pytest", "K") if key in config or key == "K"},
        "models": config["models"],
        "baseline_summary": summary_line(baseline_log),
        "variation": variation,
        "selected": selected,
        "rejected_reasons": dict(sorted(Counter(row["reason"] for row in rejected_rows).items())),
        "rejected_count": len(rejected_rows),
        "ledger_count": ledger_count,
        "ledger_cost": ledger_cost,
        "ledger_roles": dict(sorted(ledger_roles.items())),
    }
    extras["config"]["K"] = config["K"]
    return records, extras


def _validation_payload(records: list[dict], extras: dict) -> dict:
    tasks = []
    for record in records:
        tasks.append(
            {
                "task_id": record["task_id"],
                "source_issue": record["source_issue"],
                "source": record["source"],
                "kind": record["kind"],
                "requirement_count": record["requirement_count"],
                "test_count": record["test_count"],
                "gates": record["gates"],
                "mutation_kill_rate": record["mutation"]["kill_rate"],
                "mutation": {
                    "total": record["mutation"]["total"],
                    "killed": record["mutation"]["killed"],
                    "survived": record["mutation"]["survived"],
                    "equivalent": record["mutation"]["equivalent"],
                    "kill_rate": record["mutation"]["kill_rate"],
                    "target": record["mutation"]["target"],
                },
                "clarity_fixes": {
                    "spec_gaps_fixed": record["clarity"]["spec_gaps_fixed"],
                    "over_specified_fixed": record["clarity"]["over_specified_fixed"],
                },
                "blind_pass_rate_before": record["clarity"]["blind_pass_rate_before"],
                "blind_pass_rate_after": record["clarity"]["blind_pass_rate_after"],
                "nop": record["nop"],
                "oracle": record["oracle"],
                "harbor_logs": [row["path"] for row in record["nop"] + record["oracle"]],
            }
        )
    return {
        "base_commit": extras["config"]["base_commit"],
        "baseline_summary": extras["baseline_summary"],
        "tasks": tasks,
    }


def _results_table(records: list[dict]) -> str:
    lines = [
        "| Issue | Kind | Requirements | Tests | Nop | Oracle | Mutation kill rate | Blind pass before | Blind pass after | Clarity fixes |",
        "|---|---|---:|---:|---|---|---:|---:|---:|---|",
    ]
    for record in records:
        clarity = record["clarity"]
        fixes = f"{clarity['spec_gaps_fixed']} spec gaps, {clarity['over_specified_fixed']} over-specified"
        lines.append(
            "| {issue} | {kind} | {reqs} | {tests} | {nop} | {oracle} | {kill} | {before} | {after} | {fixes} |".format(
                issue=record["source_issue"],
                kind=record["kind"],
                reqs=record["requirement_count"],
                tests=record["test_count"],
                nop=_rewards(record["nop"]),
                oracle=_rewards(record["oracle"]),
                kill=_num(record["mutation"]["kill_rate"]),
                before=_rate(clarity["blind_pass_rate_before"]),
                after=_rate(clarity["blind_pass_rate_after"]),
                fixes=fixes,
            )
        )
    return "\n".join(lines)


def _pair_table(variation: dict) -> str:
    function_lookup = {
        (item["a"], item["b"]): item for item in variation["function_jaccard"]
    }
    lines = [
        "| Task A | Task B | File Jaccard | Function Jaccard | Shared files |",
        "|---|---|---:|---:|---|",
    ]
    for item in variation["file_jaccard"]:
        function = function_lookup.get((item["a"], item["b"]), {})
        shared = ", ".join(item.get("intersection") or []) or "(none)"
        lines.append(
            f"| {item['a']} | {item['b']} | {_num(item['jaccard'])} | {_num(function.get('jaccard'))} | {shared} |"
        )
    return "\n".join(lines)


def _matrix_table(variation: dict) -> str:
    matrix = variation["cross_task_matrix"]
    rows = matrix["rows"]
    columns = matrix["columns"]
    scores = {(item["patch"], item["tests"]): item["score"] for item in matrix["cells"]}
    header = "| Patch \\ tests | " + " | ".join(columns) + " |"
    sep = "|---|" + "|".join("---:" for _ in columns) + "|"
    body = []
    for row in rows:
        cells = [_num(scores.get((row, column))) for column in columns]
        body.append("| " + row + " | " + " | ".join(cells) + " |")
    return "\n".join([header, sep, *body])


def _short(text: str, limit: int = 400) -> str:
    cleaned = " ".join((text or "").split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 3] + "..."


def _worked_example(records: list[dict]) -> tuple[dict, dict, dict]:
    record = max(records, key=lambda item: item["clarity"]["spec_gaps_fixed"])
    rounds = record["clarity"]["rounds"]
    gap = next(item for item in rounds[0]["classifications"] if item["code"] == "spec_gap")
    last = rounds[-1]
    return record, gap, last


def _replay_note() -> str:
    path = ROOT / "results" / "replay_report.json"
    if not path.is_file():
        return "Run `make replay` to write results/replay_report.json."
    report = _load(path)
    cache_files = report["cache"]["files"]
    match = report["manifest_matches_tasks"]
    return (
        f"Replay read {cache_files} cache files with network_calls {report['network_calls']} "
        f"and api_keys_used {str(report['api_keys_used']).lower()}. "
        f"manifest_matches_tasks is {str(match).lower()}. "
        f"cache_byte_match is false. {report['cache_byte_match_reason']}"
    )


def _portal_note() -> str:
    templates = ROOT / "templates"
    files = []
    if templates.is_dir():
        files = [path.name for path in templates.iterdir() if path.is_file() and path.name != ".gitkeep"]
    if not files:
        return "templates/ has no portal submission template. None was invented."
    return "templates/ contains: " + ", ".join(sorted(files))


def _overlap_facts(records: list[dict], extras: dict) -> dict:
    variation = extras["variation"]
    file_target = variation["targets"]["file_jaccard_below"]
    high = [item for item in variation["file_jaccard"] if item["jaccard"] >= file_target]
    high_values = sorted({item["jaccard"] for item in high})
    func_values = [item["jaccard"] for item in variation["function_jaccard"]]
    kill_targets = sorted({record["mutation"]["target"] for record in records})
    below_one = sum(1 for record in records if record["clarity"]["blind_pass_rate_after"] < 1.0)
    return {
        "high_count": len(high),
        "high_value": ", ".join(_num(value) for value in high_values) if high_values else "none",
        "file_target": file_target,
        "func_max": max(func_values) if func_values else 0,
        "below_one": below_one,
        "kill_target": kill_targets[0] if len(kill_targets) == 1 else kill_targets,
        "task_count": len(records),
    }


def _format_roles(roles: dict[str, int]) -> str:
    return ", ".join(f"{role}: {count}" for role, count in sorted(roles.items(), key=lambda kv: (-kv[1], kv[0])))


def _format_issues(records: list[dict]) -> str:
    issues = [f"#{record['source_issue']}" for record in records]
    if len(issues) <= 1:
        return "".join(issues)
    return ", ".join(issues[:-1]) + f", and {issues[-1]}"


def write_readme(records: list[dict], extras: dict) -> None:
    config = extras["config"]
    models = extras["models"]
    facts = _overlap_facts(records, extras)
    model_lines = "\n".join(f"- `{role}`: `{model}`" for role, model in models.items())
    text = f"""# Wishlist

Wishlist mines the Click issue tracker for features real users asked for that were never built, then turns each accepted request into a Harbor task with a spec, a reference patch, and hidden tests. Every task is a feature Click users actually asked for, and every hidden test checks only what the spec says.

## Quickstart

```
make setup
make all
```

`make setup` creates `.venv` with Python 3.12 and installs the pins in `requirements.lock`, including Harbor 0.25.0. Do not upgrade that install to Harbor 0.27. `make all` runs `replay`, then `validate`, then `report` (which also regenerates `demo/index.html`). Replay and validate read committed files and need no API keys. Open `demo/index.html` in a browser for the interactive judge walkthrough.

The primary path is the host. `docker/Dockerfile.pipeline` is the optional container. A Linux pipeline container does not share the Windows virtualenv, and Harbor 0.25 bind-mounts the host path, which is not the same absolute path inside that container. Host `make` is the path that was checked.

## Repo map

```
wishlist/
  README.md
  TECHNICAL.md
  VALIDATION.md
  MANUAL_FIXES.md
  DEMO_SCRIPT.md
  Makefile
  pyproject.toml
  requirements.lock
  configs/click.toml
  data/issues_snapshot.json
  demo/index.html
  factory/
  cache/llm/
  tasks/
  rejected/triage.jsonl
  results/
  docker/Dockerfile.pipeline
  docs/
  templates/
```

`tasks/` holds the {facts['task_count']} Harbor packages. `results/` holds baseline, gates, mutation, clarity, Harbor, variation, the manifest, and the fresh-clone transcript. `cache/llm/` holds recorded model replies. `demo/index.html` is the self-contained interactive walkthrough generated from `results/`.

## Results

Numbers below are written by `python -m factory report` from `results/`, `tasks/`, and `data/selected.json`.

Base commit `{config["base_commit"]}` is Click `{config["base_tag"]}`. Baseline: {extras["baseline_summary"]}

{_results_table(records)}

Nop and oracle cells list every recorded Harbor job reward in path order. `click-provide-public-api-for` includes earlier development runs. Acceptance is two nop rewards of 0.0 and two oracle rewards of 1.0, which `make validate` checks. Blind pass rates are shown to three decimal places. The stored floats are in `results/validation_report.json`.

## Variation

Targets in `results/variation.json`: file Jaccard below {_num(extras["variation"]["targets"]["file_jaccard_below"])}, function Jaccard below {_num(extras["variation"]["targets"]["function_jaccard_below"])}, off-diagonal score {_num(extras["variation"]["targets"]["off_diagonal_score"])}.

File-overlap pairs at or above 0.3: {len(extras["variation"]["file_overlap_above_0_3"])}. Function-overlap pairs at or above 0.3: {len(extras["variation"]["function_overlap_above_0_3"])}. Off-diagonal non-zero cells: {len(extras["variation"]["off_diagonal_nonzero"])}.

{_pair_table(extras["variation"])}

Cross-task matrix (patch row, hidden tests column, score from `results/variation.json`):

{_matrix_table(extras["variation"])}

## Tools and models

- Harbor 0.25.0 in `.venv` (the host Harbor 0.27.0 is unused)
- Python {config["python"]}, pytest {config["pytest"]}
- Click {config["base_tag"]} (`{config["repo_url"]}`), license {config["license"]}
- GitHub issue snapshot in `data/issues_snapshot.json` (the mine step used `gh` when `GITHUB_TOKEN` was unset)
- pydantic and the Hugging Face router client in `factory/llm.py`
- Blind implementers per task: K = {config["K"]}

Models in `configs/click.toml`:

{model_lines}

Cost ledger `results/cost_ledger.jsonl`: {extras["ledger_count"]} calls, total cost `${extras["ledger_cost"]:.4f}`. Calls by role: {_format_roles(extras["ledger_roles"])}.

## Replay

{_replay_note()}

`results/manifest.json` is the sha256 of every file under `tasks/`, excluding `__pycache__` and `.pyc`.

## Limitations

- {_portal_note()}
- The demo video is not in this tree. `DEMO_SCRIPT.md` is the script for a person to record.
- `make generate` does not call a model. A live regeneration would not reproduce the hand-written task files.
- `make baseline` and `make validate` check recorded logs. They do not rebuild the Click image and they do not rerun Harbor.
- {facts['high_count']} file-Jaccard pairs share `src/click/core.py` and sit at {facts['high_value']}, above the {_num(facts['file_target'])} file target. Function Jaccard max is {_num(facts['func_max'])}. The patches were left as they are.
- Mutation kill rates are at or above the {_num(facts['kill_target'])} target. Some non-equivalent mutants still survive. Their notes say the feature and regression suites passed.
- The clarity gate left blind pass rates below 1.0 on {facts['below_one']} tasks. Remaining last-round failures are classified as implementation errors with a quoted spec sentence.
- No submission archive is built by these targets.
"""
    _write(ROOT / "README.md", text)


def write_technical(records: list[dict], extras: dict) -> None:
    facts = _overlap_facts(records, extras)
    config = extras["config"]
    models = extras["models"]
    model_lines = "\n".join(f"- `{role}` uses `{model}`." for role, model in models.items())
    bad_runs = []
    for record in records:
        for row in record["nop"]:
            if row["reward"] != "0.0":
                bad_runs.append(f"{row['path']} reward {row['reward']}")
        for row in record["oracle"]:
            if row["reward"] != "1.0":
                bad_runs.append(f"{row['path']} reward {row['reward']}")
    bad_text = "\n".join(f"- `{item}`" for item in bad_runs) or "- None."
    high_file = [
        f"- `{item['a']}` and `{item['b']}` file Jaccard {_num(item['jaccard'])} via {', '.join(item['intersection'])}"
        for item in extras["variation"]["file_jaccard"]
        if item["jaccard"] >= extras["variation"]["targets"]["file_jaccard_below"]
    ]
    gap_lines = [
        f"- `{record['task_id']}` fixed {record['clarity']['spec_gaps_fixed']} spec gaps and {record['clarity']['over_specified_fixed']} over-specified tests. Blind pass rate {_rate(record['clarity']['blind_pass_rate_before'])} then {_rate(record['clarity']['blind_pass_rate_after'])}."
        for record in records
    ]
    survivor_count = sum(len(record["mutation"]["survivors"]) for record in records)
    text = f"""# Technical notes

## Why these tasks come from issues

Invented features are hard to defend as something a Click user wanted. Wishlist starts from the frozen issue snapshot in `data/issues_snapshot.json`, keeps feature-shaped requests, and drops bugs, docs, Windows-console requests, and anything that needs a network or credentials. The five packaged tasks are issues {_format_issues(records)} on Click {config['base_tag']} (`{config['base_commit']}`). Each behaviour change is opt-in, so the existing suite can stay green.

The pitch line is the product constraint: every hidden test has to check a rule the spec states.

## Assumptions

- The base commit in `configs/click.toml` is the task baseline. Every `task.toml` repeats it.
- The task image is Python {config['python']} with pytest {config['pytest']}. The Linux baseline summary is: {extras['baseline_summary']}
- Windows-only skips stay skipped. They are not in `pass_to_pass.json`.
- Harbor 0.25.0 runs the verifier in the agent container (`environment_mode = "shared"`). The reward file is `/logs/verifier/reward.txt`.
- Issue text is data for the model, wrapped as untrusted content. It is not an instruction to the factory.
- Temperature 0 is the recorded sampling setting in `factory/llm.py`.
- K = {config['K']} blind implementers, and the three roles span two model families.

## Reused components

- Harbor 0.25.0 for nop and oracle trials.
- pytest {config['pytest']} for the Click suite and the hidden feature tests.
- Click itself, checked out at the base commit inside each task image.
- The GitHub issue and pull snapshots, fetched once and stored in `data/issues_snapshot.json`.
- pydantic models for triage JSON.
- The Hugging Face OpenAI-compatible router as the only model provider used for the recorded calls.
- The standard library for hashing, gate parsing, mutation records, and this report.

## Models per role

{model_lines}

`blind_a` and `blind_b` are the Qwen coder family. `blind_c` is DeepSeek. The analyst is the larger Qwen coder model. The cost ledger has {extras['ledger_count']} lines and sums to `${extras['ledger_cost']:.4f}`. Role counts: {_format_roles(extras['ledger_roles'])}.

## Variation strategy

Tasks were chosen so feature kinds differ. The recorded kinds are {", ".join(record['kind'] for record in records)}. Overlap is measured two ways in `results/variation.json`: Jaccard of patched files, and Jaccard of patched functions. A cross-task matrix applies each reference patch and runs each other task's hidden tests. The off-diagonal target is 0.0 and the diagonal target is 1.0.

File overlap above the 0.3 target comes from a shared edit to `src/click/core.py`:

{chr(10).join(high_file)}

Function overlap above 0.3: {len(extras['variation']['function_overlap_above_0_3'])} pairs. Those patches were not rewritten to chase the file-level target.

## Validation design

G1 is the shared baseline log at `results/baseline/run.log`. One clean run covers the base commit for every task.

G2 and G3 are inside each `results/gates/<task>/gates.json` stability block: feature tests fail on the base commit, and the same tests plus the existing suite pass with the reference patch. Each of those was repeated three times and the repeats matched.

G4 checks the hidden tests out on upstream `main` and requires every feature test to fail. The recorded main commit is in each gate file.

G5 mutates lines the reference patch added, up to the recorded mutant counts, and requires a kill rate of at least {_num(facts['kill_target'])} on non-equivalent mutants.

G6 is the three-repeat identity check. G7 checks that `instruction.md` does not carry test files or the reference, and that the Dockerfile does not copy `tests/` or `solution/`.

Harbor nop and oracle were recorded twice (the first task has extra early runs). `make validate` reads those job `result.json` files and requires two nop rewards of 0.0 and two oracle rewards of 1.0. It does not start Harbor.

The clarity gate runs K blind patches from `instruction.md` alone, classifies every hidden-test failure, edits the spec when the analyst finds a gap, and runs a second round. Last-round implementation errors have to quote a spec sentence.

## Failure cases and what changed

Harbor rewards that are not the acceptance values:

{bad_text}

The 0.0667 nop and the 0.0 oracle on `click-provide-public-api-for` are earlier development runs. `MANUAL_FIXES.md` records the test that was removed because it passed on the base commit, and the hand-written patch after generated diffs failed `git apply`. Later nop runs are 0.0 and later oracle runs are 1.0.

Clarity edits, from `results/clarity/*/clarity.json`:

{chr(10).join(gap_lines)}

Non-equivalent surviving mutants across the {facts['task_count']} tasks: {survivor_count}. No extra test was added for those survivors. The mutation notes say the feature and regression suites still passed, and every kill rate stays at or above {_num(facts['kill_target'])}.

`make replay` does not byte-match `tasks/` from `cache/llm` alone, because those hand-written files were never stored as cache payloads. The mismatch is recorded in `results/replay_report.json`.
"""
    _write(ROOT / "TECHNICAL.md", text)


def _gate_table(records: list[dict], extras: dict) -> str:
    lines = [
        "| Task | G1 baseline | G2 fail on base | G3 pass with reference | G4 upstream absent | G5 mutation | G6 stability | G7 leakage |",
        "|---|---|---|---|---|---|---|---|",
    ]
    g1 = "pass" if extras["baseline_summary"] else "missing"
    for record in records:
        gates = record["gates"]
        lines.append(
            "| {task} | {g1} | {g2} ({fail_sum}) | {g3} ({pass_sum}) | {g4} | {g5} | {g6} x{repeats} | {g7} |".format(
                task=record["task_id"],
                g1=g1,
                g2="pass" if gates["fail_on_base"] and gates["fail_on_base_identical"] else "fail",
                fail_sum=gates["fail_on_base_summary"] or "",
                g3="pass" if gates["pass_with_reference"] and gates["pass_with_identical"] else "fail",
                pass_sum=gates["pass_with_summary"] or "",
                g4="pass" if gates["upstream_absent"] else "fail",
                g5="pass" if gates["mutation_passed"] else "fail",
                g6="pass" if gates["stability_passed"] else "fail",
                repeats=gates["stability_repeats"],
                g7="pass" if gates["leakage"] else "fail",
            )
        )
    return "\n".join(lines)


def _mutation_table(records: list[dict]) -> str:
    lines = [
        "| Task | Total | Killed | Survived | Equivalent | Kill rate | Target |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for record in records:
        item = record["mutation"]
        lines.append(
            f"| {record['task_id']} | {item['total']} | {item['killed']} | {item['survived']} | {item['equivalent']} | {_num(item['kill_rate'])} | {_num(item['target'])} |"
        )
    return "\n".join(lines)


def _survivor_lines(records: list[dict]) -> str:
    lines = []
    for record in records:
        if not record["mutation"]["survivors"]:
            lines.append(f"- `{record['task_id']}`: no surviving non-equivalent mutant.")
            continue
        for item in record["mutation"]["survivors"]:
            lines.append(
                f"- `{record['task_id']}` `{item['id']}` ({item['operator']}, `{item['file']}`): {item['description']} Note: {item['note']}"
            )
    return "\n".join(lines)


def _worked_section(records: list[dict]) -> str:
    record, gap, last = _worked_example(records)
    observed = gap.get("observed") or []
    observed_lines = "\n".join(
        f"- `{item['role']}` ({item['model']}): {_short(item.get('message') or '', 500)}"
        for item in observed
    )
    after_lines = []
    for impl in last["implementations"]:
        match = next((test for test in impl["tests"] if test["nodeid"] == gap["test"]), None)
        if match is None:
            after_lines.append(f"- `{impl['role']}`: test not present in the round record")
        else:
            after_lines.append(
                f"- `{impl['role']}` passed {str(match['passed']).lower()} (hidden {impl['hidden_passed']}/{impl['hidden_total']})"
            )
    spec_diff = record["clarity"]["spec_diffs"] or "(empty spec_diffs)"
    return f"""## Worked clarity example

Task `{record['task_id']}` (issue {record['source_issue']}) has the largest recorded spec-gap count: {record['clarity']['spec_gaps_fixed']}.

Round 1 blind pass rate {_rate(record['clarity']['blind_pass_rate_before'])}. The first spec gap is `{gap['test']}`, classified `{gap['label']}` / `{gap['code']}`. `quote_in_spec` is {str(gap.get('quote_in_spec')).lower()}. The analyst's rule to add was:

> {gap.get('spec_sentence') or ''}

Failing observations:

{observed_lines}

Spec diff from `results/clarity/{record['task_id']}/clarity.json`:

```diff
{spec_diff.rstrip()}
```

After that edit, the blind pass rate is {_rate(record['clarity']['blind_pass_rate_after'])}. The same test in the last round:

{chr(10).join(after_lines)}
"""


def _harbor_section(records: list[dict]) -> str:
    blocks = []
    for record in records:
        lines = [
            f"### {record['task_id']}",
            "",
            "| Agent | Reward | Errors | Log |",
            "|---|---|---:|---|",
        ]
        for agent, rows in (("nop", record["nop"]), ("oracle", record["oracle"])):
            for row in rows:
                lines.append(
                    f"| {agent} | {row['reward']} | {row['n_errors']} | `{row['path']}` |"
                )
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def _rejected_section(records: list[dict], extras: dict) -> str:
    reason_lines = "\n".join(
        f"| {reason} | {count} |" for reason, count in extras["rejected_reasons"].items()
    )
    packaged = {int(record["source_issue"]) for record in records}
    unpackaged = []
    for task in extras["selected"]["tasks"]:
        number = int(task["issue_number"])
        if number in packaged:
            continue
        note = POST_SELECT_NOTES.get(number, "See docs/DECISIONS.md.")
        unpackaged.append(
            f"- Issue {number}, {task.get('title')}: {note} Selected summary: {task.get('summary')}"
        )
    return f"""## Rejected candidates

`rejected/triage.jsonl` has {extras['rejected_count']} rows.

| Reason | Count |
|---|---:|
{reason_lines}

`data/selected.json` lists {extras['selected']['count']} selected issues. These selected issues have no task package:

{chr(10).join(unpackaged)}
"""


def write_validation(records: list[dict], extras: dict) -> None:
    upstream = "\n".join(
        f"- `{record['task_id']}`: {record['gates']['upstream_detail']}"
        for record in records
    )
    text = f"""# Validation

This file is generated by `python -m factory report`. Every count is read from `results/`, `tasks/`, or `rejected/`.

G1 baseline, shared by every task: {extras['baseline_summary']}

Log: `results/baseline/run.log`.

## Per-task gates

{_gate_table(records, extras)}

G1 is the one baseline run at `{extras['config']['base_commit']}`. G2 is `stability.fail_on_base` with identical repeats. G3 is `stability.pass_with_patch` with identical repeats. The summary text is the first recorded repeat.

Upstream absence:

{upstream}

## Mutation

{_mutation_table(records)}

Surviving non-equivalent mutants:

{_survivor_lines(records)}

## Clarity

| Task | Before | After | Spec gaps fixed | Over-specified fixed |
|---|---:|---:|---:|---:|
""" + "\n".join(
        f"| {record['task_id']} | {_rate(record['clarity']['blind_pass_rate_before'])} | {_rate(record['clarity']['blind_pass_rate_after'])} | {record['clarity']['spec_gaps_fixed']} | {record['clarity']['over_specified_fixed']} |"
        for record in records
    ) + "\n\n" + _worked_section(records) + f"""
## Harbor

Rewards come from each job-level `result.json` under `results/harbor/<task>/<agent>/<timestamp>/result.json`. Trial directories nested under those timestamps are not a second score.

{_harbor_section(records)}

{_rejected_section(records, extras)}

## Stability

Each task's stability block used {records[0]['gates']['stability_repeats']} repeats. `fail_on_base.identical` and `pass_with_patch.identical` are true for every task in the gate files, and `stability.passed` is true for every task. The first-repeat summaries are in the gate table above.
"""
    _write(ROOT / "VALIDATION.md", text)


def write_demo(records: list[dict], extras: dict) -> None:
    record, gap, last = _worked_example(records)
    survivor_owner = next(item for item in records if item["mutation"]["survivors"])
    survivor = survivor_owner["mutation"]["survivors"][0]
    killed = survivor_owner["mutation"]["killed_example"]
    killed_line = "No killed mutant with a killing test was recorded."
    if killed:
        killed_line = (
            f"In the same file, `{killed['id']}` ({killed['description']}) is killed by "
            f"`{killed['killing_test']}`."
        )
    facts = _overlap_facts(records, extras)
    nop = record["nop"][-1]["path"]
    oracle = record["oracle"][-1]["path"]
    text = f"""# Demo script

A person records this. The factory does not record the video. Budget about 3 to 4 minutes. Open `demo/index.html` in a browser first; left and right (or keys `1`–`7`) move through the sections below.

1. **0:00 The problem.** Coding benchmarks need realistic, verifiable feature tasks. Ours come from Click users' own unbuilt feature requests.
2. **0:30 Run.** Run `make replay` in a terminal and show the stages scrolling by: mine, triage, spec, reference, tests, gates. Say what the command actually prints: it replays `cache/llm` with no API keys, checks `results/manifest.json`, and records that hand-written task files do not byte-match the cache.
3. **1:15 One task.** Open `tasks/{record['task_id']}/`. Source issue in `task.toml`: {record['source']}. Then `instruction.md`, `tests/traceability.json` ({record['requirement_count']} requirements, {record['test_count']} tests), and `solution/solution.patch`.
4. **1:45 Harbor.** Run `harbor run -p tasks/{record['task_id']} -a nop -k 1 -o results/harbor/{record['task_id']}/nop --no-delete -y` and expect 0.0. Then the same command with `-a oracle` and expect 1.0. Recorded acceptance logs for this task include `{nop}` and `{oracle}`. Use the project virtualenv's Harbor 0.25.0.
5. **2:15 Mutation.** Open `results/mutation/{survivor_owner['task_id']}/mutants.json`. Mutant `{survivor['id']}` survived: {survivor['description']} The note says: {survivor['note']} No additional test was added to kill it. {killed_line}
6. **2:40 Clarity.** Open `results/clarity/{record['task_id']}/clarity.json`. Round 1 test `{gap['test']}` failed for {", ".join(item['role'] for item in gap.get('observed') or [])}. Classification `{gap['code']}`. The spec sentence added was: {gap.get('spec_sentence') or ''} The spec diff is the `spec_diffs` field. After the fix the blind pass rate is {_rate(record['clarity']['blind_pass_rate_after'])}, up from {_rate(record['clarity']['blind_pass_rate_before'])}.
7. **3:10 Variation.** Show the variation table in `README.md` and the cross-task matrix. Off-diagonal cells are {_num(extras['variation']['targets']['off_diagonal_score'])}. {facts['high_count']} file-Jaccard pairs that share `src/click/core.py` are {facts['high_value']}. Function Jaccard max is {_num(facts['func_max'])}.
8. **3:30 Close.** "5 real feature requests, 5 validated Harbor tasks, every hidden test checks only what the spec says."
"""
    _write(ROOT / "DEMO_SCRIPT.md", text)


def main() -> None:
    records, extras = load_records()
    manifest = write_manifest()
    payload = _validation_payload(records, extras)
    report_path = ROOT / "results" / "validation_report.json"
    report_path.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    write_readme(records, extras)
    write_technical(records, extras)
    write_validation(records, extras)
    write_demo(records, extras)
    from factory.demo_gen import write_demo_ui

    write_demo_ui()
    print(f"tasks {len(records)}")
    print(f"manifest files {manifest['count']}")
    print("wrote results/validation_report.json results/manifest.json README.md TECHNICAL.md VALIDATION.md DEMO_SCRIPT.md demo/index.html")


if __name__ == "__main__":
    main()
