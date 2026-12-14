# crystalrp-bot

Discord bot for RP and community servers: economy, casino, moderation, levels, logs and tickets. Slash commands, SQLite, no external services.

English · [Русский](README.ru.md)

I ran a prefix-command bot for a GTA RP server and rebuilt it into this: slash commands, money in SQLite with atomic transfers, per-server settings in the database instead of hardcoded ids. The old version is gone; this is the one I would hand to another server.

![License](https://img.shields.io/github/license/Binary-Adventure/crystalrp-bot?link=https%3A%2F%2Fgithub.com%2FBinary-Adventure%2Fcrystalrp-bot%2Fblob%2Fmain%2FLICENSE)
![Python](https://img.shields.io/badge/python-3.11%2B-blue?link=https%3A%2F%2Fgithub.com%2FBinary-Adventure%2Fcrystalrp-bot%2Fblob%2Fmain%2Frequirements.txt)
![Tests](https://github.com/Binary-Adventure/crystalrp-bot/actions/workflows/tests.yml/badge.svg)

## What it does

| Area | Commands |
|---|---|
| Economy | `/balance`, `/daily`, `/work`, `/pay`, `/top`, role shop `/shop`, `/buy` |
| Casino | `/coinflip`, `/dice`, `/slots`, `/roulette`, `/blackjack`: the bet is taken before the game, the payout is credited after |
| Moderation | `/kick`, `/ban`, `/unban`, `/timeout`, `/untimeout`, `/warn`, `/warnings`, `/clear`, `/slowmode`, `/lock`, `/unlock`, plus a mod log channel |
| Automod | flood, mass mentions, caps, invites, links, banned words (`/automod`, `/word`); deletes the message, records the hit, optional timeout after N hits in an hour |
| Levels | XP per message, `/rank`, `/levels`, role rewards per level |
| Community | welcome and goodbye messages, autorole, self-assignable roles `/selfrole`, polls `/poll`, giveaways `/giveaway`, suggestions `/suggest` |
| Invites | every join through an invite link is matched to the link that was used: `/invites`, `/invites-top`, who invited whom in the log channel |
| Applications | `/form create` builds a form of up to five questions, `/form panel` posts one button, answers arrive in the review channel with Accept/Deny. `kind: предложение` turns the same form into an inbox for "ваши предложения" without a role |
| Tickets | `/ticket` opens a private thread, one button archives it |
| Logs | joins and leaves, message edits and deletions, bulk delete, voice, role and nickname changes |
| Service | `/help`, `/userinfo`, `/serverinfo`, `/ping`, `/setup` for channels |

Command names are English; replies and command descriptions are Russian.

## Quick start

```bash
# 1. code
git clone https://github.com/Binary-Adventure/crystalrp-bot
cd crystalrp-bot

# 2. dependencies
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 3. token
cp .env.example .env            # Windows: copy .env.example .env
# paste DISCORD_TOKEN from https://discord.com/developers/applications -> Bot
# in the same portal open Bot -> Privileged Gateway Intents and enable
# SERVER MEMBERS INTENT and MESSAGE CONTENT INTENT, or the bot will not start

# 4. run
python main.py
```

The bot is a service and does not exit: after `logged in as ...` it keeps listening. Stop it with `Ctrl+C`.

Invite it from the Developer Portal: OAuth2 → URL Generator, scopes `bot` and `applications.commands`. For the first run `Administrator` is the simple choice; the minimum permission list is below.

Commands appear after the first sync. Global sync can take up to an hour; put a test server id into `DEV_GUILD_ID` and `main.py` syncs commands to that server instantly.

Per-server setup: `/setup welcome`, `/setup goodbye`, `/setup autorole`, `/setup logs`, `/setup modlog`, `/setup suggestions`. `/setup show` prints what is stored.

## What is verified

```console
$ python -m pytest -q
..............................................                           [100%]
46 passed in 0.77s

$ ruff check .
All checks passed!
```

The tests cover game math (coinflip, dice, slots, roulette, blackjack), the level curve, duration parsing, automod filters (word boundaries, letter-repeat evasion, caps ratio, spam window), form parsing, and money handling: overdraft, transfers, a concurrent-take race, the balance cap. 46 tests in total. The Discord layer (embeds, buttons, permissions) is not covered by tests; it is checked by loading every cog. A live run on a test server is still the next step, not a finished claim.

## How it works

```mermaid
flowchart LR
    U[Member] -->|slash command| D[Discord]
    D --> C[Cog]
    C -->|take / add / transfer| DB[(SQLite)]
    C -->|embed, buttons| D
    L[giveaway loop] --> DB
```

One process, one SQLite database, WAL. Every query runs on the thread pool through `bot/db.py`, writes are serialized by a mutex.

Money moves only through `take`, `add` and `transfer`. A withdrawal is a single `UPDATE ... WHERE balance >= ?`, so two concurrent commands cannot drive the balance negative; a transfer is one transaction that debits and credits together. The balance is capped at 10^12.

Games live in `bot/games.py` and know nothing about Discord: the RNG is injected, so blackjack is tested with a rigged deck.

Buttons on polls, giveaways, suggestions and tickets are handled by `on_interaction` by `custom_id` without registering persistent views: old buttons keep working across restarts as long as the database is there.

Every command error goes through one `on_app_command_error` handler and answers ephemerally instead of dying in the console.

### Database

| Table | Purpose |
|---|---|
| `guilds` | welcome, goodbye, log, mod log, suggestion channels, autorole |
| `users` | balance, XP, level, daily and work timestamps |
| `shop` | role products and prices |
| `warnings` | warnings with moderator and timestamp |
| `wallet_log` | every money movement with amount, reason and time |
| `level_roles` | role rewards per level |
| `giveaways`, `giveaway_entries` | giveaways and participants |
| `polls`, `poll_votes` | polls and votes |
| `suggestions`, `suggestion_votes` | suggestions and status |
| `tickets` | open and closed tickets |

The schema is created at startup; the database file starts empty, migrations are not needed.

## One worked example

`/blackjack 100`:

1. the bet is checked against the server limits (`CASINO_MIN_BET`, `CASINO_MAX_BET`) and taken atomically;
2. the bot deals two cards each, the dealer's second card is hidden;
3. buttons "Взять" (hit) and "Хватит" (stand); the dealer draws to 17;
4. blackjack pays 2.5x, a win 2x, a push returns the bet;
5. if the player does nothing for 120 seconds the bet is refunded.

## Permissions

The full set:

`Manage Server` (setup), `Manage Roles` (shop, selfrole, autorole), `Kick Members`, `Ban Members`, `Moderate Members`, `Manage Messages`, `Manage Channels`, `Manage Threads`, `Create Private Threads`, `Read Message History`, `Send Messages`, `Embed Links`.

If the bot role is below the member or the shop role, the command answers with a refusal instead of raising.

## Configuration

<details>
<summary>.env</summary>

| Variable | Default | Meaning |
|---|---|---|
| `DISCORD_TOKEN` | — | bot token, required |
| `DEV_GUILD_ID` | empty | test server id for instant command sync |
| `DB_PATH` | `data/bot.db` | SQLite file |
| `PROXY_URL` | empty | HTTP proxy for Discord, e.g. `http://127.0.0.1:10809` where direct connections are blocked |
| `CURRENCY` | `монеты` | currency name in texts |
| `CASINO_MIN_BET` | `10` | minimum bet |
| `CASINO_MAX_BET` | `10000` | maximum bet |
| `LOG_LEVEL` | `INFO` | logging level |

</details>

<details>
<summary>Commands by cog</summary>

- `economy` — balance, daily, work, pay, top, shop, shop-add, shop-remove, buy
- `casino` — coinflip, dice, slots, roulette, blackjack
- `moderation` — kick, ban, unban, timeout, untimeout, warn, warnings, clear, slowmode, lock, unlock
- `automod` — automod (status, toggle, set, block), word (add, remove, list)
- `levels` — rank, levels, level-role, level-role-remove
- `community` — setup (welcome, goodbye, autorole, logs, modlog, suggestions, show), selfrole
- `engagement` — poll, giveaway, suggest, suggestion accept, suggestion deny
- `invites` — invites, invites-top, invites-refresh
- `applications` — form (create, delete, list, panel, pending)
- `tickets` — ticket
- `info` — help, userinfo, serverinfo, ping
- `logs` — listeners only

</details>

## Known issues

- The casino uses `random`, not a cryptographic RNG. It plays with virtual coins, it is not gambling.
- Automoderation is text-based only: it reads message content, so image spam, raids and DM abuse are out of scope, and a determined user can dodge a word filter.
- Invite tracking needs the bot to keep `Manage Server`: without that permission it cannot read the invite list and reports nothing. Vanity URLs and `Discord`'s own "invite a friend" joins are not attributed.
- Slash commands only; prefix commands are gone.
- One process and SQLite: fine for one or two servers, not for thousands.
- Tickets are private threads; the bot needs a channel where it may create them.
- The Discord layer: permissions, embeds and buttons are checked by hand. The bot has not been run against a live server in this repository state yet.
- No music or voice features.

## License

MIT, see [`LICENSE`](LICENSE).
