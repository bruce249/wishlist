# Wishlist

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

`tasks/` holds the 5 Harbor packages. `results/` holds baseline, gates, mutation, clarity, Harbor, variation, the manifest, and the fresh-clone transcript. `cache/llm/` holds recorded model replies. `demo/index.html` is the self-contained interactive walkthrough generated from `results/`.

## Results

Numbers below are written by `python -m factory report` from `results/`, `tasks/`, and `data/selected.json`.

Base commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` is Click `8.5.1`. Baseline: 2434 passed, 24 skipped, 31000 deselected, 1 xfailed in 16.40s

| Issue | Kind | Requirements | Tests | Nop | Oracle | Mutation kill rate | Blind pass before | Blind pass after | Clarity fixes |
|---|---|---:|---:|---|---|---:|---:|---:|---|
| 2361 | context_or_envvar | 7 | 14 | 0.0, 0.0667, 0.0, 0.0 | 0.0, 1.0, 1.0, 1.0 | 1.0 | 0.190 | 0.190 | 0 spec gaps, 0 over-specified |
| 2875 | prompt | 7 | 15 | 0.0, 0.0 | 1.0, 1.0 | 0.9474 | 1.000 | 1.000 | 0 spec gaps, 0 over-specified |
| 944 | help_formatting | 6 | 12 | 0.0, 0.0 | 1.0, 1.0 | 0.8889 | 0.083 | 0.083 | 0 spec gaps, 0 over-specified |
| 1431 | shell_completion | 6 | 12 | 0.0, 0.0 | 1.0, 1.0 | 0.9655 | 0.028 | 0.167 | 2 spec gaps, 0 over-specified |
| 831 | testing_utility | 6 | 12 | 0.0, 0.0 | 1.0, 1.0 | 0.9375 | 0.083 | 0.389 | 4 spec gaps, 0 over-specified |

Nop and oracle cells list every recorded Harbor job reward in path order. `click-provide-public-api-for` includes earlier development runs. Acceptance is two nop rewards of 0.0 and two oracle rewards of 1.0, which `make validate` checks. Blind pass rates are shown to three decimal places. The stored floats are in `results/validation_report.json`.

## Variation

Targets in `results/variation.json`: file Jaccard below 0.3, function Jaccard below 0.3, off-diagonal score 0.0.

File-overlap pairs at or above 0.3: 6. Function-overlap pairs at or above 0.3: 0. Off-diagonal non-zero cells: 0.

| Task A | Task B | File Jaccard | Function Jaccard | Shared files |
|---|---|---:|---:|---|
| click-provide-public-api-for | click-customize-prompt-text | 0.3333 | 0.0 | src/click/core.py |
| click-provide-public-api-for | click-color-exception-messages | 0.3333 | 0.0909 | src/click/core.py |
| click-provide-public-api-for | click-completion-without-space | 0.3333 | 0.0 | src/click/core.py |
| click-provide-public-api-for | click-invoke-parent-options | 0.0 | 0.0 | (none) |
| click-customize-prompt-text | click-color-exception-messages | 0.3333 | 0.0 | src/click/core.py |
| click-customize-prompt-text | click-completion-without-space | 0.3333 | 0.0769 | src/click/core.py |
| click-customize-prompt-text | click-invoke-parent-options | 0.0 | 0.0 | (none) |
| click-color-exception-messages | click-completion-without-space | 0.3333 | 0.0 | src/click/core.py |
| click-color-exception-messages | click-invoke-parent-options | 0.0 | 0.0 | (none) |
| click-completion-without-space | click-invoke-parent-options | 0.0 | 0.0 | (none) |

Cross-task matrix (patch row, hidden tests column, score from `results/variation.json`):

| Patch \ tests | click-provide-public-api-for | click-customize-prompt-text | click-color-exception-messages | click-completion-without-space | click-invoke-parent-options |
|---|---:|---:|---:|---:|---:|
| click-provide-public-api-for | 1.0 | 0.0 | 0.0 | 0.0 | 0.0 |
| click-customize-prompt-text | 0.0 | 1.0 | 0.0 | 0.0 | 0.0 |
| click-color-exception-messages | 0.0 | 0.0 | 1.0 | 0.0 | 0.0 |
| click-completion-without-space | 0.0 | 0.0 | 0.0 | 1.0 | 0.0 |
| click-invoke-parent-options | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 |

## Tools and models

- Harbor 0.25.0 in `.venv` (the host Harbor 0.27.0 is unused)
- Python 3.12, pytest 9.0.2
- Click 8.5.1 (`https://github.com/pallets/click`), license BSD-3-Clause
- GitHub issue snapshot in `data/issues_snapshot.json` (the mine step used `gh` when `GITHUB_TOKEN` was unset)
- pydantic and the Hugging Face router client in `factory/llm.py`
- Blind implementers per task: K = 3

Models in `configs/click.toml`:

- `triage`: `Qwen/Qwen3-Coder-30B-A3B-Instruct`
- `spec_writer`: `Qwen/Qwen3-Coder-480B-A35B-Instruct`
- `reference_implementer`: `Qwen/Qwen3-Coder-480B-A35B-Instruct`
- `test_writer`: `Qwen/Qwen3-Coder-480B-A35B-Instruct`
- `blind_a`: `Qwen/Qwen3-Coder-30B-A3B-Instruct`
- `blind_b`: `Qwen/Qwen3-Coder-30B-A3B-Instruct`
- `blind_c`: `deepseek-ai/DeepSeek-V3.2`
- `analyst`: `Qwen/Qwen3-Coder-480B-A35B-Instruct`

Cost ledger `results/cost_ledger.jsonl`: 937 calls, total cost `$0.3730`. Calls by role: triage: 859, analyst: 25, blind_b: 17, blind_a: 16, blind_c: 16, reference_implementer: 3, spec_writer: 1.

## Replay

Replay read 937 cache files with network_calls 0 and api_keys_used false. manifest_matches_tasks is true. cache_byte_match is false. cache/llm does not contain the final task-file bytes. MANUAL_FIXES.md records the hand-written instruction, test, and patch files. The committed tasks/ tree is what that cache plus those logged fixes produced. Replay checks that tree against the manifest and does not claim a cache-only byte match.

`results/manifest.json` is the sha256 of every file under `tasks/`, excluding `__pycache__` and `.pyc`.

## Limitations

- templates/ has no portal submission template. None was invented.
- The demo video is not in this tree. `DEMO_SCRIPT.md` is the script for a person to record.
- `make generate` does not call a model. A live regeneration would not reproduce the hand-written task files.
- `make baseline` and `make validate` check recorded logs. They do not rebuild the Click image and they do not rerun Harbor.
- 6 file-Jaccard pairs share `src/click/core.py` and sit at 0.3333, above the 0.3 file target. Function Jaccard max is 0.0909. The patches were left as they are.
- Mutation kill rates are at or above the 0.85 target. Some non-equivalent mutants still survive. Their notes say the feature and regression suites passed.
- The clarity gate left blind pass rates below 1.0 on 4 tasks. Remaining last-round failures are classified as implementation errors with a quoted spec sentence.
- No submission archive is built by these targets.
