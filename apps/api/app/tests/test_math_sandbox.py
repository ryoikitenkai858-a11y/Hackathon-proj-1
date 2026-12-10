"""Unit tests for the deterministic SymPy math sandbox (spec Phase 1
acceptance: valid SymPy passes, wrong option caught, `import os` blocked,
infinite loop hits timeout)."""
from __future__ import annotations

import pytest

from app.rag.math_sandbox import (
    SandboxSecurityError,
    parse_numeric_option,
    run_script,
    validate_source,
    verify_mcq,
)

PARALLEL_OPTIONS = {"A": "12 Ω", "B": "3 Ω", "C": "1/3 Ω", "D": "6 Ω"}
VALID_SCRIPT = (
    "from sympy import Rational\n"
    "rp = 1/(Rational(1,6)+Rational(1,6))\n"
    "expected_answer = rp\n"
)


class TestValidateSource:
    def test_valid_script_parses(self):
        assert validate_source(VALID_SCRIPT) is not None

    @pytest.mark.parametrize(
        "source",
        [
            "import os",
            "import os.path",
            "from os import path",
            "import subprocess",
            "import sys",
            "from pathlib import Path",
            "import requests",
        ],
    )
    def test_malicious_imports_blocked(self, source):
        with pytest.raises(SandboxSecurityError):
            validate_source(source)

    @pytest.mark.parametrize(
        "source",
        [
            "expected_answer = open('/etc/passwd')",
            "expected_answer = eval('1+1')",
            "expected_answer = exec('x=1')",
            "expected_answer = __import__('os')",
            "expected_answer = ().__class__",
            "expected_answer = {}.get('a', 0)().__class__",
        ],
    )
    def test_blocked_names_and_dunders(self, source):
        with pytest.raises(SandboxSecurityError):
            validate_source(source)

    def test_syntax_error_reported(self):
        with pytest.raises(SandboxSecurityError):
            validate_source("def broken(:)")

    def test_allowed_imports(self):
        validate_source(
            "import math\nimport sympy\nfrom fractions import Fraction\n"
            "expected_answer = math.sqrt(4)"
        )


class TestRunScript:
    def test_valid_sympy_passes(self):
        result = run_script(VALID_SCRIPT)
        assert result.passed is True
        assert result.computed_value == pytest.approx(3.0)

    def test_math_module(self):
        result = run_script("import math\nexpected_answer = math.sqrt(4)")
        assert result.passed is True
        assert result.computed_value == pytest.approx(2.0)

    def test_infinite_loop_hits_timeout(self):
        result = run_script("while True:\n    pass", timeout=1.0)
        assert result.passed is False
        assert result.timed_out is True
        assert "timeout" in (result.error or "")

    def test_malicious_import_blocked(self):
        result = run_script("import os\nexpected_answer = 1")
        assert result.passed is False
        assert result.blocked is True
        assert "os" in (result.error or "")

    def test_missing_expected_answer(self):
        result = run_script("x = 1 + 1")
        assert result.passed is False
        assert "expected_answer" in (result.error or "")

    def test_non_numeric_answer_rejected(self):
        result = run_script("expected_answer = 'hello'")
        assert result.passed is False
        assert "not numeric" in (result.error or "")

    def test_infinite_recursion_or_error_reported(self):
        result = run_script("expected_answer = 1/0")
        assert result.passed is False
        assert "ZeroDivision" in (result.error or "")

    def test_exec_error_reports_traceback(self):
        result = run_script("expected_answer = undefined_name")
        assert result.passed is False


class TestParseNumericOption:
    def test_integer_with_unit(self):
        assert parse_numeric_option("12 Ω") == pytest.approx(12.0)

    def test_fraction_with_unit(self):
        assert parse_numeric_option("1/3 Ω") == pytest.approx(1.0 / 3.0)

    def test_negative_decimal(self):
        assert parse_numeric_option("-2.5 V") == pytest.approx(-2.5)

    def test_no_number(self):
        assert parse_numeric_option("none of the above") is None


class TestVerifyMcq:
    def test_correct_answer_verified(self):
        result = verify_mcq(VALID_SCRIPT, "B", PARALLEL_OPTIONS)
        assert result.passed is True
        assert result.computed_value == pytest.approx(3.0)

    def test_wrong_answer_caught(self):
        result = verify_mcq("expected_answer = 12", "B", PARALLEL_OPTIONS)
        assert result.passed is False
        assert "does not match correct option" in (result.error or "")

    def test_duplicate_correct_options_caught(self):
        opts = {"A": "3 Ω", "B": "3 Ω"}
        result = verify_mcq(VALID_SCRIPT, "A", opts)
        assert result.passed is False
        assert "duplicate option values" in (result.error or "")

    def test_correct_id_must_exist(self):
        result = verify_mcq(VALID_SCRIPT, "Z", PARALLEL_OPTIONS)
        assert result.passed is False
        assert "not in options" in (result.error or "")

    def test_unparseable_option_rejected(self):
        opts = {"A": "12 Ω", "B": "twelve ohms"}
        result = verify_mcq(VALID_SCRIPT, "A", opts)
        assert result.passed is False
        assert "no parseable number" in (result.error or "")

    def test_timeout_propagates(self):
        result = verify_mcq(
            "while True:\n    pass", "B", PARALLEL_OPTIONS, timeout=1.0
        )
        assert result.passed is False
        assert result.timed_out is True

    def test_block_propagates(self):
        result = verify_mcq("import os\nexpected_answer = 3", "B", PARALLEL_OPTIONS)
        assert result.passed is False
        assert result.blocked is True
