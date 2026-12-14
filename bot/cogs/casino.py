"""Casino: coinflip, dice, slots, roulette and blackjack. Every bet moves real balance."""

from __future__ import annotations

import asyncio
import random
from typing import Literal

import discord
from discord import app_commands
from discord.ext import commands

from bot.games import Blackjack, coinflip, dice, roulette, slots
from bot.utils import COLOR, ERROR_COLOR, SUCCESS_COLOR, embed, money

Bet = app_commands.Range[int, 1, 1_000_000]


class Casino(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.currency = bot.config.currency  # type: ignore[attr-defined]
        self.rng = random.Random()

    async def _open_bet(self, interaction: discord.Interaction, bet: int, game: str) -> bool:
        """Validate the bet against server limits and take it. Replies and returns False on failure."""
        config = self.bot.config  # type: ignore[attr-defined]
        if bet < config.casino_min_bet or bet > config.casino_max_bet:
            await interaction.response.send_message(
                f"Ставка от **{money(config.casino_min_bet, self.currency)}** "
                f"до **{money(config.casino_max_bet, self.currency)}**.",
                ephemeral=True,
            )
            return False
        taken = await self.bot.db.take(interaction.guild_id, interaction.user.id, bet, f"casino:{game}")  # type: ignore[attr-defined]
        if not taken:
            await interaction.response.send_message("Недостаточно средств.", ephemeral=True)
            return False
        return True

    async def _finish(self, interaction: discord.Interaction, bet: int, multiplier: float, text: str) -> None:
        payout = int(bet * multiplier)
        if payout:
            await self.bot.db.add(interaction.guild_id, interaction.user.id, payout, "casino:payout")  # type: ignore[attr-defined]
        total = await self.bot.db.balance(interaction.guild_id, interaction.user.id)  # type: ignore[attr-defined]
        net = payout - bet
        color = SUCCESS_COLOR if net > 0 else (COLOR if net == 0 else ERROR_COLOR)
        lines = [text, ""]
        if net > 0:
            lines.append(f"Выигрыш: **+{money(net, self.currency)}**")
        elif net == 0:
            lines.append("Ставка вернулась.")
        else:
            lines.append(f"Проигрыш: **-{money(-net, self.currency)}**")
        lines.append(f"На счету: **{money(total, self.currency)}**")
        await interaction.response.send_message(embed=embed("Казино", "\n".join(lines), color=color))

    # ---------- simple games ----------

    @app_commands.command(name="coinflip", description="Монетка: орёл или решка")
    @app_commands.describe(choice="На что ставишь", bet="Ставка")
    @app_commands.checks.cooldown(1, 2.0)
    async def coinflip_cmd(
        self, interaction: discord.Interaction, choice: Literal["орёл", "решка"], bet: Bet
    ) -> None:
        if not await self._open_bet(interaction, bet, "coinflip"):
            return
        outcome = coinflip(choice, self.rng)
        await self._finish(
            interaction, bet, outcome.multiplier, f"Ты поставил на **{choice}**. {outcome.text}"
        )

    @app_commands.command(name="dice", description="Кубик: угадай число от 1 до 6")
    @app_commands.describe(number="Число от 1 до 6", bet="Ставка")
    @app_commands.checks.cooldown(1, 2.0)
    async def dice_cmd(self, interaction: discord.Interaction, number: app_commands.Range[int, 1, 6], bet: Bet) -> None:
        if not await self._open_bet(interaction, bet, "dice"):
            return
        outcome = dice(number, self.rng)
        await self._finish(
            interaction, bet, outcome.multiplier, f"Ты поставил на **{number}**. {outcome.text}"
        )

    @app_commands.command(name="slots", description="Игровой автомат")
    @app_commands.describe(bet="Ставка")
    @app_commands.checks.cooldown(1, 3.0)
    async def slots_cmd(self, interaction: discord.Interaction, bet: Bet) -> None:
        if not await self._open_bet(interaction, bet, "slots"):
            return

        await interaction.response.send_message(embed=embed("🎰", "`? | ? | ?`"))
        message = await interaction.original_response()
        outcome = slots(self.rng)
        for _ in range(2):
            tease = " | ".join(self.rng.choice(("🍒", "🍋", "🔔", "💎", "7️⃣")) for _ in range(3))
            await asyncio.sleep(0.4)
            await message.edit(embed=embed("🎰", f"`{tease}`"))
        await asyncio.sleep(0.4)

        payout = outcome.payout(bet)
        if payout:
            await self.bot.db.add(interaction.guild_id, interaction.user.id, payout, "casino:payout")  # type: ignore[attr-defined]
        net = payout - bet
        color = SUCCESS_COLOR if net > 0 else (COLOR if net == 0 else ERROR_COLOR)
        lines = [f"`{outcome.text}`", ""]
        if net > 0:
            lines.append(f"Выигрыш: **+{money(net, self.currency)}**")
        elif net == 0:
            lines.append("Ставка вернулась.")
        else:
            lines.append(f"Проигрыш: **-{money(-net, self.currency)}**")
        total = await self.bot.db.balance(interaction.guild_id, interaction.user.id)  # type: ignore[attr-defined]
        lines.append(f"На счету: **{money(total, self.currency)}**")
        await message.edit(embed=embed("🎰", "\n".join(lines), color=color))

    @app_commands.command(name="roulette", description="Рулетка: цвет, чётность или число")
    @app_commands.describe(choice="red, black, green, even, odd или число 0-36", bet="Ставка")
    @app_commands.checks.cooldown(1, 2.0)
    async def roulette_cmd(self, interaction: discord.Interaction, choice: str, bet: Bet) -> None:
        choice = choice.strip().lower()
        if choice.isdigit():
            number = int(choice)
            if not 0 <= number <= 36:
                await interaction.response.send_message("Число от 0 до 36.", ephemeral=True)
                return
        elif choice not in ("red", "black", "green", "even", "odd"):
            await interaction.response.send_message(
                "Выбери red, black, green, even, odd или число от 0 до 36.", ephemeral=True
            )
            return

        if not await self._open_bet(interaction, bet, "roulette"):
            return
        outcome = roulette(choice, self.rng)
        await self._finish(interaction, bet, outcome.multiplier, f"Ставка: **{choice}**. {outcome.text}")

    # ---------- blackjack ----------

    @app_commands.command(name="blackjack", description="Блэкджек против дилера")
    @app_commands.describe(bet="Ставка")
    @app_commands.checks.cooldown(1, 3.0)
    async def blackjack_cmd(self, interaction: discord.Interaction, bet: Bet) -> None:
        if not await self._open_bet(interaction, bet, "blackjack"):
            return

        game = Blackjack(self.rng)
        game.start()
        view = BlackjackView(self, bet, game, interaction.guild_id, interaction.user.id)
        await interaction.response.send_message(embed=view.embed(), view=view)
        view.message = await interaction.original_response()
        if game.finished:
            await view.finish(None)


class BlackjackView(discord.ui.View):
    def __init__(self, cog: Casino, bet: int, game: Blackjack, guild_id: int, user_id: int) -> None:
        super().__init__(timeout=120)
        self.cog = cog
        self.bet = bet
        self.game = game
        self.guild_id = guild_id
        self.user_id = user_id
        self.message: discord.Message | None = None

    def embed(self, result: str | None = None) -> discord.Embed:
        game = self.game
        dealer = (
            Blackjack.format_hand(game.dealer)
            if game.finished
            else f"`{game.dealer[0][0]}{game.dealer[0][1]}` `??`"
        )
        dealer_value = game.dealer_value if game.finished else "?"
        lines = [
            f"**Дилер:** {dealer} ({dealer_value})",
            f"**Ты:** {Blackjack.format_hand(game.player)} ({game.player_value})",
            "",
            f"Ставка: **{money(self.bet, self.cog.currency)}**",
        ]
        if result:
            lines += ["", result]
        color = SUCCESS_COLOR if result and "выиграл" in result else COLOR
        return discord.Embed(title="Блэкджек", color=color, description="\n".join(lines))

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message("Это чужая партия.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Взять", style=discord.ButtonStyle.primary)
    async def hit(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        self.game.hit()
        if self.game.finished:
            await self.finish(interaction)
        else:
            await interaction.response.edit_message(embed=self.embed(), view=self)

    @discord.ui.button(label="Хватит", style=discord.ButtonStyle.secondary)
    async def stand(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        self.game.stand()
        await self.finish(interaction)

    async def finish(self, interaction: discord.Interaction | None) -> None:
        if not self.game.finished:
            self.game.stand()

        multiplier = self.game.multiplier()
        payout = int(self.bet * multiplier)
        if payout:
            await self.cog.bot.db.add(self.guild_id, self.user_id, payout, "casino:payout")
        total = await self.cog.bot.db.balance(self.guild_id, self.user_id)
        net = payout - self.bet

        if net > 0:
            result = f"Ты выиграл **+{money(net, self.cog.currency)}**"
        elif net == 0:
            result = "Ничья, ставка вернулась."
        else:
            result = f"Ты проиграл **-{money(-net, self.cog.currency)}**"
        result += f"\nНа счету: **{money(total, self.cog.currency)}**"

        for child in self.children:
            child.disabled = True
        self.stop()

        embed_ = self.embed(result)
        if interaction is not None:
            await interaction.response.edit_message(embed=embed_, view=self)
        elif self.message is not None:
            await self.message.edit(embed=embed_, view=self)

    async def on_timeout(self) -> None:
        for child in self.children:
            child.disabled = True
        if self.game.finished:
            return
        await self.cog.bot.db.add(self.guild_id, self.user_id, self.bet, "casino:refund")
        if self.message is not None:
            embed_ = self.embed("Время вышло, ставка вернулась.")
            await self.message.edit(embed=embed_, view=self)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(Casino(bot))
