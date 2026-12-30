"""When is a level complete?

A "unit" is one approval the level asks for. A slot is one unit, filled by any one
of its people, or one unit per person when every holder must approve. One person
can cover several units, for example as Project Manager and Department Head.
"""
from collections.abc import Collection, Sequence

Units = Collection[int]


def count(completion: str, approvals: Sequence[Units]) -> int:
    """How far these people's approvals bring the level."""
    if completion == "ALL":
        return len({unit for units in approvals for unit in units})
    if completion == "ANY":
        return min(1, len(approvals))
    return _different_people(approvals)


def needed(level: dict, unit_count: int) -> int:
    return {"ALL": unit_count, "ANY": 1}.get(level["completion"], level["min_approvals"])


def _different_people(approvals: Sequence[Units]) -> int:
    """For "at least 2 of 3": each person counts once and each unit counts once,
    paired in the way that gives the most (bipartite matching)."""
    holder: dict[int, int] = {}

    def place(person: int, tried: set[int]) -> bool:
        for unit in approvals[person]:
            if unit not in tried:
                tried.add(unit)
                if unit not in holder or place(holder[unit], tried):
                    holder[unit] = person
                    return True
        return False

    return sum(place(person, set()) for person in range(len(approvals)))
