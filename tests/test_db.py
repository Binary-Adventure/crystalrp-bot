import asyncio

import pytest

from bot.db import MAX_BALANCE, Database

GUILD = 1
USER = 2
OTHER = 3


def run(coro):
    return asyncio.run(coro)


@pytest.fixture()
def db(tmp_path):
    database = Database(tmp_path / "test.db")
    run(database.connect())
    yield database
    run(database.close())


def test_balance_starts_at_zero_and_user_is_created_once(db):
    assert run(db.balance(GUILD, USER)) == 0
    assert run(db.balance(GUILD, USER)) == 0
    rows = run(db.fetchall("SELECT * FROM users WHERE guild_id = ? AND user_id = ?", (GUILD, USER)))
    assert len(rows) == 1


def test_take_refuses_when_funds_are_short(db):
    run(db.add(GUILD, USER, 100, "test"))
    assert run(db.take(GUILD, USER, 150, "test")) is False
    assert run(db.balance(GUILD, USER)) == 100
    assert run(db.take(GUILD, USER, 100, "test")) is True
    assert run(db.balance(GUILD, USER)) == 0


def test_take_rejects_non_positive_amounts(db):
    with pytest.raises(ValueError):
        run(db.take(GUILD, USER, 0, "test"))
    with pytest.raises(ValueError):
        run(db.add(GUILD, USER, -5, "test"))


def test_balance_is_capped(db):
    run(db.add(GUILD, USER, MAX_BALANCE, "test"))
    run(db.add(GUILD, USER, MAX_BALANCE, "test"))
    assert run(db.balance(GUILD, USER)) == MAX_BALANCE


def test_transfer_is_atomic(db):
    run(db.add(GUILD, USER, 500, "test"))
    assert run(db.transfer(GUILD, USER, OTHER, 200)) is True
    assert run(db.balance(GUILD, USER)) == 300
    assert run(db.balance(GUILD, OTHER)) == 200
    assert run(db.transfer(GUILD, USER, OTHER, 1000)) is False
    assert run(db.balance(GUILD, USER)) == 300
    assert run(db.balance(GUILD, OTHER)) == 200


def test_transfer_to_self_is_refused(db):
    run(db.add(GUILD, USER, 500, "test"))
    assert run(db.transfer(GUILD, USER, USER, 100)) is False
    assert run(db.balance(GUILD, USER)) == 500


def test_forms_default_to_an_application(db):
    run(db.insert(
        "INSERT INTO forms (guild_id, name, description, questions, created_at) VALUES (?, ?, ?, ?, ?)",
        (GUILD, "cop", "", '["why"]', 0),
    ))
    row = run(db.fetchone("SELECT kind FROM forms WHERE guild_id = ? AND name = ?", (GUILD, "cop")))
    assert row["kind"] == "application"


def test_concurrent_takes_cannot_overdraw(db):
    run(db.add(GUILD, USER, 500, "test"))

    async def race():
        return await asyncio.gather(*(db.take(GUILD, USER, 100, "race") for _ in range(10)))

    results = asyncio.run(race())
    assert sum(results) == 5
    assert run(db.balance(GUILD, USER)) == 0
