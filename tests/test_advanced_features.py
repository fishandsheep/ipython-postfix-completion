"""Tests for sub-expression completion, snippet stops, Vi mode, menu UX, and magics."""

from __future__ import annotations

import pytest
from IPython import get_ipython
from IPython.core.completer import provisionalcompleter
from IPython.core.error import UsageError
from IPython.terminal.ptutils import IPythonPTCompleter
from prompt_toolkit import PromptSession
from prompt_toolkit.buffer import Buffer
from prompt_toolkit.document import Document
from prompt_toolkit.enums import EditingMode
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput

import ipython_postfix_completion as postfix
from ipython_postfix_completion import smart_tab


def _run_prompt_keys(keys: str, *, editing_mode=EditingMode.EMACS, state=None) -> str:
    with create_pipe_input() as pipe_input:
        pipe_input.send_text(keys)
        session = PromptSession(
            input=pipe_input,
            output=DummyOutput(),
            editing_mode=editing_mode,
            key_bindings=postfix._make_key_bindings(state),
        )
        return session.prompt()


def _completion_texts(text: str) -> list[str]:
    ip = get_ipython()
    ip.Completer.use_jedi = False
    with provisionalcompleter():
        return [
            completion.text
            for completion in ip.Completer.completions(text=text, offset=len(text))
            if completion.type == "postfix"
        ]


# ---------------------------------------------------------------------------
# Stale placeholder state, cancellation, and undo
# ---------------------------------------------------------------------------


def test_buffer_reset_clears_stale_placeholder_state():
    buffer = Buffer(document=Document("items.for", cursor_position=len("items.for")))
    assert postfix._expand_buffer(buffer)
    assert postfix._has_active_placeholder(buffer)

    buffer.exit_selection()
    buffer.reset()
    buffer.insert_text("x = 1")

    assert not postfix._has_active_placeholder(buffer)


def test_cursor_movement_outside_placeholder_clears_state():
    buffer = Buffer(document=Document("items.for", cursor_position=len("items.for")))
    assert postfix._expand_buffer(buffer)
    buffer.exit_selection()
    buffer.cursor_position = 0  # Before `for `

    assert not postfix._has_active_placeholder(buffer)


def test_escape_cancels_active_placeholder_without_deleting_text():
    buffer = Buffer(document=Document("items.for", cursor_position=len("items.for")))
    assert postfix._expand_buffer(buffer)
    assert postfix._cancel_placeholder(buffer)
    assert buffer.text == "for item in items:\n    pass"
    assert buffer.selection_state is None
    assert not postfix._has_active_placeholder(buffer)


def test_undo_after_expand_restores_original_expression():
    buffer = Buffer(document=Document("items.for", cursor_position=len("items.for")))
    assert postfix._expand_buffer(buffer)
    assert buffer.text == "for item in items:\n    pass"

    buffer.undo()
    assert buffer.text == "items.for"


def test_typing_last_stop_allows_enter_to_submit():
    result = _run_prompt_keys("items.for\tx\tprint(x)\r")
    assert result == "for x in items:\n    print(x)"


# ---------------------------------------------------------------------------
# Vi mode support
# ---------------------------------------------------------------------------


def test_vi_mode_replaces_selected_placeholder_with_x_and_advances():
    # In Vi visual mode, 'x' would normally delete the selection and enter
    # normal mode; with our fix it replaces the placeholder and stays in insert.
    result = _run_prompt_keys(
        "items.for\tx\tprint(x)\r",
        editing_mode=EditingMode.VI,
    )
    assert result == "for x in items:\n    print(x)"


def test_vi_mode_replaces_var_placeholder_with_vi_command_letters():
    result = _run_prompt_keys(
        '"hello".var\tdata\r',
        editing_mode=EditingMode.VI,
    )
    assert result == 'data = "hello"'


def test_vi_mode_backspace_clears_selected_placeholder_and_stays_in_insert():
    result = _run_prompt_keys(
        '"hello".var\t\x7fmsg\r',
        editing_mode=EditingMode.VI,
    )
    assert result == 'msg = "hello"'


def test_vi_normal_mode_dot_is_not_hijacked():
    # Type "abc", press Escape (normal mode), press 'x' (delete 'c'), press '.'
    # (must NOT insert a literal '.' in Vi normal mode), then Enter to submit.
    result = _run_prompt_keys("abc\x1bx.\r", editing_mode=EditingMode.VI)
    assert "." not in result
    assert result in {"a", "ab"}


