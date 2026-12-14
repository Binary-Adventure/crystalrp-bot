"""Small shared helpers: embeds, money formatting, paginator, duration parsing."""

from __future__ import annotations

import re
import time
from datetime import datetime

import discord

COLOR = 0x5865F2
ERROR_COLOR = 0xED4245
SUCCESS_COLOR = 0x57F287

ROLE_HINT = "Роль бота должна стоять выше этой роли: Настройки сервера → Роли, перетащи роль бота наверх."

THIN_SPACE = "\u202f"
DURATION_RE = re.compile(r"(?P<value>\d+)\s*(?P<unit>s|m|h|d|ч|м|д|с)")
DURATION_UNITS = {"s": 1, "с": 1, "m": 60, "м": 60, "h": 3600, "ч": 3600, "d": 86400, "д": 86400}


def embed(title: str, description: str | None = None, *, color: int = COLOR) -> discord.Embed:
    result = discord.Embed(title=title, description=description, color=color)
    result.timestamp = datetime.now()
    return result


def money(amount: int, currency: str) -> str:
    return f"{amount:,}".replace(",", THIN_SPACE) + f" {currency}"


def timestamp(moment: int | float) -> str:
    return f"<t:{int(moment)}:f>"


def parse_duration(raw: str) -> int | None:
    """'1h30m' -> 5400. None when the text is not a duration."""
    matches = list(DURATION_RE.finditer(raw.lower()))
    if not matches:
        return None
    total = 0
    for match in matches:
        total += int(match.group("value")) * DURATION_UNITS[match.group("unit")]
    return total or None


class Paginator(discord.ui.View):
    """Previous/next buttons over a list of embeds. Only the caller can use it."""

    def __init__(self, pages: list[discord.Embed], author_id: int, timeout: float = 120) -> None:
        super().__init__(timeout=timeout)
        self.pages = pages
        self.author_id = author_id
        self.index = 0
        self._sync()

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("Это не твоя страница.", ephemeral=True)
            return False
        return True

    def _sync(self) -> None:
        self.previous.disabled = self.index == 0
        self.next.disabled = self.index == len(self.pages) - 1
        self.counter.label = f"{self.index + 1}/{len(self.pages)}"

    @discord.ui.button(label="◀", style=discord.ButtonStyle.secondary)
    async def previous(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        self.index = max(0, self.index - 1)
        self._sync()
        await interaction.response.edit_message(embed=self.pages[self.index], view=self)

    @discord.ui.button(label="1/1", style=discord.ButtonStyle.secondary, disabled=True)
    async def counter(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        pass

    @discord.ui.button(label="▶", style=discord.ButtonStyle.secondary)
    async def next(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        self.index = min(len(self.pages) - 1, self.index + 1)
        self._sync()
        await interaction.response.edit_message(embed=self.pages[self.index], view=self)


def now() -> int:
    return int(time.time())
