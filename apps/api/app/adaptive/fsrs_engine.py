"""FSRS spaced repetition mapped to the RPG "Shield HP" — spec §6.3.

Uses the official ``fsrs`` Python package (Free Spaced Repetition Scheduler).

  shield_hp = round(retrievability(now) * 100)
    80..100 -> emerald intact shield   (MASTERED)
    50..79  -> amber cracked shield    (DECAYING — 60s Shield Repair Raid)
    <  50   -> red fractured shield    (CRITICAL_DECAY)
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum

from fsrs import Card, Rating, Scheduler

from app.adaptive.bkt import Observation

SLOW_FACTOR = 2.0   # response > 2x expected -> "very slow" -> Hard
FAST_FACTOR = 0.6   # response <= 0.6x expected -> "fast" -> candidate Easy


class ShieldState(StrEnum):
    MASTERED = "MASTERED"          # emerald
    DECAYING = "DECAYING"          # amber — repair raid suggested
    CRITICAL_DECAY = "CRITICAL_DECAY"  # red — priority raid


def _now(now: datetime | None = None) -> datetime:
    if now is None:
        return datetime.now(timezone.utc)
    if now.tzinfo is None:
        return now.replace(tzinfo=timezone.utc)
    return now


def rate_interaction(
    observation: Observation,
    hint_level_used: int = 0,
    expected_time_ms: int | None = None,
) -> Rating:
    """Map a graded telemetry event to an FSRS rating (spec §6.3).

    Wrong                      -> Again(1)
    Correct + hints >= 2/slow  -> Hard (2)
    Correct fast, 0 hints/taps -> Easy (4)
    Correct otherwise          -> Good (3)
    """
    if not observation.is_correct:
        return Rating.Again

    very_slow = (
        expected_time_ms is not None
        and expected_time_ms > 0
        and observation.response_time_ms is not None
        and observation.response_time_ms > SLOW_FACTOR * expected_time_ms
    )
    if hint_level_used >= 2 or very_slow:
        return Rating.Hard

    fast = (
        expected_time_ms is not None
        and expected_time_ms > 0
        and observation.response_time_ms is not None
        and observation.response_time_ms <= FAST_FACTOR * expected_time_ms
    )
    if fast and hint_level_used == 0 and observation.translate_tap_count == 0:
        return Rating.Easy

    return Rating.Good


def new_card() -> Card:
    return Card()


def review(
    card: Card,
    rating: Rating,
    now: datetime | None = None,
) -> tuple[Card, object]:
    """Apply one review and return (new_card, review_log)."""
    scheduler = Scheduler()
    return scheduler.review_card(card, rating, review_datetime=_now(now))


def retrievability(card: Card, now: datetime | None = None) -> float:
    """Probability the memory is currently recallable, in [0, 1]."""
    scheduler = Scheduler()
    return scheduler.get_card_retrievability(card, current_datetime=_now(now))


def shield_hp(card: Card, now: datetime | None = None) -> int:
    """Visual RPG Shield HP (0..100) derived from FSRS retrievability."""
    return int(round(retrievability(card, now) * 100))


def shield_state_for(hp: int) -> ShieldState:
    if hp >= 80:
        return ShieldState.MASTERED
    if hp >= 50:
        return ShieldState.DECAYING
    return ShieldState.CRITICAL_DECAY


def serialize_card(card: Card) -> dict:
    """Persist FSRS card state into learner_node_states.fsrs_state (JSONB)."""
    return card.to_dict()


def deserialize_card(state: dict) -> Card:
    return Card.from_dict(state)


@dataclass(frozen=True)
class ShieldReading:
    hp: int
    state: ShieldState
    retrievability: float


def read_shield(card: Card, now: datetime | None = None) -> ShieldReading:
    hp = shield_hp(card, now)
    return ShieldReading(
        hp=hp, state=shield_state_for(hp), retrievability=retrievability(card, now)
    )
