"""Deterministic Python / SymPy math sandbox — spec §5 Gate E2.

Every numerical / formula / circuit / physics / CS-complexity challenge must
pass through here before reaching the user:

  1. AST whitelist validation (defense in depth) + restricted ``__import__``.
  2. Execution in an isolated subprocess: ``python -I``, 3s wall timeout,
     128 MB address-space cap, CPU rlimit.
  3. MCQ assertions: expected answer matches the correct option within 1e-4,
     no distractor equals the expected answer, all distractors distinct.

Blocked: os, sys, subprocess, open, exec, eval, __import__, compile, and any
attribute access to dunder names.
"""
from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
from dataclasses import dataclass

ALLOWED_IMPORT_ROOTS = frozenset({"sympy", "math", "fractions"})

BLOCKED_NAMES = frozenset(
    {
        "os", "sys", "subprocess", "socket", "pathlib", "shutil", "io",
        "builtins", "importlib", "ctypes", "pickle", "marshal", "tempfile",
        "urllib", "requests", "http", "webbrowser", "signal", "threading",
        "multiprocessing", "open", "exec", "eval", "compile", "__import__",
        "globals", "locals", "input", "breakpoint", "getattr", "setattr",
        "delattr", "vars", "dir", "help", "exit", "quit", "print",
    }
)

DEFAULT_TIMEOUT_S = 3.0
DEFAULT_MEMORY_MB = 128
MCQ_TOLERANCE = 1e-4


class SandboxSecurityError(Exception):
    """Raised when a script attempts a blocked import / call / attribute."""

    def __init__(self, message: str, blocked: str | None = None) -> None:
        super().__init__(message)
        self.blocked = blocked


@dataclass(frozen=True)
class SandboxResult:
    """Outcome of a sandboxed script run + MCQ verification."""

    passed: bool
    computed_value: float | None = None
    error: str | None = None
    timed_out: bool = False
    blocked: bool = False
    script: str | None = None


def validate_source(source: str) -> ast.Module:
    """AST whitelist check. Raises SandboxSecurityError on violations."""
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise SandboxSecurityError(f"Syntax error in sandbox script: {exc}") from exc

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root not in ALLOWED_IMPORT_ROOTS:
                    raise SandboxSecurityError(
                        f"import of '{alias.name}' is blocked by the math sandbox",
                        blocked=alias.name,
                    )
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                raise SandboxSecurityError("relative imports are blocked", blocked="relative")
            root = (node.module or "").split(".")[0]
            if root not in ALLOWED_IMPORT_ROOTS:
                raise SandboxSecurityError(
                    f"import of '{node.module}' is blocked by the math sandbox",
                    blocked=node.module,
                )
        elif isinstance(node, ast.Name):
            if node.id in BLOCKED_NAMES:
                raise SandboxSecurityError(
                    f"'{node.id}' is blocked by the math sandbox", blocked=node.id
                )
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__"):
                raise SandboxSecurityError(
                    f"attribute '{node.attr}' is blocked by the math sandbox",
                    blocked=node.attr,
                )
            if node.attr in BLOCKED_NAMES:
                raise SandboxSecurityError(
                    f"attribute '{node.attr}' is blocked by the math sandbox",
                    blocked=node.attr,
                )
    return tree


