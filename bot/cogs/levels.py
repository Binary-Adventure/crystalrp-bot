"""XP, levels, rank cards and level rewards."""

from __future__ import annotations

import random

import discord
from discord import app_commands
from discord.ext import commands

from bot.levels import level_for_xp, level_progress
from bot.utils import ROLE_HINT, SUCCESS_COLOR, Paginator, embed, now

XP_RANGE = (5, 15)
XP_COOLDOWN = 60
PAGE_SIZE = 10


class Levels(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        if message.guild is None or message.author.bot or not message.content:
            return

        db, gid, uid = self.bot.db, message.guild.id, message.author.id  # type: ignore[attr-defined]
        await db.ensure_user(gid, uid)
        gained = random.randint(*XP_RANGE)
        changed = await db.execute(
            "UPDATE users SET xp = xp + ?, last_xp_at = ? "
            "WHERE guild_id = ? AND user_id = ? AND last_xp_at <= ?",
            (gained, now(), gid, uid, now() - XP_COOLDOWN),
        )
        if not changed:
            return

        row = await db.fetchone(
            "SELECT xp, level FROM users WHERE guild_id = ? AND user_id = ?", (gid, uid)
        )
        if row is None:
            return
        new_level = level_for_xp(int(row["xp"]))
        if new_level <= int(row["level"]):
            return

        await db.execute(
            "UPDATE users SET level = ? WHERE guild_id = ? AND user_id = ?", (new_level, gid, uid)
        )
        await self.reward_roles(message.author, int(row["level"]), new_level)
        try:
            await message.channel.send(
                f"{message.author.mention} достиг **{new_level}** уровня.", delete_after=30
            )
        except discord.HTTPException:
            pass

    async def reward_roles(self, member: discord.Member, old_level: int, new_level: int) -> None:
        rows = await self.bot.db.fetchall(  # type: ignore[attr-defined]
            "SELECT role_id FROM level_roles WHERE guild_id = ? AND level > ? AND level <= ?",
            (member.guild.id, old_level, new_level),
        )
        for row in rows:
            role = member.guild.get_role(row["role_id"])
            if role is None or member.guild.me.top_role <= role:
                continue
            try:
                await member.add_roles(role, reason=f"Уровень {new_level}")
            except discord.HTTPException:
                pass

    @app_commands.command(name="rank", description="Уровень и опыт")
    @app_commands.describe(member="Чей уровень, по умолчанию свой")
    async def rank(self, interaction: discord.Interaction, member: discord.Member | None = None) -> None:
        member = member or interaction.user
        await self.bot.db.ensure_user(interaction.guild_id, member.id)  # type: ignore[attr-defined]
        row = await self.bot.db.fetchone(  # type: ignore[attr-defined]
            "SELECT xp, level FROM users WHERE guild_id = ? AND user_id = ?",
            (interaction.guild_id, member.id),
        )
        xp = int(row["xp"]) if row else 0
        level, inside, needed = level_progress(xp)
        filled = int(10 * inside / needed) if needed else 10
        bar = "▰" * filled + "▱" * (10 - filled)
        await interaction.response.send_message(
            embed=embed(
                f"Уровень {member.display_name}",
                f"**{level}** уровень\n{bar} {inside}/{needed} XP\nВсего: **{xp}** XP",
            )
        )

    @app_commands.command(name="levels", description="Топ по уровням")
    async def levels(self, interaction: discord.Interaction) -> None:
        rows = await self.bot.db.fetchall(  # type: ignore[attr-defined]
            "SELECT user_id, xp FROM users WHERE guild_id = ? AND xp > 0 ORDER BY xp DESC LIMIT 100",
            (interaction.guild_id,),
        )
        if not rows:
            await interaction.response.send_message("Пока никто не писал сообщений.", ephemeral=True)
            return

        pages = []
        for start in range(0, len(rows), PAGE_SIZE):
            lines = []
            for place, row in enumerate(rows[start : start + PAGE_SIZE], start=start + 1):
                level, _inside, _needed = level_progress(int(row["xp"]))
                lines.append(f"**{place}.** <@{row['user_id']}> — уровень {level}, {row['xp']} XP")
            pages.append(embed("Топ по уровням", "\n".join(lines)))
        await interaction.response.send_message(embed=pages[0], view=Paginator(pages, interaction.user.id))

    @app_commands.command(name="level-role", description="Выдать роль за уровень")
    @app_commands.describe(level="Уровень", role="Роль")
    @app_commands.default_permissions(manage_guild=True)
    async def level_role(self, interaction: discord.Interaction, level: app_commands.Range[int, 1, 200], role: discord.Role) -> None:
        if interaction.guild and interaction.guild.me.top_role <= role:
            await interaction.response.send_message(f"Не смогу выдать {role.mention}. {ROLE_HINT}", ephemeral=True)
            return
        await self.bot.db.execute(  # type: ignore[attr-defined]
            "INSERT INTO level_roles (guild_id, level, role_id) VALUES (?, ?, ?) "
            "ON CONFLICT (guild_id, level) DO UPDATE SET role_id = excluded.role_id",
            (interaction.guild_id, level, role.id),
        )
        await interaction.response.send_message(
            embed=embed("Награда за уровень", f"Уровень **{level}** → {role.mention}", color=SUCCESS_COLOR),
            ephemeral=True,
        )

    @app_commands.command(name="level-role-remove", description="Убрать роль за уровень")
    @app_commands.default_permissions(manage_guild=True)
    async def level_role_remove(self, interaction: discord.Interaction, level: app_commands.Range[int, 1, 200]) -> None:
        removed = await self.bot.db.execute(  # type: ignore[attr-defined]
            "DELETE FROM level_roles WHERE guild_id = ? AND level = ?", (interaction.guild_id, level)
        )
        await interaction.response.send_message(
            "Награда снята." if removed else "За этот уровень награды не было.", ephemeral=True
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Levels(bot))
