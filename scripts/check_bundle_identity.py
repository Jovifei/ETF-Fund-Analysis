#!/usr/bin/env python3
"""Deploy-time gate: the ECS consumer identity must be an approved producer.

Run before switching a release (see docs/BUNDLE_IDENTITY_AND_WEEKEND_RUNBOOK.md):

    python scripts/check_bundle_identity.py \
        --code-sha "$SHADOW_SYNC_CODE_SHA" --config-hash "$SHADOW_SYNC_CONFIG_HASH"

Exit 0 = approved producer; exit 1 = unregistered (do not treat an empty website as a
data problem before fixing the identity expectation).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.workspace.bundle_identity import check_expected_identity, registry_snapshot, unique_fields  # noqa: E402,F401


def registered_plan(registry, target, rollback):
    entries, digest = registry_snapshot(registry)
    approved = {(entry["code_sha"], entry["config_hash"]) for entry in entries}
    if target not in approved or rollback not in approved:
        raise ValueError("unregistered target or rollback")
    return {"status": "registry_matched", "registry_sha256": digest,
            "target": list(target), "rollback": list(rollback)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify an approved local-display producer identity")
    parser.add_argument("--code-sha", required=True)
    parser.add_argument("--config-hash", required=True)
    parser.add_argument("--registry", default=None, help="Override registry path")
    parser.add_argument("--rollback-code-sha")
    parser.add_argument("--rollback-config-hash")
    parser.add_argument("--registry-sha256", help="Pin the reviewed registry bytes for a two-identity plan")
    args = parser.parse_args(argv)
    if any(value is not None for value in (args.rollback_code_sha, args.rollback_config_hash, args.registry_sha256)):
        try:
            result = registered_plan(args.registry, (args.code_sha, args.config_hash),
                                     (args.rollback_code_sha, args.rollback_config_hash))
            if args.registry_sha256 is not None and result["registry_sha256"] != args.registry_sha256:
                raise ValueError("unreviewed registry")
        except (OSError, TypeError, ValueError, RecursionError):
            print(json.dumps({"status": "blocked"}))
            return 1
        print(json.dumps(result))
        return 0
    try:
        result = check_expected_identity(args.code_sha, args.config_hash, path=args.registry)
    except (OSError, TypeError, ValueError, RecursionError):
        result = {"status": "blocked"}
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] == "approved" else 1


if __name__ == "__main__":
    raise SystemExit(main())
