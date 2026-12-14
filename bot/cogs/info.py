"""Help, user and server cards, ping."""

from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from bot import __version__
from bot.utils import Paginator, embed


class Info(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="help", description="Список команд")
    async def help(self, interaction: discord.Interaction) -> None:
        lines = []
        for command in self.bot.tree.get_commands():
            if isinstance(command, app_commands.Group):
                names = ", ".join(f"/{command.name} {sub.name}" for sub in command.commands)
                lines.append(f"**/{command.name}** — {command.description}\n{names}")
            else:
                lines.append(f"**/{command.name}** — {command.description}")

        pages = []
        for start in range(0, len(lines), 6):
            pages.append(embed("Команды", "\n\n".join(lines[start : start + 6])))
        pages[-1].set_footer(text=f"Версия {__version__}")
        await interaction.response.send_message(embed=pages[0], view=Paginator(pages, interaction.user.id), ephemeral=True)

    @app_commands.command(name="userinfo", description="Карточка участника")
    async def userinfo(self, interaction: discord.Interaction, member: discord.Member | None = None) -> None:
        member = member or interaction.user
        assert isinstance(member, discord.Member)
        roles = [role.mention for role in member.roles if not role.is_default()]
        lines = [
            f"**Имя:** {member}",
            f"**Id:** `{member.id}`",
            f"**Аккаунт создан:** <t:{int(member.created_at.timestamp())}:D>",
            f"**На сервере с:** <t:{int(member.joined_at.timestamp())}:D>" if member.joined_at else "",
            f"**Высшая роль:** {member.top_role.mention}",
            f"**Роли ({len(roles)}):** " + (", ".join(roles[:15]) if roles else "нет"),
        ]
        await interaction.response.send_message(
            embed=embed(member.display_name, "\n".join(line for line in lines if line)).set_thumbnail(
                url=member.display_avatar.url
            ),
            ephemeral=True,
        )

    @app_commands.command(name="serverinfo", description="Карточка сервера")
    async def serverinfo(self, interaction: discord.Interaction) -> None:
        guild = interaction.guild
        if guild is None:
            return
        humans = sum(1 for member in guild.members if not member.bot)
        bots = guild.member_count - humans if guild.member_count else 0
        lines = [
            f"**Название:** {guild.name}",
            f"**Id:** `{guild.id}`",
            f"**Владелец:** <@{guild.owner_id}>",
            f"**Создан:** <t:{int(guild.created_at.timestamp())}:D>",
            f"**Участники:** {humans} людей, {bots} ботов",
            f"**Каналы:** {len(guild.text_channels)} текстовых, {len(guild.voice_channels)} голосовых",
            f"**Бусты:** {guild.premium_subscription_count}, уровень {guild.premium_tier}",
        ]
        emb = embed(guild.name, "\n".join(lines))
        if guild.icon:
            emb.set_thumbnail(url=guild.icon.url)
        await interaction.response.send_message(embed=emb, ephemeral=True)

    @app_commands.command(name="ping", description="Задержка бота")
    async def ping(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_message(
            embed=embed("Пинг", f"WebSocket: **{self.bot.latency * 1000:.0f} мс**"), ephemeral=True
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Info(bot))
