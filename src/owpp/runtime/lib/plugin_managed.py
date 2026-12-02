# Plugin managed library (docs/libraries.md). Every bundle gets it. It holds the decision
# every ownership guard makes about a collection the plugin manages, by id.
#
# The caller reads and writes the collection, and keeps its own safety policy. This module
# only says which entries to keep, add, replace and remove. With no owned id it changes
# nothing: a guard that cannot tell what it owns must not prune by accident.


class ManagedPlan:
    """What to do with a managed collection, by entry id.

    `keep` is the existing entries to leave as they are, in their order. `add` and `replace`
    are the wanted ids that have no existing entry and that have one to replace, in wanted
    order. `remove` is the owned existing entries that are no longer wanted, in existing
    order. `blocked` is wanted ids an entry not ours already has; its owner keeps it."""

    __slots__ = ("keep", "add", "replace", "remove", "blocked")

    def __init__(self, keep=(), add=(), replace=(), remove=(), blocked=()):
        self.keep = tuple(keep)
        self.add = tuple(add)
        self.replace = tuple(replace)
        self.remove = tuple(remove)
        self.blocked = tuple(blocked)

    def __eq__(self, other):
        if not isinstance(other, ManagedPlan):
            return NotImplemented
        return all(getattr(self, name) == getattr(other, name) for name in self.__slots__)

    def __repr__(self):
        fields = ", ".join(f"{name}={getattr(self, name)!r}" for name in self.__slots__)
        return f"ManagedPlan({fields})"


def managed_plan(
    existing,
    wanted,
    owned,
    prune: bool = True,
    take_over: bool = False,
) -> ManagedPlan:
    """The decision for a collection: `existing` and `wanted` are entry ids, and `owned` is
    the ids that are the plugin's (including the wanted ones it is about to write). An owned
    entry with a wanted id is replaced. An owned one without is removed when `prune`, else
    kept.

    An entry not ours is kept unless its id is wanted and `take_over`: then `replace` takes
    it over (adoption), otherwise it is `blocked` and the wanted entry is not added. With no
    `owned` id the plan is a no-op: keep every existing entry and add nothing."""
    existing = list(existing)
    wanted = list(wanted)
    owned = set(owned)
    if not owned:
        return ManagedPlan(keep=existing)
    have = set(existing)
    want = set(wanted)
    keep = []
    remove = []
    for entry_id in existing:
        if entry_id in owned:
            if entry_id not in want:
                (remove if prune else keep).append(entry_id)
        elif entry_id not in want or not take_over:
            keep.append(entry_id)
    replace = [
        entry_id for entry_id in wanted if entry_id in have and (entry_id in owned or take_over)
    ]
    blocked = [
        entry_id
        for entry_id in wanted
        if entry_id in have and entry_id not in owned and not take_over
    ]
    add = [entry_id for entry_id in wanted if entry_id not in have]
    return ManagedPlan(
        keep=keep,
        add=add,
        replace=replace,
        remove=remove,
        blocked=blocked,
    )


# end plugin managed library
