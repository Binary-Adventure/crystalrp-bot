"""Server setup: welcome, goodbye, autorole, log channels, self-assignable roles."""

from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from bot.utils import ROLE_HINT, SUCCESS_COLOR, embed

SETTINGS = {
    "welcome_channel": "Канал приветствий",
    "welcome_text": "Текст приветствия",
    "goodbye_channel": "Канал прощаний",
    "goodbye_text": "Текст прощания",
    "autorole_id": "Роль новичкам",
    "log_channel": "Канал логов",
    "modlog_channel": "Канал модерации",
    "suggestion_channel": "Канал предложений",
}

DEFAULT_WELCOME = "Добро пожаловать, {user}! Ты **{count}**-й участник **{server}**."
DEFAULT_GOODBYE = "{user} покинул сервер. Нас осталось **{count}**."


def render(template: str, member: discord.Member) -> str:
    return (
        template.replace("{user}", member.mention)
        .replace("{server}", member.guild.name)
        .replace("{count}", str(member.guild.member_count))
    )


class Community(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    setup = app_commands.Group(
        name="setup",
        description="Настройка сервера",
        default_permissions=discord.Permissions(manage_guild=True),
    )

    async def store(self, guild_id: int, values: dict[str, object]) -> None:
        """Write known setting columns in one UPDATE. Column names are never user input."""
        assert values.keys() <= SETTINGS.keys()
        await self.bot.db.ensure_guild(guild_id)  # type: ignore[attr-defined]
        assignments = ", ".join(f"{column} = ?" for column in values)
        await self.bot.db.execute(  # type: ignore[attr-defined]
            f"UPDATE guilds SET {assignments} WHERE guild_id = ?",
            (*values.values(), guild_id),
        )

    async def confirm(self, interaction: discord.Interaction, text: str) -> None:
        await interaction.response.send_message(
            embed=embed("Настройка сохранена", text, color=SUCCESS_COLOR), ephemeral=True
        )

    @setup.command(name="welcome", description="Канал приветствий")
    async def setup_welcome(
        self, interaction: discord.Interaction, channel: discord.TextChannel, text: str = DEFAULT_WELCOME
    ) -> None:
        await self.store(interaction.guild_id, {"welcome_channel": channel.id, "welcome_text": text})  # type: ignore[arg-type]
        await self.confirm(interaction, f"Приветствия: {channel.mention}")

    @setup.command(name="goodbye", description="Канал прощаний")
    async def setup_goodbye(
        self, interaction: discord.Interaction, channel: discord.TextChannel, text: str = DEFAULT_GOODBYE
    ) -> None:
        await self.store(interaction.guild_id, {"goodbye_channel": channel.id, "goodbye_text": text})  # type: ignore[arg-type]
        await self.confirm(interaction, f"Прощания: {channel.mention}")

    @setup.command(name="autorole", description="Роль, которая выдаётся новичкам")
    async def setup_autorole(self, interaction: discord.Interaction, role: discord.Role) -> None:
        if interaction.guild and interaction.guild.me.top_role <= role:
            await interaction.response.send_message(f"Не смогу выдать роль. {ROLE_HINT}", ephemeral=True)
            return
        await self.store(interaction.guild_id, {"autorole_id": role.id})  # type: ignore[arg-type]
        await self.confirm(interaction, f"Новичкам: {role.mention}")

    @setup.command(name="logs", description="Канал логов")
    async def setup_logs(self, interaction: discord.Interaction, channel: discord.TextChannel) -> None:
        await self.store(interaction.guild_id, {"log_channel": channel.id})  # type: ignore[arg-type]
        await self.confirm(interaction, f"Логи: {channel.mention}")

    @setup.command(name="modlog", description="Канал действий модераторов")
    async def setup_modlog(self, interaction: discord.Interaction, channel: discord.TextChannel) -> None:
        await self.store(interaction.guild_id, {"modlog_channel": channel.id})  # type: ignore[arg-type]
        await self.confirm(interaction, f"Модерация: {channel.mention}")

    @setup.command(name="suggestions", description="Канал предложений")
    async def setup_suggestions(self, interaction: discord.Interaction, channel: discord.TextChannel) -> None:
        await self.store(interaction.guild_id, {"suggestion_channel": channel.id})  # type: ignore[arg-type]
        await self.confirm(interaction, f"Предложения: {channel.mention}")

    @setup.command(name="show", description="Показать текущие настройки")
    async def setup_show(self, interaction: discord.Interaction) -> None:
        row = await self.bot.db.ensure_guild(interaction.guild_id)  # type: ignore[attr-defined]
        if interaction.guild is None:
            return
        guild = interaction.guild

        def channel(channel_id: int | None) -> str:
            found = guild.get_channel(channel_id) if channel_id else None
            return found.mention if found else "не задан"

        role = guild.get_role(row["autorole_id"]) if row["autorole_id"] else None
        lines = [
            f"Приветствия: {channel(row['welcome_channel'])}",
            f"Прощания: {channel(row['goodbye_channel'])}",
            f"Логи: {channel(row['log_channel'])}",
            f"Модерация: {channel(row['modlog_channel'])}",
            f"Предложения: {channel(row['suggestion_channel'])}",
            f"Новичкам: {role.mention if role else 'не задана'}",
        ]
        await interaction.response.send_message(embed=embed("Настройки сервера", "\n".join(lines)), ephemeral=True)

    # ---------- welcome, goodbye, autorole ----------

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        row = await self.bot.db.ensure_guild(member.guild.id)  # type: ignore[attr-defined]
        if row["autorole_id"]:
            role = member.guild.get_role(row["autorole_id"])
            if role is not None:
                try:
                    await member.add_roles(role, reason="Autorole")
                except discord.HTTPException:
                    pass
        if row["welcome_channel"]:
            channel = member.guild.get_channel(row["welcome_channel"])
            if isinstance(channel, discord.TextChannel):
                await channel.send(render(row["welcome_text"] or DEFAULT_WELCOME, member))

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member) -> None:
        row = await self.bot.db.ensure_guild(member.guild.id)  # type: ignore[attr-defined]
        if row["goodbye_channel"]:
            channel = member.guild.get_channel(row["goodbye_channel"])
            if isinstance(channel, discord.TextChannel):
                await channel.send(render(row["goodbye_text"] or DEFAULT_GOODBYE, member))

    # ---------- self-assignable roles ----------

    @app_commands.command(name="selfrole", description="Опубликовать кнопку выдачи роли")
    @app_commands.describe(role="Роль, которую участники смогут брать сами", label="Подпись кнопки")
    @app_commands.default_permissions(manage_roles=True)
    async def selfrole(
        self, interaction: discord.Interaction, role: discord.Role, label: str | None = None
    ) -> None:
        if interaction.guild is None:
            return
        if interaction.guild.me.top_role <= role:
            await interaction.response.send_message(f"Не смогу выдать роль. {ROLE_HINT}", ephemeral=True)
            return
        if role.is_default() or role.managed:
            await interaction.response.send_message("Эту роль выдать нельзя.", ephemeral=True)
            return

        view = discord.ui.View(timeout=None)
        view.add_item(
            discord.ui.Button(
                label=label or role.name,
                style=discord.ButtonStyle.secondary,
                custom_id=f"rr:{role.id}",
            )
        )
        await interaction.response.send_message(
            embed=embed("Роли", f"Нажми на кнопку, чтобы получить или снять {role.mention}"), view=view
        )

    @commands.Cog.listener()
    async def on_interaction(self, interaction: discord.Interaction) -> None:
        if interaction.type is not discord.InteractionType.component:
            return
        custom_id = (interaction.data or {}).get("custom_id", "")
        if not custom_id.startswith("rr:"):
            return
        if interaction.guild is None:
            return

        role = interaction.guild.get_role(int(custom_id[3:]))
        member = interaction.user
        if not isinstance(member, discord.Member) or role is None:
            await interaction.response.send_message("Роль больше не существует.", ephemeral=True)
            return
        if interaction.guild.me.top_role <= role:
            await interaction.response.send_message(f"Не смогу выдать {role.mention}. {ROLE_HINT}", ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)
        try:
            if role in member.roles:
                await member.remove_roles(role, reason="Selfrole")
                text = f"Роль {role.mention} снята."
            else:
                await member.add_roles(role, reason="Selfrole")
                text = f"Роль {role.mention} выдана."
        except discord.HTTPException as error:
            await interaction.followup.send(f"Не получилось: {error}", ephemeral=True)
            return

        await interaction.followup.send(text, ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Community(bot))
