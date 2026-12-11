"""Single approved display universe shared by producer, receiver and readback.

The frozen Phase A scope is documented in
``docs/audits/LOCAL_LIVE_ENDPOINT_SCOPE.md`` section 4 and mirrored
machine-readably in ``config/local_compute.example.json``.  This module is the
only runtime reader; every gate caller must fail closed when the source is
missing or invalid.  It uses the standard library only so the receiver can
import it without database or provider dependencies.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[3]
APPROVED_SCOPE_PATH = PROJECT_ROOT / "config" / "local_compute.example.json"
APPROVED_SCOPE_SIZE = 34
CODE_RE = re.compile(r"\d{6}\.(?:SH|SZ)")
MAX_REPORTED_CODES = 40


class ApprovedScopeError(ValueError):
    """Base class for fail-closed approved-scope failures."""

    code = "approved_scope_error"


class ApprovedScopeSourceError(ApprovedScopeError):
    """The single approved-scope source is missing or malformed."""

    code = "approved_scope_unavailable"


class ApprovedScopeMismatch(ApprovedScopeError):
    """A candidate universe is not exactly the approved display universe."""

    code = "scope_mismatch"

    def __init__(self, actual: list[str], *, approved: tuple[str, ...]):
        self.expected_count = len(approved)
        self.actual_count = len(actual)
        actual_set = {code for code in actual if isinstance(code, str)}
        missing = sorted(set(approved) - actual_set)
        unexpected = sorted(actual_set - set(approved))
        self.missing = missing[:MAX_REPORTED_CODES]
        self.unexpected = unexpected[:MAX_REPORTED_CODES]
        self.missing_truncated = len(missing) > MAX_REPORTED_CODES
        self.unexpected_truncated = len(unexpected) > MAX_REPORTED_CODES
        super().__init__("scope_mismatch: universe differs from the approved display scope")


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("duplicate key")
        value[key] = item
    return value


def _reject_constant(_value: str) -> None:
    raise ValueError("non-finite number")


def approved_display_universe() -> tuple[str, ...]:
    """Read and validate the single approved 34-code display universe.

    The file is read on every call (about 1.1 KiB) so a scope update is never
    hidden by a stale in-process cache.
    """
    try:
        raw = APPROVED_SCOPE_PATH.read_bytes()
    except OSError:
        raise ApprovedScopeSourceError("approved_scope_unavailable: source file missing") from None
    try:
        value = json.loads(raw, object_pairs_hook=_unique_object, parse_constant=_reject_constant)
    except (ValueError, UnicodeDecodeError):
        raise ApprovedScopeSourceError("approved_scope_unavailable: invalid JSON") from None
    universe = value.get("universe") if isinstance(value, dict) else None
    if (not isinstance(universe, list) or len(universe) != APPROVED_SCOPE_SIZE
            or len(set(universe)) != len(universe)
            or any(not isinstance(code, str) or CODE_RE.fullmatch(code) is None for code in universe)):
        raise ApprovedScopeSourceError("approved_scope_unavailable: invalid approved universe")
    return tuple(universe)


def assert_approved_display_universe(codes: Any) -> tuple[str, ...]:
    """Require an exact (count and key set) match with the approved universe."""
    approved = approved_display_universe()
    actual = list(codes) if isinstance(codes, (list, tuple)) else []
    valid_items = all(isinstance(code, str) for code in actual)
    if (not valid_items or len(actual) != len(approved) or len(set(actual)) != len(actual)
            or set(actual) != set(approved)):
        raise ApprovedScopeMismatch(actual, approved=approved)
    return approved
