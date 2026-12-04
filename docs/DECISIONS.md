# Decisions

2026-12-04: The standalone participant guide was not in the workspace or on the public event page. Section 1 of WISHLIST_AGENT_SPEC.md is the rule set used so far. Harbor facts were checked against installed Harbor 0.25.0, not against the host's Harbor 0.27.0.

2026-12-04: Project Harbor is 0.25.0 in `wishlist/.venv` (Python 3.12). The host PATH Harbor is 0.27.0 and is not used.

2026-12-04: Unknown `task.toml` keys are ignored, not rejected. `base_commit` will be written at the top level for the guide and again under `[metadata]` so Harbor keeps it.

2026-12-04: Reward file is `/logs/verifier/reward.txt`. The scaffold comment's `rewards.json` is not read. `reward.json` is reserved and will not be written, because Harbor prefers it when both exist.

2026-12-04: Real tasks use `[verifier] environment_mode = "shared"` and do not ship `tests/Dockerfile`. A separate verifier without `artifacts = ["/app"]` scored the hello oracle at 0.0; the same oracle in shared mode scored 1.0. Nop in shared mode scored 0.0.

2026-12-04: `templates/` has no portal submission template. Ask for it before Sunday.

2026-12-04: Base commit is Click 8.5.1, `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`, the newest non-prerelease tag. `requires-python` is `>=3.10`. CI at that tag tests 3.10 through 3.14. The task image is Python 3.12 because that version is in the matrix and `python:3.12-slim-bookworm` was already local.

2026-12-04: Test dependencies are the `tests` dependency group in `pyproject.toml`, which lists only pytest. `uv.lock` pins pytest 9.0.2. License in `pyproject.toml` is BSD-3-Clause, and `LICENSE.txt` is the BSD text.

2026-12-04: The slim image has no pager. With `less` installed, the 8.5.1 suite was 2434 passed, 24 skipped, 1 xfailed, 31000 deselected. The skips are Windows-only (`msvcrt` and Windows editor paths). The deselected tests are Click's own stress marker (`addopts = -m 'not stress'`). That run is `results/baseline/run.log`. The tag was not rolled back.

2026-12-04: The user directed Hugging Face inference credits for model calls. Login later succeeded for the local Hugging Face user. Triage uses `Qwen/Qwen3-Coder-30B-A3B-Instruct` on `https://router.huggingface.co/v1`, which answered a live call. No `FACTORY_BUDGET_USD` was set, so the client defaults to 8 USD and stops cleanly at that cap. `public_names` was added to the triage schema so the absence check can grep the base source.

2026-12-04: Click's live labels are docs, help output, invalid, parsing, prompt, rejected AI, shell completion, test runner, tests, typing, and windows. There is no enhancement label. The prefilter drops windows, docs, rejected AI, and invalid.

2026-12-04: S1 used `gh` because GITHUB_TOKEN was unset and the GitHub CLI was already logged in. `python -m factory mine` uses GITHUB_TOKEN when it is set. Snapshot: 1828 issues, 1921 pull requests, 528 candidates, in `data/issues_snapshot.json`.

2026-12-04: `pass_to_pass.json` lists the 2434 collected tests that passed on the Linux baseline, not the 24 Windows skips or the one existing xfail. JUnit records those as skipped, and the reward formula treats a skipped regression id as a failure, which would make every reward 0.0.

2026-12-04: Second Harbor pair for click-provide-public-api-for is nop 0.0 at results/harbor/click-provide-public-api-for/nop/2026-12-04__15-40-42 and oracle 1.0 at results/harbor/click-provide-public-api-for/oracle/2026-12-04__15-40-42.

