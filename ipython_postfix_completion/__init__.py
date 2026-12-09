"""Postfix completion extension for IPython."""

from __future__ import annotations

from IPython.core.completer import (
    CompletionContext,
    SimpleCompletion,
    context_matcher,
)
from IPython.terminal.ptutils import IPythonPTCompleter

from .config import (
    DEFAULT_SELECTED_STYLE as _SELECTED_STYLE,
)
from .config import (
    DEFAULT_STYLE as _STYLE,
)
from .config import (
    MAGIC_NAME as _MAGIC_NAME,
)
from .config import (
    NO_MAGIC as _NO_MAGIC,
)
from .config import (
    NO_MAGIC_ATTR as _NO_MAGIC_ATTR,
)
from .config import (
    STATE_NAME as _STATE_NAME,
)
from .config import (
    PostfixCompletionConfig,
    PostfixState,
)
from .magic import make_magic as _make_magic
from .parser import parse_postfix_target as _parse_postfix_target
from .placeholders import accept_placeholder as _accept_placeholder
from .placeholders import cancel_placeholder as _cancel_placeholder
from .placeholders import has_active_placeholder as _has_active_placeholder
from .placeholders import has_selected_placeholder as _has_selected_placeholder
from .placeholders import (
    replace_selected_placeholder as _replace_selected_placeholder,
)
from .placeholders import reverse_placeholder as _reverse_placeholder
from .placeholders import select_placeholders as _select_placeholders
from .smart_tab import (
    fstring_brace_is_closing as _fstring_brace_is_closing,  # noqa: F401
)
from .smart_tab import jump_over_closer as _jump_over_closer
from .smart_tab import smart_tab_jump_width as _smart_tab_jump_width
from .templates import DEFAULT_TEMPLATES, RenderedTemplate
from .templates import is_statement_template as _is_statement_template
from .templates import render_candidate as _render_candidate
from .templates import render_candidate_with_stops as _render_candidate_with_stops
from .templates import validate_template_name as _validate_template_name
from .templates import validate_templates as _validate_templates

__all__ = [
    "DEFAULT_TEMPLATES",
    "PostfixCompletionConfig",
    "PostfixPTCompleter",
    "PostfixState",
    "load_ipython_extension",
    "postfix_matcher",
    "unload_ipython_extension",
]

_ACTIVE_STATE: PostfixState | None = None


def _state_or_default(state: PostfixState | None = None) -> PostfixState | None:
    return state or _ACTIVE_STATE


def _effective_templates(state: PostfixState | None = None) -> dict[str, str]:
    state = _state_or_default(state)
    if state is None:
        return dict(DEFAULT_TEMPLATES)
    return state.effective_templates()


def _apply_template(
    name: str, expr: str, indent: str = "", state: PostfixState | None = None
) -> str:
    return _render_candidate(name, _effective_templates(state)[name], expr, indent)


def _postfix_candidates(
    line: str, *, exact: bool = False, state: PostfixState | None = None
) -> tuple[str, list[str]]:
    target = _parse_postfix_target(line)
    if target is None:
        return "", []

    templates = _effective_templates(state)
    if exact:
        template = templates.get(target.prefix)
        if template is None:
            return "", []
        if not target.at_statement_start and _is_statement_template(
            target.prefix, template
        ):
            return "", []
        return target.matched_fragment, [
            _render_candidate(target.prefix, template, target.expr, target.indent)
        ]

    names = [
        name
        for name, template in templates.items()
        if name.startswith(target.prefix)
        and (target.at_statement_start or not _is_statement_template(name, template))
    ]
    if not names:
        return "", []
    return target.matched_fragment, [
        _render_candidate(name, templates[name], target.expr, target.indent)
        for name in names
    ]


def _template_match(
    fragment: str,
    expansion: str,
    indent: str = "",
    state: PostfixState | None = None,
) -> tuple[str, RenderedTemplate] | None:
    expr, _, prefix = fragment.rpartition(".")
    clean_expr = expr.rstrip()
    for name, template in _effective_templates(state).items():
        if not name.startswith(prefix):
            continue
        rendered = _render_candidate_with_stops(name, template, clean_expr, indent)
        if rendered.text == expansion:
            return name, rendered
    return None


def _template_name(
    fragment: str,
    expansion: str,
    indent: str = "",
    state: PostfixState | None = None,
) -> str | None:
    matched = _template_match(fragment, expansion, indent, state)
    return matched[0] if matched is not None else None


