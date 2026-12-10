"""Unit tests for the 5 diagnostic rules + closed-loop RPG mutations
(spec Phase 1 acceptance: all 5 diagnosis tags emit correct actions)."""
from __future__ import annotations

from app.adaptive.policy import (
    LearnerAdaptationState,
    TelemetryEvent,
    build_adaptation_log_entry,
    evaluate,
)


def _event(**overrides) -> TelemetryEvent:
    base = dict(
        is_correct=True,
        response_time_ms=20000,
        dwell_time_ms=15000,
        expected_time_ms=30000,
        translate_tap_count=0,
        hint_level_used=0,
        misconception_tag=None,
        modality_shown="TEXT",
        code_mix_native_pct=70,
    )
    base.update(overrides)
    return TelemetryEvent(**base)


def _tags(result):
    return [d.tag for d in result.diagnoses]


def _action_types(result):
    return [a.type for a in result.actions]


class TestRule1PrereqGap:
    def test_two_wrong_with_tags_spawns_side_quest(self):
        history = [
            _event(is_correct=False, misconception_tag="SERIES_CONFUSION"),
            _event(is_correct=False, misconception_tag="SERIES_CONFUSION"),
            _event(is_correct=False, misconception_tag="SERIES_CONFUSION"),
        ]
        result = evaluate(history)
        assert "PREREQ_GAP" in _tags(result)
        assert "SPAWN_SIDE_QUEST" in _action_types(result)
        spawn = next(a for a in result.actions if a.type == "SPAWN_SIDE_QUEST")
        assert spawn.diff["misconception_tag"] == "SERIES_CONFUSION"
        assert spawn.diff["edge_type"] == "REMEDIAL_INJECT"

    def test_repeated_misconception_after_hint_triggers(self):
        history = [
            _event(is_correct=False, misconception_tag="FORGOT_RECIPROCAL"),
            _event(is_correct=False, misconception_tag="FORGOT_RECIPROCAL",
                   hint_level_used=1),
        ]
        result = evaluate(history)
        assert "PREREQ_GAP" in _tags(result)

    def test_single_plain_wrong_does_not_trigger(self):
        result = evaluate([_event(is_correct=False)])
        assert "PREREQ_GAP" not in _tags(result)


class TestRule2LexicalFriction:
    def test_two_taps_shift_code_mix_and_vocab_loot(self):
        history = [
            _event(translate_tap_count=2,
                   translated_terms=("equivalent resistance", "reciprocal")),
        ]
        result = evaluate(history)
        assert "LEXICAL_FRICTION" in _tags(result)
        assert "SHIFT_CODE_MIX" in _action_types(result)
        assert "ADD_VOCAB_LOOT" in _action_types(result)
        shift = next(a for a in result.actions if a.type == "SHIFT_CODE_MIX")
        assert shift.diff["from_pct"] == 70
        assert shift.diff["to_pct"] == 85  # 70 + 20 capped at CODE_MIX_CAP=85
        assert result.new_state.code_mix_native_pct == 85

    def test_code_mix_capped_at_85(self):
        history = [_event(translate_tap_count=4)]
        state = LearnerAdaptationState(code_mix_native_pct=80)
        result = evaluate(history, state)
        assert result.new_state.code_mix_native_pct == 85

    def test_friction_from_audio_replays(self):
        # 6 replays -> friction = 0.15 * 5 = 0.75 >= 0.5 threshold
        history = [_event(audio_replay_count=6)]
        result = evaluate(history)
        assert "LEXICAL_FRICTION" in _tags(result)

    def test_single_tap_no_trigger(self):
        result = evaluate([_event(translate_tap_count=1)])
        assert "LEXICAL_FRICTION" not in _tags(result)


class TestRule3ModalityMismatch:
    def test_two_consecutive_misses_switch_to_voice_analogy(self):
        history = [
            _event(is_correct=False),
            _event(is_correct=False),
        ]
        result = evaluate(history)
        assert "MODALITY_MISMATCH" in _tags(result)
        switch = next(a for a in result.actions if a.type == "SWITCH_MODALITY")
        assert switch.diff == {"from": "TEXT", "to": "VOICE_ANALOGY"}
        assert result.new_state.modality == "VOICE_ANALOGY"

    def test_second_stage_moves_to_visual_diagram(self):
        history = [
            _event(is_correct=False, modality_shown="VOICE_ANALOGY"),
            _event(is_correct=False, modality_shown="VOICE_ANALOGY"),
        ]
        state = LearnerAdaptationState(modality="VOICE_ANALOGY")
        result = evaluate(history, state)
        switch = next(a for a in result.actions if a.type == "SWITCH_MODALITY")
        assert switch.diff["to"] == "VISUAL_DIAGRAM"

    def test_miss_then_hit_does_not_switch(self):
        history = [_event(is_correct=False), _event(is_correct=True)]
        result = evaluate(history)
        assert "MODALITY_MISMATCH" not in _tags(result)


