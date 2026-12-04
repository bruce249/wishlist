"""Feature tests for invoking a subcommand with its parent group's options."""

from __future__ import annotations

import click
from click.testing import CliRunner
import pytest


def _app():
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

    return cli, greet


def test_r1_parent_args_reach_the_group_callback():
    cli, greet = _app()
    result = CliRunner().invoke(
        greet,
        ["--name", "Ada"],
        parent=cli,
        parent_args=["--config", "file.cfg"],
    )
    assert result.exception is None
    assert result.exit_code == 0
    assert result.output == "file.cfg:file.cfg:Ada\n"


def test_r1_parent_context_is_the_group():
    cli, greet = _app()
    seen = {}

    @cli.command(name="look")
    @click.pass_context
    def look(ctx):
        seen["parent_command"] = ctx.parent.command.name
        seen["info_name"] = ctx.info_name

    result = CliRunner().invoke(look, parent=cli, parent_args=["--config", "x"])
    assert result.exit_code == 0
    assert seen == {"parent_command": "cli", "info_name": "look"}


def test_r2_omitted_parent_args_use_the_default():
    cli, greet = _app()
    result = CliRunner().invoke(greet, ["--name", "Ada"], parent=cli)
    assert result.exit_code == 0
    assert result.output == "none:none:Ada\n"


def test_r2_string_parent_args_are_split():
    cli, greet = _app()
    result = CliRunner().invoke(
        greet, "--name Ada", parent=cli, parent_args="--config from-string"
    )
    assert result.exit_code == 0
    assert result.output == "from-string:from-string:Ada\n"


def test_r3_parent_envvar_is_used():
    @click.group()
    @click.option("--config", envvar="APP_CONFIG", default="none")
    @click.pass_context
    def cli(ctx, config):
        ctx.obj = config

    @cli.command()
    @click.pass_context
    def greet(ctx):
        click.echo(ctx.obj)

    result = CliRunner().invoke(greet, parent=cli, env={"APP_CONFIG": "from-env"})
    assert result.exit_code == 0
    assert result.output == "from-env\n"


def test_r3_standalone_mode_still_returns_the_value():
    cli, greet = _app()

    @cli.command(name="value")
    def value():
        return "ok"

    result = CliRunner().invoke(
        value,
        parent=cli,
        parent_args=["--config", "z"],
        standalone_mode=False,
    )
    assert result.exit_code == 0
    assert result.return_value == "ok"


def test_r4_unknown_parent_option_is_a_usage_error():
    cli, greet = _app()
    called = {"yes": False}

    @cli.command(name="mark")
    def mark():
        called["yes"] = True

    result = CliRunner().invoke(mark, parent=cli, parent_args=["--nope"])
    assert result.exit_code == 2
    assert "Error: No such option '--nope'." in result.output
    assert called["yes"] is False


def test_r4_missing_required_parent_option():
    @click.group()
    @click.option("--config", required=True)
    def cli(config):
        pass

    @cli.command()
    def greet():
        click.echo("ran")

    result = CliRunner().invoke(greet, parent=cli)
    assert result.exit_code == 2
    assert "Error: Missing option '--config'." in result.output
    assert "ran" not in result.output


def test_r5_parent_args_require_a_parent():
    cli, greet = _app()
    with pytest.raises(TypeError, match="^parent is required when parent_args is set$"):
        CliRunner().invoke(greet, parent_args=["--config", "x"])


def test_r5_parent_must_be_a_group():
    cli, greet = _app()
    plain = click.Command("plain", callback=lambda: None)
    with pytest.raises(TypeError, match="^parent must be a Group$"):
        CliRunner().invoke(greet, parent=plain)


def test_r6_unregistered_command_raises_usage_error():
    cli, greet = _app()
    other = click.Command("other", callback=lambda: None)
    with pytest.raises(click.UsageError, match="^'other' is not a command on 'cli'.$"):
        CliRunner().invoke(other, parent=cli)


def test_r6_first_sorted_name_is_used():
    @click.group()
    def cli():
        pass

    @cli.command(name="zebra")
    @click.pass_context
    def greet(ctx):
        click.echo(ctx.info_name)

    cli.add_command(greet, name="alpha")
    result = CliRunner().invoke(greet, parent=cli)
    assert result.exit_code == 0
    assert result.output == "alpha\n"
