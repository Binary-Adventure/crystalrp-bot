"""Environment configuration, validated once at startup."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass

from dotenv import load_dotenv

DEFAULT_CURRENCY = "монеты"
DEFAULT_DB_PATH = "data/bot.db"


class ConfigError(RuntimeError):
    """The environment cannot produce a usable config."""


@dataclass(frozen=True, slots=True)
class Config:
    token: str
    db_path: str
    dev_guild_id: int | None
    currency: str
    casino_min_bet: int
    casino_max_bet: int
    log_level: str
    proxy: str | None


def _int(name: str, default: int | None) -> int | None:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer, got {raw!r}") from exc


def load() -> Config:
    load_dotenv()

    token = os.getenv("DISCORD_TOKEN", "").strip()
    if not token:
        raise ConfigError("DISCORD_TOKEN is empty: copy .env.example to .env and paste the bot token")
    if token.count(".") != 2:
        # Discord rejects a bad token with LoginFailure anyway; warn instead of blocking a new format.
        logging.warning("DISCORD_TOKEN is %d characters without the usual two dots: check that it is the Bot token", len(token))

    min_bet = _int("CASINO_MIN_BET", 10)
    max_bet = _int("CASINO_MAX_BET", 10_000)
    if min_bet is None or max_bet is None or min_bet <= 0 or max_bet < min_bet:
        raise ConfigError("CASINO_MIN_BET must be positive and CASINO_MAX_BET must be >= CASINO_MIN_BET")

    log_level = (os.getenv("LOG_LEVEL", "INFO").strip() or "INFO").upper()
    logging.basicConfig(
        level=getattr(logging, log_level, logging.INFO),
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )

    return Config(
        token=token,
        db_path=os.getenv("DB_PATH", "").strip() or DEFAULT_DB_PATH,
        dev_guild_id=_int("DEV_GUILD_ID", None),
        currency=os.getenv("CURRENCY", "").strip() or DEFAULT_CURRENCY,
        casino_min_bet=min_bet,
        casino_max_bet=max_bet,
        log_level=log_level,
        proxy=os.getenv("PROXY_URL", "").strip() or None,
    )
