"""Automod rules. Pure functions over text, so every filter is testable without Discord."""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence

INVITE_RE = re.compile(r"(?:discord\.(?:gg|com/invite)|discordapp\.com/invite)/([a-z0-9-]+)", re.I)
LINK_RE = re.compile(r"https?://\S+|www\.\S+", re.I)
WORD_RE = re.compile(r"[\w@#$%&*+'-]+", re.U)


def normalize(text: str) -> str:
    """Casefold, collapse whitespace and characters repeated to dodge filters (spppaaam -> spam)."""
    return re.sub(r"(.)\1{2,}", r"\1", re.sub(r"\s+", " ", text.casefold())).strip()


def contains_banned_word(text: str, banned: Iterable[str]) -> str | None:
    """Return the banned word that occurs in `text` as a whole word, else None."""
    words = set(WORD_RE.findall(normalize(text)))
    for banned_word in banned:
        candidate = normalize(banned_word).strip()
        if not candidate:
            continue
        if " " in candidate:
            if candidate in normalize(text):
                return banned_word
        elif candidate in words:
            return banned_word
    return None


def contains_invite(text: str) -> bool:
    return INVITE_RE.search(text) is not None


def contains_link(text: str) -> bool:
    return LINK_RE.search(text) is not None


def caps_ratio(text: str) -> float:
    letters = [char for char in text if char.isalpha()]
    if not letters:
        return 0.0
    return sum(char.isupper() for char in letters) / len(letters)


def is_shouting(text: str, min_length: int, percent: int) -> bool:
    letters = [char for char in text if char.isalpha()]
    if len(letters) < min_length:
        return False
    return caps_ratio(text) * 100 >= percent


def is_spam(timestamps: Sequence[float], now: float, window: int, limit: int) -> bool:
    """True when `limit` or more messages arrived inside `window` seconds."""
    recent = [moment for moment in timestamps if now - moment <= window]
    return len(recent) >= limit


def is_repeated(text: str, previous: Iterable[str]) -> bool:
    target = normalize(text).strip()
    return bool(target) and any(normalize(old).strip() == target for old in previous)


def is_mass_mention(mentions: int, limit: int) -> bool:
    return mentions >= limit
