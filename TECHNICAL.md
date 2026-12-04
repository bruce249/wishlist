# Technical notes

## Why these tasks come from issues

Invented features are hard to defend as something a Click user wanted. Wishlist starts from the frozen issue snapshot in `data/issues_snapshot.json`, keeps feature-shaped requests, and drops bugs, docs, Windows-console requests, and anything that needs a network or credentials. The five packaged tasks are issues ['2361', '2875', '944', '1431', '831'] on Click 8.5.1 (`cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`). Each behaviour change is opt-in, so the existing suite can stay green.

The pitch line is the product constraint: every hidden test has to check a rule the spec states.

## Assumptions

- The base commit in `configs/click.toml` is the task baseline. Every `task.toml` repeats it.
- The task image is Python 3.12 with pytest 9.0.2. The Linux baseline summary is: 2434 passed, 24 skipped, 31000 deselected, 1 xfailed in 16.40s
- Windows-only skips stay skipped. They are not in `pass_to_pass.json`.
- Harbor 0.25.0 runs the verifier in the agent container (`environment_mode = "shared"`). The reward file is `/logs/verifier/reward.txt`.
- Issue text is data for the model, wrapped as untrusted content. It is not an instruction to the factory.
- Temperature 0 is the recorded sampling setting in `factory/llm.py`.
- K = 3 blind implementers, and the three roles span two model families.

## Reused components

- Harbor 0.25.0 for nop and oracle trials.
- pytest 9.0.2 for the Click suite and the hidden feature tests.
- Click itself, checked out at the base commit inside each task image.
- The GitHub issue and pull snapshots, fetched once and stored in `data/issues_snapshot.json`.
- pydantic models for triage JSON.
- The Hugging Face OpenAI-compatible router as the only model provider used for the recorded calls.
- The standard library for hashing, gate parsing, mutation records, and this report.

## Models per role

- `triage` uses `Qwen/Qwen3-Coder-30B-A3B-Instruct`.
- `spec_writer` uses `Qwen/Qwen3-Coder-480B-A35B-Instruct`.
- `reference_implementer` uses `Qwen/Qwen3-Coder-480B-A35B-Instruct`.
- `test_writer` uses `Qwen/Qwen3-Coder-480B-A35B-Instruct`.
- `blind_a` uses `Qwen/Qwen3-Coder-30B-A3B-Instruct`.
- `blind_b` uses `Qwen/Qwen3-Coder-30B-A3B-Instruct`.
- `blind_c` uses `deepseek-ai/DeepSeek-V3.2`.
- `analyst` uses `Qwen/Qwen3-Coder-480B-A35B-Instruct`.

`blind_a` and `blind_b` are the Qwen coder family. `blind_c` is DeepSeek. The analyst is the larger Qwen coder model. The cost ledger has 937 lines and sums to 0.373. Role counts: {"analyst": 25, "blind_a": 16, "blind_b": 17, "blind_c": 16, "reference_implementer": 3, "spec_writer": 1, "triage": 859}.

## Variation strategy

Tasks were chosen so feature kinds differ. The recorded kinds are context_or_envvar, prompt, help_formatting, shell_completion, testing_utility. Overlap is measured two ways in `results/variation.json`: Jaccard of patched files, and Jaccard of patched functions. A cross-task matrix applies each reference patch and runs each other task's hidden tests. The off-diagonal target is 0.0 and the diagonal target is 1.0.

File overlap above the 0.3 target comes from a shared edit to `src/click/core.py`:

- `click-provide-public-api-for` and `click-customize-prompt-text` file Jaccard 0.3333 via src/click/core.py
- `click-provide-public-api-for` and `click-color-exception-messages` file Jaccard 0.3333 via src/click/core.py
- `click-provide-public-api-for` and `click-completion-without-space` file Jaccard 0.3333 via src/click/core.py
- `click-customize-prompt-text` and `click-color-exception-messages` file Jaccard 0.3333 via src/click/core.py
- `click-customize-prompt-text` and `click-completion-without-space` file Jaccard 0.3333 via src/click/core.py
- `click-color-exception-messages` and `click-completion-without-space` file Jaccard 0.3333 via src/click/core.py

Function overlap above 0.3: 0 pairs. Those patches were not rewritten to chase the file-level target.

## Validation design

G1 is the shared baseline log at `results/baseline/run.log`. One clean run covers the base commit for every task.

G2 and G3 are inside each `results/gates/<task>/gates.json` stability block: feature tests fail on the base commit, and the same tests plus the existing suite pass with the reference patch. Each of those was repeated three times and the repeats matched.

G4 checks the hidden tests out on upstream `main` and requires every feature test to fail. The recorded main commit is in each gate file.

G5 mutates lines the reference patch added, up to the recorded mutant counts, and requires a kill rate of at least 0.85 on non-equivalent mutants.

G6 is the three-repeat identity check. G7 checks that `instruction.md` does not carry test files or the reference, and that the Dockerfile does not copy `tests/` or `solution/`.

Harbor nop and oracle were recorded twice (the first task has extra early runs). `make validate` reads those job `result.json` files and requires two nop rewards of 0.0 and two oracle rewards of 1.0. It does not start Harbor.

The clarity gate runs K blind patches from `instruction.md` alone, classifies every hidden-test failure, edits the spec when the analyst finds a gap, and runs a second round. Last-round implementation errors have to quote a spec sentence.

## Failure cases and what changed

Harbor rewards that are not the acceptance values:

- `results/harbor/click-provide-public-api-for/nop/2026-12-04__14-47-03/result.json reward 0.0667`
- `results/harbor/click-provide-public-api-for/oracle/2026-12-04__14-45-07/result.json reward 0.0`

The 0.0667 nop and the 0.0 oracle on `click-provide-public-api-for` are earlier development runs. `MANUAL_FIXES.md` records the test that was removed because it passed on the base commit, and the hand-written patch after generated diffs failed `git apply`. Later nop runs are 0.0 and later oracle runs are 1.0.

Clarity edits, from `results/clarity/*/clarity.json`:

- `click-provide-public-api-for` fixed 0 spec gaps and 0 over-specified tests. Blind pass rate 0.190 then 0.190.
- `click-customize-prompt-text` fixed 0 spec gaps and 0 over-specified tests. Blind pass rate 1.000 then 1.000.
- `click-color-exception-messages` fixed 0 spec gaps and 0 over-specified tests. Blind pass rate 0.083 then 0.083.
- `click-completion-without-space` fixed 2 spec gaps and 0 over-specified tests. Blind pass rate 0.028 then 0.167.
- `click-invoke-parent-options` fixed 4 spec gaps and 0 over-specified tests. Blind pass rate 0.083 then 0.389.

Non-equivalent surviving mutants across the 5 tasks: 6. No extra test was added for those survivors. The mutation notes say the feature and regression suites still passed, and every kill rate stays at or above 0.85.

`make replay` does not byte-match `tasks/` from `cache/llm` alone, because those hand-written files were never stored as cache payloads. The mismatch is recorded in `results/replay_report.json`.
