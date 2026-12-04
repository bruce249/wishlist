# Configurable stdout/stderr via Context Variables

## Background
Users need to override the standard output and error streams used by Click's `echo` and other output functions on a per-context basis, especially when embedding Click in environments like Telnet servers or other concurrent contexts. Currently, the only way involves manipulating private APIs, which risks breakage across versions. A public mechanism is needed that works with context variables to allow safe, isolated stream redirection without affecting global state.

## Requirements
R1. A new context setting named `stdout` allows specifying a `TextIO` instance to use for output instead of the default stdout.  
R2. A new context setting named `stderr` allows specifying a `TextIO` instance to use for error output instead of the default stderr.  
R3. When either `stdout` or `stderr` is set in the context, all calls to `click.echo`, `click.secho`, and similar output functions use those streams instead of the system defaults.  
R4. If neither `stdout` nor `stderr` is set, `click.echo` keeps the stream selection it has today.
R5. Setting a non-TextIO object as `stdout` or `stderr` raises a `TypeError` with message `"stdout must be a TextIO instance"` or `"stderr must be a TextIO instance"`.
R6. `click.echo(..., file=some_file)` writes to `some_file` even when the context has `stdout` or `stderr` set.
R7. `click.echo(..., err=True)` writes to the context `stderr` when `file` is omitted and `stderr` is set. `click.secho` follows the same rules because it forwards `file` and `err` to `click.echo`.

## Public interface
`click.Context` gains two attributes, both defaulting to `None`:

- `stdout: TextIO | None`
- `stderr: TextIO | None`

`Context.scope` keeps its existing positional argument and gains two keyword-only arguments:

```python
def scope(self, cleanup: bool = True, *, stdout: TextIO | None = None, stderr: TextIO | None = None):
    ...
```

`scope(stdout=stream)` sets `Context.stdout` to that stream and makes the context current for the block. The attribute stays set after the block. `scope(False)` still means `cleanup=False`. Passing `stdout` or `stderr` as a keyword does not change `cleanup`.

`click.echo` and `click.secho` stay importable from `click`. They read the current context, the one `Context.scope` pushes.

## Examples
```python
from io import StringIO
import click

@click.command()
def hello():
    click.echo("Hello")

ctx = click.Context(hello)
out = StringIO()

with ctx.scope(stdout=out):
    click.echo("Captured")

assert out.getvalue() == "Captured\n"
assert ctx.stdout is out

# Without context override, uses sys.stdout
click.echo("Not captured")
```

## Compatibility
Behaviour not described above must not change. All existing tests must keep passing.

## Out of scope
- Changes to how `nargs`, `multiple`, `envvar`, or help generation work.
- Adding support for asynchronous I/O objects.
- Modifying default behaviors of commands not explicitly opting into this feature.
