"""Unit tests for Language-Aware BKT (spec Phase 1 acceptance).

Key invariant: lexical friction DAMPENS the mastery drop caused by wrong
answers — a language barrier must not collapse estimated concept mastery.
"""
from __future__ import annotations

from app.adaptive.bkt import (
    BKTParams,
    Observation,
    effective_guess,
    effective_slip,
    lexical_friction_score,
    mastery_state_for,
    update,
)


class TestLexicalFriction:
    def test_zero_friction(self):
        assert lexical_friction_score(0, 0) == 0.0

    def test_four_translate_taps_saturate(self):
        assert lexical_friction_score(4, 0) == 1.0

    def test_audio_replays_beyond_first_add(self):
        assert abs(lexical_friction_score(0, 2) - 0.15) < 1e-9
        assert lexical_friction_score(0, 1) == 0.0

    def test_capped_at_one(self):
        assert lexical_friction_score(10, 10) == 1.0

    def test_negative_inputs_clamped(self):
        assert lexical_friction_score(-3, -1) == 0.0


class TestSlipDampening:
    def test_base_slip_without_friction(self):
        assert effective_slip(0.10, 0.0) == 0.10

    def test_friction_raises_slip(self):
        assert effective_slip(0.10, 1.0) == 0.40  # 0.10 + 0.30 * 1.0

    def test_slip_capped_at_045(self):
        assert effective_slip(0.40, 1.0) == 0.45

    def test_friction_dampens_mastery_drop(self):
        """THE Phase-1 invariant: wrong + high friction loses LESS mastery
        than wrong + zero friction (language barrier ≠ concept deficit)."""
        params = BKTParams()
        prior = 0.50
        low_friction = update(
            Observation(is_correct=False, translate_tap_count=0),
            prior, params,
        )
        high_friction = update(
            Observation(is_correct=False, translate_tap_count=4),
            prior, params,
        )
        assert high_friction.p_slip_eff > low_friction.p_slip_eff
        assert high_friction.p_after > low_friction.p_after
        assert low_friction.p_after < prior  # still learns, just less harshly
        assert high_friction.lexical_friction == 1.0


class TestFastGuess:
    def test_fast_response_flags_and_boosts_guess(self):
        p_guess, fast = effective_guess(BKTParams(), 2000)
        assert fast is True
        assert p_guess == 0.40  # 0.25 + 0.15

    def test_normal_response(self):
        p_guess, fast = effective_guess(BKTParams(), 5000)
        assert fast is False
        assert p_guess == 0.25

    def test_none_response(self):
        _, fast = effective_guess(BKTParams(), None)
        assert fast is False


class TestUpdate:
    def test_correct_increases_mastery(self):
        res = update(Observation(is_correct=True), 0.5)
        assert res.p_after > 0.5

    def test_wrong_decreases_mastery(self):
        res = update(Observation(is_correct=False), 0.5)
        assert res.p_after < 0.5

    def test_clamped_to_floor_and_ceiling(self):
        res_low = update(Observation(is_correct=False), 0.0)
        assert res_low.p_after >= 0.02
        res_high = update(Observation(is_correct=True), 1.0)
        assert res_high.p_after <= 0.99

    def test_state_transitions(self):
        assert mastery_state_for(0.44).value == "STRUGGLING"
        assert mastery_state_for(0.45).value == "LEARNING"
        assert mastery_state_for(0.79).value == "LEARNING"
        assert mastery_state_for(0.80).value == "MASTERED"

    def test_feynman_voice_guess_base(self):
        params = BKTParams(p_guess_base=0.05)
        res = update(Observation(is_correct=True), 0.5, params)
        assert res.p_guess_eff == 0.05
