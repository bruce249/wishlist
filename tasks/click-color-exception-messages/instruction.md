# Colored exception prefix

## Background
Click can style ordinary output, but the `Error:` line printed for exceptions is always plain text. Programs that already opt into color have no way to make that prefix red without replacing Click's exception classes. The prefix should be red only when a context asks for it. The message after the prefix, the usage line, and the help hint stay plain.

## Requirements
R1. `Context(color_errors=True)` and `context_settings={"color_errors": True}` on `click.command` or `click.group` make `ClickException.show` style only the `Error:` prefix in red. The styled prefix is exactly `\033[31mError:\033[0m`. The space and the message that follow that prefix are not styled. A `ClickException("boom")` raised from such a command, invoked with `CliRunner` `color=True`, exits 1 and prints `\033[31mError:\033[0m boom` followed by a newline. A message that itself contains `Error:` is not styled a second time: `ClickException("Error: already")` prints `\033[31mError:\033[0m Error: already`.
R2. `color_errors=False` and an omitted `color_errors` leave the error line unstyled. A new `Context` reports `color_errors is False`. With `color_errors=False` and `CliRunner` `color=True`, `ClickException("boom")` still prints `Error: boom` and the output contains no `\033`.
R3. `UsageError`, including a missing required option and a bad parameter, uses the same prefix rule. The usage line and the `Try '...' for help.` hint are not styled. For a command named `cli` with a required `--name` option, `color_errors=True`, and `CliRunner` `color=True`, the exit code is 2, the output contains `Usage: cli [OPTIONS]` and `Try 'cli --help' for help.`, the text before the styled prefix contains no `\033`, and the error line is `\033[31mError:\033[0m Missing option '--name'.`. For `--count` of type `int` given the value `nope`, the error line is `\033[31mError:\033[0m Invalid value for '--count': 'nope' is not a valid integer.`.
R4. The prefix rule keeps working with the existing `show_envvar` hint and with the runner's `color` flag. A required `--foo` option with `envvar="bar"` and `show_envvar=True`, under `color_errors=True` and runner `color=True`, ends with `\033[31mError:\033[0m Missing option '--foo' (env var: 'bar').` and a newline. The same command with runner `color=False` prints `Error: Missing option '--foo' (env var: 'bar').` and the output contains no `\033`.
R5. A child context inherits `color_errors` from its parent when the child does not set it. A group with `color_errors=True` and a subcommand that raises `ClickException("boom")` prints the red prefix when the group is invoked as `sub` with runner `color=True`. `color_errors=False` on that subcommand overrides the group: the same invocation prints `Error: boom` and contains no `\033`.
R6. A value that is not a bool, including the string `yes` and the integer `1`, raises `TypeError` with the message `color_errors must be a boolean`. This happens when constructing `Context` and when a command's `context_settings` is applied. `CliRunner.invoke` records that `TypeError` on `Result.exception`, does not print an `Error:` line, and uses exit code 1.

## Public interface
`color_errors` is a parameter of `click.Context`, defaulting to `None`. `None` inherits the parent context's value and otherwise means `False`. It is also a `context_settings` key for `click.command` and `click.group`. `click.Context`, `click.command`, `click.group`, `click.ClickException`, and `click.UsageError` stay importable from `click`.

## Examples
```python
import click
from click.testing import CliRunner

@click.command(context_settings={"color_errors": True})
def cli():
    raise click.ClickException("boom")

result = CliRunner().invoke(cli, color=True)
assert result.exit_code == 1
assert result.output == "\033[31mError:\033[0m boom\n"

@click.command(context_settings={"color_errors": True})
@click.option("--name", required=True)
def need(name):
    click.echo(name)

result = CliRunner().invoke(need, color=True)
assert result.exit_code == 2
assert "Usage: need [OPTIONS]" in result.output
assert result.output.endswith("\033[31mError:\033[0m Missing option '--name'.\n")
```

## Compatibility
Behaviour not described above must not change. All existing tests must keep passing. With `color_errors` left unset, error text is the same as it is today, including when the runner is asked to keep color codes.

## Out of scope
- Coloring the message body, the usage line, the help hint, or help pages.
- Changing `NoArgsIsHelpError`, which prints help text rather than an `Error:` line.
- Prompts, progress bars, and shell completion.
