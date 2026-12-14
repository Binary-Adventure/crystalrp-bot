"""SQLite storage: one connection, every call runs on a worker thread.

All money movement goes through take/add/transfer, where the balance check and
the update are a single statement, so a negative or duplicated balance is not
possible even with two commands racing.
"""

from __future__ import annotations

import asyncio
import sqlite3
import threading
import time
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Any

# 10^12 is already absurd for a game economy; the cap keeps balances inside SQLite INTEGER.
MAX_BALANCE = 10**12

SCHEMA = """
CREATE TABLE IF NOT EXISTS guilds (
    guild_id INTEGER PRIMARY KEY,
    welcome_channel INTEGER,
    welcome_text TEXT,
    goodbye_channel INTEGER,
    goodbye_text TEXT,
    autorole_id INTEGER,
    log_channel INTEGER,
    modlog_channel INTEGER,
    suggestion_channel INTEGER,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    balance INTEGER NOT NULL DEFAULT 0,
    xp INTEGER NOT NULL DEFAULT 0,
    level INTEGER NOT NULL DEFAULT 0,
    daily_at INTEGER NOT NULL DEFAULT 0,
    work_at INTEGER NOT NULL DEFAULT 0,
    last_xp_at INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, user_id)
);
CREATE INDEX IF NOT EXISTS users_top ON users (guild_id, balance DESC);

CREATE TABLE IF NOT EXISTS shop (
    guild_id INTEGER NOT NULL,
    role_id INTEGER NOT NULL,
    price INTEGER NOT NULL,
    PRIMARY KEY (guild_id, role_id)
);

CREATE TABLE IF NOT EXISTS warnings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    mod_id INTEGER NOT NULL,
    reason TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS warnings_user ON warnings (guild_id, user_id);

CREATE TABLE IF NOT EXISTS wallet_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    delta INTEGER NOT NULL,
    reason TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS wallet_log_user ON wallet_log (guild_id, user_id);

CREATE TABLE IF NOT EXISTS level_roles (
    guild_id INTEGER NOT NULL,
    level INTEGER NOT NULL,
    role_id INTEGER NOT NULL,
    PRIMARY KEY (guild_id, level)
);

CREATE TABLE IF NOT EXISTS giveaways (
    message_id INTEGER PRIMARY KEY,
    guild_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    prize TEXT NOT NULL,
    winners INTEGER NOT NULL,
    ends_at INTEGER NOT NULL,
    host_id INTEGER NOT NULL,
    ended INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS giveaway_entries (
    message_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    PRIMARY KEY (message_id, user_id)
);

CREATE TABLE IF NOT EXISTS polls (
    message_id INTEGER PRIMARY KEY,
    guild_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    question TEXT NOT NULL,
    options TEXT NOT NULL,
    multiple INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS poll_votes (
    message_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    option_index INTEGER NOT NULL,
    PRIMARY KEY (message_id, user_id, option_index)
);

CREATE TABLE IF NOT EXISTS suggestions (
    message_id INTEGER PRIMARY KEY,
    guild_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    author_id INTEGER NOT NULL,
    text TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS suggestion_votes (
    message_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    value INTEGER NOT NULL,
    PRIMARY KEY (message_id, user_id)
);

CREATE TABLE IF NOT EXISTS tickets (
    channel_id INTEGER PRIMARY KEY,
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    opened_at INTEGER NOT NULL,
    closed_at INTEGER
);

CREATE TABLE IF NOT EXISTS automod (
    guild_id INTEGER PRIMARY KEY,
    enabled INTEGER NOT NULL DEFAULT 1,
    spam_limit INTEGER NOT NULL DEFAULT 5,
    spam_window INTEGER NOT NULL DEFAULT 5,
    mention_limit INTEGER NOT NULL DEFAULT 5,
    caps_min_length INTEGER NOT NULL DEFAULT 12,
    caps_percent INTEGER NOT NULL DEFAULT 70,
    block_invites INTEGER NOT NULL DEFAULT 1,
    block_links INTEGER NOT NULL DEFAULT 0,
    timeout_after INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS automod_words (
    guild_id INTEGER NOT NULL,
    word TEXT NOT NULL,
    PRIMARY KEY (guild_id, word)
);

CREATE TABLE IF NOT EXISTS automod_hits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    kind TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS automod_hits_user ON automod_hits (guild_id, user_id, created_at);

CREATE TABLE IF NOT EXISTS invites (
    guild_id INTEGER NOT NULL,
    code TEXT NOT NULL,
    inviter_id INTEGER NOT NULL,
    uses INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (guild_id, code)
);

CREATE TABLE IF NOT EXISTS invite_uses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    inviter_id INTEGER NOT NULL,
    invited_id INTEGER NOT NULL,
    code TEXT,
    created_at INTEGER NOT NULL,
    left_at INTEGER
);
CREATE INDEX IF NOT EXISTS invite_uses_inviter ON invite_uses (guild_id, inviter_id);

CREATE TABLE IF NOT EXISTS forms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    questions TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'application',
    role_id INTEGER,
    review_channel INTEGER,
    created_at INTEGER NOT NULL,
    UNIQUE (guild_id, name)
);

CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id INTEGER NOT NULL,
    form_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    answers TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    review_message INTEGER,
    reviewer_id INTEGER,
    created_at INTEGER NOT NULL,
    reviewed_at INTEGER
);
"""


