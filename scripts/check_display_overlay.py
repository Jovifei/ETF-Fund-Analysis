"""Read-only check for the two opt-in overlays. Does not authorize a release."""

import argparse
import hashlib
import json
import re
import subprocess
import sys


IDENTITY = (
    '{{index .Config.Labels "com.docker.compose.service"}}|'
    '{{index .Config.Labels "com.docker.compose.project"}}|{{.State.Running}}'
)
DISPLAY = (
    '{{range .Config.Env}}{{if eq . "WORKSPACE_RESEARCH_SOURCE=local_bundle"}}|display'
    '{{else if eq . "SCHEDULER_ENABLED=false"}}|disabled{{end}}{{end}}'
)
POSTGRES = (
    '|{{.Config.Image}}|{{eq (json .Config.Cmd) `["postgres"]`}}'
    '{{range .Mounts}}{{if and (eq .Type "volume") (eq .Destination "/var/lib/postgresql/data") .RW}}'
    '|{{.Name}}{{end}}{{end}}'
)


def inspect(name, projection):
    result = subprocess.run(
        ["docker", "container", "inspect", "--format", IDENTITY + projection, "--", name],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10, check=True,
    )
    return result.stdout.decode().strip().split("|")


def display_ok(project, *, api_only=False):
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", project):
        return False
    roles = ("api",) if api_only else ROLES
    if api_only:
        initial = running_roles(project)
        if [role for role, _ in initial] != ["api"]:
            return False
    for role in roles:
        fields = inspect(f"{project}-{role}-1", DISPLAY + ("|{{.Id}}" if api_only else ""))
        if api_only and (not fields or fields.pop() != initial[0][1]):
            return False
        if fields[:3] != [role, project, "true"] or sorted(fields[3:]) != ["disabled", "display"]:
            return False
    return not api_only or running_roles(project) == initial


def postgres_ok(project, volume):
    expected = ["db", project, "true", "postgres:16-alpine", "true", volume]
    return bool(volume) and inspect(f"{project}-db-1", POSTGRES) == expected


REGISTRY = "/app/config/bundle_identity_registry.json"


ROLES = ("api", "worker", "scheduler")


def checked_plan(raw, reviewed_sha256, registry):
    """Bind both phases to a separately pinned plan and the reviewed registry bytes."""
    if not registry or not 0 < len(raw) <= 4096 or hashlib.sha256(raw).hexdigest() != reviewed_sha256:
        raise ValueError("unreviewed plan")
    if __package__:
        from .check_bundle_identity import registered_plan, unique_fields
    else:
        from check_bundle_identity import registered_plan, unique_fields
    plan = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_fields)
    if not isinstance(plan, dict):
        raise ValueError("invalid plan")
    for key in ("target", "rollback"):
        pair = plan.get(key)
        if not isinstance(pair, list) or len(pair) != 2 or not all(isinstance(v, str) for v in pair):
            raise ValueError("invalid identity pair")
    expected = registered_plan(registry, tuple(plan["target"]), tuple(plan["rollback"]))
    if plan != expected:
        raise ValueError("registry or plan changed")
    return plan


def running_roles(project):
    result = subprocess.run(
        ["docker", "ps", "--no-trunc", "--filter", "label=com.docker.compose.project=" + project,
         "--format", '{{.Label "com.docker.compose.service"}}|{{.ID}}'],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10, check=True,
    )
    rows = []
    for line in result.stdout.decode().splitlines():
        role, identity = line.split("|")
        if role in ROLES:
            rows.append((role, identity))
    return sorted(rows)


