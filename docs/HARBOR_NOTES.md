# Harbor 0.25.0 notes

Checked on 2026-12-04 against the package installed in `wishlist/.venv` (`harbor==0.25.0`, Python 3.12). The host `PATH` also has Harbor 0.27.0 at `C:\Users\kanik\.local\bin\harbor.exe`. Every command in this project uses the venv binary.

The current docs at docs.harborframework.com matched this package on the points below. Where a template comment disagreed with the code, the code was followed.

## Install and commands that were run

```
.venv\Scripts\harbor.exe --version
# 0.25.0

harbor run -p scratch/hello-world -a nop    -k 1 -o results/harbor/hello-world/nop    --no-delete -y
harbor run -p scratch/hello-world -a oracle -k 1 -o results/harbor/hello-world/oracle --no-delete -y
```

Flags, from `harbor/cli/jobs.py` (`harbor run` is an alias of `harbor job start`) and confirmed by the runs above:

| Flag | Meaning |
|---|---|
| `-p` | Local task directory or dataset directory |
| `-a` | Agent name |
| `-k` | Attempts per trial (`--n-attempts`) |
| `-o` | Job directory (`--jobs-dir`) |
| `--no-delete` | Keep the environment container after the trial |
| `-y` | Auto-confirm prompts |

`harbor task init <org>/<name>` scaffolds a task. With no `--verifier-mode`, the generated `task.toml` sets `verifier.environment_mode = "separate"` (`harbor/cli/init.py`). It also writes `tests/Dockerfile` unless the mode is shared.

## task.toml

Schema lives in `harbor/models/task/config.py`, class `TaskConfig`. Default `schema_version` is `"1.4"`. A legacy top-level `version` key is renamed to `schema_version`.

Pydantic's default is to ignore unknown keys. A parse test on 2026-12-04 confirmed that a top-level `base_commit` is dropped, while the same key under `[metadata]` is kept. Unknown keys are not rejected. `[metadata]` is a free-form object.

Sections that exist: `[task]`, `[metadata]`, `[verifier]`, `[agent]`, `[environment]`, `[solution]`, plus top-level `artifacts`, `source`, `steps`, and `multi_step_reward_strategy`.

Timeouts and resources used by the hello task, all accepted:

- `[verifier] timeout_sec` (default 600)
- `[agent] timeout_sec`
- `[environment] build_timeout_sec` (default 600), `cpus`, `memory_mb`, `workdir`
- `[verifier] environment_mode` is `"shared"` or `"separate"`. Omitted, with no `[verifier.environment]`, it resolves to shared (`harbor/models/task/verifier_mode.py`).

`[environment] workdir` is passed to `docker exec -w` and overrides the image `WORKDIR`.

## Where the reward is written

`tests/test.sh` runs after the agent. Harbor reads, in this order:

1. `/logs/verifier/reward.json` if that file exists
2. otherwise `/logs/verifier/reward.txt`

`reward.txt` is parsed with `float()`. Empty, non-numeric, and non-finite values are errors (a null reward), not a score of 0. A trailing newline is fine: the hello runs wrote `0.0\n` and `1.0\n` and Harbor reported 0.0 and 1.0.

If both files exist, `reward.json` wins. Do not write `reward.json` unless a labeled reward is intended.

The scaffold comment in `harbor/cli/template-task/tests/test.sh` says `/logs/verifier/rewards.json`. That filename is not read. The parser looks for `reward.json`.

Harbor deletes any existing reward files before it runs `test.sh`.

## Mounts, copies, and the working directory

From `harbor/models/trial/paths.py` and the oracle and verifier implementations:

| Host path | Container path | When |
|---|---|---|
| `solution/` | `/solution` | Oracle only, uploaded before `solve.sh` |
| `tests/` | `/tests` | Verifier, uploaded after the agent, unless the verifier image bundles tests |
| trial `agent/` | `/logs/agent` | Mounted for the trial |
| trial `verifier/` | `/logs/verifier` | Mounted for the trial |

`solution/solve.sh` and `tests/test.sh` are `chmod +x` as root, then executed. Stdout and stderr of each script are redirected to `oracle.txt` and `verifier/test-stdout.txt`. The process working directory is `[environment] workdir` when set, otherwise the image `WORKDIR`.

A `tests/Dockerfile` (or `tests/docker-compose.yaml`) in separate mode becomes the verifier image, and Harbor does not upload `tests/` at runtime. Those images must already contain `/tests/test.sh`. This project will not ship a Dockerfile under `tests/`.

## Shared and separate verification

Resolved in `harbor/models/task/verifier_mode.py` and checked with the hello task on 2026-12-04.

| Setup | Oracle reward |
|---|---|
| `environment_mode = "shared"` | 1.0 |
| `environment_mode = "separate"`, no artifacts | 0.0 |
| `environment_mode = "separate"` and `artifacts = ["/app"]` | 1.0 |

Separate mode starts a fresh container. The agent's filesystem is not visible unless those paths are listed in top-level `artifacts` (the key must sit before any `[table]`, or TOML assigns it to the previous table). Collected files are copied back to their original container paths. Nop on the shared hello task scored 0.0.

Real Click tasks will use shared mode. The verifier has to pytest the tree the solution just changed, and the spec's `test.sh` does not declare artifacts. Separate mode without `/app` makes a correct solution score 0.0.

## Job layout on disk

`-o <dir>` writes `<dir>/<timestamp>/`.

- `<timestamp>/result.json` is the job summary. The mean reward is `stats.evals.<agent>__adhoc.metrics[0].mean`, and per-trial rewards are under `stats.evals.*.reward_stats.reward`.
- `<timestamp>/<task>__<id>/result.json` is the trial. The score is `verifier_result.rewards.reward`.
- `<timestamp>/<task>__<id>/verifier/reward.txt` is the file the script wrote.
- `<timestamp>/<task>__<id>/verifier/test-stdout.txt` is the verifier script output.
- `<timestamp>/<task>__<id>/agent/oracle.txt` exists for the oracle agent.

Hello evidence:

- nop 0.0: `results/harbor/hello-world/nop/2026-12-04__12-24-35/`
- oracle 1.0: `results/harbor/hello-world/oracle/2026-12-04__12-25-05/`
- separate, no artifacts, oracle 0.0: `results/harbor/hello-separate/oracle/2026-12-04__12-26-06/`
- separate plus `/app`, oracle 1.0: `results/harbor/hello-separate-artifacts/oracle/2026-12-04__12-26-46/`

## Agents

`harbor/models/agent/name.py` lists `oracle`, `nop`, `terminus-2`, `claude-code`, `codex`, `aider`, `mini-swe-agent`, `swe-agent`, `openhands`, and others. Nop performs no actions. Oracle uploads `/solution` and runs `solve.sh`. A real-agent run is optional and needs a model key.

## Shell scripts on Windows

`solve.sh` and `test.sh` run in Linux. They must use LF line endings. A CRLF shebang fails in the container.
