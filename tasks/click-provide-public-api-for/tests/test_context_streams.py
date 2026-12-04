import io

import pytest

import click


def _command():
    @click.command()
    def hello():
        click.echo("Hello")

    return hello


def test_r1_scope_stdout_captures_echo():
    hello = _command()
    ctx = click.Context(hello)
    out = io.StringIO()
    with ctx.scope(stdout=out):
        click.echo("Captured")
    assert out.getvalue() == "Captured\n"
    assert ctx.stdout is out


def test_r1_assigned_stdout_is_used_while_current():
    hello = _command()
    ctx = click.Context(hello)
    out = io.StringIO()
    ctx.stdout = out
    with ctx.scope():
        click.echo("X")
    assert out.getvalue() == "X\n"


def test_r2_scope_stderr_captures_err_echo():
    hello = _command()
    ctx = click.Context(hello)
    err = io.StringIO()
    with ctx.scope(stderr=err):
        click.echo("bad", err=True)
    assert err.getvalue() == "bad\n"
    assert ctx.stderr is err


def test_r2_assigned_stderr_is_used_while_current():
    hello = _command()
    ctx = click.Context(hello)
    err = io.StringIO()
    ctx.stderr = err
    with ctx.scope():
        click.echo("bad", err=True)
    assert err.getvalue() == "bad\n"


def test_r3_secho_uses_context_stdout():
    hello = _command()
    ctx = click.Context(hello)
    out = io.StringIO()
    with ctx.scope(stdout=out):
        click.secho("Hi")
    assert out.getvalue() == "Hi\n"


def test_r3_stdout_and_stderr_are_independent():
    hello = _command()
    ctx = click.Context(hello)
    out = io.StringIO()
    err = io.StringIO()
    with ctx.scope(stdout=out, stderr=err):
        click.echo("o")
        click.echo("e", err=True)
    assert out.getvalue() == "o\n"
    assert err.getvalue() == "e\n"


def test_r4_unset_context_keeps_attributes_empty():
    hello = _command()
    ctx = click.Context(hello)
    with ctx.scope():
        assert ctx.stdout is None
        assert ctx.stderr is None


def test_r5_scope_rejects_non_text_stdout():
    hello = _command()
    ctx = click.Context(hello)
    with pytest.raises(TypeError) as caught:
        with ctx.scope(stdout=123):
            pass
    assert str(caught.value) == "stdout must be a TextIO instance"


def test_r5_assignment_rejects_non_text_stderr():
    hello = _command()
    ctx = click.Context(hello)
    with pytest.raises(TypeError) as caught:
        ctx.stderr = object()
    assert str(caught.value) == "stderr must be a TextIO instance"


def test_r6_explicit_file_beats_context_stdout():
    hello = _command()
    ctx = click.Context(hello)
    out = io.StringIO()
    chosen = io.StringIO()
    with ctx.scope(stdout=out):
        click.echo("file", file=chosen)
    assert chosen.getvalue() == "file\n"
    assert out.getvalue() == ""


def test_r6_explicit_file_beats_context_stderr():
    hello = _command()
    ctx = click.Context(hello)
    err = io.StringIO()
    chosen = io.StringIO()
    with ctx.scope(stderr=err):
        click.echo("file", err=True, file=chosen)
    assert chosen.getvalue() == "file\n"
    assert err.getvalue() == ""


def test_r7_err_flag_uses_stderr_not_stdout():
    hello = _command()
    ctx = click.Context(hello)
    out = io.StringIO()
    err = io.StringIO()
    with ctx.scope(stdout=out, stderr=err):
        click.echo("bad", err=True)
    assert out.getvalue() == ""
    assert err.getvalue() == "bad\n"


def test_r7_secho_err_uses_stderr():
    hello = _command()
    ctx = click.Context(hello)
    err = io.StringIO()
    with ctx.scope(stderr=err):
        click.secho("bad", err=True)
    assert err.getvalue() == "bad\n"


def test_scope_positional_cleanup_still_works():
    hello = _command()
    ctx = click.Context(hello)
    out = io.StringIO()
    with ctx.scope(False, stdout=out):
        click.echo("ok")
    assert out.getvalue() == "ok\n"
