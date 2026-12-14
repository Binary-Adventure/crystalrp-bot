"""Audit log: joins, leaves, message edits and deletions, voice and role changes."""

from __future__ import annotations

import discord
from discord.ext import commands

from bot.utils import ERROR_COLOR, SUCCESS_COLOR, embed


class Logs(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    async def channel(self, guild: discord.Guild) -> discord.TextChannel | None:
        row = await self.bot.db.fetchone(  # type: ignore[attr-defined]
            "SELECT log_channel FROM guilds WHERE guild_id = ?", (guild.id,)
        )
        channel_id = row["log_channel"] if row else None
        channel = guild.get_channel(channel_id) if channel_id else None
        return channel if isinstance(channel, discord.TextChannel) else None

    async def send(self, guild: discord.Guild | None, emb: discord.Embed) -> None:
        if guild is None:
            return
        channel = await self.channel(guild)
        if channel is not None:
            await channel.send(embed=emb)

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member) -> None:
        await self.send(
            member.guild,
            embed(
                "Участник пришёл",
                f"{member.mention} `{member}`\nАккаунт создан <t:{int(member.created_at.timestamp())}:R>",
                color=SUCCESS_COLOR,
            ),
        )

    @commands.Cog.listener()
    async def on_member_remove(self, member: discord.Member) -> None:
        await self.send(member.guild, embed("Участник ушёл", f"{member.mention} `{member}`", color=ERROR_COLOR))

    @commands.Cog.listener()
    async def on_message_edit(self, before: discord.Message, after: discord.Message) -> None:
        if before.guild is None or before.author.bot or before.content == after.content:
            return
        await self.send(
            before.guild,
            embed(
                "Сообщение изменено",
                f"{before.author.mention} в {before.channel.mention}\n"
                f"**Было:** {before.content[:900]}\n**Стало:** {after.content[:900]}",
            ),
        )

    @commands.Cog.listener()
    async def on_message_delete(self, message: discord.Message) -> None:
        if message.guild is None or message.author.bot:
            return
        await self.send(
            message.guild,
            embed(
                "Сообщение удалено",
                f"{message.author.mention} в {message.channel.mention}\n{message.content[:1500] or '*без текста*'}",
                color=ERROR_COLOR,
            ),
        )

    @commands.Cog.listener()
    async def on_bulk_message_delete(self, messages: list[discord.Message]) -> None:
        if not messages or messages[0].guild is None:
            return
        channel = messages[0].channel
        await self.send(
            messages[0].guild, embed("Массовое удаление", f"В {channel.mention} удалено **{len(messages)}** сообщений")
        )

    @commands.Cog.listener()
    async def on_voice_state_update(
        self, member: discord.Member, before: discord.VoiceState, after: discord.VoiceState
    ) -> None:
        if member.bot:
            return
        if before.channel is None and after.channel is not None:
            text, color = f"Вошёл в **{after.channel.name}**", SUCCESS_COLOR
        elif before.channel is not None and after.channel is None:
            text, color = f"Вышел из **{before.channel.name}**", ERROR_COLOR
        elif before.channel is not None and after.channel is not None and before.channel != after.channel:
            text, color = f"Перешёл из **{before.channel.name}** в **{after.channel.name}**", 0x5865F2
        else:
            return
        await self.send(member.guild, embed("Голосовой канал", f"{member.mention} {text}", color=color))

    @commands.Cog.listener()
    async def on_member_update(self, before: discord.Member, after: discord.Member) -> None:
        if before.bot:
            return
        if before.nick != after.nick:
            await self.send(
                after.guild,
                embed("Ник изменён", f"{after.mention}: `{before.nick}` → `{after.nick}`"),
            )
            return
        added = set(after.roles) - set(before.roles)
        removed = set(before.roles) - set(after.roles)
        if added or removed:
            parts = []
            if added:
                parts.append("Выданы: " + ", ".join(role.mention for role in added))
            if removed:
                parts.append("Сняты: " + ", ".join(role.mention for role in removed))
            await self.send(after.guild, embed("Роли изменены", f"{after.mention}\n" + "\n".join(parts)))


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Logs(bot))
