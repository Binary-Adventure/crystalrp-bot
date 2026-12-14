"""Balance, daily and work rewards, transfers, leaderboard and the role shop."""

from __future__ import annotations

import random

import discord
from discord import app_commands
from discord.ext import commands

from bot.db import MAX_BALANCE
from bot.utils import COLOR, ROLE_HINT, SUCCESS_COLOR, Paginator, embed, money, now

DAILY_REWARD = 500
DAILY_COOLDOWN = 24 * 3600
WORK_COOLDOWN = 3600
WORK_REWARD = (100, 250)
PAGE_SIZE = 10


class Economy(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.currency = bot.config.currency  # type: ignore[attr-defined]

    # ---------- balance ----------

    @app_commands.command(name="balance", description="Показать баланс")
    @app_commands.describe(member="Чей баланс, по умолчанию свой")
    async def balance(self, interaction: discord.Interaction, member: discord.Member | None = None) -> None:
        member = member or interaction.user
        amount = await self.bot.db.balance(interaction.guild_id, member.id)  # type: ignore[attr-defined]
        await interaction.response.send_message(
            embed=embed(f"Баланс {member.display_name}", f"**{money(amount, self.currency)}**"), ephemeral=True
        )

    @app_commands.command(name="daily", description="Ежедневная награда")
    @app_commands.checks.cooldown(1, 3.0)
    async def daily(self, interaction: discord.Interaction) -> None:
        db, gid, uid = self.bot.db, interaction.guild_id, interaction.user.id  # type: ignore[attr-defined]
        await db.ensure_user(gid, uid)
        claimed = await db.execute(
            "UPDATE users SET daily_at = ? WHERE guild_id = ? AND user_id = ? AND daily_at <= ?",
            (now(), gid, uid, now() - DAILY_COOLDOWN),
        )
        if not claimed:
            row = await db.fetchone("SELECT daily_at FROM users WHERE guild_id = ? AND user_id = ?", (gid, uid))
            ready = (row["daily_at"] if row else now()) + DAILY_COOLDOWN
            await interaction.response.send_message(
                f"Награда уже получена. Следующая <t:{ready}:R>.", ephemeral=True
            )
            return

        await db.add(gid, uid, DAILY_REWARD, "daily")
        total = await db.balance(gid, uid)
        await interaction.response.send_message(
            embed=embed(
                "Ежедневная награда",
                f"+**{money(DAILY_REWARD, self.currency)}**\nНа счету: **{money(total, self.currency)}**",
                color=SUCCESS_COLOR,
            )
        )

    @app_commands.command(name="work", description="Подработка раз в час")
    @app_commands.checks.cooldown(1, 3.0)
    async def work(self, interaction: discord.Interaction) -> None:
        db, gid, uid = self.bot.db, interaction.guild_id, interaction.user.id  # type: ignore[attr-defined]
        await db.ensure_user(gid, uid)
        claimed = await db.execute(
            "UPDATE users SET work_at = ? WHERE guild_id = ? AND user_id = ? AND work_at <= ?",
            (now(), gid, uid, now() - WORK_COOLDOWN),
        )
        if not claimed:
            row = await db.fetchone("SELECT work_at FROM users WHERE guild_id = ? AND user_id = ?", (gid, uid))
            ready = (row["work_at"] if row else now()) + WORK_COOLDOWN
            await interaction.response.send_message(f"Ты уже работал. Снова <t:{ready}:R>.", ephemeral=True)
            return

        reward = random.randint(*WORK_REWARD)
        await db.add(gid, uid, reward, "work")
        total = await db.balance(gid, uid)
        await interaction.response.send_message(
            embed=embed(
                "Подработка",
                f"Ты заработал **{money(reward, self.currency)}**\nНа счету: **{money(total, self.currency)}**",
                color=SUCCESS_COLOR,
            )
        )

    @app_commands.command(name="pay", description="Перевести деньги участнику")
    @app_commands.describe(member="Кому перевести", amount="Сколько перевести")
    async def pay(self, interaction: discord.Interaction, member: discord.Member, amount: int) -> None:
        if member.bot:
            await interaction.response.send_message("Ботам деньги не нужны.", ephemeral=True)
            return
        if member.id == interaction.user.id:
            await interaction.response.send_message("Себе переводить нечего.", ephemeral=True)
            return
        if amount <= 0:
            await interaction.response.send_message("Сумма должна быть больше нуля.", ephemeral=True)
            return

        moved = await self.bot.db.transfer(interaction.guild_id, interaction.user.id, member.id, amount)  # type: ignore[attr-defined]
        if not moved:
            await interaction.response.send_message("Недостаточно средств.", ephemeral=True)
            return

        await interaction.response.send_message(
            embed=embed(
                "Перевод",
                f"{interaction.user.mention} → {member.mention}\n**{money(amount, self.currency)}**",
                color=SUCCESS_COLOR,
            )
        )

    @app_commands.command(name="top", description="Богатейшие участники сервера")
    async def top(self, interaction: discord.Interaction) -> None:
        rows = await self.bot.db.fetchall(  # type: ignore[attr-defined]
            "SELECT user_id, balance FROM users WHERE guild_id = ? AND balance > 0 "
            "ORDER BY balance DESC LIMIT 100",
            (interaction.guild_id,),
        )
        if not rows:
            await interaction.response.send_message("Пока никто ничего не заработал.", ephemeral=True)
            return

        pages = []
        for start in range(0, len(rows), PAGE_SIZE):
            lines = []
            for place, row in enumerate(rows[start : start + PAGE_SIZE], start=start + 1):
                medal = {1: "🥇", 2: "🥈", 3: "🥉"}.get(place, f"{place}.")
                lines.append(f"{medal} <@{row['user_id']}> — **{money(row['balance'], self.currency)}**")
            pages.append(embed("Топ по балансу", "\n".join(lines)))

        await interaction.response.send_message(embed=pages[0], view=Paginator(pages, interaction.user.id))

    # ---------- shop ----------

    @app_commands.command(name="shop", description="Магазин ролей")
    async def shop(self, interaction: discord.Interaction) -> None:
        rows = await self.bot.db.fetchall(  # type: ignore[attr-defined]
            "SELECT role_id, price FROM shop WHERE guild_id = ? ORDER BY price", (interaction.guild_id,)
        )
        if not rows:
            await interaction.response.send_message("Магазин пуст.", ephemeral=True)
            return

        lines = []
        for row in rows:
            role = interaction.guild.get_role(row["role_id"]) if interaction.guild else None
            if role is not None:
                lines.append(f"{role.mention} — **{money(row['price'], self.currency)}**")

        await interaction.response.send_message(
            embed=embed("Магазин ролей", "\n".join(lines) or "Все роли магазина удалены.", color=COLOR)
        )

    @app_commands.command(name="shop-add", description="Добавить роль в магазин")
    @app_commands.describe(role="Роль", price="Цена в валюте сервера")
    @app_commands.default_permissions(manage_guild=True)
    async def shop_add(self, interaction: discord.Interaction, role: discord.Role, price: int) -> None:
        if price <= 0:
            await interaction.response.send_message("Цена должна быть больше нуля.", ephemeral=True)
            return
        await self.bot.db.execute(  # type: ignore[attr-defined]
            "INSERT INTO shop (guild_id, role_id, price) VALUES (?, ?, ?) "
            "ON CONFLICT (guild_id, role_id) DO UPDATE SET price = excluded.price",
            (interaction.guild_id, role.id, min(price, MAX_BALANCE)),
        )
        await interaction.response.send_message(
            embed=embed("Товар добавлен", f"{role.mention} — **{money(price, self.currency)}**", color=SUCCESS_COLOR),
            ephemeral=True,
        )

    @app_commands.command(name="shop-remove", description="Убрать роль из магазина")
    @app_commands.default_permissions(manage_guild=True)
    async def shop_remove(self, interaction: discord.Interaction, role: discord.Role) -> None:
        removed = await self.bot.db.execute(  # type: ignore[attr-defined]
            "DELETE FROM shop WHERE guild_id = ? AND role_id = ?", (interaction.guild_id, role.id)
        )
        text = "Роль убрана из магазина." if removed else "Этой роли не было в магазине."
        await interaction.response.send_message(text, ephemeral=True)

    @app_commands.command(name="buy", description="Купить роль из магазина")
    async def buy(self, interaction: discord.Interaction, role: discord.Role) -> None:
        if interaction.guild is None:
            return
        row = await self.bot.db.fetchone(  # type: ignore[attr-defined]
            "SELECT price FROM shop WHERE guild_id = ? AND role_id = ?", (interaction.guild_id, role.id)
        )
        if row is None:
            await interaction.response.send_message("Такой роли нет в магазине.", ephemeral=True)
            return
        if role in interaction.user.roles:
            await interaction.response.send_message("У тебя уже есть эта роль.", ephemeral=True)
            return
        if interaction.guild.me.top_role <= role:
            await interaction.response.send_message(f"Не смогу выдать {role.mention}. {ROLE_HINT}", ephemeral=True)
            return

        price = int(row["price"])
        await interaction.response.defer(ephemeral=True)
        if not await self.bot.db.take(interaction.guild_id, interaction.user.id, price, "shop:buy"):  # type: ignore[attr-defined]
            await interaction.followup.send("Недостаточно средств.", ephemeral=True)
            return

        try:
            await interaction.user.add_roles(role, reason="Куплена в магазине")
        except discord.HTTPException:
            await self.bot.db.add(interaction.guild_id, interaction.user.id, price, "shop:refund")  # type: ignore[attr-defined]
            await interaction.followup.send("Не смог выдать роль, деньги вернул.", ephemeral=True)
            return

        await interaction.followup.send(
            embed=embed(
                "Покупка",
                f"{interaction.user.mention} купил {role.mention} за **{money(price, self.currency)}**",
                color=SUCCESS_COLOR,
            )
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Economy(bot))
