"""Language-Aware Bayesian Knowledge Tracing (LA-BKT) — spec §6.2.

The accessibility-critical twist: lexical friction (translate taps, audio
replays) dampens the effective slip probability so that a learner who is
fighting a *language* barrier is not punished as if they lacked the concept.

  p_slip_eff = min(0.45, p_slip_base + 0.30 * lexical_friction)

Never naively `if wrong: give easier question` — this module produces an
explainable posterior that downstream policy.py consumes.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

FRICTION_TRANSLATE_TAP_COEF = 0.25
FRICTION_AUDIO_REPLAY_COEF = 0.15
SLIP_FRICTION_COEF = 0.30
SLIP_CAP = 0.45
FAST_GUESS_THRESHOLD_MS = 2500
FAST_GUESS_GUESS_BOOST = 0.15
GUESS_CAP = 0.60
MASTERY_FLOOR = 0.02
MASTERY_CEILING = 0.99


class MasteryState(StrEnum):
    STRUGGLING = "STRUGGLING"
    LEARNING = "LEARNING"
    MASTERED = "MASTERED"


@dataclass(frozen=True)
class BKTParams:
    """Per-concept BKT hyperparameters (spec defaults)."""

    p_init: float = 0.25
    p_transit: float = 0.18
    p_slip_base: float = 0.10
    p_guess_base: float = 0.25  # 4-option MCQ; use 0.05 for Feynman voice
    p_slip_cap: float = SLIP_CAP
    slip_friction_coef: float = SLIP_FRICTION_COEF
    fast_guess_threshold_ms: int = FAST_GUESS_THRESHOLD_MS
    fast_guess_guess_boost: float = FAST_GUESS_GUESS_BOOST
    p_guess_cap: float = GUESS_CAP
    mastery_floor: float = MASTERY_FLOOR
    mastery_ceiling: float = MASTERY_CEILING


@dataclass(frozen=True)
class Observation:
    """A single graded interaction (one telemetry event, spec §6.1)."""

    is_correct: bool
    translate_tap_count: int = 0
    audio_replay_count: int = 0
    response_time_ms: int | None = None


@dataclass(frozen=True)
class BKTUpdate:
    """Explainable result consumed by policy.py + adaptation_logs."""

    p_before: float
    p_after: float
    p_posterior: float
    p_slip_eff: float
    p_guess_eff: float
    lexical_friction: float
    fast_guess_flag: bool
    mastery_state: MasteryState


def lexical_friction_score(
    translate_tap_count: int, audio_replay_count: int
) -> float:
    """Friction in [0, 1] from language-scaffolding behavior.

    4 translate taps -> 1.0 (saturated); each audio replay beyond the first
    adds 0.15.
    """
    taps = max(0, translate_tap_count)
    replays = max(0, audio_replay_count)
    score = (
        FRICTION_TRANSLATE_TAP_COEF * taps
        + FRICTION_AUDIO_REPLAY_COEF * max(0, replays - 1)
    )
    return min(1.0, score)


def effective_slip(
    p_slip_base: float, lexical_friction: float, p_slip_cap: float = SLIP_CAP
) -> float:
    """Dampened slip: language friction raises slip so a 'wrong' answer caused
    by translation struggle does not collapse mastery."""
    return min(p_slip_cap, p_slip_base + SLIP_FRICTION_COEF * lexical_friction)


def effective_guess(
    params: BKTParams, response_time_ms: int | None
) -> tuple[float, bool]:
    """Return (p_guess_eff, fast_guess_flag).

    Sub-2.5s responses are treated as fast clicking: the guess probability is
    boosted so lucky fast answers do not inflate mastery."""
    fast = (
        response_time_ms is not None
        and response_time_ms < params.fast_guess_threshold_ms
    )
    if fast:
        return min(params.p_guess_cap, params.p_guess_base + FAST_GUESS_GUESS_BOOST), True
    return params.p_guess_base, False


def mastery_state_for(p_mastery: float) -> MasteryState:
    if p_mastery < 0.45:
        return MasteryState.STRUGGLING
    if p_mastery < 0.80:
        return MasteryState.LEARNING
    return MasteryState.MASTERED


def update(
    observation: Observation,
    p_prior: float,
    params: BKTParams | None = None,
) -> BKTUpdate:
    """Run one standard BKT posterior + transition step (spec §6.2 math)."""
    params = params or BKTParams()

    friction = lexical_friction_score(
        observation.translate_tap_count, observation.audio_replay_count
    )
    p_slip_eff = effective_slip(params.p_slip_base, friction, params.p_slip_cap)
    p_guess_eff, fast_flag = effective_guess(params, observation.response_time_ms)

    p_l = min(max(p_prior, 0.0), 1.0)

    if observation.is_correct:
        num = p_l * (1.0 - p_slip_eff)
        den = num + (1.0 - p_l) * p_guess_eff
    else:
        num = p_l * p_slip_eff
        den = num + (1.0 - p_l) * (1.0 - p_guess_eff)

    p_posterior = num / den if den > 0 else p_l

    p_next = p_posterior + (1.0 - p_posterior) * params.p_transit
    p_next = min(max(p_next, params.mastery_floor), params.mastery_ceiling)

    return BKTUpdate(
        p_before=p_l,
        p_after=p_next,
        p_posterior=p_posterior,
        p_slip_eff=p_slip_eff,
        p_guess_eff=p_guess_eff,
        lexical_friction=friction,
        fast_guess_flag=fast_flag,
        mastery_state=mastery_state_for(p_next),
    )
