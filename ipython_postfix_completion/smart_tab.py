"""Smart Tab navigation over Python string and bracket closing tokens."""

from __future__ import annotations

import io
import re
import tokenize

OPENING_BRACKETS = {"(": ")", "[": "]", "{": "}"}
CLOSING_BRACKETS = {closer: opener for opener, closer in OPENING_BRACKETS.items()}
_CLOSER_CHARS = frozenset({"'", '"', ")", "]", "}"})
_STRING_START_RE = re.compile(r"(?i)^(?P<prefix>[rubf]*)(?P<quote>'''|\"\"\"|'|\")")


def _line_offsets(source: str) -> list[int]:
    offsets = [0]
    offsets.extend(match.end() for match in re.finditer("\n", source))
    return offsets


def _absolute_token_position(
    position: tuple[int, int], line_offsets: list[int], source_length: int
) -> int:
    row, column = position
    if 0 < row <= len(line_offsets):
        return min(line_offsets[row - 1] + column, source_length)
    return source_length


def _python_tokens(source: str) -> list[tuple[tokenize.TokenInfo, int, int]]:
    line_offsets = _line_offsets(source)
    tokens: list[tuple[tokenize.TokenInfo, int, int]] = []
    generator = tokenize.generate_tokens(io.StringIO(source).readline)
    try:
        for token in generator:
            start = _absolute_token_position(token.start, line_offsets, len(source))
            end = _absolute_token_position(token.end, line_offsets, len(source))
            tokens.append((token, start, end))
    except (IndentationError, SyntaxError, tokenize.TokenError):
        # Incomplete interactive input is normal. Tokens emitted before the
        # error still describe whether the adjacent closer is syntactic.
        pass
    return tokens


def _string_parts(value: str) -> tuple[str, str] | None:
    match = _STRING_START_RE.match(value)
    if match is None:
        return None
    return match.group("prefix"), match.group("quote")


def _quoted_string_end(value: str, quote_start: int) -> int:
    quote = value[quote_start : quote_start + 3]
    delimiter = quote if quote in {"'''", '"""'} else value[quote_start]
    index = quote_start + len(delimiter)
    while index < len(value):
        if value.startswith(delimiter, index):
            backslashes = 0
            before = index - 1
            while before >= quote_start and value[before] == "\\":
                backslashes += 1
                before -= 1
            if backslashes % 2 == 0:
                return index + len(delimiter)
        index += 1
    return len(value)


def fstring_brace_is_closing(value: str, cursor: int) -> bool:
    parts = _string_parts(value)
    if parts is None:
        return False
    prefix, quote = parts
    if "f" not in prefix.lower() or not value.endswith(quote):
        return False

    content_start = len(prefix) + len(quote)
    content_end = len(value) - len(quote)
    if not (content_start <= cursor < content_end) or value[cursor] != "}":
        return False

    # Each context is [kind, is_format_spec, bracket_stack]. Literal f-string
    # text and Python replacement expressions follow different brace rules.
    contexts: list[list[object]] = [["literal", False, []]]
    index = content_start
    while index <= cursor and contexts:
        kind, is_format_spec, bracket_stack = contexts[-1]
        character = value[index]

        if kind == "literal":
            if character == "{" and value.startswith("{{", index):
                index += 2
                continue
            if character == "{":
                contexts.append(["expression", False, []])
                index += 1
                continue
            if character == "}" and is_format_spec:
                if index == cursor:
                    return True
                contexts.pop()
                index += 1
                continue
            if character == "}" and value.startswith("}}", index):
                index += 2
                continue
            if character == "}":
                return False
            index += 1
            continue

        assert isinstance(bracket_stack, list)
        if character in {"'", '"'}:
            string_end = _quoted_string_end(value, index)
            if index < cursor < string_end:
                # A nested f-string can contain the candidate brace.
                prefix_start = index
                while prefix_start > content_start and value[prefix_start - 1] in (
                    "rRuUbBfF"
                ):
                    prefix_start -= 1
                nested = value[prefix_start:string_end]
                if "f" in value[prefix_start:index].lower():
                    return fstring_brace_is_closing(nested, cursor - prefix_start)
                return False
            index = string_end
            continue
        if character == "#":
            newline = value.find("\n", index)
            if newline == -1 or cursor < newline:
                return False
            index = newline + 1
            continue
        if character in OPENING_BRACKETS:
            bracket_stack.append(character)
            index += 1
            continue
        if character in CLOSING_BRACKETS:
            if bracket_stack:
                if bracket_stack[-1] != CLOSING_BRACKETS[character]:
                    return False
                bracket_stack.pop()
                index += 1
                continue
            if character == "}":
                if index == cursor:
                    return True
                contexts.pop()
                index += 1
                continue
            return False
        if character == ":" and not bracket_stack:
            contexts[-1] = ["literal", True, []]
            index += 1
            continue
        index += 1
    return False


