"""Pure game logic. No Discord objects, randomness is injected, so every game is testable."""

from __future__ import annotations

import random
from dataclasses import dataclass

COIN_SIDES = ("орёл", "решка")

SLOT_SYMBOLS = ("🍒", "🍋", "🔔", "💎", "7️⃣")
SLOT_TRIPLE_SEVEN = 25.0
SLOT_TRIPLE = 8.0
SLOT_PAIR = 1.5

ROULETTE_RED = frozenset({1, 3, 5, 7, 9, 12, 14, 16, 18, 19, 21, 23, 25, 27, 30, 32, 34, 36})
ROULETTE_CHOICES = ("red", "black", "green", "even", "odd")

SUITS = ("♠", "♥", "♦", "♣")
RANKS = ("2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K", "A")


@dataclass(frozen=True, slots=True)
class Outcome:
    """What happened and how much of the bet comes back (multiplier includes the stake)."""

    text: str
    multiplier: float

    @property
    def won(self) -> bool:
        return self.multiplier > 1.0

    def payout(self, bet: int) -> int:
        return int(bet * self.multiplier)


def coinflip(choice: str, rng: random.Random) -> Outcome:
    side = rng.choice(COIN_SIDES)
    return Outcome(f"Выпало: **{side}**", 2.0 if side == choice else 0.0)


def dice(choice: int, rng: random.Random) -> Outcome:
    roll = rng.randint(1, 6)
    return Outcome(f"Выпало: **{roll}**", 5.0 if roll == choice else 0.0)


def slots(rng: random.Random) -> Outcome:
    reels = [rng.choice(SLOT_SYMBOLS) for _ in range(3)]
    if reels[0] == reels[1] == reels[2]:
        multiplier = SLOT_TRIPLE_SEVEN if reels[0] == SLOT_SYMBOLS[-1] else SLOT_TRIPLE
    elif len(set(reels)) == 2:
        multiplier = SLOT_PAIR
    else:
        multiplier = 0.0
    return Outcome(" | ".join(reels), multiplier)


def roulette(choice: str, rng: random.Random) -> Outcome:
    """choice: red/black/green/even/odd or a number 0-36."""
    number = rng.randint(0, 36)
    color = "зелёное" if number == 0 else ("красное" if number in ROULETTE_RED else "чёрное")

    if choice in ("red", "black"):
        won = number != 0 and ((number in ROULETTE_RED) == (choice == "red"))
        multiplier = 2.0 if won else 0.0
    elif choice == "green":
        multiplier = 14.0 if number == 0 else 0.0
    elif choice in ("even", "odd"):
        won = number != 0 and ((number % 2 == 0) == (choice == "even"))
        multiplier = 2.0 if won else 0.0
    else:
        multiplier = 36.0 if int(choice) == number else 0.0

    return Outcome(f"Выпало: **{number}** ({color})", multiplier)


class Blackjack:
    """One round against the dealer. The dealer stands on any 17."""

    def __init__(self, rng: random.Random) -> None:
        self._rng = rng
        self._deck: list[tuple[str, str]] = [(rank, suit) for suit in SUITS for rank in RANKS]
        rng.shuffle(self._deck)
        self.player: list[tuple[str, str]] = []
        self.dealer: list[tuple[str, str]] = []
        self.finished = False

    @staticmethod
    def value(hand: list[tuple[str, str]]) -> int:
        total = 0
        aces = 0
        for rank, _suit in hand:
            if rank == "A":
                total += 11
                aces += 1
            elif rank in ("J", "Q", "K"):
                total += 10
            else:
                total += int(rank)
        while total > 21 and aces:
            total -= 10
            aces -= 1
        return total

    @staticmethod
    def format_hand(hand: list[tuple[str, str]]) -> str:
        return " ".join(f"`{rank}{suit}`" for rank, suit in hand)

    def start(self) -> None:
        self.player = [self._draw(), self._draw()]
        self.dealer = [self._draw(), self._draw()]
        if self.value(self.player) == 21 or self.value(self.dealer) == 21:
            self.finished = True

    def _draw(self) -> tuple[str, str]:
        if not self._deck:  # six-deck shoe is not needed for one round; reshuffle instead
            self._deck = [(rank, suit) for suit in SUITS for rank in RANKS]
            self._rng.shuffle(self._deck)
        return self._deck.pop()

    @property
    def player_value(self) -> int:
        return self.value(self.player)

    @property
    def dealer_value(self) -> int:
        return self.value(self.dealer)

    @property
    def player_blackjack(self) -> bool:
        return len(self.player) == 2 and self.player_value == 21

    def hit(self) -> bool:
        """Draw one card. Returns False when the player busts."""
        self.player.append(self._draw())
        if self.player_value > 21:
            self.finished = True
            return False
        return True

    def stand(self) -> None:
        while self.dealer_value < 17:
            self.dealer.append(self._draw())
        self.finished = True

    def outcome(self) -> str:
        """blackjack / win / push / lose. Only valid once the round is finished."""
        if not self.finished:
            raise RuntimeError("round is still running")
        player, dealer = self.player_value, self.dealer_value
        if self.player_blackjack and dealer != 21:
            return "blackjack"
        if player > 21:
            return "lose"
        if dealer > 21:
            return "win"
        if player == dealer:
            return "push"
        return "win" if player > dealer else "lose"

    def multiplier(self) -> float:
        return {"blackjack": 2.5, "win": 2.0, "push": 1.0, "lose": 0.0}[self.outcome()]
