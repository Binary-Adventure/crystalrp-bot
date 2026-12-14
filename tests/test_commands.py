"""Discord rejects a whole command sync when one name or description is out of bounds.

This test builds the real command tree and checks every payload before a token is ever used.
"""

import asyncio
from types import SimpleNamespace

from bot.main import COGS, CommunityBot

NAME_LIMIT = 32
DESCRIPTION_LIMIT = 100


def payloads():
    config = SimpleNamespace(
        token="a.b.c",
        db_path="data/test.db",
        dev_guild_id=None,
        currency="монеты",
        casino_min_bet=10,
        casino_max_bet=10_000,
        log_level="INFO",
        proxy=None,
    )

    async def build():
        bot = CommunityBot(config)
        try:
            for name in COGS:
                await bot.load_extension(f"bot.cogs.{name}")
            return [command.to_dict(bot.tree) for command in bot.tree.get_commands()]
        finally:
            await bot.close()

    return asyncio.run(build())


def walk(payload):
    yield payload
    for option in payload.get("options", []):
        yield from walk(option)


def test_every_command_payload_fits_discord_limits():
    for payload in payloads():
        for node in walk(payload):
            name = node["name"]
            description = node.get("description", "")
            assert 1 <= len(name) <= NAME_LIMIT, name
            assert name == name.lower(), name
            assert 1 <= len(description) <= DESCRIPTION_LIMIT, (name, description)
            for choice in node.get("choices", []):
                assert len(choice["name"]) <= DESCRIPTION_LIMIT, choice


def test_expected_commands_are_registered():
    names = {payload["name"] for payload in payloads()}
    for expected in ("balance", "blackjack", "ban", "ticket", "setup", "giveaway", "rank"):
        assert expected in names
