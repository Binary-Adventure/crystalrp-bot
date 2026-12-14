"""Moderation commands and the mod log."""

from __future__ import annotations

from datetime import timedelta

import discord
from discord import app_commands
from discord.ext import commands

from bot.utils import ERROR_COLOR, SUCCESS_COLOR, embed, parse_duration, timestamp

MOD_COLOR = 0xFEE75C


class Moderation(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def modlog(self, guild: discord.Guild | None, title: str, description: str) -> None:
        if guild is None:
            return
        row = await self.bot.db.fetchone(  # type: ignore[attr-defined]
            "SELECT modlog_channel FROM guilds WHERE guild_id = ?", (guild.id,)
        )
        channel_id = row["modlog_channel"] if row else None
        channel = guild.get_channel(channel_id) if channel_id else None
        if isinstance(channel, discord.TextChannel):
            await channel.send(embed=embed(title, description, color=MOD_COLOR))

    def hierarchy_error(self, interaction: discord.Interaction, target: discord.Member) -> str | None:
        if target.id == interaction.user.id:
            return "На себя нельзя."
        if target.id == self.bot.user.id:  # type: ignore[union-attr]
            return "На меня нельзя."
        if (
            not interaction.user.guild_permissions.administrator
            and target.top_role >= interaction.user.top_role
        ):
            return "Эта роль выше или равна твоей."
        if interaction.guild and interaction.guild.me.top_role <= target.top_role:
            return "Моя роль ниже роли участника, я не смогу это сделать."
        return None

    @app_commands.command(name="kick", description="Кикнуть участника")
    @app_commands.describe(member="Кого кикнуть", reason="Причина")
    @app_commands.default_permissions(kick_members=True)
    async def kick(self, interaction: discord.Interaction, member: discord.Member, reason: str = "не указана") -> None:
        problem = self.hierarchy_error(interaction, member)
        if problem:
            await interaction.response.send_message(problem, ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        try:
            await member.kick(reason=f"{interaction.user}: {reason}")
        except discord.HTTPException as error:
            await interaction.followup.send(f"Не получилось: {error}", ephemeral=True)
            return
        await interaction.followup.send(
            embed=embed("Кик", f"{member.mention} кикнут\nПричина: {reason}", color=SUCCESS_COLOR)
        )
        await self.modlog(interaction.guild, "Кик", f"{member} ({member.id})\nМодератор: {interaction.user}\n{reason}")  # type: ignore[arg-type]

    @app_commands.command(name="ban", description="Забанить участника")
    @app_commands.describe(member="Кого забанить", reason="Причина", delete_days="Удалить сообщения за N дней")
    @app_commands.default_permissions(ban_members=True)
    async def ban(
        self,
        interaction: discord.Interaction,
        member: discord.Member,
        reason: str = "не указана",
        delete_days: app_commands.Range[int, 0, 7] = 0,
    ) -> None:
        problem = self.hierarchy_error(interaction, member)
        if problem:
            await interaction.response.send_message(problem, ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        try:
            await member.ban(reason=f"{interaction.user}: {reason}", delete_message_days=delete_days)
        except discord.HTTPException as error:
            await interaction.followup.send(f"Не получилось: {error}", ephemeral=True)
            return
        await interaction.followup.send(
            embed=embed("Бан", f"{member.mention} забанен\nПричина: {reason}", color=ERROR_COLOR)
        )
        await self.modlog(interaction.guild, "Бан", f"{member} ({member.id})\nМодератор: {interaction.user}\n{reason}")  # type: ignore[arg-type]

    @app_commands.command(name="unban", description="Разбанить по id")
    @app_commands.describe(user_id="Id пользователя", reason="Причина")
    @app_commands.default_permissions(ban_members=True)
    async def unban(self, interaction: discord.Interaction, user_id: str, reason: str = "не указана") -> None:
        if not user_id.isdigit() or interaction.guild is None:
            await interaction.response.send_message("Нужен числовой id пользователя.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        try:
            user = await self.bot.fetch_user(int(user_id))
            await interaction.guild.unban(user, reason=f"{interaction.user}: {reason}")
        except discord.NotFound:
            await interaction.followup.send("Такого бана нет.", ephemeral=True)
            return
        except discord.HTTPException as error:
            await interaction.followup.send(f"Не получилось: {error}", ephemeral=True)
            return
        await interaction.followup.send(f"{user} разбанен.", ephemeral=True)
        await self.modlog(interaction.guild, "Разбан", f"{user} ({user.id})\nМодератор: {interaction.user}\n{reason}")

    @app_commands.command(name="timeout", description="Заглушить участника на время")
    @app_commands.describe(member="Кого", duration="Например 10m, 2h, 3d", reason="Причина")
    @app_commands.default_permissions(moderate_members=True)
    async def timeout(
        self, interaction: discord.Interaction, member: discord.Member, duration: str, reason: str = "не указана"
    ) -> None:
        problem = self.hierarchy_error(interaction, member)
        if problem:
            await interaction.response.send_message(problem, ephemeral=True)
            return
        seconds = parse_duration(duration)
        if seconds is None:
            await interaction.response.send_message("Формат: 30s, 10m, 2h, 3d.", ephemeral=True)
            return
        seconds = min(seconds, 28 * 86400)
        await interaction.response.defer(ephemeral=True)
        try:
            await member.timeout(timedelta(seconds=seconds), reason=f"{interaction.user}: {reason}")
        except discord.HTTPException as error:
            await interaction.followup.send(f"Не получилось: {error}", ephemeral=True)
            return
        await interaction.followup.send(
            embed=embed(
                "Мут", f"{member.mention} заглушён до {timestamp(discord.utils.utcnow().timestamp() + seconds)}",
                color=MOD_COLOR,
            )
        )
        await self.modlog(
            interaction.guild, "Мут",
            f"{member} ({member.id}), {duration}\nМодератор: {interaction.user}\n{reason}",  # type: ignore[arg-type]
        )

    @app_commands.command(name="untimeout", description="Снять мут")
    @app_commands.default_permissions(moderate_members=True)
    async def untimeout(self, interaction: discord.Interaction, member: discord.Member) -> None:
        await interaction.response.defer(ephemeral=True)
        try:
            await member.timeout(None, reason=str(interaction.user))
        except discord.HTTPException as error:
            await interaction.followup.send(f"Не получилось: {error}", ephemeral=True)
            return
        await interaction.followup.send(f"С {member.mention} снят мут.", ephemeral=True)
        await self.modlog(interaction.guild, "Размут", f"{member} ({member.id})\nМодератор: {interaction.user}")  # type: ignore[arg-type]

    @app_commands.command(name="warn", description="Выдать предупреждение")
    @app_commands.describe(member="Кому", reason="За что")
    @app_commands.default_permissions(moderate_members=True)
    async def warn(self, interaction: discord.Interaction, member: discord.Member, reason: str) -> None:
        if member.bot:
            await interaction.response.send_message("Ботам предупреждения не нужны.", ephemeral=True)
            return
        await self.bot.db.execute(  # type: ignore[attr-defined]
            "INSERT INTO warnings (guild_id, user_id, mod_id, reason, created_at) VALUES (?, ?, ?, ?, ?)",
            (interaction.guild_id, member.id, interaction.user.id, reason, int(discord.utils.utcnow().timestamp())),
        )
        count = await self.bot.db.fetchone(  # type: ignore[attr-defined]
            "SELECT COUNT(*) AS n FROM warnings WHERE guild_id = ? AND user_id = ?",
            (interaction.guild_id, member.id),
        )
        await interaction.response.send_message(
            embed=embed(
                "Предупреждение",
                f"{member.mention} получил предупреждение ({count['n']} всего)\nПричина: {reason}",
                color=MOD_COLOR,
            )
        )
        await self.modlog(interaction.guild, "Предупреждение", f"{member} ({member.id})\nМодератор: {interaction.user}\n{reason}")  # type: ignore[arg-type]

    @app_commands.command(name="warnings", description="Предупреждения участника")
    @app_commands.default_permissions(moderate_members=True)
    async def warnings(self, interaction: discord.Interaction, member: discord.Member) -> None:
        rows = await self.bot.db.fetchall(  # type: ignore[attr-defined]
            "SELECT mod_id, reason, created_at FROM warnings WHERE guild_id = ? AND user_id = ? "
            "ORDER BY id DESC LIMIT 15",
            (interaction.guild_id, member.id),
        )
        if not rows:
            await interaction.response.send_message(f"У {member.mention} предупреждений нет.", ephemeral=True)
            return
        lines = [f"{timestamp(row['created_at'])} — <@{row['mod_id']}>: {row['reason']}" for row in rows]
        await interaction.response.send_message(
            embed=embed(f"Предупреждения {member.display_name}", "\n".join(lines)), ephemeral=True
        )

    @app_commands.command(name="clear", description="Удалить сообщения в канале")
    @app_commands.describe(amount="Сколько сообщений, 1-100", member="Только сообщения участника")
    @app_commands.default_permissions(manage_messages=True)
    async def clear(
        self, interaction: discord.Interaction, amount: app_commands.Range[int, 1, 100], member: discord.Member | None = None
    ) -> None:
        if not isinstance(interaction.channel, discord.TextChannel):
            await interaction.response.send_message("Только в текстовом канале.", ephemeral=True)
            return
        check = (lambda message: message.author.id == member.id) if member else None
        await interaction.response.defer(ephemeral=True)
        deleted = await interaction.channel.purge(limit=amount, check=check)
        await interaction.followup.send(f"Удалено: **{len(deleted)}**.", ephemeral=True)
        await self.modlog(
            interaction.guild, "Очистка", f"{interaction.channel.mention}: {len(deleted)}\nМодератор: {interaction.user}"  # type: ignore[arg-type]
        )

    @app_commands.command(name="slowmode", description="Медленный режим в канале")
    @app_commands.describe(seconds="0 выключает, максимум 21600")
    @app_commands.default_permissions(manage_channels=True)
    async def slowmode(
        self, interaction: discord.Interaction, seconds: app_commands.Range[int, 0, 21600]
    ) -> None:
        if not isinstance(interaction.channel, discord.TextChannel):
            await interaction.response.send_message("Только в текстовом канале.", ephemeral=True)
            return
        await interaction.channel.edit(slowmode_delay=seconds, reason=str(interaction.user))
        text = "Медленный режим выключен." if seconds == 0 else f"Медленный режим: {seconds} с."
        await interaction.response.send_message(text, ephemeral=True)

    @app_commands.command(name="lock", description="Запретить писать в канал")
    @app_commands.default_permissions(manage_channels=True)
    async def lock(self, interaction: discord.Interaction) -> None:
        if not isinstance(interaction.channel, discord.TextChannel):
            await interaction.response.send_message("Только в текстовом канале.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        await interaction.channel.set_permissions(
            interaction.guild.default_role, send_messages=False, reason=str(interaction.user)
        )
        await interaction.followup.send("Канал закрыт.", ephemeral=True)
        await self.modlog(interaction.guild, "Канал закрыт", f"{interaction.channel.mention}\nМодератор: {interaction.user}")  # type: ignore[arg-type]

    @app_commands.command(name="unlock", description="Разрешить писать в канал")
    @app_commands.default_permissions(manage_channels=True)
    async def unlock(self, interaction: discord.Interaction) -> None:
        if not isinstance(interaction.channel, discord.TextChannel):
            await interaction.response.send_message("Только в текстовом канале.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        await interaction.channel.set_permissions(
            interaction.guild.default_role, send_messages=None, reason=str(interaction.user)
        )
        await interaction.followup.send("Канал открыт.", ephemeral=True)
        await self.modlog(interaction.guild, "Канал открыт", f"{interaction.channel.mention}\nМодератор: {interaction.user}")  # type: ignore[arg-type]


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Moderation(bot))
