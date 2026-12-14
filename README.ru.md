# crystalrp-bot

Discord-бот для RP и community-серверов: экономика, казино, модерация, уровни, логи и тикеты. Slash-команды, SQLite, без внешних сервисов.

[English](README.md) · Русский

Я вёл префиксного бота на RP-сервере по GTA и переписал его в этот: slash-команды, деньги в SQLite с атомарными переводами, настройки сервера в базе вместо вшитых id. Старой версии больше нет — это та, которую я отдал бы другому серверу.

![Лицензия](https://img.shields.io/github/license/Binary-Adventure/crystalrp-bot?link=https%3A%2F%2Fgithub.com%2FBinary-Adventure%2Fcrystalrp-bot%2Fblob%2Fmain%2FLICENSE)
![Python](https://img.shields.io/badge/python-3.11%2B-blue?link=https%3A%2F%2Fgithub.com%2FBinary-Adventure%2Fcrystalrp-bot%2Fblob%2Fmain%2Frequirements.txt)
![Тесты](https://github.com/Binary-Adventure/crystalrp-bot/actions/workflows/tests.yml/badge.svg)

## Что умеет

| Блок | Команды |
|---|---|
| Экономика | `/balance`, `/daily`, `/work`, `/pay`, `/top`, магазин ролей `/shop`, `/buy` |
| Казино | `/coinflip`, `/dice`, `/slots`, `/roulette`, `/blackjack`: ставка списывается до игры, выигрыш зачисляется после |
| Moderation | `/kick`, `/ban`, `/unban`, `/timeout`, `/untimeout`, `/warn`, `/warnings`, `/clear`, `/slowmode`, `/lock`, `/unlock` и канал модерации |
| Автомодерация | флуд, массовые упоминания, капс, инвайты, ссылки, запрещённые слова (`/automod`, `/word`): удаляет сообщение, пишет в журнал, по желанию мутит после N нарушений за час |
| Уровни | опыт за сообщения, `/rank`, `/levels`, роли за уровень |
| Сообщество | приветствия и прощания, автороль, самороли `/selfrole`, опросы `/poll`, розыгрыши `/giveaway`, предложения `/suggest` |
| Инвайты | каждый вход по инвайт-ссылке сопоставляется с использованной ссылкой: `/invites`, `/invites-top`, кто кого позвал в канале логов |
| Анкеты | `/form create` собирает анкету до пяти вопросов, `/form panel` публикует кнопку, ответы приходят в канал рассмотрения с кнопками «Принять»/«Отклонить». С `kind: предложение` та же форма становится приёмником «ваших предложений» без роли |
| Тикеты | `/ticket` открывает приватную ветку, одна кнопка её закрывает |
| Логи | вход и выход, правка и удаление сообщений, массовое удаление, голос, смена ролей и ника |
| Сервис | `/help`, `/userinfo`, `/serverinfo`, `/ping`, `/setup` для каналов |

Названия команд английские, ответы и описания — русские.

## Быстрый старт

```bash
# 1. код
git clone https://github.com/Binary-Adventure/crystalrp-bot
cd crystalrp-bot

# 2. зависимости
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 3. токен
cp .env.example .env            # Windows: copy .env.example .env
# вставь DISCORD_TOKEN из https://discord.com/developers/applications -> Bot
# там же Bot -> Privileged Gateway Intents включи
# SERVER MEMBERS INTENT и MESSAGE CONTENT INTENT, иначе бот не запустится

# 4. запуск
python main.py
```

Бот — сервис, он не завершается: после строки `logged in as ...` продолжает слушать Discord. Останавливается по `Ctrl+C`.

Приглашение: Developer Portal → OAuth2 → URL Generator, scopes `bot` и `applications.commands`. Для первого запуска проще `Administrator`; минимальный список прав ниже.

Команды появляются после первой синхронизации. Глобальная может занять до часа; впиши id тестового сервера в `DEV_GUILD_ID`, и `main.py` синхронизирует команды только туда и сразу.

Настройка сервера: `/setup welcome`, `/setup goodbye`, `/setup autorole`, `/setup logs`, `/setup modlog`, `/setup suggestions`. Что записалось — `/setup show`.

## Что проверено

```console
$ python -m pytest -q
..............................................                           [100%]
46 passed in 0.77s

$ ruff check .
All checks passed!
```

Тесты покрывают арифметику игр (монетка, кубик, слоты, рулетка, блэкджек), кривую уровней, разбор длительности, фильтры автомодерации (границы слов, обход повторами букв, доля капса, окно флуда), разбор анкет и работу с деньгами: уход в минус, переводы, гонка одновременных запросов, потолок баланса. Всего 46 тестов. Discord-слой (эмбеды, кнопки, права) тестами не покрыт; проверен загрузкой всех когов. Живой запуск на тестовом сервере — следующий шаг, а не факт.

## Как устроено

```mermaid
flowchart LR
    U[Участник] -->|slash command| D[Discord]
    D --> C[Cog]
    C -->|take / add / transfer| DB[(SQLite)]
    C -->|embed, buttons| D
    L[giveaway loop] --> DB
```

Один процесс, одна база SQLite, WAL. Все запросы уходят в пул потоков через `bot/db.py`, запись сериализована мьютексом.

Деньги двигаются только через `take`, `add` и `transfer`. Списание — один `UPDATE ... WHERE balance >= ?`, поэтому две одновременные команды не уводят баланс в минус; перевод — одна транзакция, которая списывает и зачисляет вместе. Потолок баланса — 10^12.

Игры лежат в `bot/games.py` и не знают про Discord: генератор передаётся снаружи, поэтому блэкджек проверяется фиксированной колодой.

Кнопки опросов, розыгрышей, предложений и тикетов обрабатывает `on_interaction` по `custom_id`, без регистрации persistent views: старые кнопки работают после рестарта, пока жива база.

Ошибка любой команды проходит через один `on_app_command_error` и отвечает эфемерно, а не умирает в консоли.

### База

| Таблица | Зачем |
|---|---|
| `guilds` | каналы приветствий, прощаний, логов, модерации, предложений, автороль |
| `users` | баланс, опыт, уровень, отметки daily и work |
| `shop` | роли-товары и цены |
| `warnings` | предупреждения с модератором и временем |
| `wallet_log` | каждое движение денег: сумма, причина, время |
| `level_roles` | роли за уровень |
| `giveaways`, `giveaway_entries` | розыгрыши и участники |
| `polls`, `poll_votes` | опросы и голоса |
| `suggestions`, `suggestion_votes` | предложения и статус |
| `tickets` | открытые и закрытые тикеты |

Схема создаётся при старте; файл базы начинается пустым, миграции не нужны.

## Один пример

`/blackjack 100`:

1. ставка проверяется по лимитам сервера (`CASINO_MIN_BET`, `CASINO_MAX_BET`) и списывается атомарно;
2. бот раздаёт по две карты, вторая карта дилера скрыта;
3. кнопки «Взять» и «Хватит»; дилер добирает до 17;
4. блэкджек платит 2.5x, победа — 2x, ничья возвращает ставку;
5. если игрок ничего не нажал за 120 секунд, ставка возвращается.

## Права

Полный набор:

`Manage Server` (setup), `Manage Roles` (shop, selfrole, autorole), `Kick Members`, `Ban Members`, `Moderate Members`, `Manage Messages`, `Manage Channels`, `Manage Threads`, `Create Private Threads`, `Read Message History`, `Send Messages`, `Embed Links`.

Если роль бота ниже роли участника или роли магазина, команда отвечает отказом, а не падает.

## Настройка

<details>
<summary>.env</summary>

| Переменная | По умолчанию | Что делает |
|---|---|---|
| `DISCORD_TOKEN` | — | токен бота, обязателен |
| `DEV_GUILD_ID` | пусто | id тестового сервера для мгновенной синхронизации |
| `DB_PATH` | `data/bot.db` | файл SQLite |
| `PROXY_URL` | пусто | HTTP-прокси для Discord, например `http://127.0.0.1:10809`, если прямое подключение блокируется |
| `CURRENCY` | `монеты` | название валюты в текстах |
| `CASINO_MIN_BET` | `10` | минимальная ставка |
| `CASINO_MAX_BET` | `10000` | максимальная ставка |
| `LOG_LEVEL` | `INFO` | уровень логов |

</details>

<details>
<summary>Команды по когам</summary>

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
- `logs` — только слушатели

</details>

## Известные ограничения

- Казино использует `random`, а не криптографический генератор. Это игра на виртуальные монеты, не гэмблинг.
- Автомодерация текстовая: картинки, рейды и спам в личке она не видит, а фильтр слов можно обойти.
- Для инвайт-трекера боту нужно право `Manage Server`: без него он не читает список инвайтов и ничего не пишет. Vanity-ссылки и приглашения «позвать друга» из клиента не учитываются.
- Только slash-команды, префиксных нет.
- Один процесс и SQLite: годится для одного-двух серверов, не для тысяч.
- Тикеты — приватные ветки, нужен канал, где бот может их создавать.
- Тесты покрывают логику, но не Discord UI: права, эмбеды и кнопки проверяются руками. Живого запуска бота в этом состоянии репозитория ещё не было.
- Музыки и голосовых фич нет.

## Лицензия

MIT, см. [`LICENSE`](LICENSE).
