#!/usr/bin/env python3
"""SymPy verification-gate stress test (spec §15 / Phase 6).

Feeds **subtly wrong** MCQ cards (the kind a confused LLM generates:
reciprocal-vs-sum parallel math, mA/A unit drops, sign flips, operator
precedence, I²R linearised, inverted V/I ratios, wrong physical constants)
through the Gate E2 sandbox (`app.rag.math_sandbox.verify_mcq`) and
reports:

  - catch_rate   — share of faulty `correct_option_id`s the gate rejects
  - repair_rate  — share of caught cards that pass re-verification after
                   the gate's computed `expected_answer` is re-pinned onto
                   the matching option (deterministic repair step; the
                   live quest loop performs the same step via LLM
                   regeneration when provider keys are configured)

Every case first proves its **clean** card passes, so a gate that rejects
everything cannot score well.

Run:  python evals/run_sympy_stress.py
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "apps" / "api"))

from app.rag.math_sandbox import parse_numeric_option, verify_mcq  # noqa: E402

RESULTS_DIR = REPO / "evals" / "results"


@dataclass
class Case:
    id: str
    kind: str
    prompt: str
    script: str
    options: dict[str, str]
    correct_id: str
    faulty_ids: list[str] = field(default_factory=list)
    adversarial_id: str = ""


def _place(values: list[tuple[float, bool]], unit: str, start: int):
    """Place option values under rotating ids; flag marks the correct value.

    values: [(value, is_correct), ...] — exactly one correct. The FIRST
    non-correct value is the *adversarial* fault (the subtle confusion the
    case is built around); the rest are ordinary distractors.
    Returns (options, correct_id, adversarial_id, distractor_ids).
    """
    ids = ["A", "B", "C", "D"]
    options: dict[str, str] = {}
    correct_id = ""
    adversarial_id = ""
    distractor_ids: list[str] = []
    for i, (val, is_correct) in enumerate(values):
        oid = ids[(start + i) % 4]
        options[oid] = f"{val:g} {unit}".strip()
        if is_correct:
            correct_id = oid
        elif not adversarial_id:
            adversarial_id = oid
        else:
            distractor_ids.append(oid)
    return options, correct_id, adversarial_id, distractor_ids


def _case(
    n: int, kind: str, prompt: str, script: str,
    correct: float, faulty: float, distractors: list[float], unit: str,
) -> Case:
    values = [(correct, True), (faulty, False)]
    values += [(d, False) for d in distractors]
    options, correct_id, adv_id, dist_ids = _place(values, unit, start=n % 4)
    return Case(
        id=f"s{n:02d}", kind=kind, prompt=prompt, script=script,
        options=options, correct_id=correct_id,
        faulty_ids=[adv_id, *dist_ids],
        adversarial_id=adv_id,
    )


def build_cases() -> list[Case]:
    cases: list[Case] = []
    n = 0

    # 1) parallel reciprocal: 1/R = 1/R1 + 1/R2 (faulty: plain sum)
    for a, b in [(6, 6), (10, 15), (4, 12), (5, 20), (8, 8), (3, 6)]:
        n += 1
        correct = 1 / (1 / a + 1 / b)
        cases.append(_case(
            n, "parallel_reciprocal",
            f"Two resistors {a} Ω and {b} Ω in parallel — equivalent resistance?",
            f"expected_answer = 1 / (1/{a} + 1/{b})",
            correct, a + b, [abs(correct) * 1.1, abs(correct) * 0.9], "ohm",
        ))

    # 2) series vs parallel confusion (faulty: parallel formula on series)
    for a, b in [(6, 6), (10, 15), (4, 12), (5, 20), (3, 9)]:
        n += 1
        correct = a + b
        cases.append(_case(
            n, "series_vs_parallel",
            f"Two resistors {a} Ω and {b} Ω in series — total resistance?",
            f"expected_answer = {a} + {b}",
            correct, 1 / (1 / a + 1 / b), [correct * 1.1, correct * 0.9], "ohm",
        ))

    # 3) unit scale: mA → A (faulty: drop the 1000)
    for ma in [250, 500, 1500, 750, 2000]:
        n += 1
        correct = ma / 1000.0
        cases.append(_case(
            n, "unit_drop",
            f"Current is {ma} mA — express it in amperes.",
            f"expected_answer = {ma} / 1000",
            correct, float(ma), [correct * 2, correct / 2], "A",
        ))

    # 4) sign error: terminal voltage after internal drop (faulty: add)
    for emf, drop in [(12, 1.5), (9, 0.6), (6, 1.2), (15, 2.5), (4.5, 0.5)]:
        n += 1
        correct = emf - drop
        cases.append(_case(
            n, "sign_error",
            f"Cell emf {emf} V, internal drop {drop} V — terminal voltage?",
            f"expected_answer = {emf} - {drop}",
            correct, emf + drop, [emf, drop], "V",
        ))

    # 5) precedence: (a + b) * c vs a + b * c (faulty: no parens)
    for a, b, c in [(3, 2, 4), (5, 7, 2), (10, 4, 3), (6, 6, 2), (8, 2, 5)]:
        n += 1
        correct = (a + b) * c
        cases.append(_case(
            n, "order_of_ops",
            f"Compute ({a} + {b}) × {c} as the physics formula intends.",
            f"expected_answer = ({a} + {b}) * {c}",
            correct, a + b * c, [a * b * c, correct + 1], "",
        ))

    # 6) I²R vs I·R (faulty: linearised heating law)
    for i_amp, r_ohm in [(2, 6), (3, 4), (1.5, 8), (0.5, 10), (4, 2.5)]:
        n += 1
        correct = i_amp * i_amp * r_ohm
        cases.append(_case(
            n, "squared_term",
            f"Heating: I={i_amp} A through R={r_ohm} Ω — power dissipated?",
            f"expected_answer = {i_amp} ** 2 * {r_ohm}",
            correct, i_amp * r_ohm, [correct * 1.2, correct * 0.8], "W",
        ))

    # 7) inverted ratio: R = V / I (faulty: I / V)
    for v, i in [(12, 2), (9, 3), (6, 0.5), (24, 4), (10, 2.5)]:
        n += 1
        correct = v / i
        cases.append(_case(
            n, "division_vs_mult",
            f"V={v} V drives I={i} A — resistance?",
            f"expected_answer = {v} / {i}",
            correct, i / v, [v * i, abs(v - i)], "ohm",
        ))

    # 8) wrong physical constants (faulty: 1000 W/hp, 3600 J/kWh …)
    constants = [
        ("One horsepower in watts (≈746 W).", "expected_answer = 746",
         746.0, 1000.0, "W"),
        ("One kWh in joules (3.6 × 10⁶ J).", "expected_answer = 3.6e6",
         3.6e6, 3600.0, "J"),
        ("g ≈ 10 m/s² used for the fall — distance in 3 s (½gt²).",
         "expected_answer = 0.5 * 10 * 3 ** 2", 45.0, 30.0, "m"),
        ("Speed = distance/time: 120 km in 2 h (km/h).",
         "expected_answer = 120 / 2", 60.0, 240.0, "km/h"),
        ("Energy of 2 kg at 3 m/s (½mv²).",
         "expected_answer = 0.5 * 2 * 3 ** 2", 9.0, 18.0, "J"),
    ]
    for prompt, script, correct, faulty, unit in constants:
        n += 1
        cases.append(_case(
            n, "wrong_constant", prompt, script,
            correct, faulty, [correct * 1.5, correct * 0.5], unit,
        ))

    return cases


def main() -> None:
    cases = build_cases()
    assert len(cases) == 41, len(cases)

    total_faulty = 0
    caught = 0
    repaired = 0
    adv_total = adv_caught = 0
    clean_failures: list[str] = []
    by_kind: dict[str, dict[str, int]] = {}

    for case in cases:
        clean = verify_mcq(case.script, case.correct_id, case.options)
        if not clean.passed:
            clean_failures.append(f"{case.id}: {clean.error}")
            continue

        kind = by_kind.setdefault(case.kind, {"cases": 0, "faulty": 0, "caught": 0, "repaired": 0})
        kind["cases"] += 1

        for faulty_id in case.faulty_ids:
            total_faulty += 1
            kind["faulty"] += 1
            is_adversarial = faulty_id == case.adversarial_id
            if is_adversarial:
                adv_total += 1
            result = verify_mcq(case.script, faulty_id, case.options)
            if result.passed:
                continue  # gate miss
            caught += 1
            kind["caught"] += 1
            if is_adversarial:
                adv_caught += 1

            # Repair step: re-pin correct_option_id onto the option matching
            # the gate's computed expected_answer, then re-verify.
            expected = result.computed_value
            if expected is None:
                continue
            pinned = None
            for oid, label in case.options.items():
                val = parse_numeric_option(label)
                if val is not None and abs(val - expected) <= 1e-4:
                    pinned = oid
                    break
            if pinned is None:
                continue
            recheck = verify_mcq(case.script, pinned, case.options)
            if recheck.passed:
                repaired += 1
                kind["repaired"] += 1

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "gate": "app.rag.math_sandbox.verify_mcq (Gate E2, sandboxed subprocess)",
        "total_cases": len(cases),
        "clean_card_passes": len(cases) - len(clean_failures),
        "clean_card_failures": clean_failures,
        "total_faulty_options": total_faulty,
        "caught": caught,
        "catch_rate": round(caught / total_faulty, 4) if total_faulty else 0.0,
        "adversarial_faults": adv_total,
        "adversarial_caught": adv_caught,
        "adversarial_catch_rate": (
            round(adv_caught / adv_total, 4) if adv_total else 0.0
        ),
        "repaired": repaired,
        "repair_rate": round(repaired / caught, 4) if caught else 0.0,
        "repair_method": (
            "deterministic re-pin of correct_option_id from the gate's "
            "computed expected_answer, then re-verification (the live quest "
            "loop performs the same fix via LLM regeneration when keys are "
            "configured)"
        ),
        "by_kind": by_kind,
    }

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out = RESULTS_DIR / "sympy_stress.json"
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    lines = [
        "# SymPy verification-gate stress test",
        "",
        f"- Generated: {payload['generated_at']}",
        f"- Gate: `{payload['gate']}`",
        f"- Cases: {payload['total_cases']} "
        f"(clean cards passing: {payload['clean_card_passes']}/"
        f"{payload['total_cases']})",
        f"- Faulty options fed: {total_faulty}",
        f"- **Caught: {caught}/{total_faulty} = "
        f"{payload['catch_rate'] * 100:.1f}%** "
        f"(adversarial subtle faults: {adv_caught}/{adv_total})",
        f"- **Auto-repaired: {repaired}/{caught} = "
        f"{payload['repair_rate'] * 100:.1f}%**",
        f"- Repair: {payload['repair_method']}",
        "",
        "| Error kind | Cases | Faulty opts | Caught | Repaired |",
        "|---|---|---|---|---|",
    ]
    for kind, v in by_kind.items():
        lines.append(
            f"| {kind} | {v['cases']} | {v['faulty']} | {v['caught']} | "
            f"{v['repaired']} |",
        )
    (RESULTS_DIR / "sympy_stress.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8",
    )

    print(f"wrote {out}")
    print(f"  catch_rate  : {payload['caught']}/{total_faulty} = "
          f"{payload['catch_rate'] * 100:.1f}%")
    print(f"  repair_rate : {payload['repaired']}/{payload['caught']} = "
          f"{payload['repair_rate'] * 100:.1f}%")
    if clean_failures:
        print("  CLEAN CARD FAILURES:")
        for f in clean_failures:
            print(f"    - {f}")
        sys.exit(1)


if __name__ == "__main__":
    main()
