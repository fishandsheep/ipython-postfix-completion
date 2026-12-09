# IPython Postfix Completion

Complete Python expressions with postfix templates in IPython: type an
expression, a dot, and a template name, then press Tab.

## Install

```bash
uv tool install ipython --with ipython-postfix-completion
```

Start IPython and load the extension:

```python
%load_ext ipython_postfix_completion
```

## Common Templates

`items.for<Tab>` creates a loop. Tab selects `item`, then `pass`; type to
replace a selection.

```python
for item in items:
    pass
```

An integer literal is wrapped in `range(...)`, so `10.for<Tab>` produces
`for item in range(10):`.

`items.fori<Tab>` creates an indexed loop. Tab selects `i`, `value`, then
`pass`. For an integer literal, it uses `enumerate(range(n))`.

`condition.if<Tab>`, `value.ifn<Tab>` (`is None`), and `value.ifnn<Tab>`
(`is not None`) create conditional blocks with a selected `pass`:

```python
if condition:
    pass
```

`condition.ef<Tab>` creates `if`/`elif`/`else` branches. Tab selects each
placeholder in order: `pass`, `cond`, `pass`, `pass`. The `cond` selection
does not include its colon.

`call().try<Tab>` wraps an expression in `try`/`except` with sequential Tab
stops for `Exception`, `exc`, and `pass`.

Expression templates also work inline inside assignments, calls, conditions,
and `return` statements:

```python
n = items.len<Tab>        # -> n = len(items)
if flag.not<Tab>          # -> if not flag
print(items[0].str<Tab>   # -> print(str(items[0])
```

Other built-ins: `print`, `len`, `not`, `par`, `var`, `await`, `return`,
`while`, `raise`, `yield`, `str`, `repr`, `bool`, `int`, `float`, `list`,
`set`, `dict`, `tuple`, `sorted`, `type`, and `range`. Use
`%postfix_template list` to see their expansions.

Shift+Tab moves back to the previous placeholder, Escape cancels active
placeholders without deleting text, and Undo restores the pre-expansion
expression. Works in both Emacs and Vi editing modes in terminal IPython, and
accepting a postfix template from the completion menu with Enter activates its
placeholders.

## Smart Tab & Runtime Commands

Smart Tab jump is enabled by default in terminal IPython: when the cursor is
immediately before a closing quote or bracket (`'`, `"`, `'''`, `"""`, `)`,
`]`, `}`), pressing Tab jumps over it without modifying code.

Manage templates and Smart Tab at runtime with `%postfix_template`:

```python
%postfix_template list
%postfix_template add debug "print({expr}=)"
%postfix_template remove tuple
%postfix_template smart_tab off    # or on / status
%postfix_template export           # print ipython_config.py snippet
%postfix_template help
```

## Load Automatically

The default configuration file is:

```text
~/.ipython/profile_default/ipython_config.py
```

Create it with:

```bash
ipython profile create
```

Add the extension and any persistent templates (including custom `${1:default}`
Tab stops and `$0` final cursor positions) there:

```python
c.InteractiveShellApp.extensions = ["ipython_postfix_completion"]
c.PostfixCompletionConfig.templates = {
    "debug": "print({expr}=)",
    "withopen": "with open({expr}, ${1:'r'}) as ${2:fh}:\n{indent}    $0",
}
```

Use `%postfix_template export` inside an IPython session to print a
ready-to-paste `ipython_config.py` snippet for your active customizations.

`IPYTHONDIR` and `--ipython-dir` can change the configuration directory. Use
`ipython locate profile default` to find the active profile. See the [official
IPython configuration guide](https://ipython.readthedocs.io/en/stable/development/config.html).

For runtime template commands, detailed behavior, and contributor or release
steps, see [the extended guide](docs/REFERENCE.md).
