"""Tickets as private threads."""

from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from bot.utils import COLOR, SUCCESS_COLOR, embed, now


class Tickets(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="ticket", description="Открыть обращение к администрации")
    async def ticket(self, interaction: discord.Interaction) -> None:
        if not isinstance(interaction.channel, discord.TextChannel):
            await interaction.response.send_message("Тикеты открываются из текстового канала.", ephemeral=True)
            return
        open_ticket = await self.bot.db.fetchone(  # type: ignore[attr-defined]
            "SELECT channel_id FROM tickets WHERE guild_id = ? AND user_id = ? AND closed_at IS NULL",
            (interaction.guild_id, interaction.user.id),
        )
        if open_ticket:
            await interaction.response.send_message(
                f"У тебя уже есть открытый тикет: <#{open_ticket['channel_id']}>", ephemeral=True
            )
            return

        try:
            await interaction.response.defer(ephemeral=True)
        except discord.HTTPException:
            return

        try:
            thread = await interaction.channel.create_thread(
                name=f"ticket-{interaction.user.name}"[:100],
                type=discord.ChannelType.private_thread,
                invitable=False,
                auto_archive_duration=1440,
            )
            await thread.add_user(interaction.user)
        except discord.HTTPException as error:
            await interaction.followup.send(f"Не получилось создать тикет: {error}", ephemeral=True)
            return

        view = discord.ui.View(timeout=None)
        view.add_item(
            discord.ui.Button(label="Закрыть", style=discord.ButtonStyle.danger, custom_id="ticket:close")
        )
        await thread.send(
            embed=embed(
                "Обращение",
                f"{interaction.user.mention}, опиши вопрос одним сообщением. "
                "Администратор ответит здесь. Кнопка ниже закрывает тикет.",
                color=COLOR,
            ),
            view=view,
        )
        await self.bot.db.execute(  # type: ignore[attr-defined]
            "INSERT INTO tickets (channel_id, guild_id, user_id, opened_at) VALUES (?, ?, ?, ?)",
            (thread.id, interaction.guild_id, interaction.user.id, now()),
        )
        await interaction.followup.send(f"Тикет открыт: {thread.mention}", ephemeral=True)

    @commands.Cog.listener()
    async def on_interaction(self, interaction: discord.Interaction) -> None:
        if interaction.type is not discord.InteractionType.component:
            return
        custom_id = (interaction.data or {}).get("custom_id", "")
        if custom_id != "ticket:close":
            return
        if not isinstance(interaction.channel, discord.Thread) or interaction.guild is None:
            await interaction.response.send_message("Это не тикет.", ephemeral=True)
            return

        row = await self.bot.db.fetchone(  # type: ignore[attr-defined]
            "SELECT user_id, closed_at FROM tickets WHERE channel_id = ?", (interaction.channel.id,)
        )
        if row is None:
            await interaction.response.send_message("Этот тикет не в базе.", ephemeral=True)
            return
        is_owner = interaction.user.id == row["user_id"]
        if not is_owner and not interaction.user.guild_permissions.manage_threads:
            await interaction.response.send_message("Закрыть тикет может автор или модератор.", ephemeral=True)
            return
        if row["closed_at"]:
            await interaction.response.send_message("Тикет уже закрыт.", ephemeral=True)
            return

        await self.bot.db.execute(  # type: ignore[attr-defined]
            "UPDATE tickets SET closed_at = ? WHERE channel_id = ?", (now(), interaction.channel.id)
        )
        await interaction.response.send_message(
            embed=embed("Тикет закрыт", f"Закрыл: {interaction.user.mention}", color=SUCCESS_COLOR)
        )
        try:
            await interaction.channel.edit(locked=True, archived=True, reason=str(interaction.user))
        except discord.HTTPException:
            pass


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Tickets(bot))