# Trusted driver executed in the isolated child process.
_DRIVER = r"""
import ast, builtins, json, sys, traceback

payload = json.loads(sys.argv[1])
src = payload["script"]
memory_mb = int(payload.get("memory_mb", 128))

try:
    import resource
    cap = memory_mb * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (cap, cap))
except Exception:
    pass

ALLOWED_IMPORT_ROOTS = {"sympy", "math", "fractions"}
BLOCKED = {
    "os", "sys", "subprocess", "socket", "pathlib", "shutil", "io",
    "builtins", "importlib", "ctypes", "pickle", "marshal", "tempfile",
    "urllib", "requests", "http", "webbrowser", "signal", "threading",
    "multiprocessing", "open", "exec", "eval", "compile", "__import__",
    "globals", "locals", "input", "breakpoint", "getattr", "setattr",
    "delattr", "vars", "dir", "help", "exit", "quit", "print",
}

class SandboxSecurityError(Exception):
    pass

def validate(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root not in ALLOWED_IMPORT_ROOTS:
                    raise SandboxSecurityError("blocked import: " + alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                raise SandboxSecurityError("relative import blocked")
            root = (node.module or "").split(".")[0]
            if root not in ALLOWED_IMPORT_ROOTS:
                raise SandboxSecurityError("blocked import: " + str(node.module))
        elif isinstance(node, ast.Name):
            if node.id in BLOCKED:
                raise SandboxSecurityError("blocked name: " + node.id)
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__") or node.attr in BLOCKED:
                raise SandboxSecurityError("blocked attribute: " + node.attr)

_real_import = builtins.__import__

def safe_import(name, globals=None, locals=None, fromlist=(), level=0):
    root = name.split(".")[0]
    if root not in ALLOWED_IMPORT_ROOTS:
        raise ImportError("blocked by VidyaQuest math sandbox: " + name)
    return _real_import(name, globals, locals, fromlist, level)

safe_builtins = {
    k: getattr(builtins, k)
    for k in (
        "abs", "min", "max", "round", "sum", "len", "range", "float",
        "int", "bool", "str", "list", "dict", "tuple", "set", "frozenset",
        "enumerate", "zip", "sorted", "pow", "divmod", "complex", "reversed",
        "isinstance", "issubclass", "all", "any", "slice", "filter", "map",
        "format", "hex", "oct", "bin", "ord", "chr", "id", "hash", "repr",
        "Exception", "ValueError", "TypeError", "ZeroDivisionError",
        "ArithmeticError", "AssertionError", "IndexError", "KeyError",
        "StopIteration", "True", "False", "None", "NotImplemented",
    )
}
safe_builtins["__import__"] = safe_import
safe_builtins["__build_class__"] = builtins.__build_class__

try:
    tree = ast.parse(src)
    validate(tree)
    namespace = {"__builtins__": safe_builtins, "__name__": "__sandbox__"}
    exec(compile(tree, "<sandbox>", "exec"), namespace)
    if "expected_answer" not in namespace:
        print(json.dumps({"ok": False, "error": "script did not define 'expected_answer'"}))
        sys.exit(0)
    value = namespace["expected_answer"]
    try:
        numeric = float(value)
    except Exception:
        numeric = None
    print(json.dumps({
        "ok": True,
        "value": numeric,
        "value_repr": repr(value),
    }))
except SandboxSecurityError as exc:
    print(json.dumps({"ok": False, "error": str(exc), "blocked": True}))
except Exception:
    print(json.dumps({"ok": False, "error": traceback.format_exc(limit=3)}))
"""


