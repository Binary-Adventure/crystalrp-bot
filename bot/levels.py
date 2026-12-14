"""Level curve. Kept out of the cog so the numbers can be tested without Discord."""

from __future__ import annotations

MAX_LEVEL = 200


def xp_for_level(level: int) -> int:
    """XP needed to go from `level` to `level + 1`."""
    return 5 * level * level + 50 * level + 100


def level_for_xp(xp: int) -> int:
    level = 0
    while level < MAX_LEVEL and xp >= xp_for_level(level):
        xp -= xp_for_level(level)
        level += 1
    return level


def level_progress(xp: int) -> tuple[int, int, int]:
    """(level, xp inside the level, xp needed for the next level)."""
    level = 0
    while level < MAX_LEVEL and xp >= xp_for_level(level):
        xp -= xp_for_level(level)
        level += 1
    return level, xp, xp_for_level(min(level, MAX_LEVEL))


def xp_for_total_level(level: int) -> int:
    """Total XP required to reach `level` from zero."""
    return sum(xp_for_level(step) for step in range(min(level, MAX_LEVEL)))
