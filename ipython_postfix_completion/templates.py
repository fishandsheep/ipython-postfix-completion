"""Template definitions, snippet placeholders, validation, and rendering."""

from __future__ import annotations

import ast
import re
import string
from dataclasses import dataclass

from IPython.core.error import UsageError

TEMPLATE_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
ALLOWED_TEMPLATE_FIELDS = {"expr", "indent"}

# Matches $$, $0, $1, ${1}, ${1:default text}
_SNIPPET_TOKEN_RE = re.compile(
    r"\$\$|\$(?P<num>\d+)|\$\{(?P<bnum>\d+)(?::(?P<default>[^{}]*))?\}"
)
_UNCLOSED_SNIPPET_RE = re.compile(r"(?<!\$)\$\{")

VAR_TEMPLATE = "key = {expr}"
VAR_PLACEHOLDER = "key"
FOR_TEMPLATE = "for item in {expr}:\n{indent}    pass"
FORI_TEMPLATE = "for i, value in enumerate({expr}):\n{indent}    pass"
IF_TEMPLATE = "if {expr}:\n{indent}    pass"
IFN_TEMPLATE = "if {expr} is None:\n{indent}    pass"
IFNN_TEMPLATE = "if {expr} is not None:\n{indent}    pass"
EF_TEMPLATE = (
    "if {expr}:\n{indent}    pass\n{indent}elif cond:\n{indent}    pass"
    "\n{indent}else:\n{indent}    pass"
)
TRY_TEMPLATE = (
    (
        "try:\n{indent}    {expr}\n{indent}except ${{1:Exception}} as ${{2:exc}}:\n"
        "{indent}    ${{3:pass}}"
    )
    .replace("{{", "{")
    .replace("}}", "}")
)

TEMPLATE_PLACEHOLDERS: dict[str, tuple[str, tuple[str, ...]]] = {
    "var": (VAR_TEMPLATE, (VAR_PLACEHOLDER,)),
    "for": (FOR_TEMPLATE, ("item", "pass")),
    "fori": (FORI_TEMPLATE, ("i", "value", "pass")),
    "if": (IF_TEMPLATE, ("pass",)),
    "ifn": (IFN_TEMPLATE, ("pass",)),
    "ifnn": (IFNN_TEMPLATE, ("pass",)),
    "ef": (EF_TEMPLATE, ("pass", "cond", "pass", "pass")),
}

DEFAULT_TEMPLATES: dict[str, str] = {
    "print": "print({expr})",
    "len": "len({expr})",
    "not": "not {expr}",
    "par": "({expr})",
    "var": VAR_TEMPLATE,
    "await": "await {expr}",
    "return": "return {expr}",
    "if": IF_TEMPLATE,
    "ifn": IFN_TEMPLATE,
    "ifnn": IFNN_TEMPLATE,
    "while": "while {expr}:\n{indent}    ",
    "for": FOR_TEMPLATE,
    "fori": FORI_TEMPLATE,
    "ef": EF_TEMPLATE,
    "try": TRY_TEMPLATE,
    "raise": "raise {expr}",
    "yield": "yield {expr}",
    "str": "str({expr})",
    "repr": "repr({expr})",
    "bool": "bool({expr})",
    "int": "int({expr})",
    "float": "float({expr})",
    "list": "list({expr})",
    "set": "set({expr})",
    "dict": "dict({expr})",
    "tuple": "tuple({expr})",
    "sorted": "sorted({expr})",
    "type": "type({expr})",
    "range": "range({expr})",
}

STATEMENT_ONLY_BUILTINS: frozenset[str] = frozenset(
    {
        "print",
        "var",
        "if",
        "ifn",
        "ifnn",
        "while",
        "for",
        "fori",
        "ef",
        "try",
        "return",
        "raise",
        "yield",
    }
)

_STATEMENT_START_RE = re.compile(
    r"^(?:if|for|while|return|raise|yield|with|try|def|class|assert|del|import|from)\b"
)
_ASSIGNMENT_START_RE = re.compile(
    r"^(?:[A-Za-z_][A-Za-z0-9_]*|\$\{\d+:[^}]*\})\s*=(?!=)"
)


@dataclass(frozen=True)
class RenderedTemplate:
    """Rendered postfix template text with optional tab stops and final cursor."""

    text: str
    placeholder_ranges: list[tuple[int, int]]
    final_cursor_offset: int


class _TemplateFormatter(string.Formatter):
    def get_value(self, key, args, kwargs):
        if isinstance(key, str):
            return kwargs[key]
        return super().get_value(key, args, kwargs)


_FORMATTER = _TemplateFormatter()


def _strip_snippet_tokens(template: str) -> str:
    """Replace snippet tokens with harmless text for str.format validation."""
    return _SNIPPET_TOKEN_RE.sub("", template)


def _has_snippet_tokens(template: str) -> bool:
    return bool(_SNIPPET_TOKEN_RE.search(template))


