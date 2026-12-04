# Completion suggestions without a trailing space

## Background
Shell completion in Click always lets the shell insert a space after a suggestion. That is wrong for path fragments and for any token the user still needs to extend. A suggestion should be able to opt out of that space, and an option should be able to opt out for its own names, without changing suggestions that do not opt out.

## Requirements
R1. `CompletionItem` takes a keyword-only `add_space` argument that defaults to `True`. `CompletionItem("notes").add_space` is `True`, and the four built-in formatters keep today's text: bash `plain,notes`, zsh `plain\nnotes\n_`, fish `plain,notes`, and PowerShell `plain\nnotes\n_`. `add_space=False` prefixes the type with `nospace:`. `CompletionItem("src", type="file", add_space=False)` formats as bash `nospace:file,src`, zsh `nospace:file\nsrc\n_`, fish `nospace:file,src`, and PowerShell `nospace:file\nsrc\n_`.
R2. `click.option` and `click.Option` take `complete_add_space`, defaulting to `True`. When Click completes that option's own flag names, the `CompletionItem` uses this flag. A command with `--json` (`is_flag=True`, `complete_add_space=False`, help `emit json`) and `--yaml` (`is_flag=True`), completed for bash with `COMP_WORDS="cli --j"` and `COMP_CWORD="1"`, prints `nospace:plain,--json` and a newline. The same setup for `--yaml` with `complete_add_space=True`, `COMP_WORDS="cli --y"`, prints `plain,--yaml` and a newline. The option's `complete_add_space` attribute is that boolean.
R3. Strings returned from an option's `shell_complete` function become `CompletionItem` values that use the option's `complete_add_space`. `CompletionItem` objects returned from that function keep the `add_space` they were given, even when it disagrees with the option. For `--color` with `complete_add_space=False` whose function returns the strings `red` and `blue`, bash completion with `COMP_WORDS="cli --color"` and `COMP_CWORD="2"` prints `nospace:plain,red\nnospace:plain,blue\n`. If that function instead returns `CompletionItem("red", add_space=True)` and `CompletionItem("blue", help="the sea", add_space=False)`, zsh completion prints `plain\nred\n_\nnospace:plain\nblue\nthe sea\n`.
R4. Help text stays attached when space is suppressed. `CompletionItem("notes", help="first\nsecond\tthird", add_space=False)` formats as fish `nospace:plain,notes\tfirst\\nsecond third`, zsh `nospace:plain\nnotes\nfirst\nsecond\tthird`, and PowerShell `nospace:plain\nnotes\nfirst second\tthird`. A hidden option is still omitted. An option with `multiple=True` is still offered after it has already been used, and it still honors `complete_add_space`. For a command with `--tag` (`multiple=True`, `complete_add_space=False`, help `a tag`) and a hidden `--secret` (`complete_add_space=False`), zsh completion of `COMP_WORDS="cli --tag red --"` and `COMP_CWORD="3"` prints `nospace:plain\n--tag\na tag\nplain\n--help\nShow this message and exit.\n` and does not mention `--secret`. The default help option stays `plain`.
R5. The installed completion scripts recognize the prefix. Bash source contains `compopt -o nospace` and `${type#nospace:}`. Zsh source contains `compadd -S ''` and `${type#nospace:}`. Fish source contains `string match -q "nospace:*"`. PowerShell source contains `StartsWith('nospace:')` and `Substring(8)`. Suggestions that do not opt out keep the historical type token, so existing completion output is unchanged.
R6. A non-boolean `add_space` raises `TypeError` with the message `add_space must be a boolean`. This includes the string `no` and the integer `1`. A non-boolean `complete_add_space` raises `TypeError` with the message `complete_add_space must be a boolean`, both from `click.Option([...], complete_add_space="no")` and from `@click.option("--json", complete_add_space=1)`.

The installed completion scripts for bash and zsh must include `compopt -o nospace` and `${type#nospace:}` in their source output.

The installed completion scripts for fish and PowerShell must include `string match -q "nospace:*"`, `StartsWith('nospace:')`, and `Substring(8)` in their source output.

## Public interface
`add_space` is a keyword-only argument of `click.shell_completion.CompletionItem`, defaulting to `True`. `complete_add_space` is an argument of `click.option` and `click.Option`, defaulting to `True`. `CompletionItem` is importable from `click.shell_completion`. `click.option` and `click.Option` stay importable from `click`.

## Examples
```python
import click
from click.shell_completion import BashComplete, CompletionItem
from click.testing import CliRunner

item = CompletionItem("src/", type="plain", add_space=False)
cli = click.Command("tool")
assert BashComplete(cli, {}, "tool", "_TOOL_COMPLETE").format_completion(item) == "nospace:plain,src/"

@click.command()
@click.option("--path", complete_add_space=False, help="partial path")
def tool(path):
    click.echo(path)

env = {"COMP_WORDS": "tool --p", "COMP_CWORD": "1", "_TOOL_COMPLETE": "bash_complete"}
result = CliRunner().invoke(tool, env=env)
assert result.output == "nospace:plain,--path\n"
```

## Compatibility
Behaviour not described above must not change. All existing tests must keep passing. Omitting `add_space` and `complete_add_space` keeps today's completion text and today's shell scripts' handling of `plain`, `file`, and `dir`.

## Out of scope
- Changing how file and directory completions ask the shell to list filesystem entries, aside from recognizing a `nospace:` prefix in front of those types.
- Help pages, prompts, and exception formatting.