def producer_projection(code, config):
    expected = {
        "WORKSPACE_RESEARCH_SOURCE": ("local_bundle", "display"),
        "SCHEDULER_ENABLED": ("false", "disabled"),
        # Same producer metadata required by observe_local_cadence. The image has its own OCI revision.
        "GIT_COMMIT_SHA": (code, "revision"),
        "SHADOW_SYNC_CODE_SHA": (code, "code"),
        "SHADOW_SYNC_CONFIG_HASH": (config, "config"),
        "SHADOW_SYNC_ENABLED": ("true", "enabled"),
    }
    # Emit only constant markers, including conflicting and case-variant keys.
    checks = "".join(
        '{{if eq . "' + key + '=' + value + '"}}|' + marker
        + '{{else if eq (upper (index (split . "=") 0)) "' + key + '"}}|conflict{{end}}'
        for key, (value, marker) in expected.items()
    )
    return (
        '|{{.Id}}{{range .Config.Env}}' + checks + '{{end}}'
        '{{range .Mounts}}{{if and (eq .Destination "' + REGISTRY + '") (eq .Type "bind") (not .RW)}}'
        '|readonly{{end}}{{end}}'
    )


def registry_hash(container):
    result = subprocess.run(
        ["docker", "exec", "--", container, "sha256sum", REGISTRY],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10, check=True,
    )
    fields = result.stdout.decode().split()
    return fields[0] if len(fields) == 2 and fields[1] == REGISTRY else None


def producers_ok(project, phase, plan, *, api_only=False):
    """Compare a reviewed plan with all running roles, without exposing their environment."""
    if (not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", project) or phase not in ("before", "after")
            or not isinstance(plan, dict) or plan.get("status") != "registry_matched"
            or not isinstance(plan.get("registry_sha256"), str)
            or not re.fullmatch("[0-9a-f]{64}", plan["registry_sha256"])):
        return False
    for key in ("target", "rollback"):
        pair = plan.get(key)
        if (not isinstance(pair, list) or len(pair) != 2 or not all(isinstance(v, str) for v in pair)
                or not re.fullmatch("[0-9a-f]{40}", pair[0]) or not re.fullmatch("[0-9a-f]{64}", pair[1])):
            return False

    code, config = plan["rollback" if phase == "before" else "target"]
    projection = producer_projection(code, config)
    expected = ["code", "config", "disabled", "display", "enabled", "readonly", "revision"]
    initial = running_roles(project)
    checked = {}
    for role in (("api",) if api_only else ROLES):
        name = f"{project}-{role}-1"
        fields = inspect(name, projection)
        if (len(fields) != 4 + len(expected) or fields[:3] != [role, project, "true"]
                or not re.fullmatch("[0-9a-f]{64}", fields[3]) or sorted(fields[4:]) != expected):
            return False
        if registry_hash(fields[3]) != plan["registry_sha256"]:
            return False
        checked[name] = fields
    required = sorted((fields[0], fields[3]) for fields in checked.values())
    if initial != required:
        return False
    # Recheck the bind contents too. An in-place edit need not change the ID.
    for name, fields in checked.items():
        if inspect(name, projection) != fields or registry_hash(fields[3]) != plan["registry_sha256"]:
            return False
    return running_roles(project) == required


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["display", "postgres", "producers"])
    parser.add_argument("project")
    parser.add_argument("--volume")
    parser.add_argument("--phase", choices=("before", "after"))
    parser.add_argument("--plan-sha256")
    parser.add_argument("--registry")
    parser.add_argument("--api-only", action="store_true", help="Require exactly one display API and no background roles")
    args = parser.parse_args()
    if args.api_only and args.mode == "postgres":
        parser.error("API topology does not configure PostgreSQL")
    try:
        if args.mode == "producers":
            raw = sys.stdin.buffer.read(4097)
            plan = checked_plan(raw, args.plan_sha256, args.registry)
            ok = producers_ok(args.project, args.phase, plan, api_only=args.api_only)
        else:
            ok = (display_ok(args.project, api_only=args.api_only) if args.mode == "display"
                  else postgres_ok(args.project, args.volume))
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, RecursionError, ImportError):
        ok = False
    if not ok:
        raise SystemExit("BLOCK: unverified overlay prerequisites")
    print("Matched existing container settings only. Release checks still required.")


if __name__ == "__main__":
    main()
