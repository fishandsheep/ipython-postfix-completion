"""Placeholder selection and sequential Tab/Shift+Tab navigation."""

from __future__ import annotations

from dataclasses import dataclass

PLACEHOLDER_ATTR = "_postfix_completion_placeholder"


@dataclass
class PlaceholderSession:
    """Tracks active tab stops and surrounding text invariants for a buffer."""

    ranges: list[tuple[int, int]]
    index: int
    final_cursor: int
    prefix_text: str
    suffix_text: str


def clear_placeholder(buffer) -> None:
    if hasattr(buffer, PLACEHOLDER_ATTR):
        delattr(buffer, PLACEHOLDER_ATTR)


def cancel_placeholder(buffer) -> bool:
    session = _get_valid_session(buffer)
    if session is None:
        clear_placeholder(buffer)
        return False
    if buffer.selection_state is not None:
        buffer.exit_selection()
    clear_placeholder(buffer)
    return True


def select_placeholder(buffer, start: int, end: int, final_cursor: int) -> None:
    select_placeholders(buffer, start, [(start, end)], final_cursor, absolute=True)


def select_placeholders(
    buffer,
    start: int,
    ranges: list[tuple[int, int]],
    final_cursor: int,
    *,
    absolute: bool = False,
    index: int = 0,
) -> None:
    from prompt_toolkit.selection import SelectionState, SelectionType

    if not absolute:
        ranges = [(start + left, start + right) for left, right in ranges]
    if not ranges:
        clear_placeholder(buffer)
        buffer.cursor_position = final_cursor
        return

    left, right = ranges[index]
    text = buffer.text
    session = PlaceholderSession(
        ranges=list(ranges),
        index=index,
        final_cursor=final_cursor,
        prefix_text=text[:left],
        suffix_text=text[right:],
    )
    setattr(buffer, PLACEHOLDER_ATTR, session)
    buffer.cursor_position = right
    if left < right:
        buffer.selection_state = SelectionState(left, SelectionType.CHARACTERS)
        buffer.selection_state.enter_shift_mode()
    elif buffer.selection_state is not None:
        buffer.exit_selection()


def _get_valid_session(buffer) -> PlaceholderSession | None:
    session = getattr(buffer, PLACEHOLDER_ATTR, None)
    if not isinstance(session, PlaceholderSession):
        if session is not None:
            clear_placeholder(buffer)
        return None

    text = buffer.text
    prefix_len = len(session.prefix_text)
    suffix_len = len(session.suffix_text)
    if (
        len(text) < prefix_len + suffix_len
        or not text.startswith(session.prefix_text)
        or not text.endswith(session.suffix_text)
    ):
        clear_placeholder(buffer)
        return None

    current_end = len(text) - suffix_len
    if not (prefix_len <= buffer.cursor_position <= current_end):
        clear_placeholder(buffer)
        return None

    return session


def has_selected_placeholder(buffer) -> bool:
    session = _get_valid_session(buffer)
    if session is None:
        return False
    selection = buffer.selection_state
    if selection is None:
        return False
    start, end = session.ranges[session.index]
    return (
        selection.shift_mode
        and selection.original_cursor_position == start
        and buffer.cursor_position == end
    )


def has_active_placeholder(buffer) -> bool:
    session = _get_valid_session(buffer)
    if session is None:
        return False
    if has_selected_placeholder(buffer):
        return True
    selection = buffer.selection_state
    if selection is not None:
        return False
    # After typing into a placeholder (selection cleared), keep navigation active
    # when there are multiple stops (e.g. Tab to next stop or Shift+Tab back).
    if len(session.ranges) > 1:
        return True
    # Single-stop placeholder whose selection was cleared: allow completion only
    # if it was an empty cursor stop; otherwise normal Tab/Enter should take over.
    start, end = session.ranges[session.index]
    if start == end:
        return True
    clear_placeholder(buffer)
    return False


def update_placeholder_after_edit(buffer) -> tuple[list[tuple[int, int]], int, int]:
    session = _get_valid_session(buffer)
    assert session is not None
    ranges = session.ranges
    index = session.index
    final_cursor = session.final_cursor
    if buffer.selection_state is None:
        start, old_end = ranges[index]
        new_end = len(buffer.text) - len(session.suffix_text)
        delta = new_end - old_end
        final_cursor += delta
        ranges = [
            (start, new_end)
            if stop == index
            else (left + delta, right + delta)
            if stop > index
            else (left, right)
            for stop, (left, right) in enumerate(ranges)
        ]
        session.ranges = ranges
        session.final_cursor = final_cursor
    return ranges, index, final_cursor


def replace_selected_placeholder(buffer, replacement: str) -> bool:
    """Replace the currently selected placeholder with exact [start, end) bounds."""
    if not has_selected_placeholder(buffer):
        return False
    session = _get_valid_session(buffer)
    assert session is not None
    start, end = session.ranges[session.index]
    buffer.exit_selection()
    buffer.cursor_position = end
    if end > start:
        buffer.delete_before_cursor(end - start)
    if replacement:
        buffer.insert_text(replacement)
    return True


def accept_placeholder(buffer) -> bool:
    if not has_active_placeholder(buffer):
        return False
    ranges, index, final_cursor = update_placeholder_after_edit(buffer)
    if buffer.selection_state is not None:
        buffer.exit_selection()
    if index + 1 < len(ranges):
        select_placeholders(
            buffer, 0, ranges, final_cursor, absolute=True, index=index + 1
        )
    else:
        clear_placeholder(buffer)
        buffer.cursor_position = min(final_cursor, len(buffer.text))
    return True


def reverse_placeholder(buffer) -> bool:
    if not has_active_placeholder(buffer):
        return False
    ranges, index, final_cursor = update_placeholder_after_edit(buffer)
    previous_index = max(0, index - 1)
    select_placeholders(
        buffer,
        0,
        ranges,
        final_cursor,
        absolute=True,
        index=previous_index,
    )
    return True
