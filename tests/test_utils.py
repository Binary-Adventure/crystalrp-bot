from bot.utils import money, parse_duration


def test_money_uses_thin_spaces():
    assert money(1234567, "монеты") == "1\u202f234\u202f567 монеты"


def test_parse_duration_units():
    assert parse_duration("30s") == 30
    assert parse_duration("10m") == 600
    assert parse_duration("1h30m") == 5400
    assert parse_duration("2d") == 172800
    assert parse_duration("2ч") == 7200


def test_parse_duration_rejects_garbage():
    assert parse_duration("soon") is None
    assert parse_duration("") is None
    assert parse_duration("0m") is None
