# Invoke a subcommand with its parent options

## Background
`CliRunner.invoke` runs the command object it is given. A subcommand tested that way never sees the options declared on the group that owns it, so tests cannot set those options without reimplementing the group callback. The runner should be able to execute the group and the subcommand together, using the same command object the test already imported.

## Requirements
R1. `CliRunner.invoke(subcommand, args, parent=group, parent_args=...)` runs `group`, then `subcommand`. `parent_args` holds only the group's options and arguments. The runner inserts the subcommand's registered name between `parent_args` and `args`. The group callback runs before the subcommand. For a group `cli` with `--config` (default `none`) that stores the value on `ctx.obj`, and a subcommand `greet` with `--name`, invoking `greet` with args `["--name", "Ada"]`, `parent=cli`, and `parent_args=["--config", "file.cfg"]` exits 0 with no exception and prints `file.cfg:file.cfg:Ada`. The first `file.cfg` is `ctx.parent.params["config"]` inside `greet`. The second is `ctx.obj`, which the group callback set. A subcommand `look` invoked the same way with `parent_args=["--config", "x"]` sees `ctx.parent.command.name == "cli"` and `ctx.info_name == "look"`.
R2. Omitting `parent_args` is the same as an empty list: the group's defaults apply. The `greet` invocation from R1 with no `parent_args` prints `none:none:Ada`. A string `parent_args` and a string `args` are split with the same shell rules Click already uses for a string `args`. `invoke(greet, "--name Ada", parent=cli, parent_args="--config from-string")` prints `from-string:from-string:Ada`.
R3. Parent options keep their existing `envvar` behavior, and other keyword arguments of `invoke` are still forwarded to `Command.main` of the group. A group option `--config` with `envvar="APP_CONFIG"` and default `none`, invoked as `invoke(greet, parent=cli, env={"APP_CONFIG": "from-env"})`, prints `from-env`. `invoke(value, parent=cli, parent_args=["--config", "z"], standalone_mode=False)` returns the subcommand's return value `"ok"` on `Result.return_value` and exits 0, for a subcommand whose callback is `return "ok"`.
R4. A bad parent option fails before the subcommand callback runs. `parent_args=["--nope"]` on the R1 group exits 2 and the output contains `Error: No such option '--nope'.`. A group option `--config` with `required=True`, invoked with `parent` and no `parent_args`, exits 2, the output contains `Error: Missing option '--config'.`, and the subcommand does not run.
R5. `parent_args` without `parent` raises `TypeError` with the message `parent is required when parent_args is set`. The exception is raised to the caller and is not only stored on a `Result`. `parent` set to a `click.Command` that is not a `click.Group` raises `TypeError` with the message `parent must be a Group`, also to the caller.
R6. If `parent.get_command` never returns the same object as the command passed to `invoke`, the runner raises `click.UsageError` to the caller with the message `'{command.name}' is not a command on '{parent.name}'.`. A command object registered as both `zebra` and `alpha` uses the earliest name from `list_commands`. For the default group that order is sorted, so the name is `alpha`, and the subcommand's `ctx.info_name` is `alpha`.

The runner must ensure that the group callback is executed before the subcommand, with `parent_args` applied to the group.

The subcommand's context must have `ctx.parent.command` pointing to the group and `ctx.info_name` set to the subcommand's registered name.

When `parent_args` is omitted, the group must be invoked with its default option values.

If `parent_args` is a string, it must be split using the same shell-like rules used for `args`.

## Public interface
`parent` and `parent_args` are keyword-only arguments of `click.testing.CliRunner.invoke`. `parent` defaults to `None`. `parent_args` defaults to `None`. `CliRunner` stays importable from `click.testing` and from `click`.

```python
invoke(cli, args=None, input=None, env=None, catch_exceptions=None, color=False, *, parent=None, parent_args=None, **extra)
```

## Examples
```python
import click
from click.testing import CliRunner

@click.group()
@click.option("--config", default="none")
@click.pass_context
def cli(ctx, config):
    ctx.obj = config

@cli.command()
@click.option("--name", default="anon")
@click.pass_context
def greet(ctx, name):
    click.echo(f"{ctx.parent.params['config']}:{ctx.obj}:{name}")

result = CliRunner().invoke(
    greet, ["--name", "Ada"], parent=cli, parent_args=["--config", "file.cfg"]
)
assert result.exit_code == 0
assert result.output == "file.cfg:file.cfg:Ada\n"
```

## Compatibility
Behaviour not described above must not change. All existing tests must keep passing. Calling `invoke` without `parent` and without `parent_args` is unchanged.

## Out of scope
- Chained groups (`chain=True`).
- Inventing a parent for a command that was not registered on the given group.
- Changing how `env`, `input`, or `catch_exceptions` work when `parent` is omitted.
