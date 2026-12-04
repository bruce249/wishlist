"""Feature tests for an opt-in red Error: prefix."""

from __future__ import annotations

import click
from click.testing import CliRunner

STYLED = "\033[31mError:\033[0m"


def test_r1_click_exception_styles_error_prefix():
    @click.command(context_settings={"color_errors": True})
    def cli():
        raise click.ClickException("boom")

    result = CliRunner().invoke(cli, color=True)
    assert result.exit_code == 1
    assert result.output == f"{STYLED} boom\n"


def test_r1_message_body_is_not_styled():
    @click.command(context_settings={"color_errors": True})
    def cli():
        raise click.ClickException("Error: already")

    result = CliRunner().invoke(cli, color=True)
    assert result.exit_code == 1
    assert result.output == f"{STYLED} Error: already\n"
    assert result.output.count("\033") == 2


def test_r2_explicit_false_keeps_plain_error():
    @click.command(context_settings={"color_errors": False})
    def cli():
        raise click.ClickException("boom")

    result = CliRunner().invoke(cli, color=True)
    assert result.exit_code == 1
    assert result.output == "Error: boom\n"
    assert "\033" not in result.output


def test_r2_omitted_flag_is_false_on_context():
    ctx = click.Context(click.Command("cli"))
    assert ctx.color_errors is False


def test_r3_usage_error_styles_only_the_error_line():
    @click.command(context_settings={"color_errors": True})
    @click.option("--name", required=True)
    def cli(name):
        click.echo(name)

    result = CliRunner().invoke(cli, color=True)
    assert result.exit_code == 2
    head, sep, tail = result.output.partition(STYLED)
    assert sep == STYLED
    assert "Usage: cli [OPTIONS]" in head
    assert "Try 'cli --help' for help." in head
    assert "\033" not in head
    assert tail == " Missing option '--name'.\n"


def test_r3_bad_parameter_styles_only_the_prefix():
    @click.command(context_settings={"color_errors": True})
    @click.option("--count", type=int)
    def cli(count):
        click.echo(count)

    result = CliRunner().invoke(cli, ["--count", "nope"], color=True)
    assert result.exit_code == 2
    head, sep, tail = result.output.partition(STYLED)
    assert sep == STYLED
    assert "\033" not in head
    assert tail == " Invalid value for '--count': 'nope' is not a valid integer.\n"


def test_r4_show_envvar_hint_stays_unstyled():
    @click.command(context_settings={"color_errors": True})
    @click.option("--foo", envvar="bar", show_envvar=True, required=True)
    def cli(foo):
        click.echo(foo)

    result = CliRunner().invoke(cli, color=True)
    assert result.exit_code == 2
    assert result.output.endswith(f"{STYLED} Missing option '--foo' (env var: 'bar').\n")
    head, _, _ = result.output.partition(STYLED)
    assert "\033" not in head


def test_r4_runner_color_false_strips_the_prefix():
    @click.command(context_settings={"color_errors": True})
    @click.option("--foo", envvar="bar", show_envvar=True, required=True)
    def cli(foo):
        click.echo(foo)

    result = CliRunner().invoke(cli, color=False)
    assert result.exit_code == 2
    assert result.output.endswith("Error: Missing option '--foo' (env var: 'bar').\n")
    assert "\033" not in result.output


def test_r5_subcommand_inherits_group_flag():
    @click.group(context_settings={"color_errors": True})
    def cli():
        pass

    @cli.command()
    def sub():
        raise click.ClickException("boom")

    result = CliRunner().invoke(cli, ["sub"], color=True)
    assert result.exit_code == 1
    assert result.output == f"{STYLED} boom\n"


def test_r5_subcommand_false_overrides_group():
    @click.group(context_settings={"color_errors": True})
    def cli():
        pass

    @cli.command(context_settings={"color_errors": False})
    def sub():
        raise click.ClickException("boom")

    result = CliRunner().invoke(cli, ["sub"], color=True)
    assert result.exit_code == 1
    assert result.output == "Error: boom\n"
    assert "\033" not in result.output


def test_r6_context_rejects_non_boolean():
    command = click.Command("cli")
    with pytest_raises(TypeError, "color_errors must be a boolean"):
        click.Context(command, color_errors="yes")
    with pytest_raises(TypeError, "color_errors must be a boolean"):
        click.Context(command, color_errors=1)


def test_r6_command_settings_reject_non_boolean():
    @click.command(context_settings={"color_errors": "yes"})
    def cli():
        click.echo("ran")

    result = CliRunner().invoke(cli)
    assert result.exit_code == 1
    assert type(result.exception) is TypeError
    assert str(result.exception) == "color_errors must be a boolean"
    assert "Error:" not in result.output
    assert "ran" not in result.output


def pytest_raises(exc_type, message):
    import pytest

    return pytest.raises(exc_type, match=f"^{message}$")
