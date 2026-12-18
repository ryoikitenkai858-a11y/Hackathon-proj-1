"""Diagnostic rules & closed-loop RPG mutations — spec §6.4.

Evaluates a rolling window (last 3 interactions + current event) and emits
explainable diagnoses + machine-readable actions. EVERY mutation must also be
written to `adaptation_logs` and streamed over SSE (`event: adaptation_log`).

Rules:
  1. PREREQ_GAP        -> spawn remedial SIDE_QUEST node in the live skill tree
  2. LEXICAL_FRICTION  -> +20 native code-mix (cap 85) + Vocab Flash-Loot
  3. MODALITY_MISMATCH -> TEXT -> VOICE_ANALOGY -> VISUAL_DIAGRAM
  4. COGNITIVE_OVERLOAD-> MICRO chunks (<= 35 words) + gentle Calm Mode prompt
  5. UNDER_CHALLENGED  -> -15 native code-mix (floor 15) + fast-track/boss
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any

from app.adaptive.bkt import lexical_friction_score

WINDOW_SIZE = 3

CODE_MIX_STEP_UP = 20
CODE_MIX_CAP = 85
CODE_MIX_STEP_DOWN = 15
CODE_MIX_FLOOR = 15

MODALITY_CHAIN = ["TEXT", "VOICE_ANALOGY", "VISUAL_DIAGRAM"]
FAST_GUESS_MS = 2500
OVERLOAD_DWELL_FACTOR = 2.2
FAST_WIN_FACTOR = 0.6

# Diagnosis confidence defaults (calibrated constants, logged with each tag)
CONFIDENCE = {
    "PREREQ_GAP": 0.74,
    "LEXICAL_FRICTION": 0.82,
    "MODALITY_MISMATCH": 0.78,
    "COGNITIVE_OVERLOAD": 0.70,
    "UNDER_CHALLENGED": 0.85,
}


@dataclass(frozen=True)
class TelemetryEvent:
    """Rolling-window telemetry event (spec §6.1 signals)."""

    is_correct: bool
    response_time_ms: int = 0
    dwell_time_ms: int = 0
    expected_time_ms: int = 0
    translate_tap_count: int = 0
    translated_terms: tuple[str, ...] = ()
    audio_replay_count: int = 0
    hint_level_used: int = 0
    misconception_tag: str | None = None
    modality_shown: str = "TEXT"
    code_mix_native_pct: int = 70


@dataclass(frozen=True)
class LearnerAdaptationState:
    """Mutable learner knobs the policy is allowed to shift."""

    code_mix_native_pct: int = 70
    modality: str = "TEXT"
    chunk_level: str = "STANDARD"  # STANDARD | MICRO
    focus_mode_offered: bool = False


@dataclass(frozen=True)
class Diagnosis:
    tag: str
    confidence: float
    detail: str = ""


@dataclass(frozen=True)
class Action:
    type: str  # SPAWN_SIDE_QUEST | SHIFT_CODE_MIX | SWITCH_MODALITY |
    # SET_CHUNK_LEVEL | OFFER_CALM_MODE | ADD_VOCAB_LOOT | FAST_TRACK
    label: str
    diff: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class PolicyResult:
    diagnoses: list[Diagnosis]
    actions: list[Action]
    new_state: LearnerAdaptationState
    telemetry_summary: str


def summarize(events: list[TelemetryEvent]) -> str:
    """Human-readable telemetry line for the AI Adaptation Log drawer."""
    if not events:
        return "no telemetry"
    cur = events[-1]
    outcome = "correct" if cur.is_correct else "wrong"
    if cur.misconception_tag:
        outcome += f"({cur.misconception_tag})"
    parts = [
        outcome,
        f"dwell={cur.dwell_time_ms / 1000:.1f}s",
        f"translate_taps={cur.translate_tap_count}",
        f"audio_replays={cur.audio_replay_count}",
    ]
    return " | ".join(parts)


def _consecutive_misses(events: list[TelemetryEvent]) -> int:
    count = 0
    for ev in reversed(events):
        if ev.is_correct:
            break
        count += 1
    return count


def evaluate(
    history: list[TelemetryEvent],
    state: LearnerAdaptationState | None = None,
) -> PolicyResult:
    """Run all 5 diagnostic rules over the rolling window.

    `history` must end with the current event; only the last
    ``WINDOW_SIZE + 1`` events are considered.
    """
    state = state or LearnerAdaptationState()
    if not history:
        return PolicyResult([], [], state, "no telemetry")

    window = history[-(WINDOW_SIZE + 1):]
    current = window[-1]

    diagnoses: list[Diagnosis] = []
    actions: list[Action] = []
    new_state = state

    # --- Rule 1: PREREQ_GAP --------------------------------------------
    wrong_with_tag = [
        e for e in window if not e.is_correct and e.misconception_tag
    ]
    repeated_tag = None
    if len(wrong_with_tag) >= 2:
        tags = [e.misconception_tag for e in wrong_with_tag]
        for tag in tags:
            if tags.count(tag) >= 2:
                repeated_tag = tag
                break
        if repeated_tag is None and len(wrong_with_tag) >= 2:
            # ≥2 wrong answers carrying misconception tags (any mix) also triggers
            repeated_tag = wrong_with_tag[-1].misconception_tag
    elif (
        not current.is_correct
        and current.misconception_tag
        and current.hint_level_used >= 1
    ):
        prior_same = any(
            not e.is_correct and e.misconception_tag == current.misconception_tag
            for e in window[:-1]
        )
        if prior_same:
            repeated_tag = current.misconception_tag

    if repeated_tag:
        diagnoses.append(
            Diagnosis("PREREQ_GAP", CONFIDENCE["PREREQ_GAP"], detail=str(repeated_tag))
        )
        actions.append(
            Action(
                "SPAWN_SIDE_QUEST",
                f"Injected remedial Side-Quest for misconception {repeated_tag}",
                {"misconception_tag": repeated_tag, "edge_type": "REMEDIAL_INJECT"},
            )
        )

    # --- Rule 2: LEXICAL_FRICTION ---------------------------------------
    friction = lexical_friction_score(
        current.translate_tap_count, current.audio_replay_count
    )
    if current.translate_tap_count >= 2 or friction >= 0.5:
        target = min(CODE_MIX_CAP, new_state.code_mix_native_pct + CODE_MIX_STEP_UP)
        diagnoses.append(
            Diagnosis("LEXICAL_FRICTION", CONFIDENCE["LEXICAL_FRICTION"],
                     detail=f"friction={friction:.2f}")
        )
        actions.append(
            Action(
                "SHIFT_CODE_MIX",
                f"Native ratio {new_state.code_mix_native_pct}% -> {target}% (language scaffolding)",
                {"from_pct": new_state.code_mix_native_pct, "to_pct": target},
            )
        )
        new_state = replace(new_state, code_mix_native_pct=target)
        if current.translated_terms:
            actions.append(
                Action(
                    "ADD_VOCAB_LOOT",
                    f"Added {len(current.translated_terms)} term(s) to Vocab Flash-Loot",
                    {"terms": list(current.translated_terms)},
                )
            )

    # --- Rule 3: MODALITY_MISMATCH --------------------------------------
    consecutive_misses = _consecutive_misses(window)
    if consecutive_misses >= 2 and new_state.modality == "TEXT":
        next_modality = "VOICE_ANALOGY"
        diagnoses.append(
            Diagnosis("MODALITY_MISMATCH", CONFIDENCE["MODALITY_MISMATCH"],
                     detail=f"{consecutive_misses} consecutive misses in TEXT")
        )
        actions.append(
            Action(
                "SWITCH_MODALITY",
                "Switched to Voice + culturally grounded Indian analogy",
                {"from": new_state.modality, "to": next_modality},
            )
        )
        new_state = replace(new_state, modality=next_modality)
    elif consecutive_misses >= 2 and new_state.modality == "VOICE_ANALOGY":
        next_modality = "VISUAL_DIAGRAM"
        diagnoses.append(
            Diagnosis("MODALITY_MISMATCH", CONFIDENCE["MODALITY_MISMATCH"],
                     detail=f"{consecutive_misses} consecutive misses in VOICE_ANALOGY")
        )
        actions.append(
            Action(
                "SWITCH_MODALITY",
                "Switched to interactive accessible SVG diagram",
                {"from": new_state.modality, "to": next_modality},
            )
        )
        new_state = replace(new_state, modality=next_modality)

    # --- Rule 4: COGNITIVE_OVERLOAD -------------------------------------
    overload = False
    if (
        current.expected_time_ms > 0
        and current.dwell_time_ms > OVERLOAD_DWELL_FACTOR * current.expected_time_ms
        and not current.is_correct
    ):
        overload = True
    if (
        len(window) >= 2
        and all(e.response_time_ms < FAST_GUESS_MS for e in window[-2:])
        and all(not e.is_correct for e in window[-2:])
    ):
        overload = True

    if overload:
        diagnoses.append(
            Diagnosis("COGNITIVE_OVERLOAD", CONFIDENCE["COGNITIVE_OVERLOAD"])
        )
        if new_state.chunk_level != "MICRO":
            actions.append(
                Action(
                    "SET_CHUNK_LEVEL",
                    "Reading chunks shrunk to MICRO (<= 35 words, max 2 ideas)",
                    {"from": new_state.chunk_level, "to": "MICRO"},
                )
            )
            new_state = replace(new_state, chunk_level="MICRO")
        if not new_state.focus_mode_offered:
            actions.append(
                Action(
                    "OFFER_CALM_MODE",
                    'Gentle non-punishing prompt: "Switch to Focus Mode?"',
                    {},
                )
            )
            new_state = replace(new_state, focus_mode_offered=True)

    # --- Rule 5: UNDER_CHALLENGED ---------------------------------------
    recent = window[-3:]
    if len(recent) == 3 and all(e.is_correct for e in recent) and all(
        e.hint_level_used == 0 and e.translate_tap_count == 0 for e in recent
    ) and all(
        e.expected_time_ms > 0
        and e.response_time_ms <= FAST_WIN_FACTOR * e.expected_time_ms
        for e in recent
    ):
        target = max(CODE_MIX_FLOOR, new_state.code_mix_native_pct - CODE_MIX_STEP_DOWN)
        diagnoses.append(
            Diagnosis("UNDER_CHALLENGED", CONFIDENCE["UNDER_CHALLENGED"])
        )
        actions.append(
            Action(
                "SHIFT_CODE_MIX",
                f"Native ratio {new_state.code_mix_native_pct}% -> {target}% (graduating to English exam fluency)",
                {"from_pct": new_state.code_mix_native_pct, "to_pct": target},
            )
        )
        actions.append(
            Action(
                "FAST_TRACK",
                "Skipped redundant drills, bumped Bloom level, unlocked early Feynman Boss",
                {"bump_bloom": True, "unlock_boss": True},
            )
        )
        new_state = replace(new_state, code_mix_native_pct=target)

    return PolicyResult(
        diagnoses=diagnoses,
        actions=actions,
        new_state=new_state,
        telemetry_summary=summarize(window),
    )


def build_adaptation_log_entry(
    result: PolicyResult,
    bkt_before: float | None = None,
    bkt_after: float | None = None,
    slip_before: float | None = None,
    slip_after: float | None = None,
    fsrs_next_review_hours: float | None = None,
    log_id: str | None = None,
) -> dict[str, Any]:
    """Structured record for `adaptation_logs` + SSE drawer (spec §9.3)."""
    return {
        "log_id": log_id,
        "telemetry_summary": result.telemetry_summary,
        "diagnoses": [
            {"tag": d.tag, "confidence": d.confidence, "detail": d.detail}
            for d in result.diagnoses
        ],
        "bkt_delta": {
            "before": bkt_before,
            "after": bkt_after,
            "slip_used": slip_after,
            "dampened": (
                slip_before is not None
                and slip_after is not None
                and slip_after > slip_before
            ),
        },
        "fsrs_update": {
            "next_review_hours": fsrs_next_review_hours,
        },
        "actions": [
            {"type": a.type, "label": a.label, **a.diff} for a in result.actions
        ],
    }
