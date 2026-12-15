# crystalrp-bot

A slash-command Discord bot for RP and community servers: economy with a role shop, casino, moderation and automod, levels, logs, applications and tickets; one process, SQLite, no external services.

[![tests](https://github.com/Binary-Adventure/crystalrp-bot/actions/workflows/tests.yml/badge.svg)](https://github.com/Binary-Adventure/crystalrp-bot/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-3da639)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)](pyproject.toml)

English · [Русский](README.ru.md)

![CrystalRP bot in Discord: balance, leaderboard and a finished blackjack hand](docs/screenshot.png)

## Why this exists

I ran a prefix-command bot for a GTA RP server and rebuilt it as this one: slash commands, money in SQLite with atomic transfers, per-server settings stored in the database instead of hardcoded ids. The old version is gone; this is the one I would hand to another server.

## Status

Works: 67 slash commands in 12 cogs — economy, role shop with role grant, casino, moderation with a mod log, automod (flood, mentions, caps, invites, links, banned words, optional timeout), levels with role rewards, welcome/goodbye/autorole/selfroles, polls, giveaways, suggestions, invite tracking, applications and suggestion forms (modal, review buttons, DM notice), tickets as private threads, audit logs, `/setup` and paginated `/help`.

Verified in a live run on a test guild: ping, balance, daily and work, blackjack with buttons (bet taken, payout correct), poll voting, form create/panel/modal/review, suggestion form and accept, ticket open and close by button, shop add/list/buy with role grant, rank, help pagination, giveaway entry and settlement, suggest card.

Not tested live: automod firing on a real non-admin member (covered by a test with a fake message), invite tracking (needs a second account), `/setup` subcommands through the UI (channels were set in the database), selfrole, autorole and level roles (the roles on the test guild sat below the bot role).

Not built: music and voice features. Nothing is in progress.

`python -m pytest -q` passes 46 tests and `ruff check .` is clean; CI runs both on push and pull request. Tests cover game math, the level curve, duration parsing, automod filters (word boundaries, letter-repeat evasion, caps ratio, spam window), form parsing and money handling (overdraft, transfers, a race on concurrent takes, the balance cap); the Discord layer (embeds, buttons, permissions) is checked by loading every cog and has no tests.

## Quick start

Python 3.11+ and the packages in `requirements.txt` (`discord.py==2.7.1`, `python-dotenv`); network access to Discord; a bot token from the Developer Portal; no external services, SQLite is part of Python.

```bash
git clone https://github.com/Binary-Adventure/crystalrp-bot
cd crystalrp-bot
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # Windows: copy .env.example .env
# paste DISCORD_TOKEN from https://discord.com/developers/applications -> Bot
# in Bot -> Privileged Gateway Intents enable SERVER MEMBERS INTENT and MESSAGE CONTENT INTENT, or the bot will not start
python main.py
```

The bot is a service and does not exit: after `logged in as ...` it keeps listening. Stop it with `Ctrl+C`.

Invite it from the Developer Portal: OAuth2 → URL Generator, scopes `bot` and `applications.commands`. `Administrator` is the simple choice for a first run; the permissions it actually uses are `Manage Server` (setup, invites), `Manage Roles` (shop, selfrole, autorole, level roles, accepted applications), `Kick Members`, `Ban Members`, `Moderate Members`, `Manage Messages`, `Manage Channels`, `Manage Threads`, `Create Private Threads`, `Read Message History`, `Send Messages` and `Embed Links`. If the bot role is below the member or target role, the command answers with a refusal instead of raising.

Commands appear after the first sync. Global sync can take up to an hour; put a test server id into `DEV_GUILD_ID` and `main.py` syncs commands to that server immediately.

Server setup: `/setup welcome`, `/setup goodbye`, `/setup autorole`, `/setup logs`, `/setup modlog`, `/setup suggestions`; `/setup show` prints what is stored.

## Commands

Command names are English; replies and command descriptions are Russian.

- Economy — `/balance`, `/daily`, `/work`, `/pay`, `/top`, and the role shop `/shop`, `/shop-add`, `/shop-remove`, `/buy`: a bought role is granted immediately and the price is refunded if the grant fails.
- Casino — `/coinflip`, `/dice`, `/slots`, `/roulette`, `/blackjack`. The bet is checked against `CASINO_MIN_BET`/`CASINO_MAX_BET` and taken before the game, the payout is credited after; `/blackjack` deals two cards, has hit and stand buttons, the dealer draws to 17, blackjack pays 2.5x, a win 2x, a push returns the bet, and 120 seconds of inactivity refunds it. The RNG is Python's `random`, not cryptographic: it plays with virtual coins, not gambling.
- Moderation — `/kick`, `/ban`, `/unban`, `/timeout` (`30s`, `10m`, `2h`, `3d`), `/untimeout`, `/warn`, `/warnings`, `/clear`, `/slowmode`, `/lock`, `/unlock`, with every action copied to the mod log channel.
- Automod — flood, mass mentions, caps, invites, links, banned words and repeated messages (`/automod status|toggle|set|block`, `/word add|remove|list`): deletes the message, records the hit in `automod_hits`, optionally times out for 10 minutes after N hits in an hour. Members with Manage Messages and bots are exempt.
- Levels — 5 to 15 XP per message with a 60-second cooldown, `/rank`, `/levels`, `/level-role`, `/level-role-remove`.
- Community — welcome and goodbye messages with `{user}`, `{server}` and `{count}`, autorole on join, self-assignable role buttons `/selfrole`, polls `/poll` (2 to 5 options), giveaways `/giveaway`, suggestions `/suggest` with vote buttons and `/suggestion accept|deny`.
- Invites — every join through an invite link is matched to the link that was used: `/invites`, `/invites-top`, `/invites-refresh`, and who invited whom in the log channel. It reads the server's invite list, so it needs Manage Server; vanity URLs and Discord's own invite-a-friend joins are not attributed.
- Applications — `/form create` builds a form of 1 to 5 questions, `/form panel` posts one button, answers open in a modal and arrive in the form's review channel with Accept/Deny buttons, and the applicant gets the decision in DMs; accepting a form of kind application grants its role, kind suggestion grants no role. `/form list`, `/form pending`, `/form delete`.
- Tickets — `/ticket` opens a private thread (one open ticket per member), one button locks and archives it; needs Create Private Threads and Manage Threads in that channel.
- Logs — joins and leaves, message edits and deletions, bulk delete, voice changes, role and nickname changes.
- Service — `/help` (paginated), `/userinfo`, `/serverinfo`, `/ping`, `/setup welcome|goodbye|autorole|logs|modlog|suggestions|show`.

## How it works

One process, one SQLite database with WAL. Every query runs on the thread pool through `bot/db.py`, and writes are serialized by a mutex. Money moves only through `take`, `add` and `transfer`: a withdrawal is a single `UPDATE ... WHERE balance >= ?`, so two concurrent commands cannot drive a balance negative, a transfer debits and credits in one transaction, the balance is capped at 10^12 and every movement is written to `wallet_log`.

Games live in `bot/games.py` and know nothing about Discord: the RNG is injected, so blackjack is tested with a fixed deck. Buttons on polls, giveaways, suggestions, forms, tickets and selfroles are routed by `custom_id` in `on_interaction`, so they keep working after a restart as long as the database is there. Every command error goes through one `on_app_command_error` handler and answers ephemerally instead of dying in the console. One process and one SQLite file is sized for one or two servers, not thousands.

## Configuration and layout

<details>
<summary>Configuration</summary>

- `DISCORD_TOKEN` — bot token, required.
- `DEV_GUILD_ID` — test server id for instant command sync; empty means global sync.
- `DB_PATH` — SQLite file, `data/bot.db` by default.
- `PROXY_URL` — HTTP proxy for Discord, for example `http://127.0.0.1:10809` where direct connections are blocked.
- `CURRENCY` — currency name in texts; the default is the Russian word for coins.
- `CASINO_MIN_BET`, `CASINO_MAX_BET` — bet limits, 10 and 10000 by default.
- `LOG_LEVEL` — `INFO` by default.

</details>

<details>
<summary>Commands by cog</summary>

- `economy` — balance, daily, work, pay, top, shop, shop-add, shop-remove, buy
- `casino` — coinflip, dice, slots, roulette, blackjack
- `moderation` — kick, ban, unban, timeout, untimeout, warn, warnings, clear, slowmode, lock, unlock
- `automod` — automod (status, toggle, set, block), word (add, remove, list)
- `levels` — rank, levels, level-role, level-role-remove
- `community` — setup (welcome, goodbye, autorole, logs, modlog, suggestions, show), selfrole
- `engagement` — poll, giveaway, suggest, suggestion (accept, deny)
- `invites` — invites, invites-top, invites-refresh
- `applications` — form (create, delete, list, panel, pending)
- `tickets` — ticket
- `info` — help, userinfo, serverinfo, ping
- `logs` — listeners only

</details>

<details>
<summary>Schema</summary>

Tables: `guilds`, `users`, `shop`, `warnings`, `wallet_log`, `level_roles`, `giveaways`, `giveaway_entries`, `polls`, `poll_votes`, `suggestions`, `suggestion_votes`, `tickets`, `automod`, `automod_words`, `automod_hits`, `invites`, `invite_uses`, `forms`, `applications`.

The schema is created at startup and migrates additively: a database from an older build gets new columns in place (for example `forms.kind`), existing data stays.

</details>

## Known issues

- When a banned word is written with spaces or look-alike characters, it slips past the filter, and image spam, raids and DM abuse reach the server unseen because only message text is read. Workaround: the mod log and the optional timeout. <!-- bot/automod.py: contains_banned_word -->
- When an applicant has DMs closed, the accept or deny notice is silently dropped and the applicant never learns the decision; the review channel still shows it. No workaround yet. <!-- bot/cogs/applications.py: Applications.review -->

## License

MIT, see [`LICENSE`](LICENSE).