@context_matcher(identifier="ipython_postfix_completion")
def postfix_matcher(context: CompletionContext) -> dict:
    line = context.line_with_cursor[: context.cursor_position]
    matched_fragment, candidates = _postfix_candidates(line)
    return {
        "completions": [
            SimpleCompletion(candidate, type="postfix") for candidate in candidates
        ],
        "matched_fragment": matched_fragment or context.token,
        "suppress": False,
    }


def _activate_rendered_stops(
    buffer,
    expansion_start: int,
    placeholder_ranges: list[tuple[int, int]],
    final_cursor_offset: int,
) -> None:
    final_cursor = expansion_start + final_cursor_offset
    if placeholder_ranges:
        _select_placeholders(
            buffer,
            expansion_start,
            placeholder_ranges,
            final_cursor,
        )
    elif final_cursor != buffer.cursor_position:
        buffer.cursor_position = min(final_cursor, len(buffer.text))


def _expand_buffer(buffer, state: PostfixState | None = None) -> bool:
    document = buffer.document
    line = document.current_line_before_cursor
    target = _parse_postfix_target(line)
    if target is None:
        return False
    templates = _effective_templates(state)
    template = templates.get(target.prefix)
    if template is None:
        return False
    if not target.at_statement_start and _is_statement_template(
        target.prefix, template
    ):
        return False
    rendered = _render_candidate_with_stops(
        target.prefix, template, target.expr, target.indent
    )
    if hasattr(buffer, "save_to_undo_stack"):
        buffer.save_to_undo_stack()
    buffer.delete_before_cursor(len(target.matched_fragment))
    expansion_start = buffer.cursor_position
    buffer.insert_text(rendered.text)
    _activate_rendered_stops(
        buffer,
        expansion_start,
        rendered.placeholder_ranges,
        rendered.final_cursor_offset,
    )
    return True


def _accept_menu_postfix_completion(buffer) -> bool:
    complete_state = buffer.complete_state
    if complete_state is None:
        return False
    completion = complete_state.current_completion
    if completion is None or completion.display_meta_text != "postfix":
        return False
    # Revert any menu preview first so the undo snapshot captures the typed text.
    buffer.go_to_completion(None)
    if hasattr(buffer, "save_to_undo_stack"):
        buffer.save_to_undo_stack()
    buffer.apply_completion(completion)
    expansion_start = buffer.cursor_position - len(completion.text)
    ranges = getattr(completion, "placeholder_ranges", [])
    final_cursor_offset = getattr(
        completion, "final_cursor_offset", len(completion.text)
    )
    _activate_rendered_stops(buffer, expansion_start, ranges, final_cursor_offset)
    return True


def _smart_tab_jump_enabled(state: PostfixState | None = None) -> bool:
    state = _state_or_default(state)
    return state is None or state.config.smart_tab_jump


def _can_smart_tab_jump(buffer, state: PostfixState | None = None) -> bool:
    if not _smart_tab_jump_enabled(state) or _has_active_placeholder(buffer):
        return False
    if _postfix_candidates(
        buffer.document.current_line_before_cursor, exact=True, state=state
    )[1]:
        return False
    return bool(_smart_tab_jump_width(buffer.text, buffer.cursor_position))


def _insert_trigger_and_maybe_complete(buffer) -> bool:
    if _has_selected_placeholder(buffer):
        _replace_selected_placeholder(buffer, ".")
    else:
        if buffer.selection_state is not None:
            buffer.cut_selection()
        buffer.insert_text(".")
    if not _postfix_candidates(buffer.document.current_line_before_cursor)[1]:
        return False
    buffer.start_completion(select_first=False)
    return True


