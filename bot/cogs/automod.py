"""Automod: spam, mass mentions, caps, invites, links, banned words. Deletes and records a hit."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from datetime import timedelta

import discord
from discord import app_commands
from discord.ext import commands

from bot import automod
from bot.utils import ERROR_COLOR, SUCCESS_COLOR, embed, now

HISTORY = 8
NOTICE_TTL = 8


class Automod(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.recent: dict[int, deque[float]] = defaultdict(lambda: deque(maxlen=HISTORY))
        self.last_text: dict[int, deque[str]] = defaultdict(lambda: deque(maxlen=3))

    async def settings(self, guild_id: int) -> dict:
        await self.bot.db.execute(  # type: ignore[attr-defined]
            "INSERT INTO automod (guild_id) VALUES (?) ON CONFLICT (guild_id) DO NOTHING", (guild_id,)
        )
        row = await self.bot.db.fetchone("SELECT * FROM automod WHERE guild_id = ?", (guild_id,))  # type: ignore[attr-defined]
        return dict(row) if row else {}

    async def words(self, guild_id: int) -> set[str]:
        rows = await self.bot.db.fetchall(  # type: ignore[attr-defined]
            "SELECT word FROM automod_words WHERE guild_id = ?", (guild_id,)
        )
        return {row["word"] for row in rows}

    def exempt(self, message: discord.Message, config: dict) -> bool:
        """Admins and bots are never filtered. Duck typing keeps this testable and safe on partial members."""
        author = message.author
        permissions = getattr(author, "guild_permissions", None)
        if getattr(author, "bot", False):
            return True
        return bool(permissions and permissions.manage_messages)

    def check(self, message: discord.Message, config: dict, banned: set[str]) -> str | None:
        """Return the rule name that fired, or None. The order is by how obvious the abuse is."""
        content = message.content
        timestamps = self.recent[message.author.id]
        timestamps.append(time.monotonic())
        self.last_text[message.author.id].append(content)

        if automod.is_mass_mention(len(message.mentions), int(config["mention_limit"])):
            return "массовые упоминания"
        if config["block_invites"] and automod.contains_invite(content):
            return "чужие инвайты"
        if config["block_links"] and automod.contains_link(content):
            return "ссылки"
        banned_word = automod.contains_banned_word(content, banned)
        if banned_word:
            return f"запрещённое слово: {banned_word}"
        if automod.is_shouting(content, int(config["caps_min_length"]), int(config["caps_percent"])):
            return "капс"
        if automod.is_spam(list(timestamps), time.monotonic(), int(config["spam_window"]), int(config["spam_limit"])):
            return "флуд"
        if automod.is_repeated(content, list(self.last_text[message.author.id])[:-1]):
            return "повторы"
        return None

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.guild is None or not message.content:
            return
        config = await self.settings(message.guild.id)
        if not config.get("enabled"):
            return
        if self.exempt(message, config):
            return

        rule = self.check(message, config, await self.words(message.guild.id))
        if rule is None:
            return

        try:
            await message.delete()
        except discord.HTTPException:
            pass

        await self.bot.db.execute(  # type: ignore[attr-defined]
            "INSERT INTO automod_hits (guild_id, user_id, kind, created_at) VALUES (?, ?, ?, ?)",
            (message.guild.id, message.author.id, rule, now()),
        )
        await self.punish(message, config, rule)
        await self.notice(message, rule)
        await self.log(message, rule)

    async def punish(self, message: discord.Message, config: dict, rule: str) -> None:
        limit = int(config["timeout_after"])
        if limit <= 0:
            return
        hits = await self.bot.db.fetchone(  # type: ignore[attr-defined]
            "SELECT COUNT(*) AS n FROM automod_hits WHERE guild_id = ? AND user_id = ? AND created_at >= ?",
            (message.guild.id, message.author.id, now() - 3600),
        )
        if not hits or int(hits["n"]) < limit:
            return
        if not isinstance(message.author, discord.Member) or message.guild.me.top_role <= message.author.top_role:
            return
        try:
            await message.author.timeout(
                discord.utils.utcnow().replace(microsecond=0) + timedelta(minutes=10),
                reason=f"Автомодерация: {rule}",
            )
        except discord.HTTPException:
            return
        await self.log(message, f"{rule} → мут 10 минут")

    async def notice(self, message: discord.Message, rule: str) -> None:
        try:
            await message.channel.send(
                f"{message.author.mention}, сообщение удалено: {rule}.", delete_after=NOTICE_TTL
            )
        except discord.HTTPException:
            pass

    async def log(self, message: discord.Message, rule: str) -> None:
        row = await self.bot.db.fetchone(  # type: ignore[attr-defined]
            "SELECT modlog_channel FROM guilds WHERE guild_id = ?", (message.guild.id,)
        )
        channel = message.guild.get_channel(row["modlog_channel"]) if row and row["modlog_channel"] else None
        if isinstance(channel, discord.TextChannel):
            content = message.content[:500] or "*без текста*"
            await channel.send(
                embed=embed(
                    "Автомодерация",
                    f"{message.author.mention} в {message.channel.mention}\n"
                    f"Правило: {rule}\n{content}",
                    color=ERROR_COLOR,
                )
            )

    # ---------- commands ----------

    automod = app_commands.Group(
        name="automod",
        description="Автомодерация",
        default_permissions=discord.Permissions(manage_guild=True),
    )

    @automod.command(name="status", description="Показать настройки автомодерации")
    async def automod_status(self, interaction: discord.Interaction) -> None:
        config = await self.settings(interaction.guild_id)  # type: ignore[arg-type]
        words = sorted(await self.words(interaction.guild_id))  # type: ignore[arg-type]
        lines = [
            f"Включена: {'да' if config['enabled'] else 'нет'}",
            f"Флуд: {config['spam_limit']} сообщений за {config['spam_window']} с",
            f"Упоминания: не больше {config['mention_limit']}",
            f"Капс: от {config['caps_min_length']} букв и {config['caps_percent']}%",
            f"Инвайты: {'блок' if config['block_invites'] else 'разрешены'}",
            f"Ссылки: {'блок' if config['block_links'] else 'разрешены'}",
            f"Мут после: {config['timeout_after'] or 'выключено'}",
            "Слова: " + (", ".join(words) if words else "нет"),
        ]
        await interaction.response.send_message(embed=embed("Автомодерация", "\n".join(lines)), ephemeral=True)

    @automod.command(name="toggle", description="Включить или выключить автомодерацию")
    async def automod_toggle(self, interaction: discord.Interaction, enabled: bool) -> None:
        await self.settings(interaction.guild_id)  # type: ignore[arg-type]
        await self.bot.db.execute(  # type: ignore[attr-defined]
            "UPDATE automod SET enabled = ? WHERE guild_id = ?", (int(enabled), interaction.guild_id)
        )
        await interaction.response.send_message(
            embed=embed("Автомодерация", "Включена." if enabled else "Выключена.", color=SUCCESS_COLOR),
            ephemeral=True,
        )

    @automod.command(name="set", description="Изменить порог правила")
    @app_commands.describe(rule="Что настроить", value="Новое значение")
    @app_commands.choices(
        rule=[
            app_commands.Choice(name="spam_limit", value="spam_limit"),
            app_commands.Choice(name="spam_window", value="spam_window"),
            app_commands.Choice(name="mention_limit", value="mention_limit"),
            app_commands.Choice(name="caps_min_length", value="caps_min_length"),
            app_commands.Choice(name="caps_percent", value="caps_percent"),
            app_commands.Choice(name="timeout_after", value="timeout_after"),
        ]
    )
    async def automod_set(
        self, interaction: discord.Interaction, rule: app_commands.Choice[str], value: app_commands.Range[int, 0, 1000]
    ) -> None:
        if rule.value == "caps_percent" and not 0 <= value <= 100:
            await interaction.response.send_message("Процент от 0 до 100.", ephemeral=True)
            return
        await self.settings(interaction.guild_id)  # type: ignore[arg-type]
        await self.bot.db.execute(  # type: ignore[attr-defined]
            f"UPDATE automod SET {rule.value} = ? WHERE guild_id = ?", (value, interaction.guild_id)
        )
        await interaction.response.send_message(f"{rule.value} = {value}", ephemeral=True)

    @automod.command(name="block", description="Разрешить или запретить инвайты и ссылки")
    async def automod_block(
        self,
        interaction: discord.Interaction,
        invites: bool | None = None,
        links: bool | None = None,
    ) -> None:
        await self.settings(interaction.guild_id)  # type: ignore[arg-type]
        if invites is not None:
            await self.bot.db.execute(  # type: ignore[attr-defined]
                "UPDATE automod SET block_invites = ? WHERE guild_id = ?", (int(invites), interaction.guild_id)
            )
        if links is not None:
            await self.bot.db.execute(  # type: ignore[attr-defined]
                "UPDATE automod SET block_links = ? WHERE guild_id = ?", (int(links), interaction.guild_id)
            )
        await interaction.response.send_message("Сохранено.", ephemeral=True)

    word = app_commands.Group(
        name="word",
        description="Запрещённые слова",
        default_permissions=discord.Permissions(manage_guild=True),
    )

    @word.command(name="add", description="Добавить слово в фильтр")
    async def word_add(self, interaction: discord.Interaction, word: str) -> None:
        if len(word) > 60:
            await interaction.response.send_message("Слишком длинное слово.", ephemeral=True)
            return
        await self.bot.db.execute(  # type: ignore[attr-defined]
            "INSERT INTO automod_words (guild_id, word) VALUES (?, ?) ON CONFLICT (guild_id, word) DO NOTHING",
            (interaction.guild_id, word.casefold().strip()),
        )
        await interaction.response.send_message(f"Добавлено: `{word}`", ephemeral=True)

    @word.command(name="remove", description="Убрать слово из фильтра")
    async def word_remove(self, interaction: discord.Interaction, word: str) -> None:
        removed = await self.bot.db.execute(  # type: ignore[attr-defined]
            "DELETE FROM automod_words WHERE guild_id = ? AND word = ?",
            (interaction.guild_id, word.casefold().strip()),
        )
        await interaction.response.send_message("Убрано." if removed else "Такого слова нет.", ephemeral=True)

    @word.command(name="list", description="Список запрещённых слов")
    async def word_list(self, interaction: discord.Interaction) -> None:
        words = sorted(await self.words(interaction.guild_id))  # type: ignore[arg-type]
        await interaction.response.send_message(
            "Слова: " + (", ".join(f"`{word}`" for word in words) if words else "список пуст"), ephemeral=True
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Automod(bot))
