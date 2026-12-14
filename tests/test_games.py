import random

import pytest

from bot import games
from bot.games import Blackjack


class FixedRandom(random.Random):
    """random.Random with the answers queued in advance."""

    def __init__(self, *values):
        super().__init__(0)
        self._values = list(values)

    def choice(self, seq):
        return self._values.pop(0)

    def randint(self, a, b):
        return self._values.pop(0)


def test_coinflip_win_and_lose():
    assert games.coinflip("орёл", FixedRandom("орёл")).multiplier == 2.0
    assert games.coinflip("орёл", FixedRandom("решка")).multiplier == 0.0


def test_dice_hit_pays_five():
    assert games.dice(4, FixedRandom(4)).multiplier == 5.0
    assert games.dice(4, FixedRandom(6)).multiplier == 0.0


def test_slots_three_sevens_and_pair():
    outcome = games.slots(FixedRandom("7️⃣", "7️⃣", "7️⃣"))
    assert outcome.multiplier == games.SLOT_TRIPLE_SEVEN
    assert games.slots(FixedRandom("🍒", "🍒", "🔔")).multiplier == games.SLOT_PAIR
    assert games.slots(FixedRandom("🍒", "🍋", "🔔")).multiplier == 0.0


def test_roulette_colors_and_number():
    assert games.roulette("red", FixedRandom(32)).multiplier == 2.0
    assert games.roulette("black", FixedRandom(32)).multiplier == 0.0
    assert games.roulette("green", FixedRandom(0)).multiplier == 14.0
    assert games.roulette("0", FixedRandom(0)).multiplier == 36.0
    assert games.roulette("even", FixedRandom(0)).multiplier == 0.0


def test_roulette_even_odd():
    assert games.roulette("even", FixedRandom(4)).multiplier == 2.0
    assert games.roulette("odd", FixedRandom(4)).multiplier == 0.0
    assert games.roulette("odd", FixedRandom(3)).multiplier == 2.0


def deck(*cards):
    """Cards are dealt from the end, so the first listed card is dealt first."""
    return [(rank, "♠") for rank in reversed(cards)]


def test_blackjack_natural():
    game = Blackjack(FixedRandom())
    game._deck = deck("A", "K", "9", "7")
    game.start()
    assert game.player_blackjack
    assert game.finished
    assert game.outcome() == "blackjack"
    assert game.multiplier() == 2.5


def test_blackjack_bust_loses():
    game = Blackjack(FixedRandom())
    game._deck = deck("10", "6", "9", "7", "K")
    game.start()
    assert not game.hit()
    assert game.outcome() == "lose"


def test_blackjack_dealer_bust_wins():
    game = Blackjack(FixedRandom())
    game._deck = deck("10", "9", "6", "K", "7", "10")
    game.start()
    game.stand()
    assert game.dealer_value > 21
    assert game.outcome() == "win"


def test_blackjack_push():
    game = Blackjack(FixedRandom())
    game._deck = deck("10", "9", "9", "10")
    game.start()
    game.stand()
    assert game.player_value == game.dealer_value == 19
    assert game.outcome() == "push"
    assert game.multiplier() == 1.0


def test_blackjack_value_counts_aces():
    assert Blackjack.value([("A", "♠"), ("K", "♥")]) == 21
    assert Blackjack.value([("A", "♠"), ("A", "♥"), ("9", "♦")]) == 21


def test_blackjack_outcome_requires_finished_round():
    game = Blackjack(FixedRandom())
    game._deck = deck("10", "9", "8", "7")
    game.start()
    with pytest.raises(RuntimeError):
        game.outcome()
