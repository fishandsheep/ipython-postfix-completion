"""Configuration and runtime state for IPython postfix completion."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from IPython.core.completer import CompletionContext
from traitlets import Bool, Unicode
from traitlets import Dict as TraitletsDict
from traitlets import List as TraitletsList
from traitlets.config.configurable import Configurable

from .templates import (
    DEFAULT_TEMPLATES,
    validate_template_name,
    validate_templates,
)

STATE_NAME = "postfix_completion"
DEFAULT_STYLE = "bg:#44475a #f8f8f2"
DEFAULT_SELECTED_STYLE = "bg:#6272a4 #ffffff"
MAGIC_NAME = "postfix_template"
NO_MAGIC = object()
NO_MAGIC_ATTR = object()


class PostfixCompletionConfig(Configurable):
    """Configurable postfix completion templates."""

    templates = TraitletsDict(
        default_value={},
        help="Postfix template strings keyed by template name.",
    ).tag(config=True)
    disabled_templates = TraitletsList(
        Unicode(),
        default_value=[],
        help="Template names to disable.",
    ).tag(config=True)
    style = Unicode(
        DEFAULT_STYLE,
        help="Prompt-toolkit style for postfix completion menu entries.",
    ).tag(config=True)
    selected_style = Unicode(
        DEFAULT_SELECTED_STYLE,
        help="Prompt-toolkit selected style for postfix completion menu entries.",
    ).tag(config=True)
    smart_tab_jump = Bool(
        True,
        help="Move Tab over adjacent Python string and bracket closing tokens.",
    ).tag(config=True)


@dataclass
class PostfixState:
    """Per-shell runtime state for the postfix completion extension."""

    matcher: Callable[[CompletionContext], dict]
    config: PostfixCompletionConfig
    original_key_bindings: object | None = None
    original_completer: object | None = None
    original_magic: object = NO_MAGIC
    original_magic_attr: object = NO_MAGIC_ATTR
    runtime_templates: dict[str, str] | None = None
    runtime_disabled_templates: set[str] | None = None
    _cached_key: tuple | None = None
    _cached_templates: dict[str, str] | None = None

    def __post_init__(self) -> None:
        if self.runtime_templates is None:
            self.runtime_templates = {}
        if self.runtime_disabled_templates is None:
            self.runtime_disabled_templates = set()

    def invalidate_cache(self) -> None:
        self._cached_key = None
        self._cached_templates = None

    def effective_templates(self) -> dict[str, str]:
        config_templates = tuple(self.config.templates.items())
        config_disabled = tuple(self.config.disabled_templates)
        runtime_templates = tuple((self.runtime_templates or {}).items())
        runtime_disabled = frozenset(self.runtime_disabled_templates or ())
        cache_key = (
            config_templates,
            config_disabled,
            runtime_templates,
            runtime_disabled,
        )
        if self._cached_key == cache_key and self._cached_templates is not None:
            return dict(self._cached_templates)

        validate_templates(dict(self.config.templates))
        for name in config_disabled:
            validate_template_name(name)

        templates = dict(DEFAULT_TEMPLATES)
        templates.update(self.config.templates)
        templates.update(self.runtime_templates or {})
        disabled = set(config_disabled) | set(runtime_disabled)
        for name in disabled:
            templates.pop(name, None)

        self._cached_key = cache_key
        self._cached_templates = templates
        return dict(templates)

    def template_origin(self, name: str) -> str:
        if name in (self.runtime_disabled_templates or set()) or name in set(
            self.config.disabled_templates
        ):
            return "disabled"
        if name in (self.runtime_templates or {}):
            return "custom"
        if name in self.config.templates:
            return "custom"
        if name in DEFAULT_TEMPLATES:
            return "builtin"
        return "custom"