class TestRule4CognitiveOverload:
    def test_slow_dwell_and_wrong_sets_micro_and_calm_prompt(self):
        history = [
            _event(is_correct=False, dwell_time_ms=70000, expected_time_ms=30000),
        ]
        result = evaluate(history)
        assert "COGNITIVE_OVERLOAD" in _tags(result)
        assert "SET_CHUNK_LEVEL" in _action_types(result)
        assert "OFFER_CALM_MODE" in _action_types(result)
        assert result.new_state.chunk_level == "MICRO"
        assert result.new_state.focus_mode_offered is True

    def test_double_fast_wrong_guessing_triggers(self):
        history = [
            _event(is_correct=False, response_time_ms=1800),
            _event(is_correct=False, response_time_ms=2100),
        ]
        result = evaluate(history)
        assert "COGNITIVE_OVERLOAD" in _tags(result)

    def test_calm_mode_offered_only_once(self):
        history = [
            _event(is_correct=False, dwell_time_ms=70000, expected_time_ms=30000),
        ]
        state = LearnerAdaptationState(chunk_level="MICRO", focus_mode_offered=True)
        result = evaluate(history, state)
        assert "OFFER_CALM_MODE" not in _action_types(result)


class TestRule5UnderChallenged:
    def _streak(self):
        return [
            _event(is_correct=True, response_time_ms=8000, expected_time_ms=30000),
            _event(is_correct=True, response_time_ms=9000, expected_time_ms=30000),
            _event(is_correct=True, response_time_ms=7000, expected_time_ms=30000),
        ]

    def test_three_fast_wins_shift_down_and_fast_track(self):
        result = evaluate(self._streak())
        assert "UNDER_CHALLENGED" in _tags(result)
        assert "SHIFT_CODE_MIX" in _action_types(result)
        assert "FAST_TRACK" in _action_types(result)
        shift = next(a for a in result.actions if a.type == "SHIFT_CODE_MIX")
        assert shift.diff["from_pct"] == 70
        assert shift.diff["to_pct"] == 55
        assert result.new_state.code_mix_native_pct == 55

    def test_code_mix_floor_at_15(self):
        state = LearnerAdaptationState(code_mix_native_pct=20)
        result = evaluate(self._streak(), state)
        assert result.new_state.code_mix_native_pct == 15

    def test_slow_or_hinted_streak_does_not_trigger(self):
        history = [
            _event(is_correct=True, response_time_ms=8000, expected_time_ms=30000),
            _event(is_correct=True, response_time_ms=9000, expected_time_ms=30000),
            _event(is_correct=True, response_time_ms=9000, expected_time_ms=30000,
                   hint_level_used=1),
        ]
        result = evaluate(history)
        assert "UNDER_CHALLENGED" not in _tags(result)


class TestBaselineAndLog:
    def test_healthy_interaction_emits_no_diagnoses(self):
        result = evaluate([_event()])
        assert result.diagnoses == []
        assert result.actions == []

    def test_empty_history_safe(self):
        result = evaluate([])
        assert result.diagnoses == []
        assert "no telemetry" in result.telemetry_summary

    def test_adaptation_log_entry_structure(self):
        history = [
            _event(is_correct=False, misconception_tag="FORGOT_RECIPROCAL"),
            _event(is_correct=False, misconception_tag="FORGOT_RECIPROCAL",
                   translate_tap_count=3, translated_terms=("reciprocal",)),
        ]
        result = evaluate(history)
        log = build_adaptation_log_entry(
            result, bkt_before=0.42, bkt_after=0.37,
            slip_before=0.10, slip_after=0.40,
            fsrs_next_review_hours=18.0, log_id="log-1",
        )
        assert log["log_id"] == "log-1"
        assert "FORGOT_RECIPROCAL" in log["telemetry_summary"]
        assert any(d["tag"] == "PREREQ_GAP" for d in log["diagnoses"])
        assert log["bkt_delta"]["dampened"] is True
        assert log["fsrs_update"]["next_review_hours"] == 18.0
        assert any(a["type"] == "SPAWN_SIDE_QUEST" for a in log["actions"])

    def test_window_limited_to_four_events(self):
        history = [
            _event(is_correct=False, misconception_tag="X"),
            _event(is_correct=False, misconception_tag="X"),
            _event(is_correct=False, misconception_tag="X"),
            # Older events outside the window must not matter:
            _event(is_correct=True),
        ]
        result = evaluate(history)
        assert "PREREQ_GAP" in _tags(result)