class Database:
    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        self._conn: sqlite3.Connection | None = None
        self._lock = threading.Lock()

    async def connect(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = await asyncio.to_thread(self._connect)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(SCHEMA)
        self._migrate(conn)
        conn.commit()
        return conn

    @staticmethod
    def _migrate(conn: sqlite3.Connection) -> None:
        """Additive changes for databases created by an older build."""
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(forms)")}
        if "kind" not in columns:
            conn.execute("ALTER TABLE forms ADD COLUMN kind TEXT NOT NULL DEFAULT 'application'")

    async def close(self) -> None:
        if self._conn is not None:
            conn, self._conn = self._conn, None
            await asyncio.to_thread(conn.close)

    def _call(self, fn: Callable[[sqlite3.Connection], Any]) -> Any:
        if self._conn is None:
            raise RuntimeError("database is not connected")
        with self._lock:
            result = fn(self._conn)
            self._conn.commit()
            return result

    async def execute(self, sql: str, params: Sequence[Any] = ()) -> int:
        return await asyncio.to_thread(self._call, lambda c: c.execute(sql, params).rowcount)

    async def executemany(self, sql: str, rows: Iterable[Sequence[Any]]) -> None:
        await asyncio.to_thread(self._call, lambda c: c.executemany(sql, list(rows)))

    async def fetchone(self, sql: str, params: Sequence[Any] = ()) -> sqlite3.Row | None:
        return await asyncio.to_thread(self._call, lambda c: c.execute(sql, params).fetchone())

    async def fetchall(self, sql: str, params: Sequence[Any] = ()) -> list[sqlite3.Row]:
        return await asyncio.to_thread(self._call, lambda c: c.execute(sql, params).fetchall())

    async def insert(self, sql: str, params: Sequence[Any] = ()) -> int:
        """Run an INSERT and return the new rowid."""
        return await asyncio.to_thread(self._call, lambda c: c.execute(sql, params).lastrowid)

    # ---------- guilds and users ----------

    async def ensure_guild(self, guild_id: int) -> sqlite3.Row:
        await self.execute(
            "INSERT INTO guilds (guild_id, created_at) VALUES (?, ?) ON CONFLICT (guild_id) DO NOTHING",
            (guild_id, int(time.time())),
        )
        row = await self.fetchone("SELECT * FROM guilds WHERE guild_id = ?", (guild_id,))
        assert row is not None
        return row

    async def ensure_user(self, guild_id: int, user_id: int) -> None:
        await self.execute(
            "INSERT INTO users (guild_id, user_id) VALUES (?, ?) ON CONFLICT (guild_id, user_id) DO NOTHING",
            (guild_id, user_id),
        )

    # ---------- money ----------

    async def balance(self, guild_id: int, user_id: int) -> int:
        await self.ensure_user(guild_id, user_id)
        row = await self.fetchone(
            "SELECT balance FROM users WHERE guild_id = ? AND user_id = ?", (guild_id, user_id)
        )
        return int(row["balance"]) if row else 0

    def _take(self, guild_id: int, user_id: int, amount: int, reason: str) -> bool:
        def run(conn: sqlite3.Connection) -> bool:
            cur = conn.execute(
                "UPDATE users SET balance = balance - ? "
                "WHERE guild_id = ? AND user_id = ? AND balance >= ?",
                (amount, guild_id, user_id, amount),
            )
            if cur.rowcount != 1:
                return False
            conn.execute(
                "INSERT INTO wallet_log (guild_id, user_id, delta, reason, created_at) VALUES (?, ?, ?, ?, ?)",
                (guild_id, user_id, -amount, reason, int(time.time())),
            )
            return True

        return self._call(run)

    def _add(self, guild_id: int, user_id: int, amount: int, reason: str) -> None:
        def run(conn: sqlite3.Connection) -> None:
            conn.execute(
                "UPDATE users SET balance = MIN(balance + ?, ?) WHERE guild_id = ? AND user_id = ?",
                (amount, MAX_BALANCE, guild_id, user_id),
            )
            conn.execute(
                "INSERT INTO wallet_log (guild_id, user_id, delta, reason, created_at) VALUES (?, ?, ?, ?, ?)",
                (guild_id, user_id, amount, reason, int(time.time())),
            )

        self._call(run)

    def _transfer(self, guild_id: int, source: int, target: int, amount: int) -> bool:
        def run(conn: sqlite3.Connection) -> bool:
            cur = conn.execute(
                "UPDATE users SET balance = balance - ? "
                "WHERE guild_id = ? AND user_id = ? AND balance >= ?",
                (amount, guild_id, source, amount),
            )
            if cur.rowcount != 1:
                return False
            conn.execute(
                "UPDATE users SET balance = MIN(balance + ?, ?) WHERE guild_id = ? AND user_id = ?",
                (amount, MAX_BALANCE, guild_id, target),
            )
            now = int(time.time())
            conn.executemany(
                "INSERT INTO wallet_log (guild_id, user_id, delta, reason, created_at) VALUES (?, ?, ?, ?, ?)",
                [
                    (guild_id, source, -amount, "transfer:out", now),
                    (guild_id, target, amount, "transfer:in", now),
                ],
            )
            return True

        return self._call(run)

    async def take(self, guild_id: int, user_id: int, amount: int, reason: str) -> bool:
        """Withdraw amount if the balance covers it. False when it does not."""
        if amount <= 0 or amount > MAX_BALANCE:
            raise ValueError("amount must be a positive integer")
        await self.ensure_user(guild_id, user_id)
        return await asyncio.to_thread(self._take, guild_id, user_id, amount, reason)

    async def add(self, guild_id: int, user_id: int, amount: int, reason: str) -> None:
        if amount <= 0 or amount > MAX_BALANCE:
            raise ValueError("amount must be a positive integer")
        await self.ensure_user(guild_id, user_id)
        await asyncio.to_thread(self._add, guild_id, user_id, amount, reason)

    async def transfer(self, guild_id: int, source: int, target: int, amount: int) -> bool:
        """Move amount between two balances in one transaction. False when funds are short."""
        if amount <= 0 or amount > MAX_BALANCE:
            raise ValueError("amount must be a positive integer")
        if source == target:
            return False
        await self.ensure_user(guild_id, source)
        await self.ensure_user(guild_id, target)
        return await asyncio.to_thread(self._transfer, guild_id, source, target, amount)