def _string_closer_width(
    source: str,
    cursor: int,
    tokens: list[tuple[tokenize.TokenInfo, int, int]],
) -> int:
    fstring_end_types = {
        token_type
        for token_type in (
            getattr(tokenize, "FSTRING_END", None),
            getattr(tokenize, "TSTRING_END", None),
        )
        if token_type is not None
    }
    for token, start, end in tokens:
        if (
            token.type in fstring_end_types
            and start == cursor
            and token.string in {"'", '"', "'''", '"""'}
        ):
            return len(token.string)
        if token.type != tokenize.STRING:
            continue
        parts = _string_parts(token.string)
        if parts is None:
            continue
        _, quote = parts
        if end - len(quote) == cursor and source.startswith(quote, cursor):
            return len(quote)
    return 0


def _bracket_closer_is_syntactic(
    source: str,
    cursor: int,
    tokens: list[tuple[tokenize.TokenInfo, int, int]],
) -> bool:
    closer = source[cursor]
    stack: list[str] = []
    for token, start, _ in tokens:
        if start > cursor:
            break
        if token.type != tokenize.OP or token.string not in (
            OPENING_BRACKETS | CLOSING_BRACKETS
        ):
            continue
        if start == cursor:
            return (
                token.string == closer
                and bool(stack)
                and (stack[-1] == CLOSING_BRACKETS[closer])
            )
        if token.string in OPENING_BRACKETS:
            stack.append(token.string)
        elif not stack or stack[-1] != CLOSING_BRACKETS[token.string]:
            return False
        else:
            stack.pop()
    return False


def _fstring_brace_fallback(
    source: str,
    cursor: int,
    tokens: list[tuple[tokenize.TokenInfo, int, int]],
) -> bool:
    for token, start, end in tokens:
        if token.type == tokenize.STRING and start < cursor < end:
            return fstring_brace_is_closing(token.string, cursor - start)
    return False


def smart_tab_jump_width(source: str, cursor: int) -> int:
    if cursor >= len(source) or source[cursor] not in _CLOSER_CHARS:
        return 0

    tokens = _python_tokens(source)
    quote_width = _string_closer_width(source, cursor, tokens)
    if quote_width:
        return quote_width

    if source[cursor] not in CLOSING_BRACKETS:
        return 0
    line_start = source.rfind("\n", 0, cursor) + 1
    if not source[line_start:cursor].strip():
        return 0
    if _bracket_closer_is_syntactic(source, cursor, tokens):
        return 1
    if source[cursor] == "}" and _fstring_brace_fallback(source, cursor, tokens):
        return 1
    return 0


def jump_over_closer(buffer) -> bool:
    width = smart_tab_jump_width(buffer.text, buffer.cursor_position)
    if not width:
        return False
    if buffer.complete_state is not None:
        buffer.cancel_completion()
        width = smart_tab_jump_width(buffer.text, buffer.cursor_position)
        if not width:
            return False
    buffer.cursor_position += width
    return True
