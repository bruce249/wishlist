import click
import pytest
from click.testing import CliRunner


def _builder(calls, shown="ASK"):
    def builder(text, suffix, show_default, default, show_choices, type):
        calls.append((text, suffix, show_default, default, show_choices, type))
        return shown

    return builder


def test_r1_builder_string_is_the_prompt():
    calls = []

    @click.command()
    def ask():
        click.echo(click.prompt("Name", default="Ada", prompt_builder=_builder(calls)))

    result = CliRunner().invoke(ask, input="Sam\n")
    assert result.exception is None
    assert calls
    assert "ASK" in result.output
    assert "Sam" in result.output


def test_r1_builder_string_is_not_rewritten():
    calls = []

    @click.command()
    def ask():
        click.echo(click.prompt("Name", default="Ada", prompt_builder=_builder(calls, "ASK")))

    result = CliRunner().invoke(ask, input="Sam\n")
    assert result.exception is None
    assert "ASK" in result.output
    assert "Name: " not in result.output


def test_r2_prompt_passes_six_arguments():
    calls = []

    @click.command()
    def ask():
        click.prompt(
            "Name",
            default="Ada",
            show_default="custom",
            prompt_suffix="? ",
            prompt_builder=_builder(calls),
        )

    result = CliRunner().invoke(ask, input="Ada\n")
    assert result.exception is None
    assert calls[0] == ("Name", "? ", "custom", "Ada", True, None)


def test_r2_show_default_and_choice_type_are_forwarded():
    calls = []
    kind = click.Choice(["a", "b"])

    @click.command()
    def ask():
        click.prompt(
            "Group",
            default="a",
            type=kind,
            show_choices=False,
            prompt_builder=_builder(calls),
        )

    result = CliRunner().invoke(ask, input="a\n")
    assert result.exception is None
    text, suffix, show_default, default, show_choices, received = calls[0]
    assert (text, suffix, show_default, default, show_choices) == ("Group", ": ", True, "a", False)
    assert received.choices == ("a", "b")


def test_r3_option_prompt_uses_builder():
    calls = []

    @click.command()
    @click.option("--color", type=click.Choice(["red", "blue"]), prompt=True, prompt_builder=_builder(calls, "PICK"))
    def paint(color):
        click.echo(color)

    result = CliRunner().invoke(paint, input="red\n")
    assert result.exception is None
    assert calls[0][0] == "Color"
    assert calls[0][5].choices == ("red", "blue")
    assert calls[0][4] is True
    assert "PICK" in result.output
    assert "(red, blue)" not in result.output
    assert "red" in result.output


def test_r3_option_show_choices_false_is_forwarded():
    calls = []

    @click.command()
    @click.option(
        "--color",
        type=click.Choice(["red", "blue"]),
        prompt=True,
        show_choices=False,
        prompt_builder=_builder(calls, "PICK"),
    )
    def paint(color):
        click.echo(color)

    result = CliRunner().invoke(paint, input="red\n")
    assert result.exception is None
    assert calls[0][4] is False
    assert calls[0][0] == "Color"
    assert "PICK" in result.output
    assert "(red, blue)" not in result.output


def test_r4_cli_value_skips_builder():
    calls = []

    @click.command()
    @click.option("--name", prompt=True, prompt_builder=_builder(calls))
    def greet(name):
        click.echo(name)

    result = CliRunner().invoke(greet, ["--name", "Ada"])
    assert result.exception is None
    assert calls == []
    assert "Ada" in result.output


def test_r4_envvar_skips_builder():
    calls = []

    @click.command()
    @click.option("--name", prompt=True, envvar="WISH_PROMPT_NAME", prompt_builder=_builder(calls))
    def greet(name):
        click.echo(name)

    result = CliRunner().invoke(greet, env={"WISH_PROMPT_NAME": "Ada"})
    assert result.exception is None
    assert calls == []
    assert "Ada" in result.output


def test_r5_int_return_raises_type_error():
    def builder(text, suffix, show_default, default, show_choices, type):
        return 5

    with pytest.raises(TypeError) as caught:
        click.prompt("Name", prompt_builder=builder)
    assert str(caught.value) == "prompt_builder must return a string"


def test_r5_confirm_none_return_raises_type_error():
    def builder(text, suffix, show_default, default, show_choices, type):
        return None

    with pytest.raises(TypeError) as caught:
        click.confirm("Delete", prompt_builder=builder)
    assert str(caught.value) == "prompt_builder must return a string"


def test_r6_confirmation_second_call_uses_repeat_text():
    calls = []

    @click.command()
    def ask():
        click.echo(click.prompt("Password", confirmation_prompt=True, prompt_builder=_builder(calls)))

    result = CliRunner().invoke(ask, input="secret\nsecret\n")
    assert result.exception is None
    assert calls[0][0] == "Password"
    assert calls[1][0] == "Repeat for confirmation"
    assert calls[1][1] == ": "
    assert calls[1][2] is False
    assert calls[1][3] is None
    assert calls[1][4] is True
    assert calls[1][5] is None


def test_r6_custom_confirmation_text_is_passed():
    calls = []

    @click.command()
    def ask():
        click.echo(
            click.prompt(
                "Password",
                confirmation_prompt="Again",
                prompt_suffix="> ",
                prompt_builder=_builder(calls),
            )
        )

    result = CliRunner().invoke(ask, input="secret\nsecret\n")
    assert result.exception is None
    assert calls[1][0] == "Again"
    assert calls[1][1] == "> "


def test_r7_confirm_false_default_passes_yn():
    calls = []

    @click.command()
    def ask():
        answer = click.confirm("Delete", default=False, prompt_builder=_builder(calls, "GO"))
        click.echo("yes" if answer else "no")

    result = CliRunner().invoke(ask, input="n\n")
    assert result.exception is None
    assert calls[0][0] == "Delete"
    assert calls[0][1] == ": "
    assert calls[0][2] is True
    assert calls[0][3] == "y/N"
    assert calls[0][4] is True
    assert calls[0][5] is None
    assert "GO" in result.output
    assert "no" in result.output


def test_r7_confirm_true_default_passes_yn():
    calls = []

    @click.command()
    def ask():
        answer = click.confirm("Delete", default=True, prompt_builder=_builder(calls, "GO"))
        click.echo("yes" if answer else "no")

    result = CliRunner().invoke(ask, input="\n")
    assert result.exception is None
    assert calls[0][3] == "Y/n"
    assert "yes" in result.output


def test_r7_confirm_none_default_passes_yn():
    calls = []

    @click.command()
    def ask():
        answer = click.confirm("Delete", default=None, prompt_builder=_builder(calls, "GO"))
        click.echo("yes" if answer else "no")

    result = CliRunner().invoke(ask, input="y\n")
    assert result.exception is None
    assert calls[0][3] == "y/n"
    assert "yes" in result.output