# ---------------------------------------------------------------------------
# Sub-expression / inline postfix completion
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "source, expected",
    [
        ("x = items.len", "x = len(items)"),
        ("x += items.len", "x += len(items)"),
        ("print(items.len", "print(len(items)"),
        ("foo(a, b.str", "foo(a, str(b)"),
        ("foo(key=val.repr", "foo(key=repr(val)"),
        ("return x.not", "return not x"),
        ("if cond.not", "if not cond"),
        ("if a and b.not", "if a and not b"),
        ("for i in n.range", "for i in range(n)"),
        ("res = task.await", "res = await task"),
        ("data = [x.str", "data = [str(x)"),
        ('data = {"k": v.int', 'data = {"k": int(v)'),
        ("x = obj.attr(1, 2)[0].len", "x = len(obj.attr(1, 2)[0])"),
        ("x = a + b.str", "x = a + str(b)"),
        ("x .len", "len(x)"),
    ],
)
def test_subexpression_postfix_expansion(source: str, expected: str):
    buffer = Buffer(document=Document(source, cursor_position=len(source)))
    assert postfix._expand_buffer(buffer)
    assert buffer.text == expected


@pytest.mark.parametrize(
    "source",
    [
        "x = 1.print",
        "x = items.for",
        "x = items.if",
        "x = items.var",
        "import os.len",
        "from os.len",
        "def foo.len",
        'print("x.len',
        "x # comment.len",
    ],
)
def test_subexpression_rejects_statement_templates_and_invalid_contexts(source: str):
    buffer = Buffer(document=Document(source, cursor_position=len(source)))
    assert not postfix._expand_buffer(buffer)
    assert buffer.text == source


# ---------------------------------------------------------------------------
# New built-ins and unified snippet placeholder engine
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "source, expected",
    [
        ("x.ifn", "if x is None:\n    pass"),
        ("x.ifnn", "if x is not None:\n    pass"),
        ("call().try", "try:\n    call()\nexcept Exception as exc:\n    pass"),
        ("x.bool", "bool(x)"),
        ("x.int", "int(x)"),
        ("x.float", "float(x)"),
        ("x.repr", "repr(x)"),
        ("items.sorted", "sorted(items)"),
    ],
)
def test_new_builtin_templates_expand(source: str, expected: str):
    buffer = Buffer(document=Document(source, cursor_position=len(source)))
    assert postfix._expand_buffer(buffer)
    assert buffer.text == expected


def test_try_template_tab_stops():
    buffer = Buffer(document=Document("call().try", cursor_position=len("call().try")))
    assert postfix._expand_buffer(buffer)
    assert buffer.text == "try:\n    call()\nexcept Exception as exc:\n    pass"
    start, end = next(buffer.document.selection_ranges())
    assert buffer.text[start:end] == "Exception"

    assert postfix._accept_placeholder(buffer)
    start, end = next(buffer.document.selection_ranges())
    assert buffer.text[start:end] == "exc"

    assert postfix._accept_placeholder(buffer)
    start, end = next(buffer.document.selection_ranges())
    assert buffer.text[start:end] == "pass"


def test_custom_template_with_snippet_placeholders_and_final_cursor():
    ip = get_ipython()
    postfix.load_ipython_extension(ip)
    try:
        ip.run_line_magic(
            "postfix_template",
            "add withopen \"with open({expr}, ${1:'r'}) as ${2:fh}:\\n{indent}    $0\"",
        )
        buffer = Buffer(
            document=Document("path.withopen", cursor_position=len("path.withopen"))
        )
        assert postfix._expand_buffer(buffer)
        assert buffer.text == "with open(path, 'r') as fh:\n    "
        start, end = next(buffer.document.selection_ranges())
        assert buffer.text[start:end] == "'r'"

        assert postfix._accept_placeholder(buffer)
        start, end = next(buffer.document.selection_ranges())
        assert buffer.text[start:end] == "fh"

        assert postfix._accept_placeholder(buffer)
        assert buffer.cursor_position == len(buffer.text)
    finally:
        postfix.unload_ipython_extension(ip)


def test_custom_template_with_dollar_zero_cursor_only():
    ip = get_ipython()
    postfix.load_ipython_extension(ip)
    try:
        ip.run_line_magic("postfix_template", 'add wrap "fn({expr}, $0)"')
        buffer = Buffer(document=Document("x.wrap", cursor_position=len("x.wrap")))
        assert postfix._expand_buffer(buffer)
        assert buffer.text == "fn(x, )"
        assert buffer.cursor_position == len("fn(x, ")
    finally:
        postfix.unload_ipython_extension(ip)


def test_expr_containing_dollar_tokens_is_not_interpreted_as_snippet():
    buffer = Buffer(document=Document('"$1".var', cursor_position=len('"$1".var')))
    assert postfix._expand_buffer(buffer)
    assert buffer.text == 'key = "$1"'


