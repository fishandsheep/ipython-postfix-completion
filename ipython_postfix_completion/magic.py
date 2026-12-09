"""Runtime line magic (%postfix_template) for managing postfix templates."""

from __future__ import annotations

import ast
from collections.abc import Callable

from IPython.core.error import UsageError

from .config import PostfixState
from .templates import DEFAULT_TEMPLATES, validate_template, validate_template_name

_USAGE = "Usage: %postfix_template list|add|remove|reset|smart_tab|export|help ..."

_HELP_TEXT = """\
%postfix_template commands:
  list                          Show built-in, custom, and disabled templates
  add NAME TEMPLATE             Add or override a template for this session
  remove NAME                   Disable a template for this session
  reset NAME | --all            Reset one or all runtime template changes
  smart_tab [on|off|status]     Toggle or inspect Smart Tab jump at runtime
  export                        Print an ipython_config.py snippet for custom settings
  help                          Show this help message

Template placeholders:
  {expr}                        Matched expression to the left of '.' (required)
  {indent}                      Leading whitespace of the current line
  ${1:default}, $1              Numbered Tab stop (optional default text)
  $0                            Final cursor position after Tab stops
  $$                            Literal '$'"""


def strip_optional_quotes(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        try:
            parsed = ast.literal_eval(value)
        except (SyntaxError, ValueError):
            return value[1:-1]
        if isinstance(parsed, str):
            return parsed
    return value


def list_postfix_templates(state: PostfixState) -> None:
    effective = state.effective_templates()
    names = (
        set(DEFAULT_TEMPLATES)
        | set(state.config.templates)
        | set(state.runtime_templates or {})
        | set(state.config.disabled_templates)
        | set(state.runtime_disabled_templates or set())
    )
    for name in sorted(names):
        origin = state.template_origin(name)
        template = effective.get(name, "<disabled>")
        print(f"{name}\t{origin}\t{template}")


def export_postfix_config(state: PostfixState) -> None:
    custom_templates = dict(state.config.templates)
    custom_templates.update(state.runtime_templates or {})
    disabled = sorted(
        set(state.config.disabled_templates)
        | (state.runtime_disabled_templates or set())
    )
    for name in disabled:
        custom_templates.pop(name, None)

    lines = ['c.InteractiveShellApp.extensions.append("ipython_postfix_completion")']
    if custom_templates:
        lines.append("c.PostfixCompletionConfig.templates = {")
        for name in sorted(custom_templates):
            lines.append(f"    {name!r}: {custom_templates[name]!r},")
        lines.append("}")
    if disabled:
        lines.append(f"c.PostfixCompletionConfig.disabled_templates = {disabled!r}")
    if not state.config.smart_tab_jump:
        lines.append("c.PostfixCompletionConfig.smart_tab_jump = False")
    print("\n".join(lines))


def make_magic(get_state: Callable[[], PostfixState | None]):
    def postfix_template_magic(line: str) -> None:
        state = get_state()
        if state is None:
            raise UsageError("Postfix completion extension is not loaded.")

        command_line = line.strip()
        if not command_line:
            raise UsageError(_USAGE)

        command, _, rest = command_line.partition(" ")
        rest = rest.strip()

        if command == "help":
            if rest:
                raise UsageError("Usage: %postfix_template help")
            print(_HELP_TEXT)
            return

        if command == "list":
            if rest:
                raise UsageError("Usage: %postfix_template list")
            list_postfix_templates(state)
            return

        if command == "export":
            if rest:
                raise UsageError("Usage: %postfix_template export")
            export_postfix_config(state)
            return

        if command == "smart_tab":
            if not rest or rest == "status":
                status = "on" if state.config.smart_tab_jump else "off"
                print(f"smart_tab_jump: {status}")
                return
            if rest in {"on", "true", "1"}:
                state.config.smart_tab_jump = True
                print("smart_tab_jump: on")
                return
            if rest in {"off", "false", "0"}:
                state.config.smart_tab_jump = False
                print("smart_tab_jump: off")
                return
            raise UsageError("Usage: %postfix_template smart_tab [on|off|status]")

        if command == "add":
            name, sep, template = rest.partition(" ")
            if not sep or not template.strip():
                raise UsageError("Usage: %postfix_template add NAME TEMPLATE")
            template = strip_optional_quotes(template)
            validate_template_name(name)
            validate_template(template)
            assert state.runtime_templates is not None
            assert state.runtime_disabled_templates is not None
            state.runtime_templates[name] = template
            state.runtime_disabled_templates.discard(name)
            state.invalidate_cache()
            return

        if command == "remove":
            if not rest or " " in rest:
                raise UsageError("Usage: %postfix_template remove NAME")
            validate_template_name(rest)
            assert state.runtime_templates is not None
            assert state.runtime_disabled_templates is not None
            state.runtime_templates.pop(rest, None)
            state.runtime_disabled_templates.add(rest)
            state.invalidate_cache()
            return

        if command == "reset":
            if rest == "--all":
                assert state.runtime_templates is not None
                assert state.runtime_disabled_templates is not None
                state.runtime_templates.clear()
                state.runtime_disabled_templates.clear()
                state.invalidate_cache()
                return
            if not rest or " " in rest:
                raise UsageError("Usage: %postfix_template reset NAME|--all")
            validate_template_name(rest)
            assert state.runtime_templates is not None
            assert state.runtime_disabled_templates is not None
            state.runtime_templates.pop(rest, None)
            state.runtime_disabled_templates.discard(rest)
            state.invalidate_cache()
            return

        raise UsageError(_USAGE)

    return postfix_template_magic
