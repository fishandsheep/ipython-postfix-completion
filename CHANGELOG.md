# Changelog

All notable changes to this project are documented here.

## [Unreleased]

### Added

- Sub-expression (inline) postfix completion for expression templates inside
  assignments, function calls, conditions, comprehensions, and `return`
  statements (e.g., `n = items.len<Tab>` -> `n = len(items)`).
- Unified snippet placeholder syntax (`${1:default}`, `$1`, `$0`, `$$`) for
  both built-in and custom templates.
- New built-in templates: `.ifn`, `.ifnn`, `.try`, `.bool`, `.int`, `.float`,
  `.repr`, and `.sorted`.
- Full Vi editing mode support for placeholder replacement and dot trigger
  scoping (no longer hijacks `.` in Vi normal mode).
- Placeholder activation when accepting postfix templates from the completion
  menu with Enter, plus single-line `↵` menu previews for multiline templates.
- Escape key cancellation for active placeholder sessions and single-step Undo
  support for postfix expansions.
- New `%postfix_template` subcommands: `smart_tab [on|off|status]`, `export`,
  and `help`.

### Fixed

- Fixed stale placeholder state persisting after buffer reset, Ctrl-C, or
  cursor movement outside the active placeholder.
- Stripped trailing whitespace before `.` so `x .len` expands to `len(x)`.
- Prevented Enter from being swallowed after typing code into the final
  placeholder stop.

### Changed

- Modularized the package into cohesive submodules (`config`, `templates`,
  `parser`, `placeholders`, `smart_tab`, `magic`).
- Optimized Smart Tab jump with an O(1) pre-check before tokenizing, cached
  validated templates in `PostfixState`, and batched non-postfix completions in
  `PostfixPTCompleter`.

## [0.2.1] - 2026-10-05

### Added

- Added built-in `.for`, `.fori`, `.ef`, `.type`, and `.range` templates.
- Added editable, sequential Tab stops for loop and conditional templates,
  with Shift+Tab navigation to previous stops.
- Wrapped integer literals in `range(...)` for `.for` and `.fori` templates.

### Changed

- Updated the built-in `.if` template to include an editable `pass` body.
- Simplified the README and moved detailed usage and maintenance notes to
  `docs/REFERENCE.md`.

## [0.2.0] - 2026-08-09

### Added

- Smart Tab navigation over Python string and bracket closing tokens.
- Editable `key` placeholder for the built-in `.var` template.
- Runtime configuration for enabling or disabling Smart Tab.
- CI coverage for Python 3.11–3.14 and IPython 9.x.

### Changed

- `.var` now expands `expr.var` to `key = expr` and selects `key`.
- Smart Tab navigation is enabled by default in terminal IPython.
- IPython 10+ is not currently supported.

### Migration from 0.1.x

The `.var` expansion changed from `expr = ` to `key = expr`. Users who
depend on the old cursor position or assignment shape should keep using a
custom template until they migrate.

## [0.1.1] - 2026-07-10

- Added the `.var` and `.await` templates.

## [0.1.0] - 2026-07-05

- Initial release.
