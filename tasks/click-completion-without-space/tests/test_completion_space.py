"""Feature tests for opt-in completion suggestions without a trailing space."""

from __future__ import annotations

import click
from click.shell_completion import BashComplete
from click.shell_completion import CompletionItem
from click.shell_completion import FishComplete
from click.shell_completion import PowerShellComplete
from click.shell_completion import ZshComplete
from click.testing import CliRunner
import pytest


def _completer(shell, cli):
    kinds = {
        "bash": BashComplete,
        "zsh": ZshComplete,
        "fish": FishComplete,
        "powershell": PowerShellComplete,
    }
    return kinds[shell](cli, {}, "cli", "_CLI_COMPLETE")


def test_r1_default_add_space_keeps_historical_format():
    cli = click.Command("cli")
    item = CompletionItem("notes")
    assert item.add_space is True
    assert _completer("bash", cli).format_completion(item) == "plain,notes"
    assert _completer("zsh", cli).format_completion(item) == "plain\nnotes\n_"
    assert _completer("fish", cli).format_completion(item) == "plain,notes"
    assert _completer("powershell", cli).format_completion(item) == "plain\nnotes\n_"


def test_r1_false_prefixes_type_for_every_shell():
    cli = click.Command("cli")
    item = CompletionItem("src", type="file", add_space=False)
    assert _completer("bash", cli).format_completion(item) == "nospace:file,src"
    assert _completer("zsh", cli).format_completion(item) == "nospace:file\nsrc\n_"
    assert _completer("fish", cli).format_completion(item) == "nospace:file,src"
    assert (
        _completer("powershell", cli).format_completion(item) == "nospace:file\nsrc\n_"
    )


def test_r2_option_flag_completion_omits_space():
    @click.command()
    @click.option("--json", is_flag=True, complete_add_space=False, help="emit json")
    @click.option("--yaml", is_flag=True, help="emit yaml")
    def cli(json, yaml):
        pass

    env = {
        "COMP_WORDS": "cli --j",
        "COMP_CWORD": "1",
        "_CLI_COMPLETE": "bash_complete",
    }
    result = CliRunner().invoke(cli, env=env)
    assert result.output == "nospace:plain,--json\n"


def test_r2_default_option_flag_still_uses_plain():
    @click.command()
    @click.option("--yaml", is_flag=True, complete_add_space=True, help="emit yaml")
    def cli(yaml):
        pass

    env = {
        "COMP_WORDS": "cli --y",
        "COMP_CWORD": "1",
        "_CLI_COMPLETE": "bash_complete",
    }
    result = CliRunner().invoke(cli, env=env)
    assert result.output == "plain,--yaml\n"
    assert cli.params[0].complete_add_space is True


def test_r3_string_completions_use_option_flag():
    def complete(ctx, param, incomplete):
        return [item for item in ("red", "blue") if item.startswith(incomplete)]

    @click.command()
    @click.option("--color", shell_complete=complete, complete_add_space=False)
    def cli(color):
        pass

    env = {
        "COMP_WORDS": "cli --color",
        "COMP_CWORD": "2",
        "_CLI_COMPLETE": "bash_complete",
    }
    result = CliRunner().invoke(cli, env=env)
    assert result.output == "nospace:plain,red\nnospace:plain,blue\n"


def test_r3_completion_items_keep_their_own_flag():
    def complete(ctx, param, incomplete):
        return [
            CompletionItem("red", add_space=True),
            CompletionItem("blue", help="the sea", add_space=False),
        ]

    @click.command()
    @click.option("--color", shell_complete=complete, complete_add_space=False)
    def cli(color):
        pass

    env = {
        "COMP_WORDS": "cli --color",
        "COMP_CWORD": "2",
        "_CLI_COMPLETE": "zsh_complete",
    }
    result = CliRunner().invoke(cli, env=env)
    assert result.output == "plain\nred\n_\nnospace:plain\nblue\nthe sea\n"


def test_r4_help_is_kept_when_space_is_suppressed():
    cli = click.Command("cli")
    item = CompletionItem("notes", help="first\nsecond\tthird", add_space=False)
    assert (
        _completer("fish", cli).format_completion(item)
        == "nospace:plain,notes\tfirst\\nsecond third"
    )
    assert (
        _completer("zsh", cli).format_completion(item)
        == "nospace:plain\nnotes\nfirst\nsecond\tthird"
    )
    assert (
        _completer("powershell", cli).format_completion(item)
        == "nospace:plain\nnotes\nfirst second\tthird"
    )


def test_r4_hidden_skipped_and_multiple_still_completes():
    @click.command()
    @click.option("--tag", multiple=True, complete_add_space=False, help="a tag")
    @click.option("--secret", hidden=True, complete_add_space=False, help="nope")
    def cli(tag, secret):
        pass

    env = {
        "COMP_WORDS": "cli --tag red --",
        "COMP_CWORD": "3",
        "_CLI_COMPLETE": "zsh_complete",
    }
    result = CliRunner().invoke(cli, env=env)
    assert result.output == (
        "nospace:plain\n--tag\na tag\n"
        "plain\n--help\nShow this message and exit.\n"
    )
    assert "--secret" not in result.output


def test_r5_bash_and_zsh_source_request_no_space():
    cli = click.Command("cli")
    bash = _completer("bash", cli).source()
    zsh = _completer("zsh", cli).source()
    assert "compopt -o nospace" in bash
    assert "${type#nospace:}" in bash
    assert "compadd -S ''" in zsh
    assert '${type#nospace:}' in zsh


def test_r5_fish_and_powershell_source_recognize_prefix():
    cli = click.Command("cli")
    fish = _completer("fish", cli).source()
    powershell = _completer("powershell", cli).source()
    assert 'string match -q "nospace:*"' in fish
    assert "StartsWith('nospace:')" in powershell
    assert "Substring(8)" in powershell


def test_r6_completion_item_rejects_non_boolean():
    with pytest.raises(TypeError, match="^add_space must be a boolean$"):
        CompletionItem("notes", add_space="no")
    with pytest.raises(TypeError, match="^add_space must be a boolean$"):
        CompletionItem("notes", add_space=1)


def test_r6_option_rejects_non_boolean():
    with pytest.raises(TypeError, match="^complete_add_space must be a boolean$"):
        click.Option(["--json"], complete_add_space="no")

    with pytest.raises(TypeError, match="^complete_add_space must be a boolean$"):

        @click.command()
        @click.option("--json", complete_add_space=1)
        def cli(json):
            pass
