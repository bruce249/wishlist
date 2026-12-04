# Custom prompt text

## Background
Click builds prompt and confirmation questions with one fixed layout: the label, then choices, then a default, then a suffix. Programs that need a different layout have to replace a private helper. A public hook should let the caller supply the exact prompt text while leaving the default layout in place for everyone else.

## Requirements
R1. When `prompt_builder` is passed to `click.prompt`, the text shown to the user is exactly the string the builder returns. Click does not append a suffix, a default, or a choice list after that string.
R2. `click.prompt` calls the builder with six positional arguments, in this order: the prompt text, the prompt suffix, the `show_default` value, the `default` value, the `show_choices` value, and the `type`. The defaults are suffix `": "`, `show_default=True`, `show_choices=True`, and `type=None`. A string passed as `show_default` is forwarded as that string, not as a formatted preview.
R3. `@click.option(..., prompt=True, prompt_builder=fn)` and `click.Option(..., prompt_builder=fn)` use that builder when the option prompts. The text argument is the prompt text Click already uses for the option. With `prompt=True` and no custom prompt string, that text is the option name with underscores replaced by spaces and the first character capitalized (`color` becomes `Color`). The `type` argument is the option's type object. The `show_choices` argument is the option's `show_choices` value.
R4. The builder is not called when the option value is given on the command line, and it is not called when the value comes from the option's `envvar`.
R5. If the builder returns anything other than a `str`, Click raises `TypeError` with the message `prompt_builder must return a string`. This holds for `click.prompt`, `click.confirm`, and an option prompt.
R6. `click.prompt(..., confirmation_prompt=True)` calls the builder a second time. That call's text is `Repeat for confirmation`, its suffix is the same prompt suffix, `show_default` is `False`, `default` is `None`, `show_choices` is `True`, and `type` is `None`. When `confirmation_prompt` is a string, that string is the text of the second call.
R7. `click.confirm(..., prompt_builder=fn)` calls the builder once before reading input. The `default` argument is `Y/n` when `default` is `True`, `y/N` when `default` is `False`, and `y/n` when `default` is `None`. The other arguments are the question text, the suffix (default `": "`), the `show_default` flag (default `True`), `show_choices=True`, and `type=None`.

## Public interface
`prompt_builder` is a keyword-only argument of `click.prompt` and `click.confirm`, defaulting to `None`. It is also a parameter of `click.option` and `click.Option`, defaulting to `None`.

```python
builder(text: str, suffix: str, show_default: bool | str, default: object | None, show_choices: bool, type: object | None) -> str
```

`click.prompt`, `click.confirm`, `click.option`, and `click.Option` stay importable from `click`. Omitting `prompt_builder` keeps today's prompt text.

## Examples
```python
import click
from click.testing import CliRunner

def builder(text, suffix, show_default, default, show_choices, type):
    return "ASK"

@click.command()
def ask():
    click.echo(click.prompt("Name", default="Ada", prompt_builder=builder))

result = CliRunner().invoke(ask, input="Sam\n")
assert "ASK" in result.output
assert "Name: " not in result.output
assert "Sam" in result.output

@click.command()
@click.option("--color", type=click.Choice(["red", "blue"]), prompt=True, prompt_builder=builder)
def paint(color):
    click.echo(color)

result = CliRunner().invoke(paint, input="red\n")
assert "ASK" in result.output
assert "(red, blue)" not in result.output
```

## Compatibility
Behaviour not described above must not change. All existing tests must keep passing.

## Out of scope
- Changing the prompt layout used when `prompt_builder` is omitted.
- Shell completion, help pages, and styling of prompt text.
- Hidden input and password display.
