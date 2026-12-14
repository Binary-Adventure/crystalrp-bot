"""The automod listener against a fake message: no Discord connection needed."""

import asyncio
from types import SimpleNamespace

from bot.cogs.automod import Automod

DEFAULTS = {
    "guild_id": 1,
    "enabled": 1,
    "spam_limit": 5,
    "spam_window": 5,
    "mention_limit": 5,
    "caps_min_length": 200,
    "caps_percent": 99,
    "block_invites": 1,
    "block_links": 0,
    "timeout_after": 0,
}


class FakeDB:
    def __init__(self):
        self.hits = []

    async def execute(self, sql, params=()):
        if "automod_hits" in sql:
            self.hits.append(params)
        return 1

    async def fetchone(self, sql, params=()):
        if "FROM automod " in sql:
            return DEFAULTS
        if "modlog_channel" in sql:
            return {"modlog_channel": None}
        return None

    async def fetchall(self, sql, params=()):
        if "automod_words" in sql:
            return [{"word": "казино"}]
        return []


def message(content, can_manage=False, is_bot=False):
    channel = SimpleNamespace(sent=[])

    async def send(*args, **kwargs):
        channel.sent.append((args, kwargs))

    channel.send = send
    state = SimpleNamespace(deleted=False)

    async def delete():
        state.deleted = True

    author = SimpleNamespace(id=42, bot=is_bot, mention="<@42>")
    if can_manage:
        author.guild_permissions = SimpleNamespace(manage_messages=True)
    else:
        author.guild_permissions = SimpleNamespace(manage_messages=False)

    msg = SimpleNamespace(
        id=1,
        content=content,
        author=author,
        channel=channel,
        guild=SimpleNamespace(id=1, me=SimpleNamespace(top_role=SimpleNamespace(position=99))),
        mentions=[],
        delete=delete,
        state=state,
    )
    return msg


def run(content, **kwargs):
    bot = SimpleNamespace(db=FakeDB())
    cog = Automod(bot)
    msg = message(content, **kwargs)
    asyncio.run(cog.on_message(msg))
    return cog, bot.db, msg


def test_banned_word_is_deleted_and_recorded():
    _, db, msg = run("заходи в казино")
    assert msg.state.deleted is True
    assert len(db.hits) == 1
    assert "казино" in db.hits[0][2]


def test_admin_message_is_not_touched():
    _, db, msg = run("заходи в казино", can_manage=True)
    assert msg.state.deleted is False
    assert db.hits == []


def test_bot_message_is_not_touched():
    _, db, msg = run("заходи в казино", is_bot=True)
    assert msg.state.deleted is False
    assert db.hits == []


def test_invite_link_is_deleted():
    _, db, msg = run("join discord.gg/abcdef")
    assert msg.state.deleted is True
    assert db.hits[0][2] == "чужие инвайты"


def test_clean_message_passes():
    _, db, msg = run("добрый вечер, как дела")
    assert msg.state.deleted is False
    assert db.hits == []


def test_links_pass_while_block_links_is_off():
    _, db, msg = run("смотри https://example.com")
    assert msg.state.deleted is False
    assert db.hits == []
