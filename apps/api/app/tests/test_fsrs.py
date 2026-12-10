"""Unit tests for FSRS -> RPG Shield HP mapping (spec Phase 1 acceptance)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fsrs import Card, Rating

from app.adaptive.bkt import Observation
from app.adaptive.fsrs_engine import (
    ShieldState,
    new_card,
    rate_interaction,
    read_shield,
    retrievability,
    review,
    serialize_card,
    deserialize_card,
    shield_hp,
    shield_state_for,
)

NOW = datetime(2027, 1, 20, 12, 0, tzinfo=timezone.utc)


class TestRatingMapping:
    def test_wrong_maps_to_again(self):
        assert rate_interaction(Observation(is_correct=False)) == Rating.Again

    def test_many_hints_maps_to_hard(self):
        obs = Observation(is_correct=True, response_time_ms=20000)
        assert rate_interaction(obs, hint_level_used=2, expected_time_ms=30000) == Rating.Hard

    def test_very_slow_maps_to_hard(self):
        obs = Observation(is_correct=True, response_time_ms=90000)
        assert rate_interaction(obs, hint_level_used=0, expected_time_ms=30000) == Rating.Hard

    def test_fast_clean_maps_to_easy(self):
        obs = Observation(is_correct=True, response_time_ms=10000)
        assert rate_interaction(obs, hint_level_used=0, expected_time_ms=30000) == Rating.Easy

    def test_fast_but_tapped_translate_is_good_not_easy(self):
        obs = Observation(is_correct=True, response_time_ms=10000, translate_tap_count=2)
        assert rate_interaction(obs, hint_level_used=0, expected_time_ms=30000) == Rating.Good

    def test_normal_clean_correct_maps_to_good(self):
        obs = Observation(is_correct=True, response_time_ms=25000)
        assert rate_interaction(obs, hint_level_used=0, expected_time_ms=30000) == Rating.Good


class TestShieldHP:
    def test_immediately_after_review_is_full(self):
        card, _ = review(new_card(), Rating.Good, now=NOW)
        assert shield_hp(card, NOW) == 100

    def test_decay_over_five_days(self):
        """The '+5 Days Sim' demo: HP must visibly drop."""
        card, _ = review(new_card(), Rating.Good, now=NOW)
        later = NOW + timedelta(days=5)
        assert shield_hp(card, later) < shield_hp(card, NOW)

    def test_hp_within_bounds(self):
        card, _ = review(new_card(), Rating.Hard, now=NOW)
        hp = shield_hp(card, NOW + timedelta(days=20))
        assert 0 <= hp <= 100

    def test_retrievability_bounds(self):
        card, _ = review(new_card(), Rating.Good, now=NOW)
        r = retrievability(card, NOW + timedelta(days=3))
        assert 0.0 <= r <= 1.0


class TestShieldBands:
    def test_mastered_band(self):
        assert shield_state_for(94) == ShieldState.MASTERED
        assert shield_state_for(80) == ShieldState.MASTERED

    def test_decaying_band(self):
        assert shield_state_for(79) == ShieldState.DECAYING
        assert shield_state_for(50) == ShieldState.DECAYING

    def test_critical_band(self):
        assert shield_state_for(49) == ShieldState.CRITICAL_DECAY
        assert shield_state_for(0) == ShieldState.CRITICAL_DECAY

    def test_reading_combines_hp_and_state(self):
        card, _ = review(new_card(), Rating.Good, now=NOW)
        reading = read_shield(card, NOW)
        assert reading.hp == 100
        assert reading.state == ShieldState.MASTERED


class TestSerialization:
    def test_roundtrip_preserves_state(self):
        card, _ = review(new_card(), Rating.Good, now=NOW)
        state = serialize_card(card)
        restored = deserialize_card(state)
        assert shield_hp(restored, NOW) == shield_hp(card, NOW)
        assert restored.card_id == card.card_id

    def test_restore_then_decay_matches(self):
        card, _ = review(new_card(), Rating.Again, now=NOW)
        restored = deserialize_card(serialize_card(card))
        later = NOW + timedelta(days=2)
        assert shield_hp(restored, later) == shield_hp(card, later)