def validate_template_name(name: str) -> None:
    if not TEMPLATE_NAME_RE.match(name):
        raise UsageError(
            f"Invalid postfix template name {name!r}: expected [A-Za-z_][A-Za-z0-9_]*"
        )


def validate_template(template: str) -> None:
    stripped = _strip_snippet_tokens(template)
    if _UNCLOSED_SNIPPET_RE.search(stripped):
        raise UsageError("Invalid postfix template: unclosed placeholder '${...}'")

    try:
        parsed = list(_FORMATTER.parse(stripped))
    except ValueError as error:
        raise UsageError(f"Invalid postfix template: {error}") from error

    fields = set()
    for _, field_name, format_spec, conversion in parsed:
        if field_name is None:
            continue
        if format_spec or conversion is not None:
            raise UsageError(
                "Postfix template fields must use plain {expr} or {indent}."
            )
        fields.add(field_name)

    unknown = fields - ALLOWED_TEMPLATE_FIELDS
    if unknown:
        names = ", ".join(sorted(f"{{{name}}}" for name in unknown))
        raise UsageError(
            "Postfix template may only use {expr} and {indent}; "
            f"unknown field(s): {names}"
        )
    if "expr" not in fields:
        raise UsageError("Postfix template must include {expr}.")


def validate_templates(templates: dict[str, str]) -> None:
    for name, template in templates.items():
        validate_template_name(name)
        if not isinstance(template, str):
            raise UsageError(f"Postfix template {name!r} must be a string.")
        validate_template(template)


def render_template(template: str, expr: str, indent: str = "") -> str:
    return _FORMATTER.format(template, expr=expr, indent=indent)


def is_integer_literal(expr: str) -> bool:
    try:
        node = ast.parse(expr, mode="eval").body
    except SyntaxError:
        return False
    if isinstance(node, ast.Constant):
        return type(node.value) is int
    return (
        isinstance(node, ast.UnaryOp)
        and isinstance(node.op, (ast.UAdd, ast.USub))
        and is_integer_literal(ast.unparse(node.operand))
    )


def is_statement_template(name: str, template: str) -> bool:
    """Return True if a template produces a statement rather than an expression."""
    if name in STATEMENT_ONLY_BUILTINS and template == DEFAULT_TEMPLATES.get(name):
        return True
    if "\n" in template:
        return True
    stripped = template.lstrip()
    return bool(
        _STATEMENT_START_RE.match(stripped) or _ASSIGNMENT_START_RE.match(stripped)
    )


def render_candidate_with_stops(
    name: str, template: str, expr: str, indent: str = ""
) -> RenderedTemplate:
    """Render a template and return its text, tab-stop ranges, and final cursor."""
    wraps_integer = is_integer_literal(expr) and (
        (name == "for" and template == FOR_TEMPLATE)
        or (name == "fori" and template == FORI_TEMPLATE)
    )
    rendered_expr = f"range({expr})" if wraps_integer else expr

    if _has_snippet_tokens(template):
        parts: list[str] = []
        numbered_stops: list[tuple[int, int, int]] = []
        final_cursor: int | None = None
        offset = 0
        pos = 0
        for match in _SNIPPET_TOKEN_RE.finditer(template):
            literal = render_template(
                template[pos : match.start()], rendered_expr, indent
            )
            parts.append(literal)
            offset += len(literal)
            pos = match.end()

            token = match.group(0)
            if token == "$$":
                parts.append("$")
                offset += 1
                continue

            stop_num = int(match.group("num") or match.group("bnum"))
            default_text = match.group("default") or ""
            start = offset
            if default_text:
                parts.append(default_text)
                offset += len(default_text)
            end = offset

            if stop_num == 0:
                final_cursor = start
            else:
                numbered_stops.append((stop_num, start, end))

        tail = render_template(template[pos:], rendered_expr, indent)
        parts.append(tail)
        offset += len(tail)
        text = "".join(parts)

        numbered_stops.sort(key=lambda item: (item[0], item[1]))
        ranges = [(start, end) for _, start, end in numbered_stops]
        return RenderedTemplate(
            text=text,
            placeholder_ranges=ranges,
            final_cursor_offset=offset if final_cursor is None else final_cursor,
        )

    text = render_template(template, rendered_expr, indent)
    placeholder_config = TEMPLATE_PLACEHOLDERS.get(name)
    if placeholder_config is not None and template == placeholder_config[0]:
        search_from = 0
        ranges: list[tuple[int, int]] = []
        for placeholder_text in placeholder_config[1]:
            start = text.index(placeholder_text, search_from)
            end = start + len(placeholder_text)
            ranges.append((start, end))
            search_from = end
        return RenderedTemplate(
            text=text,
            placeholder_ranges=ranges,
            final_cursor_offset=len(text),
        )

    return RenderedTemplate(
        text=text,
        placeholder_ranges=[],
        final_cursor_offset=len(text),
    )


def render_candidate(name: str, template: str, expr: str, indent: str = "") -> str:
    return render_candidate_with_stops(name, template, expr, indent).text