2026-12-04: Upstream absence for click-provide-public-api-for passed. All 14 feature tests failed on origin/main 08b803cf32ceb2ae6a772c62d5da42757a897d44 (Python 3.11 cleanups, #3921). gh search found no merged pull request mentioning 2361. Log: results/gates/click-provide-public-api-for/upstream_pytest.txt.

2026-12-04: Mutation for click-provide-public-api-for: 26 mutants on the patch, 25 killed, 1 equivalent, 0 survived, kill rate 1.0. The equivalent mutant only removes the `_stdout` and `_stderr` annotations. Results: results/mutation/click-provide-public-api-for/mutants.json.

2026-12-04: Skipped issue 587 because `Argument.help` has existed since Click 8.5.0. Skipped issue 2514 because `flag_value=None` already stores None; `UNSET` is the sentinel. The next task is issue 2875, an opt-in `prompt_builder` on `click.prompt`, `click.confirm`, and `click.option`.

2026-12-04: click-customize-prompt-text Harbor pairs are nop 0.0 and oracle 1.0 at results/harbor/click-customize-prompt-text/nop/2026-12-04__15-53-40, oracle/2026-12-04__15-53-39, nop/2026-12-04__15-54-30, and oracle/2026-12-04__15-54-30. On the base commit all 15 feature tests fail and the existing 2434 tests pass. With the patch, 2449 tests pass.

2026-12-04: Skipped issue 587 because `Argument.help` has been a constructor parameter since Click 8.5.0. Skipped issue 2514 because `flag_value=None` already stores None and `UNSET` is the omitted-value sentinel. Issue 257 (mutually exclusive options) is absent, and was not built because three selected candidates were still unbuilt: 944, 1431, and 831.

2026-12-04: click-color-exception-messages (issue 944, help_formatting, exceptions.py) adds opt-in `Context.color_errors`, which styles only the `Error:` prefix. Harbor nop 0.0 at results/harbor/click-color-exception-messages/nop/2026-12-04__16-03-22 and nop/2026-12-04__16-04-39. Oracle 1.0 at oracle/2026-12-04__16-03-23 and oracle/2026-12-04__16-04-39. With the patch the suite is 2446 passed, 24 skipped, 1 xfailed.

2026-12-04: click-completion-without-space (issue 1431, shell_completion, shell_completion.py) adds `CompletionItem.add_space` and `Option.complete_add_space`. Harbor nop 0.0 at results/harbor/click-completion-without-space/nop/2026-12-04__16-06-17 and nop/2026-12-04__16-07-19. Oracle 1.0 at oracle/2026-12-04__16-06-17 and oracle/2026-12-04__16-07-20.

2026-12-04: click-invoke-parent-options (issue 831, testing_utility, testing.py) adds keyword-only `parent` and `parent_args` on `CliRunner.invoke`. Harbor nop 0.0 at results/harbor/click-invoke-parent-options/nop/2026-12-04__16-07-43 and nop/2026-12-04__16-08-13. Oracle 1.0 at oracle/2026-12-04__16-07-43 and oracle/2026-12-04__16-08-12.

2026-12-04: Upstream absence for the three new tasks passed. All 12 feature tests in each file failed on origin/main 08b803cf32ceb2ae6a772c62d5da42757a897d44 (Python 3.11 cleanups, #3921). Records: results/gates/click-color-exception-messages/gates.json, results/gates/click-completion-without-space/gates.json, and results/gates/click-invoke-parent-options/gates.json. Mutation was not run.

2026-12-04: Upstream absence for click-customize-prompt-text passed. All 15 feature tests failed on 08b803cf32ceb2ae6a772c62d5da42757a897d44 (Python 3.11 cleanups, #3921). gh search found no merged pull request mentioning 2875. Log: results/gates/click-customize-prompt-text/upstream_pytest.txt.

2026-12-04: Mutation for click-customize-prompt-text: 20 mutants, 18 killed, 1 survived, 1 equivalent, kill rate 0.9474. The equivalent mutant only removes the Option.prompt_builder annotation. The survivor stops passing prompt_builder into confirm() for an option confirmation. Results: results/mutation/click-customize-prompt-text/mutants.json.

2026-12-04: Mutation for click-color-exception-messages: 29 mutants, 24 killed, 3 survived, 2 equivalent, kill rate 0.8889. Equivalents are the Context docstring and the color_errors annotation. Survivors skip the UsageError ctx reassignment or flip the no-context fallback to True. Results: results/mutation/click-color-exception-messages/mutants.json.

2026-12-04: Mutation for click-completion-without-space: 30 mutants, 28 killed, 1 survived, 1 equivalent, kill rate 0.9655. The equivalent mutant only removes the complete_add_space docstring. The survivor removes the zsh nospace array declarations. Results: results/mutation/click-completion-without-space/mutants.json.

2026-12-04: Mutation for click-invoke-parent-options: 17 mutants, 15 killed, 1 survived, 1 equivalent, kill rate 0.9375. The equivalent mutant only removes the parent parameter docstring. The survivor changes the probe context info_name from `parent.name or ""` to `parent.name and ''`. Results: results/mutation/click-invoke-parent-options/mutants.json.

2026-12-04: Variation evidence is results/variation.json. Function Jaccard max is 0.0909. File Jaccard is 0.3333 for the six pairs that share src/click/core.py, above the 0.3 target. Every off-diagonal cross-task cell is 0.0 and every diagonal cell is 1.0. v1-valid was not created. G6 and G7 are still unrecorded.

2026-12-04: File overlap in results/variation.json: six pairs have file Jaccard 0.3333 because they share only src/click/core.py, function Jaccard is at or below 0.0909, and every cross-task off-diagonal cell is 0.0. The patches were not rewritten to chase the 0.3 file target.

2026-12-04: Annotated tag v1-valid is 15f7587636679e7a95699bc31927f4c08c0f9843 and its commit is f6b2fc9b70117eedfd84439ddd4527c081639f19. git rev-parse v1-valid^{commit} matches git rev-parse HEAD. The tag object hash differs from HEAD because the tag is annotated. The tag was not moved.

2026-12-04: S7 clarity after v1-valid f6b2fc9b70117eedfd84439ddd4527c081639f19. Tasks recorded: 5. Spent $0.3730 of $8.00. click-provide-public-api-for before 0.190 after 0.190 gaps 0 over 0 click-customize-prompt-text before 1.000 after 1.000 gaps 0 over 0 click-color-exception-messages before 0.083 after 0.083 gaps 0 over 0 click-completion-without-space before 0.028 after 0.167 gaps 2 over 0 click-invoke-parent-options before 0.083 after 0.389 gaps 4 over 0

2026-12-04: v2-clarity commit is bbf0fb128e9598010d756e3d6ecae45b086f8364 and v1-valid commit remains f6b2fc9b70117eedfd84439ddd4527c081639f19. The clarity gate was recorded without moving v1-valid.

2026-12-04: Judge targets do not rerun Harbor and do not spend model budget. `make baseline` checks `results/baseline/run.log`. `make generate` refuses to call a model, because MANUAL_FIXES.md records hand-written task files and a second record run would not reproduce them. It exits 2 when no record-mode key is set. `make replay` reads `cache/llm` with keys removed from the process, writes `results/replay_report.json`, and checks `tasks/` against `results/manifest.json`. `cache_byte_match` stays false. The committed tree is the cache plus those logged manual fixes, and replay does not invent a byte match. `make validate` reads the recorded G1-G7 files and Harbor job rewards. `make report` writes the docs and `results/validation_report.json` from those files. `make all` is replay, then validate, then report.

2026-12-04: `docker build` of `docker/Dockerfile.pipeline` succeeded and tagged `wishlist`. The spec command `docker run` with the host directory mounted at the same absolute path and used as the working directory failed: the engine rejected the Windows drive path as the working directory. Host `make` is the primary path. A Linux container also cannot execute the Windows `.venv`. The socket run was not verified past that error.

2026-12-04: Added `factory/demo_gen.py` so `make report` and `make demo` regenerate `demo/index.html` from `results/` and `tasks/`. Fixed `factory/report.py` so `DEMO_SCRIPT.md` keeps its `demo/index.html` opener, prose no longer prints raw Python lists or JSON dicts, `docs/HARBOR_NOTES.md` drops the local host username path, `configs/click.toml` drops its stale empty-models comment, and `pyproject.toml` plus `templates/.gitkeep` match the spec layout. `tasks/` and both git tags (`v1-valid`, `v2-clarity`) were left untouched.