def _make_key_bindings(state: PostfixState | None = None):
    from prompt_toolkit.application.current import get_app
    from prompt_toolkit.filters import (
        Condition,
        vi_mode,
        vi_navigation_mode,
        vi_selection_mode,
    )
    from prompt_toolkit.key_binding import KeyBindings
    from prompt_toolkit.keys import Keys

    key_bindings = KeyBindings()

    @Condition
    def has_exact_postfix() -> bool:
        buffer = get_app().current_buffer
        return bool(
            _postfix_candidates(
                buffer.document.current_line_before_cursor,
                exact=True,
                state=state,
            )[1]
        )

    @Condition
    def has_active_placeholder() -> bool:
        return _has_active_placeholder(get_app().current_buffer)

    @Condition
    def has_selected_placeholder() -> bool:
        return _has_selected_placeholder(get_app().current_buffer)

    @Condition
    def has_selected_postfix_completion() -> bool:
        complete_state = get_app().current_buffer.complete_state
        if complete_state is None or complete_state.current_completion is None:
            return False
        return complete_state.current_completion.display_meta_text == "postfix"

    @Condition
    def can_smart_tab_jump() -> bool:
        return _can_smart_tab_jump(get_app().current_buffer, state)

    can_insert_trigger = (~vi_navigation_mode & ~vi_selection_mode) | (
        vi_mode & has_selected_placeholder
    )

    @key_bindings.add("enter", filter=has_selected_postfix_completion)
    def accept_postfix_menu_completion(event) -> None:
        _accept_menu_postfix_completion(event.current_buffer)

    @key_bindings.add("tab", filter=has_active_placeholder)
    def accept_placeholder(event) -> None:
        _accept_placeholder(event.current_buffer)

    @key_bindings.add("s-tab", filter=has_active_placeholder)
    def reverse_placeholder(event) -> None:
        _reverse_placeholder(event.current_buffer)

    @key_bindings.add("enter", filter=has_selected_placeholder)
    def accept_placeholder_with_enter(event) -> None:
        _accept_placeholder(event.current_buffer)

    @key_bindings.add("escape", filter=has_active_placeholder)
    def cancel_active_placeholder(event) -> None:
        _cancel_placeholder(event.current_buffer)

    @key_bindings.add("backspace", filter=vi_mode & has_selected_placeholder)
    def vi_delete_selected_placeholder(event) -> None:
        from prompt_toolkit.key_binding.vi_state import InputMode

        _replace_selected_placeholder(event.current_buffer, "")
        event.app.vi_state.input_mode = InputMode.INSERT

    def _vi_replace_selected_placeholder(event) -> None:
        from prompt_toolkit.key_binding.vi_state import InputMode

        data = event.data
        if data and data.isprintable():
            _replace_selected_placeholder(event.current_buffer, data)
            event.app.vi_state.input_mode = InputMode.INSERT

    # Register explicit bindings for printable ASCII so they take precedence over
    # Vi visual-mode single-character commands (x, d, c, h, j, k, l, ...), since
    # prompt_toolkit always prioritizes specific keys over Keys.Any.
    vi_placeholder_filter = vi_mode & has_selected_placeholder
    for _char in (chr(code) for code in range(32, 127)):
        if _char != ".":
            key_bindings.add(_char, filter=vi_placeholder_filter)(
                _vi_replace_selected_placeholder
            )
    key_bindings.add(Keys.Any, filter=vi_placeholder_filter)(
        _vi_replace_selected_placeholder
    )

    @key_bindings.add("tab", filter=has_exact_postfix)
    def expand_postfix(event) -> None:
        _expand_buffer(event.current_buffer, state)

    @key_bindings.add("tab", filter=can_smart_tab_jump)
    def smart_tab_jump(event) -> None:
        _jump_over_closer(event.current_buffer)

    @key_bindings.add(".", filter=can_insert_trigger)
    def insert_trigger(event) -> None:
        _insert_trigger_and_maybe_complete(event.current_buffer)

    return key_bindings


_postfix_template_magic = _make_magic(lambda: _ACTIVE_STATE)


def _format_display_preview(text: str, max_length: int = 60) -> str:
    if "\n" not in text:
        return (
            text if len(text) <= max_length else text[: max_length - 1].rstrip() + "…"
        )
    lines = [line.strip() for line in text.splitlines()]
    preview = " ↵ ".join(line for line in lines if line)
    if len(preview) > max_length:
        preview = preview[: max_length - 1].rstrip() + "…"
    return preview


class PostfixPTCompleter(IPythonPTCompleter):
    """Prompt-toolkit adapter that gives postfix completions distinct display."""

    def __init__(self, wrapped: IPythonPTCompleter):
        super().__init__(
            ipy_completer=getattr(wrapped, "_ipy_completer", None),
            shell=getattr(wrapped, "shell", None),
        )
        self._wrapped = wrapped

    def _get_completions(self, body, offset, cursor_position, ipyc):
        from IPython.core.completer import _deduplicate_completions
        from prompt_toolkit.completion import Completion

        completions = list(
            _deduplicate_completions(body, ipyc.completions(body, offset))
        )
        state = _state_or_default()
        config = state.config if state is not None else None
        style = config.style if config is not None else _STYLE
        selected_style = (
            config.selected_style if config is not None else _SELECTED_STYLE
        )

        non_postfix_batch: list = []

        def flush_non_postfix():
            if not non_postfix_batch:
                return
            yield from self._wrapped._get_completions(
                body,
                offset,
                cursor_position,
                _BatchCompletion(list(non_postfix_batch)),
            )
            non_postfix_batch.clear()

        for completion in completions:
            if completion.type != "postfix":
                non_postfix_batch.append(completion)
                continue

            yield from flush_non_postfix()

            fragment = body[completion.start : completion.end]
            line_start = body.rfind("\n", 0, completion.start) + 1
            line_before = body[line_start : completion.start]
            indent = line_before[: len(line_before) - len(line_before.lstrip(" \t"))]
            matched = _template_match(fragment, completion.text, indent, state)
            if matched is not None:
                key, rendered = matched
                placeholder_ranges = rendered.placeholder_ranges
                final_cursor_offset = rendered.final_cursor_offset
            else:
                key = "postfix"
                placeholder_ranges = []
                final_cursor_offset = len(completion.text)

            display = f".{key} -> {_format_display_preview(completion.text)}"
            pt_completion = Completion(
                completion.text,
                start_position=completion.start - offset,
                display=display,
                display_meta="postfix",
                style=style,
                selected_style=selected_style,
            )
            pt_completion.placeholder_ranges = placeholder_ranges
            pt_completion.final_cursor_offset = final_cursor_offset
            yield pt_completion

        yield from flush_non_postfix()


