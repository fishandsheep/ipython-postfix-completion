"""Expression parsing and sub-expression extraction for postfix completion."""

from __future__ import annotations

import ast
import io
import re
import tokenize
from dataclasses import dataclass

POSTFIX_RE = re.compile(r"^(?P<indent>[ \t]*)(?P<body>.*)\.(?P<prefix>[A-Za-z_]*)$")
PREFIX_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

_IGNORED_TOKENS = {
    tokenize.ENCODING,
    tokenize.ENDMARKER,
    tokenize.NL,
    tokenize.NEWLINE,
    tokenize.INDENT,
    tokenize.DEDENT,
}

_OPENING_BRACKETS = {"(": ")", "[": "]", "{": "}"}
_CLOSING_TO_OPENING = {v: k for k, v in _OPENING_BRACKETS.items()}

_BOUNDARY_OPS = frozenset(
    {
        "(",
        "[",
        "{",
        ",",
        ":",
        ";",
        "=",
        ":=",
        "+=",
        "-=",
        "*=",
        "/=",
        "//=",
        "%=",
        "**=",
        "&=",
        "|=",
        "^=",
        ">>=",
        "<<=",
        "@=",
        "+",
        "-",
        "*",
        "/",
        "//",
        "%",
        "**",
        "==",
        "!=",
        "<",
        "<=",
        ">",
        ">=",
        "&",
        "|",
        "^",
        "<<",
        ">>",
        "@",
        "~",
    }
)

_BOUNDARY_KEYWORDS = frozenset(
    {
        "return",
        "yield",
        "if",
        "elif",
        "while",
        "assert",
        "in",
        "not",
        "and",
        "or",
        "is",
        "lambda",
        "await",
        "raise",
    }
)


@dataclass(frozen=True)
class PostfixTarget:
    """Parsed postfix completion target on a line."""

    indent: str
    expr: str
    matched_fragment: str
    prefix: str
    at_statement_start: bool


def line_prefix(line: str) -> tuple[str, str, str] | None:
    match = POSTFIX_RE.match(line)
    if not match:
        return None
    expr = match.group("body")
    prefix = match.group("prefix")
    if not expr or not expr.strip() or (prefix and not PREFIX_RE.match(prefix)):
        return None
    return match.group("indent"), expr, prefix


def valid_expression(expr: str) -> bool:
    try:
        ast.parse(expr, mode="eval")
    except SyntaxError:
        return False

    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(expr).readline))
    except tokenize.TokenError:
        return False

    meaningful = [token for token in tokens if token.type not in _IGNORED_TOKENS]
    if not meaningful:
        return False
    if any(
        token.type in {tokenize.COMMENT, tokenize.ERRORTOKEN} for token in meaningful
    ):
        return False
    return meaningful[-1].end[1] == len(expr.rstrip())


def _tokenize_partial(body: str) -> list[tokenize.TokenInfo] | None:
    """Tokenize a possibly incomplete line, rejecting unclosed strings/comments."""
    tokens: list[tokenize.TokenInfo] = []
    generator = tokenize.generate_tokens(io.StringIO(body).readline)
    try:
        for token in generator:
            if token.type not in _IGNORED_TOKENS:
                tokens.append(token)
    except (tokenize.TokenError, IndentationError) as error:
        message = str(error)
        # Unclosed brackets produce "EOF in multi-line statement", which is
        # expected for inline expressions like `print(items.len`. Unclosed
        # strings must be rejected.
        if "multi-line statement" not in message:
            return None

    if not tokens:
        return None
    if any(token.type == tokenize.ERRORTOKEN for token in tokens):
        return None
    if tokens[-1].type == tokenize.COMMENT:
        return None
    if tokens[-1].end[1] != len(body.rstrip()):
        return None
    return tokens


def _is_boundary_token(token: tokenize.TokenInfo) -> bool:
    if token.type == tokenize.OP and token.string in _BOUNDARY_OPS:
        return True
    return token.type == tokenize.NAME and token.string in _BOUNDARY_KEYWORDS


def _extract_subexpression(body: str) -> tuple[str, str] | None:
    """Extract the rightmost postfixable sub-expression from a partial statement.

    Returns ``(clean_expr, raw_expr_slice)`` or ``None``.
    """
    tokens = _tokenize_partial(body)
    if not tokens:
        return None

    # Walk backward from the last token through balanced brackets/atoms/attrs.
    bracket_stack: list[str] = []
    index = len(tokens) - 1
    while index >= 0:
        token = tokens[index]
        if token.type == tokenize.OP and token.string in _CLOSING_TO_OPENING:
            bracket_stack.append(_CLOSING_TO_OPENING[token.string])
            index -= 1
            continue
        if token.type == tokenize.OP and token.string in _OPENING_BRACKETS:
            if bracket_stack:
                if bracket_stack[-1] != token.string:
                    return None
                bracket_stack.pop()
                index -= 1
                continue
            # Unmatched opener at depth 0 is a valid sub-expression boundary.
            break
        if bracket_stack:
            index -= 1
            continue
        if _is_boundary_token(token):
            break
        if token.type == tokenize.COMMENT:
            return None
        index -= 1

    if bracket_stack:
        return None

    # Must have hit a valid boundary token before the sub-expression.
    if index < 0 or not _is_boundary_token(tokens[index]):
        return None

    start_index = index + 1
    if start_index >= len(tokens):
        return None

    start_col = tokens[start_index].start[1]
    raw_slice = body[start_col:]
    clean_expr = raw_slice.rstrip()
    if not clean_expr or not valid_expression(clean_expr):
        return None
    return clean_expr, raw_slice


def parse_postfix_target(line: str) -> PostfixTarget | None:
    """Parse a line before the cursor into a postfix completion target."""
    parsed = line_prefix(line)
    if parsed is None:
        return None
    indent, body, prefix = parsed
    clean_body = body.rstrip()
    if clean_body and valid_expression(clean_body):
        return PostfixTarget(
            indent=indent,
            expr=clean_body,
            matched_fragment=f"{body}.{prefix}",
            prefix=prefix,
            at_statement_start=True,
        )

    sub = _extract_subexpression(body)
    if sub is None:
        return None
    clean_expr, raw_slice = sub
    return PostfixTarget(
        indent=indent,
        expr=clean_expr,
        matched_fragment=f"{raw_slice}.{prefix}",
        prefix=prefix,
        at_statement_start=False,
    )
