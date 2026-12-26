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
import hashlib
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.workspace.bundle_identity import DEFAULT_REGISTRY, check_expected_identity, validate_registry  # noqa: E402


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate registry field")
        result[key] = value
    return result


def registered_plan(registry, target, rollback):
    path = Path(registry) if registry is not None else DEFAULT_REGISTRY
    if path.is_symlink() or not path.is_file():
        raise ValueError("invalid registry file")
    with path.open("rb") as stream:
        raw = stream.read(262145)
    if len(raw) > 262144:
        raise ValueError("registry too large")
    entries = validate_registry(json.loads(raw.decode("utf-8"), object_pairs_hook=unique_fields))
    approved = {(entry["code_sha"], entry["config_hash"]) for entry in entries}
    if target not in approved or rollback not in approved:
        raise ValueError("unregistered target or rollback")
    return {"status": "registry_matched", "registry_sha256": hashlib.sha256(raw).hexdigest(),
            "target": list(target), "rollback": list(rollback)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify an approved local-display producer identity")
    parser.add_argument("--code-sha", required=True)
    parser.add_argument("--config-hash", required=True)
    parser.add_argument("--registry", default=None, help="Override registry path")
    parser.add_argument("--rollback-code-sha")
    parser.add_argument("--rollback-config-hash")
    args = parser.parse_args(argv)
    if args.rollback_code_sha is not None or args.rollback_config_hash is not None:
        try:
            result = registered_plan(args.registry, (args.code_sha, args.config_hash),
                                     (args.rollback_code_sha, args.rollback_config_hash))
        except (OSError, TypeError, ValueError, RecursionError):
            print(json.dumps({"status": "blocked"}))
            return 1
        print(json.dumps(result))
        return 0
    result = check_expected_identity(args.code_sha, args.config_hash, path=args.registry)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] == "approved" else 1


if __name__ == "__main__":
    raise SystemExit(main())
