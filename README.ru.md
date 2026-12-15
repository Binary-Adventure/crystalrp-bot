# crystalrp-bot

Slash-командный Discord-бот для RP и community-серверов: экономика с магазином ролей, казино, модерация и автомодерация, уровни, логи, анкеты и тикеты; один процесс, SQLite, без внешних сервисов.

[![tests](https://github.com/Binary-Adventure/crystalrp-bot/actions/workflows/tests.yml/badge.svg)](https://github.com/Binary-Adventure/crystalrp-bot/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-3da639)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)](pyproject.toml)

[English](README.md) · Русский

![Бот CrystalRP в Discord: баланс, таблица лидеров и завершённая партия в блэкджек](docs/screenshot.png)

## Зачем это

Я вёл префиксного бота на RP-сервере по GTA и переписал его в этого: slash-команды, деньги в SQLite с атомарными переводами, настройки сервера в базе вместо вшитых id. Старой версии больше нет; это та, которую я отдал бы другому серверу.

## Статус

Работает: 67 slash-команд в 12 когах — экономика, магазин ролей с выдачей роли, казино, модерация с каналом модерации, автомодерация (флуд, упоминания, капс, инвайты, ссылки, запрещённые слова, необязательный мут), уровни с ролями за уровень, приветствия/прощания/автороль/самороли, опросы, розыгрыши, предложения, инвайт-трекер, анкеты и формы предложений (модальное окно, кнопки рассмотрения, уведомление в личку), тикеты приватными ветками, журнал действий, `/setup` и `/help` по страницам.

Проверено живым запуском на тестовом сервере: пинг, баланс, daily и work, блэкджек с кнопками (ставка списана, выигрыш верный), голосование в опросе, создание/публикация/модалка/рассмотрение анкеты, форма предложения и её принятие, открытие и закрытие тикета кнопкой, добавление/список/покупка в магазине с выдачей роли, rank, страницы `/help`, вход и завершение розыгрыша, карточка предложения.

Не проверено вживую: срабатывание автомодерации на реальном не-админе (покрыто тестом с фейковым сообщением), инвайт-трекер (нужен второй аккаунт), подкоманды `/setup` через интерфейс (каналы выставлялись через базу), самороли, автороль и роли за уровень (на тестовом сервере все роли стояли ниже роли бота).

Не сделано: музыка и голосовые функции. В работе ничего нет.

`python -m pytest -q` — 46 тестов, `ruff check .` чист; CI гоняет оба на push и pull request. Тесты покрывают арифметику игр, кривую уровней, разбор длительности, фильтры автомодерации (границы слов, обход повторами букв, доля капса, окно флуда), разбор анкет и работу с деньгами (уход в минус, переводы, гонка одновременных списаний, потолок баланса); Discord-слой (эмбеды, кнопки, права) проверяется загрузкой всех когов и тестами не покрыт.

## Быстрый старт

Python 3.11+ и пакеты из `requirements.txt` (`discord.py==2.7.1`, `python-dotenv`); сеть до Discord; токен бота из Developer Portal; внешних сервисов нет, SQLite входит в Python.

```bash
git clone https://github.com/Binary-Adventure/crystalrp-bot
cd crystalrp-bot
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # Windows: copy .env.example .env
# вставь DISCORD_TOKEN из https://discord.com/developers/applications -> Bot
# там же Bot -> Privileged Gateway Intents включи SERVER MEMBERS INTENT и MESSAGE CONTENT INTENT, иначе бот не запустится
python main.py
```

Бот — сервис, он не завершается: после строки `logged in as ...` продолжает слушать Discord. Останавливается по `Ctrl+C`.

Приглашение: Developer Portal → OAuth2 → URL Generator, scopes `bot` и `applications.commands`. Для первого запуска проще `Administrator`; реально нужные права: `Manage Server` (setup, инвайты), `Manage Roles` (магазин, самороли, автороль, роли за уровень, принятые анкеты), `Kick Members`, `Ban Members`, `Moderate Members`, `Manage Messages`, `Manage Channels`, `Manage Threads`, `Create Private Threads`, `Read Message History`, `Send Messages` и `Embed Links`. Если роль бота ниже роли участника или целевой роли, команда отвечает отказом, а не падает.

Команды появляются после первой синхронизации. Глобальная может занять до часа; впиши id тестового сервера в `DEV_GUILD_ID`, и `main.py` синхронизирует команды туда сразу.

Настройка сервера: `/setup welcome`, `/setup goodbye`, `/setup autorole`, `/setup logs`, `/setup modlog`, `/setup suggestions`; что записалось — `/setup show`.

## Команды

Названия команд английские; ответы и описания команд русские.

- Экономика — `/balance`, `/daily`, `/work`, `/pay`, `/top` и магазин ролей `/shop`, `/shop-add`, `/shop-remove`, `/buy`: купленная роль выдаётся сразу, при ошибке выдачи цена возвращается.
- Казино — `/coinflip`, `/dice`, `/slots`, `/roulette`, `/blackjack`. Ставка проверяется по `CASINO_MIN_BET`/`CASINO_MAX_BET` и списывается до игры, выигрыш зачисляется после; `/blackjack` раздаёт по две карты, кнопки «Взять» и «Хватит», дилер добирает до 17, блэкджек платит 2.5x, победа — 2x, ничья возвращает ставку, 120 секунд без нажатий возвращают ставку. Генератор — `random` из Python, не криптографический: это игра на виртуальные монеты, не гэмблинг.
- Модерация — `/kick`, `/ban`, `/unban`, `/timeout` (`30s`, `10m`, `2h`, `3d`), `/untimeout`, `/warn`, `/warnings`, `/clear`, `/slowmode`, `/lock`, `/unlock`, каждое действие дублируется в канал модерации.
- Автомодерация — флуд, массовые упоминания, капс, инвайты, ссылки, запрещённые слова и повторы (`/automod status|toggle|set|block`, `/word add|remove|list`): удаляет сообщение, пишет нарушение в `automod_hits`, по желанию мутит на 10 минут после N нарушений за час. Участники с Manage Messages и боты не фильтруются.
- Уровни — 5–15 опыта за сообщение с паузой 60 секунд, `/rank`, `/levels`, `/level-role`, `/level-role-remove`.
- Сообщество — приветствие и прощание с `{user}`, `{server}` и `{count}`, автороль при входе, кнопки саморолей `/selfrole`, опросы `/poll` (2–5 вариантов), розыгрыши `/giveaway`, предложения `/suggest` с кнопками голосов и `/suggestion accept|deny`.
- Инвайты — каждый вход по инвайт-ссылке сопоставляется с использованной ссылкой: `/invites`, `/invites-top`, `/invites-refresh` и кто кого позвал в канале логов. Читает список инвайтов сервера, поэтому нужно право Manage Server; vanity-ссылки и приглашения «позвать друга» из клиента не учитываются.
- Анкеты — `/form create` собирает анкету из 1–5 вопросов, `/form panel` публикует одну кнопку, ответы открываются в модальном окне и приходят в канал рассмотрения формы с кнопками «Принять»/«Отклонить», автору приходит итог в личные сообщения; принятие формы вида «анкета» выдаёт её роль, вид «предложение» роль не выдаёт. `/form list`, `/form pending`, `/form delete`.
- Тикеты — `/ticket` открывает приватную ветку (один открытый тикет на участника), одна кнопка закрывает и архивирует её; нужны Create Private Threads и Manage Threads в этом канале.
- Логи — вход и выход, правка и удаление сообщений, массовое удаление, голос, смена ролей и ника.
- Сервис — `/help` (по страницам), `/userinfo`, `/serverinfo`, `/ping`, `/setup welcome|goodbye|autorole|logs|modlog|suggestions|show`.

## Как устроено

Один процесс, одна база SQLite с WAL. Все запросы уходят в пул потоков через `bot/db.py`, запись сериализована мьютексом. Деньги двигаются только через `take`, `add` и `transfer`: списание — один `UPDATE ... WHERE balance >= ?`, поэтому две одновременные команды не уводят баланс в минус, перевод списывает и зачисляет в одной транзакции, потолок баланса — 10^12, и каждое движение пишется в `wallet_log`.

Игры лежат в `bot/games.py` и не знают про Discord: генератор передаётся снаружи, поэтому блэкджек проверяется фиксированной колодой. Кнопки опросов, розыгрышей, предложений, анкет, тикетов и саморолей маршрутизируются по `custom_id` в `on_interaction`, поэтому работают после рестарта, пока жива база. Ошибка любой команды проходит через один `on_app_command_error` и отвечает эфемерно, а не умирает в консоли. Одного процесса и одной базы SQLite хватает на один-два сервера, не на тысячи.

## Настройка и схема

<details>
<summary>Настройка</summary>

- `DISCORD_TOKEN` — токен бота, обязателен.
- `DEV_GUILD_ID` — id тестового сервера для мгновенной синхронизации; пусто — глобальная.
- `DB_PATH` — файл SQLite, по умолчанию `data/bot.db`.
- `PROXY_URL` — HTTP-прокси для Discord, например `http://127.0.0.1:10809`, если прямое подключение блокируется.
- `CURRENCY` — название валюты в текстах; по умолчанию `монеты`.
- `CASINO_MIN_BET`, `CASINO_MAX_BET` — лимиты ставки, по умолчанию 10 и 10000.
- `LOG_LEVEL` — по умолчанию `INFO`.

</details>

<details>
<summary>Команды по когам</summary>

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
- `logs` — только слушатели

</details>

<details>
<summary>Схема</summary>

Таблицы: `guilds`, `users`, `shop`, `warnings`, `wallet_log`, `level_roles`, `giveaways`, `giveaway_entries`, `polls`, `poll_votes`, `suggestions`, `suggestion_votes`, `tickets`, `automod`, `automod_words`, `automod_hits`, `invites`, `invite_uses`, `forms`, `applications`.

Схема создаётся при старте и мигрирует аддитивно: база от старой сборки получает новые колонки на месте (например `forms.kind`), данные остаются.

</details>

## Известные ограничения

- Когда запрещённое слово написано с пробелами или похожими символами, оно проходит фильтр, а картинки, рейды и спам в личке доходят до сервера незамеченными, потому что читается только текст сообщений. Обходной путь: канал модерации и необязательный мут. <!-- bot/automod.py: contains_banned_word -->
- Если у автора заявки закрыты личные сообщения, уведомление о решении молча теряется и автор решения не узнаёт; в канале рассмотрения решение остаётся. Обходного пути нет. <!-- bot/cogs/applications.py: Applications.review -->

## Лицензия

MIT, см. [`LICENSE`](LICENSE).