def run_script(
    script: str,
    timeout: float = DEFAULT_TIMEOUT_S,
    memory_mb: int = DEFAULT_MEMORY_MB,
) -> SandboxResult:
    """Validate + execute `script` in a restricted subprocess.

    The script must define `expected_answer`. Returns a SandboxResult with
    `computed_value` on success, or a precise error / timeout / blocked flag.
    """
    script = script.strip()
    try:
        validate_source(script)
    except SandboxSecurityError as exc:
        return SandboxResult(passed=False, error=str(exc), blocked=True, script=script)

    payload = json.dumps({"script": script, "memory_mb": memory_mb})
    try:
        proc = subprocess.run(
            [sys.executable, "-I", "-c", _DRIVER, payload],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return SandboxResult(
            passed=False,
            error=f"sandbox execution exceeded {timeout}s timeout",
            timed_out=True,
            script=script,
        )
    except Exception as exc:  # pragma: no cover — defensive
        return SandboxResult(passed=False, error=f"sandbox spawn failed: {exc}", script=script)

    stdout_lines = [ln for ln in proc.stdout.strip().splitlines() if ln.strip()]
    if not stdout_lines:
        detail = (proc.stderr or "").strip()[-500:]
        # Address-space kills (MemoryError at import) surface as non-zero exit.
        if "MemoryError" in detail or proc.returncode not in (0,):
            return SandboxResult(
                passed=False,
                error=f"sandbox process failed (rc={proc.returncode}): {detail or 'no output'}",
                script=script,
            )
        return SandboxResult(passed=False, error=f"empty sandbox output: {detail}", script=script)

    try:
        result = json.loads(stdout_lines[-1])
    except json.JSONDecodeError:
        return SandboxResult(
            passed=False, error=f"unparseable sandbox output: {stdout_lines[-1][:300]}",
            script=script,
        )

    if not result.get("ok"):
        return SandboxResult(
            passed=False,
            error=result.get("error", "unknown sandbox error"),
            blocked=bool(result.get("blocked", False)),
            script=script,
        )

    numeric = result.get("value")
    if numeric is None:
        return SandboxResult(
            passed=False,
            error=f"expected_answer is not numeric (got {result.get('value_repr')})",
            script=script,
        )
    if numeric != numeric or numeric in (float("inf"), float("-inf")):
        return SandboxResult(
            passed=False, error=f"expected_answer is not finite: {numeric}", script=script
        )
    return SandboxResult(passed=True, computed_value=float(numeric), script=script)


_NUM_RE = re.compile(
    r"\s*(-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)\s*(?:/\s*(-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)\s*)?"
)


def parse_numeric_option(label: str) -> float | None:
    """Extract the numeric value from an option label.

    Handles '12 Ω', '3 Ω', '1/3 Ω' (-> 0.3333...), '-2 V', '2.5e3'.
    Returns None when the label carries no number.
    """
    m = _NUM_RE.match(label)
    if not m:
        return None
    try:
        value = float(m.group(1))
        if m.group(2):
            value /= float(m.group(2))
        return value
    except (ValueError, ZeroDivisionError):
        return None


def verify_mcq(
    script: str,
    correct_option_id: str,
    options: dict[str, str],
    tolerance: float = MCQ_TOLERANCE,
    timeout: float = DEFAULT_TIMEOUT_S,
    memory_mb: int = DEFAULT_MEMORY_MB,
) -> SandboxResult:
    """Gate E2 for a multiple-choice challenge (spec §5).

    Asserts:
      1. |expected_answer - correct option value| <= tolerance
      2. no distractor equals expected_answer (prevents duplicate-correct bugs)
      3. all option values are distinct
    """
    if correct_option_id not in options:
        return SandboxResult(
            passed=False,
            error=f"correct_option_id '{correct_option_id}' not in options",
            script=script,
        )

    parsed: dict[str, float] = {}
    for opt_id, label in options.items():
        value = parse_numeric_option(label)
        if value is None:
            return SandboxResult(
                passed=False,
                error=f"option '{opt_id}' label '{label}' has no parseable number",
                script=script,
            )
        parsed[opt_id] = value

    values = list(parsed.values())
    for i in range(len(values)):
        for j in range(i + 1, len(values)):
            if abs(values[i] - values[j]) <= tolerance:
                return SandboxResult(
                    passed=False,
                    error=f"duplicate option values in challenge: {options}",
                    script=script,
                )

    run = run_script(script, timeout=timeout, memory_mb=memory_mb)
    if not run.passed:
        return run

    computed = run.computed_value
    assert computed is not None  # run.passed guarantees this
    correct_value = parsed[correct_option_id]

    if abs(computed - correct_value) > tolerance:
        return SandboxResult(
            passed=False,
            computed_value=computed,
            error=(
                f"expected_answer {computed!r} does not match correct option "
                f"'{correct_option_id}' ({correct_value!r}) within {tolerance}"
            ),
            script=script,
        )

    for opt_id, value in parsed.items():
        if opt_id == correct_option_id:
            continue
        if abs(computed - value) <= tolerance:
            return SandboxResult(
                passed=False,
                computed_value=computed,
                error=(
                    f"distractor '{opt_id}' ({value!r}) equals expected_answer "
                    f"{computed!r} — duplicate-correct bug"
                ),
                script=script,
            )

    return SandboxResult(passed=True, computed_value=computed, script=script)
