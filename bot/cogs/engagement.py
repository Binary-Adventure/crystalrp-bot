"""Polls, giveaways and suggestions."""

from __future__ import annotations

import json
import random

import discord
from discord import app_commands
from discord.ext import commands, tasks

from bot.utils import COLOR, SUCCESS_COLOR, embed, now, parse_duration, timestamp

POLL_PREFIX = "poll:"
GIVEAWAY_PREFIX = "gw:"
SUGGESTION_PREFIX = "sugg:"

STATUS = {
    "open": "на рассмотрении",
    "accepted": "принято",
    "denied": "отклонено",
}


class Engagement(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.giveaway_loop.start()

    def cog_unload(self) -> None:
        self.giveaway_loop.cancel()

    # ---------- polls ----------

    @staticmethod
    def poll_embed(question: str, options: list[str], counts: dict[int, int], multiple: bool) -> discord.Embed:
        lines = []
        for index, option in enumerate(options):
            lines.append(f"**{index + 1}.** {option} — {counts.get(index, 0)}")
        lines.append("")
        lines.append("Можно выбрать несколько." if multiple else "Один голос на участника.")
        return embed(f"Опрос: {question}", "\n".join(lines))

    @app_commands.command(name="poll", description="Создать опрос")
    @app_commands.describe(question="Вопрос", options="Варианты через |, от 2 до 5", multiple="Разрешить несколько ответов")
    async def poll(
        self, interaction: discord.Interaction, question: str, options: str, multiple: bool = False
    ) -> None:
        parts = [part.strip() for part in options.split("|") if part.strip()]
        if not 2 <= len(parts) <= 5:
            await interaction.response.send_message("Нужно от 2 до 5 вариантов через `|`.", ephemeral=True)
            return

        view = discord.ui.View(timeout=None)
        for index, option in enumerate(parts):
            view.add_item(
                discord.ui.Button(
                    label=option[:80], style=discord.ButtonStyle.secondary, custom_id=f"{POLL_PREFIX}{index}"
                )
            )

        await interaction.response.send_message(
            embed=self.poll_embed(question, parts, {}, multiple), view=view
        )
        message = await interaction.original_response()
        await self.bot.db.execute(  # type: ignore[attr-defined]
            "INSERT INTO polls (message_id, guild_id, channel_id, question, options, multiple) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (message.id, interaction.guild_id, message.channel.id, question, json.dumps(parts), int(multiple)),
        )

    async def handle_poll(self, interaction: discord.Interaction, index: int) -> None:
        if interaction.message is None:
            return
        row = await self.bot.db.fetchone(  # type: ignore[attr-defined]
            "SELECT question, options, multiple FROM polls WHERE message_id = ?", (interaction.message.id,)
        )
        if row is None:
            await interaction.response.send_message("Этот опрос больше не в базе.", ephemeral=True)
            return

        message_id, user_id = interaction.message.id, interaction.user.id
        already = await self.bot.db.fetchone(  # type: ignore[attr-defined]
            "SELECT option_index FROM poll_votes WHERE message_id = ? AND user_id = ? AND option_index = ?",
            (message_id, user_id, index),
        )
        if already is not None:
            await self.bot.db.execute(  # type: ignore[attr-defined]
                "DELETE FROM poll_votes WHERE message_id = ? AND user_id = ? AND option_index = ?",
                (message_id, user_id, index),
            )
        else:
            if not row["multiple"]:
                await self.bot.db.execute(  # type: ignore[attr-defined]
                    "DELETE FROM poll_votes WHERE message_id = ? AND user_id = ?", (message_id, user_id)
                )
            await self.bot.db.execute(  # type: ignore[attr-defined]
                "INSERT INTO poll_votes (message_id, user_id, option_index) VALUES (?, ?, ?)",
                (message_id, user_id, index),
            )

        counts = {
            vote["option_index"]: vote["n"]
            for vote in await self.bot.db.fetchall(  # type: ignore[attr-defined]
                "SELECT option_index, COUNT(*) AS n FROM poll_votes WHERE message_id = ? GROUP BY option_index",
                (message_id,),
            )
        }
        options = json.loads(row["options"])
        await interaction.response.edit_message(
            embed=self.poll_embed(row["question"], options, counts, bool(row["multiple"]))
        )

    # ---------- giveaways ----------

    @staticmethod
    def giveaway_embed(
        prize: str, winners: int, ends_at: int, host_id: int, ended: bool = False, winner_ids: list[int] | None = None
    ) -> discord.Embed:
        if ended:
            mentioned = ", ".join(f"<@{user_id}>" for user_id in winner_ids or []) or "нет участников"
            return embed("Розыгрыш завершён", f"**Приз:** {prize}\n**Победители:** {mentioned}", color=SUCCESS_COLOR)
        return embed(
            "Розыгрыш",
            f"**Приз:** {prize}\n**Победителей:** {winners}\n"
            f"**Хост:** <@{host_id}>\n**Конец:** {timestamp(ends_at)}\n\nНажми на кнопку, чтобы участвовать.",
        )

    @app_commands.command(name="giveaway", description="Запустить розыгрыш")
    @app_commands.describe(prize="Что разыгрываем", duration="Например 1h, 2d", winners="Сколько победителей")
    @app_commands.default_permissions(manage_guild=True)
    async def giveaway(
        self,
        interaction: discord.Interaction,
        prize: str,
        duration: str,
        winners: app_commands.Range[int, 1, 20] = 1,
    ) -> None:
        seconds = parse_duration(duration)
        if seconds is None:
            await interaction.response.send_message("Формат времени: 30m, 2h, 3d.", ephemeral=True)
            return

        ends_at = now() + seconds
        view = discord.ui.View(timeout=None)
        view.add_item(
            discord.ui.Button(label="Участвовать", style=discord.ButtonStyle.primary, custom_id=f"{GIVEAWAY_PREFIX}enter")
        )
        await interaction.response.send_message(
            embed=self.giveaway_embed(prize, winners, ends_at, interaction.user.id), view=view
        )
        message = await interaction.original_response()
        await self.bot.db.execute(  # type: ignore[attr-defined]
            "INSERT INTO giveaways (message_id, guild_id, channel_id, prize, winners, ends_at, host_id, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (message.id, interaction.guild_id, message.channel.id, prize, winners, ends_at, interaction.user.id, now()),
        )

    async def handle_giveaway(self, interaction: discord.Interaction) -> None:
        if interaction.message is None:
            return
        row = await self.bot.db.fetchone(  # type: ignore[attr-defined]
            "SELECT ends_at, ended FROM giveaways WHERE message_id = ?", (interaction.message.id,)
        )
        if row is None:
            await interaction.response.send_message("Этот розыгрыш больше не в базе.", ephemeral=True)
            return
        if row["ended"] or row["ends_at"] <= now():
            await interaction.response.send_message("Розыгрыш уже закончился.", ephemeral=True)
            return

        added = await self.bot.db.execute(  # type: ignore[attr-defined]
            "INSERT INTO giveaway_entries (message_id, user_id) VALUES (?, ?) "
            "ON CONFLICT (message_id, user_id) DO NOTHING",
            (interaction.message.id, interaction.user.id),
        )
        if added:
            await interaction.response.send_message("Ты в списке участников.", ephemeral=True)
        else:
            await interaction.response.send_message("Ты уже участвуешь.", ephemeral=True)

    @tasks.loop(seconds=30)
    async def giveaway_loop(self) -> None:
        rows = await self.bot.db.fetchall(  # type: ignore[attr-defined]
            "SELECT * FROM giveaways WHERE ended = 0 AND ends_at <= ?", (now(),)
        )
        for row in rows:
            await self.finish_giveaway(row)

    @giveaway_loop.before_loop
    async def before_giveaway_loop(self) -> None:
        await self.bot.wait_until_ready()

    async def finish_giveaway(self, row) -> None:
        entries = [
            entry["user_id"]
            for entry in await self.bot.db.fetchall(  # type: ignore[attr-defined]
                "SELECT user_id FROM giveaway_entries WHERE message_id = ?", (row["message_id"],)
            )
        ]
        winner_ids = random.sample(entries, min(int(row["winners"]), len(entries))) if entries else []
        await self.bot.db.execute(  # type: ignore[attr-defined]
            "UPDATE giveaways SET ended = 1 WHERE message_id = ?", (row["message_id"],)
        )

        channel = self.bot.get_channel(row["channel_id"])
        if not isinstance(channel, discord.TextChannel):
            return
        try:
            message = await channel.fetch_message(row["message_id"])
            await message.edit(
                embed=self.giveaway_embed(
                    row["prize"], int(row["winners"]), int(row["ends_at"]), row["host_id"], True, winner_ids
                ),
                view=None,
            )
        except discord.HTTPException:
            pass
        winners_text = ", ".join(f"<@{user_id}>" for user_id in winner_ids) or "никто не участвовал"
        await channel.send(f"Розыгрыш **{row['prize']}** завершён. Победители: {winners_text}")

    # ---------- suggestions ----------

    @staticmethod
    def suggestion_embed(author_id: int, text: str, ups: int, downs: int, status: str) -> discord.Embed:
        return embed(
            "Предложение",
            f"От <@{author_id}>\n\n{text}\n\n👍 **{ups}** · 👎 **{downs}** · {STATUS.get(status, status)}",
            color=0x57F287 if status == "accepted" else (0xED4245 if status == "denied" else COLOR),
        )

    @app_commands.command(name="suggest", description="Предложить идею серверу")
    async def suggest(self, interaction: discord.Interaction, text: str) -> None:
        row = await self.bot.db.ensure_guild(interaction.guild_id)  # type: ignore[attr-defined]
        channel = interaction.guild.get_channel(row["suggestion_channel"]) if interaction.guild else None
        if not isinstance(channel, discord.TextChannel):
            await interaction.response.send_message(
                "Админы ещё не настроили канал предложений: /setup suggestions.", ephemeral=True
            )
            return

        await interaction.response.defer(ephemeral=True)
        view = discord.ui.View(timeout=None)
        view.add_item(discord.ui.Button(emoji="👍", style=discord.ButtonStyle.secondary, custom_id=f"{SUGGESTION_PREFIX}up"))
        view.add_item(discord.ui.Button(emoji="👎", style=discord.ButtonStyle.secondary, custom_id=f"{SUGGESTION_PREFIX}down"))
        message = await channel.send(embed=self.suggestion_embed(interaction.user.id, text, 0, 0, "open"), view=view)
        await self.bot.db.execute(  # type: ignore[attr-defined]
            "INSERT INTO suggestions (message_id, guild_id, channel_id, author_id, text, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (message.id, interaction.guild_id, channel.id, interaction.user.id, text, now()),
        )
        await interaction.followup.send(f"Предложение отправлено в {channel.mention}.", ephemeral=True)

    async def handle_suggestion(self, interaction: discord.Interaction, value: int) -> None:
        if interaction.message is None:
            return
        row = await self.bot.db.fetchone(  # type: ignore[attr-defined]
            "SELECT author_id, text, status FROM suggestions WHERE message_id = ?", (interaction.message.id,)
        )
        if row is None:
            await interaction.response.send_message("Это предложение больше не в базе.", ephemeral=True)
            return

        message_id, user_id = interaction.message.id, interaction.user.id
        previous = await self.bot.db.fetchone(  # type: ignore[attr-defined]
            "SELECT value FROM suggestion_votes WHERE message_id = ? AND user_id = ?", (message_id, user_id)
        )
        if previous is not None and previous["value"] == value:
            await self.bot.db.execute(  # type: ignore[attr-defined]
                "DELETE FROM suggestion_votes WHERE message_id = ? AND user_id = ?", (message_id, user_id)
            )
        else:
            await self.bot.db.execute(  # type: ignore[attr-defined]
                "INSERT INTO suggestion_votes (message_id, user_id, value) VALUES (?, ?, ?) "
                "ON CONFLICT (message_id, user_id) DO UPDATE SET value = excluded.value",
                (message_id, user_id, value),
            )

        counts = await self.bot.db.fetchone(  # type: ignore[attr-defined]
            "SELECT "
            "COALESCE(SUM(CASE WHEN value = 1 THEN 1 ELSE 0 END), 0) AS ups, "
            "COALESCE(SUM(CASE WHEN value = -1 THEN 1 ELSE 0 END), 0) AS downs "
            "FROM suggestion_votes WHERE message_id = ?",
            (message_id,),
        )
        await interaction.response.edit_message(
            embed=self.suggestion_embed(row["author_id"], row["text"], counts["ups"], counts["downs"], row["status"])
        )

    suggestion = app_commands.Group(
        name="suggestion",
        description="Статус предложения",
        default_permissions=discord.Permissions(manage_guild=True),
    )

    async def set_status(self, interaction: discord.Interaction, message_id: int, status: str) -> None:
        row = await self.bot.db.fetchone(  # type: ignore[attr-defined]
            "SELECT * FROM suggestions WHERE message_id = ?", (message_id,)
        )
        if row is None:
            await interaction.response.send_message("Такого предложения нет.", ephemeral=True)
            return
        await self.bot.db.execute(  # type: ignore[attr-defined]
            "UPDATE suggestions SET status = ? WHERE message_id = ?", (status, message_id)
        )
        counts = await self.bot.db.fetchone(  # type: ignore[attr-defined]
            "SELECT "
            "COALESCE(SUM(CASE WHEN value = 1 THEN 1 ELSE 0 END), 0) AS ups, "
            "COALESCE(SUM(CASE WHEN value = -1 THEN 1 ELSE 0 END), 0) AS downs "
            "FROM suggestion_votes WHERE message_id = ?",
            (message_id,),
        )
        channel = self.bot.get_channel(row["channel_id"])
        if isinstance(channel, discord.TextChannel):
            try:
                message = await channel.fetch_message(message_id)
                await message.edit(
                    embed=self.suggestion_embed(row["author_id"], row["text"], counts["ups"], counts["downs"], status)
                )
            except discord.HTTPException:
                pass
        await interaction.response.send_message(f"Статус: {STATUS[status]}.", ephemeral=True)

    @suggestion.command(name="accept", description="Принять предложение")
    async def suggestion_accept(self, interaction: discord.Interaction, message_id: str) -> None:
        if not message_id.isdigit():
            await interaction.response.send_message("Нужен id сообщения.", ephemeral=True)
            return
        await self.set_status(interaction, int(message_id), "accepted")

    @suggestion.command(name="deny", description="Отклонить предложение")
    async def suggestion_deny(self, interaction: discord.Interaction, message_id: str) -> None:
        if not message_id.isdigit():
            await interaction.response.send_message("Нужен id сообщения.", ephemeral=True)
            return
        await self.set_status(interaction, int(message_id), "denied")

    # ---------- routing ----------

    @commands.Cog.listener()
    async def on_interaction(self, interaction: discord.Interaction) -> None:
        if interaction.type is not discord.InteractionType.component:
            return
        custom_id = (interaction.data or {}).get("custom_id", "")
        if custom_id.startswith(POLL_PREFIX):
            await self.handle_poll(interaction, int(custom_id[len(POLL_PREFIX) :]))
        elif custom_id == f"{GIVEAWAY_PREFIX}enter":
            await self.handle_giveaway(interaction)
        elif custom_id.startswith(SUGGESTION_PREFIX):
            await self.handle_suggestion(interaction, 1 if custom_id.endswith("up") else -1)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Engagement(bot))
