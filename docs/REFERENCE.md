# Extended Reference

This guide contains detailed template, configuration, Tab behavior, development,
and release information. For installation and common usage, see the [README](../README.md).

## Template Reference

Templates take the expression to the left of the dot as `{expr}`. `{indent}` is
the leading indentation of the input line. Custom templates can also define
numbered Tab stops (`${1:default}`, `$1`), a final cursor position (`$0`), and
literal dollar signs (`$$`).

These are the built-in templates:

| Name | Scope | Expansion |
| --- | --- | --- |
| `print` | statement | `print({expr})` |
| `len` | expression | `len({expr})` |
| `not` | expression | `not {expr}` |
| `par` | expression | `({expr})` |
| `var` | statement | `key = {expr}`; selects `key` |
| `await` | expression | `await {expr}` |
| `return` | statement | `return {expr}` |
| `if` | statement | `if {expr}:` with an indented `pass` |
| `ifn` | statement | `if {expr} is None:` with an indented `pass` |
| `ifnn` | statement | `if {expr} is not None:` with an indented `pass` |
| `while` | statement | `while {expr}:` with an indented blank body |
| `for` | statement | `for item in {expr}:` with an indented `pass` |
| `fori` | statement | `for i, value in enumerate({expr}):` with an indented `pass` |
| `ef` | statement | `if {expr}:`, `elif cond:`, and `else:` branches, each with `pass` |
| `try` | statement | `try:` wrapping `{expr}` with `except Exception as exc:` and `pass` |
| `raise` | statement | `raise {expr}` |
| `yield` | statement | `yield {expr}` |
| `str` | expression | `str({expr})` |
| `repr` | expression | `repr({expr})` |
| `bool` | expression | `bool({expr})` |
| `int` | expression | `int({expr})` |
| `float` | expression | `float({expr})` |
| `list` | expression | `list({expr})` |
| `set` | expression | `set({expr})` |
| `dict` | expression | `dict({expr})` |
| `tuple` | expression | `tuple({expr})` |
| `sorted` | expression | `sorted({expr})` |
| `type` | expression | `type({expr})` |
| `range` | expression | `range({expr})` |

Expression-scoped templates work both at the start of a line and inline inside
assignments, calls, conditions, comprehensions, and `return` statements (for
example `n = items.len<Tab>` -> `n = len(items)` or `if flag.not<Tab>` ->
`if not flag`). Statement-scoped templates only trigger at the start of a
statement.

Integer literals used with `.for` or `.fori` are wrapped in `range(...)`.
Signed and underscored integer literals are recognized. A variable such as `n`
is left unchanged because completion cannot know its runtime type. Thus
`10.fori` uses `enumerate(range(10))`, while `items.fori` uses
`enumerate(items)`.

When a partial name matches multiple templates, the completion menu lists each
match with a single-line preview (`↵` marks line breaks). In particular, `.f`
shows `float`, `for`, and `fori`; Tab on the exact `.for` or `.if` suffix
expands immediately, and pressing Enter on a highlighted postfix completion in
the menu applies it and activates its placeholders.

## Placeholder and Tab Behavior

For built-in placeholder templates (`.var`, `.for`, `.fori`, `.if`, `.ifn`,
`.ifnn`, `.ef`, `.try`) and any custom template using `${1:default}`, `$1`, or
`$0`, Tab accepts the current stop and advances to the next one. Shift+Tab
selects the previous stop. Typing replaces the selected text in both Emacs and
Vi editing modes. Pressing Escape cancels the placeholder session without
deleting text, and Undo restores the pre-expansion expression. After the final
stop, Tab accepts it and places the cursor at `$0` (or at the end of the
expansion). Enter accepts a selected placeholder; once you type your own code
into the final stop, Enter submits or inserts a newline normally.

Built-in placeholder selections for `.var`, `.for`, `.fori`, `.if`, `.ifn`,
`.ifnn`, and `.ef` apply when the template retains its built-in definition. If
you override a built-in template and want custom Tab stops, use `${1:default}`
and `$0` syntax directly in your template string.

### Smart Tab Jump

Smart Tab jump is enabled by default in terminal IPython. When the cursor is
immediately before a valid Python closing token, Tab moves over it without
changing source text. Repeated presses exit nested constructs:

```text
"hello|"                 -> "hello"|
print("hello|")          -> print("hello"|) -> print("hello")|
print(f"{name|}")        -> print(f"{name}|") -> print(f"{name}"|) -> print(f"{name}")|
items[index|]            -> items[index]|
list[dict[str, int|]]    -> list[dict[str, int]|] -> list[dict[str, int]]|
{"name": value|}         -> {"name": value}|
```

`|` marks the cursor and is not typed. Supported closers are single and triple
quotes plus `)`, `]`, and `}`. Detection follows Python tokens, including
multiline input, string prefixes, and f-string expressions. Tab processes an
active placeholder and an exact postfix template first, then falls back to
IPython completion, closer movement, or indentation. Ambiguous `< >`, colon,
and comma are not treated as closers.

Disable smart Tab jump persistently in `ipython_config.py` with:

```python
c.PostfixCompletionConfig.smart_tab_jump = False
```

Or toggle it at runtime with `%postfix_template smart_tab off` / `on`.

## Runtime Template Commands

Add or override a template for the current IPython session:

```python
%postfix_template add debug "print({expr}=)"
%postfix_template add withopen "with open({expr}, ${1:'r'}) as ${2:fh}:\n{indent}    $0"
```

Disable, reset one, or reset all runtime changes:

```python
%postfix_template remove tuple
%postfix_template reset withopen
%postfix_template reset --all
```

Inspect templates, toggle Smart Tab jump, export persistent config, or show help:

```python
%postfix_template list
%postfix_template smart_tab off
%postfix_template smart_tab on
%postfix_template smart_tab status
%postfix_template export
%postfix_template help
```

Runtime changes last only for the current session.

Persistent configuration belongs in
`~/.ipython/profile_default/ipython_config.py` by default. Create the profile
with `ipython profile create`; locate the active path with
`ipython locate profile default`. `IPYTHONDIR` or `--ipython-dir` can change
the IPython directory. See the [official IPython configuration guide](https://ipython.readthedocs.io/en/stable/development/config.html).

Template names must match `[A-Za-z_][A-Za-z0-9_]*`. Templates must include
`{expr}` and may also use `{indent}`, numbered snippet stops (`${1:default}`,
`$1`), final cursor position (`$0`), and literal `$$`. No other format fields,
conversions, or format specifiers are allowed.

## Development

Run tests and style checks:

```bash
uv run --extra test pytest -q
uv run --extra dev ruff check .
uv run --extra dev ruff format --check .
```

Run IPython against the current checkout without installing into system Python:

```bash
uv run --with ipython --with-editable . ipython
```

Then load `ipython_postfix_completion` in that IPython session.

Build and validate release artifacts:

```bash
uv run --extra dev python -m build
uv run --extra dev python -m twine check dist/*
```

## Publishing

Releases use GitHub Actions and PyPI Trusted Publishing. Configure the PyPI
publisher for the `fishandsheep/ipython-postfix-completion` repository, the
`publish.yml` workflow, and the `pypi` environment. Update the version in
`pyproject.toml`, push the change, then create and push the matching `v` tag.
The workflow checks the tag against the project version, runs tests, builds and
checks distributions, and publishes them. Published PyPI versions and release
tags are immutable; use a new version for fixes.

See [CHANGELOG.md](../CHANGELOG.md) for release history.
