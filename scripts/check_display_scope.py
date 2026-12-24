#!/usr/bin/env python3
"""Read-only readback of an accepted local-display-v2 generation's scope.

Compares the accepted generation's ``manifest.universe`` with the single
approved 34-code display scope.  Exit codes: 0 approved, 1 scope_mismatch,
2 unavailable or approved-scope source invalid.  No network, database,
notification or write path; the store directory is never created.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.workspace import display_scope


def _emit(payload: dict, rc: int) -> int:
    print(json.dumps(payload, ensure_ascii=False, allow_nan=False))
    return rc


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", required=True, help="local-display-v2 store directory")
    parser.add_argument("--generation", default=None,
                        help="latest (default), previous, or an explicit sequence/hash alias")
    args = parser.parse_args(argv)
    store_dir = Path(args.store)
    if not store_dir.is_dir():
        return _emit({"status": "unavailable", "reason": "store_directory_missing"}, 2)
    try:
        approved = display_scope.approved_display_universe()
    except display_scope.ApprovedScopeError as exc:
        return _emit({"status": exc.code, "reason": str(exc)}, 2)
    from app.workspace.local_display_read import LocalDisplayStore
    store = LocalDisplayStore(store_dir)
    if args.generation in (None, "latest"):
        bundle = store.load_bundle()
        selected = "latest"
    elif args.generation == "previous":
        bundle = store.load_previous_bundle()
        selected = "previous"
    else:
        bundle = store.load_bundle(args.generation)
        selected = args.generation
    if not bundle:
        return _emit({"status": "unavailable", "reason": "accepted_generation_unavailable",
                      "generation": str(selected)}, 2)
    manifest = bundle.get("manifest") or {}
    universe = manifest.get("universe")
    try:
        display_scope.assert_approved_display_universe(universe)
    except display_scope.ApprovedScopeMismatch as exc:
        return _emit({"status": "scope_mismatch", "scope_approved": False,
                      "generation": str(selected), "expected_count": exc.expected_count,
                      "actual_count": exc.actual_count, "missing": exc.missing,
                      "unexpected": exc.unexpected,
                      "missing_truncated": exc.missing_truncated,
                      "unexpected_truncated": exc.unexpected_truncated}, 1)
    except display_scope.ApprovedScopeError as exc:
        return _emit({"status": exc.code, "scope_approved": False,
                      "generation": str(selected), "reason": str(exc)}, 2)
    return _emit({"status": "ok", "scope_approved": True, "generation": str(selected),
                  "sequence": manifest.get("sequence"), "universe_count": len(universe),
                  "approved_count": len(approved)}, 0)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, TypeError, KeyError):
        print(json.dumps({"status": "unavailable", "reason": "invalid_or_unavailable_store"}))
        raise SystemExit(2)