def test_unclosed_snippet_placeholder_is_rejected():
    ip = get_ipython()
    postfix.load_ipython_extension(ip)
    try:
        with pytest.raises(UsageError, match="unclosed placeholder"):
            ip.run_line_magic("postfix_template", 'add bad "for ${1:item in {expr}:"')
    finally:
        postfix.unload_ipython_extension(ip)


# ---------------------------------------------------------------------------
# Completion menu UX and menu Enter acceptance
# ---------------------------------------------------------------------------


def test_completion_menu_formats_multiline_without_newlines():
    ip = get_ipython()
    postfix.load_ipython_extension(ip)
    try:
        wrapped = postfix.PostfixPTCompleter(IPythonPTCompleter(shell=ip))
        with provisionalcompleter():
            completions = list(
                wrapped._get_completions(
                    "items.f", len("items.f"), len("items.f"), ip.Completer
                )
            )
        for_items = [c for c in completions if c.display_text.startswith(".for ->")]
        assert len(for_items) == 1
        assert "\n" not in for_items[0].display_text
        assert "↵" in for_items[0].display_text
        assert for_items[0].placeholder_ranges
    finally:
        postfix.unload_ipython_extension(ip)


def test_accepting_postfix_from_completion_menu_activates_placeholders_and_undo():
    ip = get_ipython()
    postfix.load_ipython_extension(ip)
    try:
        wrapped = postfix.PostfixPTCompleter(IPythonPTCompleter(shell=ip))
        with provisionalcompleter():
            completions = list(
                wrapped._get_completions(
                    "items.f", len("items.f"), len("items.f"), ip.Completer
                )
            )
        for_completion = next(
            c for c in completions if c.display_text.startswith(".for ->")
        )
        buffer = Buffer(document=Document("items.f", cursor_position=len("items.f")))
        buffer._set_completions([for_completion])
        buffer.go_to_completion(0)

        assert postfix._accept_menu_postfix_completion(buffer)
        assert buffer.text == "for item in items:\n    pass"
        start, end = next(buffer.document.selection_ranges())
        assert buffer.text[start:end] == "item"

        buffer.undo()
        assert buffer.text == "items.f"
    finally:
        postfix.unload_ipython_extension(ip)


# ---------------------------------------------------------------------------
# Magic commands: smart_tab, export, help
# ---------------------------------------------------------------------------


def test_magic_smart_tab_toggle_and_status(capsys):
    ip = get_ipython()
    postfix.load_ipython_extension(ip)
    try:
        ip.run_line_magic("postfix_template", "smart_tab status")
        assert "smart_tab_jump: on" in capsys.readouterr().out

        ip.run_line_magic("postfix_template", "smart_tab off")
        assert "smart_tab_jump: off" in capsys.readouterr().out
        assert ip.meta.postfix_completion.config.smart_tab_jump is False

        ip.run_line_magic("postfix_template", "smart_tab on")
        assert "smart_tab_jump: on" in capsys.readouterr().out
        assert ip.meta.postfix_completion.config.smart_tab_jump is True

        with pytest.raises(UsageError, match="smart_tab"):
            ip.run_line_magic("postfix_template", "smart_tab maybe")
    finally:
        postfix.unload_ipython_extension(ip)


def test_magic_export_and_help(capsys):
    ip = get_ipython()
    postfix.load_ipython_extension(ip)
    try:
        ip.run_line_magic("postfix_template", 'add debug "print({expr}=)"')
        ip.run_line_magic("postfix_template", "remove tuple")
        ip.run_line_magic("postfix_template", "smart_tab off")
        capsys.readouterr()

        ip.run_line_magic("postfix_template", "export")
        exported = capsys.readouterr().out
        assert "ipython_postfix_completion" in exported
        assert "'debug': 'print({expr}=)'" in exported
        assert "disabled_templates = ['tuple']" in exported
        assert "smart_tab_jump = False" in exported

        ip.run_line_magic("postfix_template", "help")
        help_out = capsys.readouterr().out
        assert "smart_tab" in help_out
        assert "${1:default}" in help_out
    finally:
        postfix.unload_ipython_extension(ip)


# ---------------------------------------------------------------------------
# Performance guards
# ---------------------------------------------------------------------------


def test_smart_tab_short_circuits_without_tokenizing(monkeypatch):
    called = False

    def fail_tokens(_source):
        nonlocal called
        called = True
        raise AssertionError("Should not tokenize when cursor is not at a closer")

    monkeypatch.setattr(smart_tab, "_python_tokens", fail_tokens)
    assert smart_tab.smart_tab_jump_width("hello world", 3) == 0
    assert smart_tab.smart_tab_jump_width("hello", 5) == 0
    assert not called
