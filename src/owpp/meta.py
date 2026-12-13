"""What a deploy stores in a function's `meta`."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class FunctionMeta:
    managed_by: str = ""
    description: str = ""
    sources: dict = field(default_factory=dict)
    requires: dict | None = None
    origin: dict | None = None

    @classmethod
    def of(cls, function: Any) -> FunctionMeta:
        from .openwebui import field_of

        return cls.from_stored(field_of(function, "meta"))

    @classmethod
    def from_stored(cls, meta: Any) -> FunctionMeta:
        meta = meta if isinstance(meta, dict) else {}
        requires = meta.get("requires")
        origin = meta.get("origin")
        return cls(
            managed_by=meta.get("managed_by") or "",
            description=meta.get("description") or "",
            sources=meta.get("sources") or {},
            requires=requires if isinstance(requires, dict) else None,
            origin=origin if isinstance(origin, dict) else None,
        )

    def stored(self) -> dict:
        meta: dict = {"description": self.description, "managed_by": self.managed_by}
        if self.sources:
            meta["sources"] = self.sources
        meta["requires"] = self.requires or {}
        if self.origin:
            meta["origin"] = self.origin
        return meta

    def same_as(self, other: FunctionMeta) -> bool:
        return self.stored() == other.stored()


def function_meta(content: str, plugin: Any = None) -> FunctionMeta:
    from .bundle import NOTE, parse_frontmatter, text_of
    from .openwebui import MANAGED_BY
    from .origin import plugin_origin

    description = " ".join(text_of(parse_frontmatter(content).get("description")).split())
    requires = plugin.manifest.get("requires") if plugin is not None else None
    sources = dict(plugin.pins) if plugin is not None else {}
    return FunctionMeta(
        managed_by=MANAGED_BY,
        description=f"{NOTE} {description}" if description else NOTE,
        sources=sources,
        requires=dict(requires) if isinstance(requires, dict) else {},
        origin=plugin_origin(plugin.folder) if plugin is not None else None,
    )