class _BatchCompletion:
    def __init__(self, completions):
        self._completions = completions
        self.debug = False

    def completions(self, body, offset):
        yield from self._completions


def _install_completer(ip, state: PostfixState) -> None:
    pt_app = getattr(ip, "pt_app", None)
    if pt_app is None:
        return
    original = getattr(pt_app, "completer", None)
    if not isinstance(original, IPythonPTCompleter):
        return

    state.original_completer = original
    pt_app.completer = PostfixPTCompleter(original)


def _install_key_binding(ip, state: PostfixState) -> None:
    pt_app = getattr(ip, "pt_app", None)
    if pt_app is None:
        return
    original = getattr(pt_app, "key_bindings", None)
    if original is None:
        return

    from prompt_toolkit.key_binding import merge_key_bindings

    state.original_key_bindings = original
    # prompt-toolkit resolves the last active binding. Keep extension bindings
    # last so their filtered Tab cases win while native bindings remain fallback.
    pt_app.key_bindings = merge_key_bindings([original, _make_key_bindings(state)])


def load_ipython_extension(ip) -> None:
    global _ACTIVE_STATE
    existing = getattr(ip.meta, _STATE_NAME, None)
    if existing is not None:
        return

    config = PostfixCompletionConfig(parent=ip)
    _validate_templates(dict(config.templates))
    for name in config.disabled_templates:
        _validate_template_name(name)

    state = PostfixState(matcher=postfix_matcher, config=config)
    state.original_magic = ip.magics_manager.magics["line"].get(_MAGIC_NAME, _NO_MAGIC)
    state.original_magic_attr = getattr(
        ip.magics_manager.user_magics, _MAGIC_NAME, _NO_MAGIC_ATTR
    )
    ip.Completer.custom_matchers.insert(0, postfix_matcher)
    ip.register_magic_function(_postfix_template_magic, "line", _MAGIC_NAME)
    _install_completer(ip, state)
    _install_key_binding(ip, state)
    setattr(ip.meta, _STATE_NAME, state)
    _ACTIVE_STATE = state


def unload_ipython_extension(ip) -> None:
    global _ACTIVE_STATE
    state = getattr(ip.meta, _STATE_NAME, None)
    if state is None:
        return

    try:
        ip.Completer.custom_matchers.remove(state.matcher)
    except ValueError:
        pass

    pt_app = getattr(ip, "pt_app", None)
    if pt_app is not None and state.original_key_bindings is not None:
        pt_app.key_bindings = state.original_key_bindings
    if pt_app is not None and state.original_completer is not None:
        pt_app.completer = state.original_completer

    current_magic = ip.magics_manager.magics["line"].get(_MAGIC_NAME)
    if current_magic is _postfix_template_magic:
        if state.original_magic is _NO_MAGIC:
            ip.magics_manager.magics["line"].pop(_MAGIC_NAME, None)
            if getattr(ip.magics_manager, "user_magics", None) is not None:
                try:
                    delattr(ip.magics_manager.user_magics, _MAGIC_NAME)
                except AttributeError:
                    pass
        else:
            ip.magics_manager.magics["line"][_MAGIC_NAME] = state.original_magic
            if state.original_magic_attr is _NO_MAGIC_ATTR:
                try:
                    delattr(ip.magics_manager.user_magics, _MAGIC_NAME)
                except AttributeError:
                    pass
            else:
                setattr(
                    ip.magics_manager.user_magics,
                    _MAGIC_NAME,
                    state.original_magic_attr,
                )

    try:
        del ip.meta[_STATE_NAME]
    except KeyError:
        pass
    if _ACTIVE_STATE is state:
        _ACTIVE_STATE = None
