"""Entry point: build the bot, load cogs, sync commands, run."""

from __future__ import annotations

import logging

import discord
from discord import app_commands
from discord.ext import commands

from bot import config as config_module
from bot.db import Database

COGS = (
    "economy",
    "casino",
    "moderation",
    "automod",
    "logs",
    "community",
    "levels",
    "engagement",
    "invites",
    "applications",
    "tickets",
    "info",
)


class CommunityBot(commands.Bot):
    def __init__(self, config: config_module.Config) -> None:
        intents = discord.Intents.default()
        intents.members = True
        intents.message_content = True
        super().__init__(
            command_prefix=commands.when_mentioned,
            intents=intents,
            help_command=None,
            allowed_mentions=discord.AllowedMentions(everyone=False, roles=False, users=True),
            proxy=config.proxy,
        )
        self.config = config
        self.db = Database(config.db_path)
        self.log = logging.getLogger("bot")

    async def setup_hook(self) -> None:
        await self.db.connect()
        for name in COGS:
            await self.load_extension(f"bot.cogs.{name}")
            self.log.info("loaded cog %s", name)

        self.tree.interaction_check = self.guild_only

        if self.config.dev_guild_id:
            guild = discord.Object(self.config.dev_guild_id)
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
            self.log.info("commands synced to dev guild %s", self.config.dev_guild_id)
        else:
            await self.tree.sync()
            self.log.info("commands synced globally")

    async def guild_only(self, interaction: discord.Interaction) -> bool:
        if interaction.guild is not None:
            return True
        await interaction.response.send_message("Команды работают только на сервере.", ephemeral=True)
        return False

    async def on_app_command_error(
        self, interaction: discord.Interaction, error: app_commands.AppCommandError
    ) -> None:
        if isinstance(error, app_commands.CommandOnCooldown):
            message = f"Слишком часто. Попробуй через {error.retry_after:.1f} с."
        elif isinstance(error, app_commands.MissingPermissions):
            message = "У тебя нет прав на эту команду."
        elif isinstance(error, app_commands.BotMissingPermissions):
            message = "Мне не хватает прав: " + ", ".join(error.missing_permissions)
        elif isinstance(error, app_commands.CommandInvokeError) and isinstance(
            error.original, discord.Forbidden
        ):
            message = "Discord запретил действие: проверь права бота и иерархию ролей."
        else:
            self.log.error(
                "command /%s failed", getattr(interaction.command, "name", "?"), exc_info=error
            )
            message = "Команда сломалась, ошибка записана в лог."

        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(message, ephemeral=True)

    async def on_ready(self) -> None:
        self.log.info("logged in as %s (%s), guilds: %d", self.user, self.user.id, len(self.guilds))

    async def close(self) -> None:
        await self.db.close()
        await super().close()


def main() -> None:
    try:
        config = config_module.load()
    except config_module.ConfigError as error:
        raise SystemExit(f"config error: {error}") from None
    try:
        CommunityBot(config).run(config.token, log_handler=None)
    except discord.LoginFailure as error:
        raise SystemExit(
            "Discord rejected the token. Reset it in the Developer Portal -> Bot -> Reset Token "
            "and paste the Bot token, not the Client Secret."
        ) from error


if __name__ == "__main__":
    main()
