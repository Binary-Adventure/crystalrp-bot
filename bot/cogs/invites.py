"""Invite tracker: who brought whom. Uses the guild's invite list, so it needs Manage Guild."""

from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from bot.utils import SUCCESS_COLOR, embed, now


class Invites(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.cache: dict[int, dict[str, int]] = {}

    async def snapshot(self, guild: discord.Guild) -> dict[str, int]:
        try:
            invites = await guild.invites()
        except discord.HTTPException:
            invites = []
        return {invite.code: invite.uses or 0 for invite in invites}

    async def save(self, guild: discord.Guild, invites) -> None:
        await self.bot.db.executemany(  # type: ignore[attr-defined]
            "INSERT INTO invites (guild_id, code, inviter_id, uses) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (guild_id, code) DO UPDATE SET uses = excluded.uses",
            [(guild.id, invite.code, invite.inviter.id if invite.inviter else 0, invite.uses or 0) for invite in invites],
        )

    @commands.Cog.listener()
    async def on_ready(self) -> None:
        for guild in self.bot.guilds:
            try:
                invites = await guild.invites()
            except discord.HTTPException:
                continue
            self.cache[guild.id] = {invite.code: invite.uses or 0 for invite in invites}
            await self.save(guild, invites)

    @commands.Cog.listener()
    async def on_invite_create(self, invite: discord.Invite) -> None:
        if invite.guild is None:
            return
        self.cache.setdefault(invite.guild.id, {})[invite.code] = invite.uses or 0
        await self.save(invite.guild, [invite])

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        guild = member.guild
        before = self.cache.get(guild.id, {})
        try:
            invites = await guild.invites()
        except discord.HTTPException:
            return

        used = None
        for invite in invites:
            if (invite.uses or 0) > before.get(invite.code, 0):
                used = invite
                break

        self.cache[guild.id] = {invite.code: invite.uses or 0 for invite in invites}
        await self.save(guild, invites)
        if used is None:
            return

        inviter_id = used.inviter.id if used.inviter else 0
        await self.bot.db.execute(  # type: ignore[attr-defined]
            "INSERT INTO invite_uses (guild_id, inviter_id, invited_id, code, created_at) VALUES (?, ?, ?, ?, ?)",
            (guild.id, inviter_id, member.id, used.code, now()),
        )
        await self.announce(member, inviter_id, used.code)

    async def announce(self, member: discord.Member, inviter_id: int, code: str) -> None:
        row = await self.bot.db.fetchone(  # type: ignore[attr-defined]
            "SELECT log_channel FROM guilds WHERE guild_id = ?", (member.guild.id,)
        )
        channel = member.guild.get_channel(row["log_channel"]) if row and row["log_channel"] else None
        if not isinstance(channel, discord.TextChannel):
            return
        text = f"{member.mention} пришёл по инвайту <@{inviter_id}> (`{code}`)" if inviter_id else (
            f"{member.mention} пришёл, инвайт не определён"
        )
        await channel.send(embed=embed("Новый участник", text, color=SUCCESS_COLOR))

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member) -> None:
        await self.bot.db.execute(  # type: ignore[attr-defined]
            "UPDATE invite_uses SET left_at = ? WHERE guild_id = ? AND invited_id = ? AND left_at IS NULL",
            (now(), member.guild.id, member.id),
        )

    async def stats(self, guild_id: int, user_id: int) -> tuple[int, int]:
        total = await self.bot.db.fetchone(  # type: ignore[attr-defined]
            "SELECT COUNT(*) AS n FROM invite_uses WHERE guild_id = ? AND inviter_id = ?", (guild_id, user_id)
        )
        left = await self.bot.db.fetchone(  # type: ignore[attr-defined]
            "SELECT COUNT(*) AS n FROM invite_uses WHERE guild_id = ? AND inviter_id = ? AND left_at IS NOT NULL",
            (guild_id, user_id),
        )
        return (int(total["n"]) if total else 0, int(left["n"]) if left else 0)

    @app_commands.command(name="invites", description="Сколько людей пригласил участник")
    async def invites(self, interaction: discord.Interaction, member: discord.Member | None = None) -> None:
        member = member or interaction.user
        total, left = await self.stats(interaction.guild_id, member.id)  # type: ignore[arg-type]
        await interaction.response.send_message(
            embed=embed(
                f"Инвайты {member.display_name}",
                f"Пришло: **{total}**\nОсталось на сервере: **{total - left}**\nУшло: **{left}**",
            ),
            ephemeral=True,
        )

    @app_commands.command(name="invites-top", description="Кто привёл больше всех")
    async def invites_top(self, interaction: discord.Interaction) -> None:
        rows = await self.bot.db.fetchall(  # type: ignore[attr-defined]
            "SELECT inviter_id, COUNT(*) AS total, "
            "SUM(CASE WHEN left_at IS NULL THEN 1 ELSE 0 END) AS staying "
            "FROM invite_uses WHERE guild_id = ? AND inviter_id != 0 "
            "GROUP BY inviter_id ORDER BY total DESC LIMIT 15",
            (interaction.guild_id,),
        )
        if not rows:
            await interaction.response.send_message("Пока никто не приглашал по ссылке.", ephemeral=True)
            return
        lines = [
            f"**{index}.** <@{row['inviter_id']}> — {row['total']} (осталось {row['staying']})"
            for index, row in enumerate(rows, start=1)
        ]
        await interaction.response.send_message(embed=embed("Топ по инвайтам", "\n".join(lines)))

    @app_commands.command(name="invites-refresh", description="Перечитать инвайты сервера")
    @app_commands.default_permissions(manage_guild=True)
    async def invites_refresh(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            return
        invites = await interaction.guild.invites()
        self.cache[interaction.guild.id] = {invite.code: invite.uses or 0 for invite in invites}
        await self.save(interaction.guild, invites)
        await interaction.response.send_message(f"Перечитано инвайтов: {len(invites)}.", ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Invites(bot))
