from bot import automod

BANNED = ["казино", "плохое слово"]


def test_banned_word_matches_whole_word_only():
    assert automod.contains_banned_word("заходи в казино", BANNED) == "казино"
    assert automod.contains_banned_word("Казино!!!", BANNED) == "казино"
    assert automod.contains_banned_word("казиношка", BANNED) is None


def test_banned_word_survives_letter_repeats():
    assert automod.contains_banned_word("казиииино", BANNED) == "казино"


def test_banned_phrase_needs_both_words():
    assert automod.contains_banned_word("это плохое слово", BANNED) == "плохое слово"
    assert automod.contains_banned_word("плохое настроение", BANNED) is None


def test_invites_and_links():
    assert automod.contains_invite("join discord.gg/abcdef")
    assert automod.contains_invite("https://discord.com/invite/xyz")
    assert not automod.contains_invite("discord.gg is a site")
    assert automod.contains_link("see https://example.com/page")
    assert automod.contains_link("www.example.com")
    assert not automod.contains_link("no links here")


def test_shouting_needs_length_and_ratio():
    assert automod.is_shouting("ПРИВЕТ КАК ДЕЛА ВСЕМ", 12, 70)
    assert not automod.is_shouting("ПРИВЕТ", 12, 70)
    assert not automod.is_shouting("Привет, как дела у всех", 12, 70)


def test_caps_ratio_ignores_digits_and_symbols():
    assert automod.caps_ratio("ABC123") == 1.0
    assert automod.caps_ratio("123") == 0.0
    assert automod.caps_ratio("Abc") == 1 / 3


def test_spam_window():
    timestamps = [100.0, 101.0, 102.0, 103.0, 104.0]
    assert automod.is_spam(timestamps, now=105.0, window=5, limit=5)
    assert not automod.is_spam(timestamps, now=105.0, window=5, limit=6)
    assert not automod.is_spam(timestamps, now=200.0, window=5, limit=5)


def test_repeated_message():
    history = ["ку", "Привет мир"]
    assert automod.is_repeated("привет  МИР", history)
    assert not automod.is_repeated("другое", history)
    assert not automod.is_repeated("", history)


def test_mass_mention_threshold():
    assert automod.is_mass_mention(5, 5)
    assert not automod.is_mass_mention(4, 5)
