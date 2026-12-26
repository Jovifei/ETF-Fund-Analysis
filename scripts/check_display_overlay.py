"""Read-only check for the two opt-in overlays. Does not authorize a release."""

import argparse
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


def display_ok(project):
    for role in ("api", "worker", "scheduler"):
        fields = inspect(f"{project}-{role}-1", DISPLAY)
        if fields[:3] != [role, project, "true"] or sorted(fields[3:]) != ["disabled", "display"]:
            return False
    return True


def postgres_ok(project, volume):
    expected = ["db", project, "true", "postgres:16-alpine", "true", volume]
    return bool(volume) and inspect(f"{project}-db-1", POSTGRES) == expected


REGISTRY = "/app/config/bundle_identity_registry.json"


def registry_hash(container):
    result = subprocess.run(
        ["docker", "exec", "--", container, "sha256sum", REGISTRY],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10, check=True,
    )
    fields = result.stdout.decode().split()
    return fields[0] if len(fields) == 2 and fields[1] == REGISTRY else None


def producers_ok(project, phase, plan):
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
    projection = (
        '|{{.Id}}' + DISPLAY +
        '{{range .Config.Env}}{{if eq . "SHADOW_SYNC_CODE_SHA=' + code + '"}}|code'
        '{{else if eq . "SHADOW_SYNC_CONFIG_HASH=' + config + '"}}|config'
        '{{else if eq . "SHADOW_SYNC_ENABLED=true"}}|enabled{{end}}{{end}}'
        '{{range .Mounts}}{{if and (eq .Destination "' + REGISTRY + '") (eq .Type "bind") (not .RW)}}'
        '|readonly{{end}}{{end}}'
    )
    expected = ["code", "config", "disabled", "display", "enabled", "readonly"]
    checked = {}
    for role in ("api", "worker", "scheduler"):
        name = f"{project}-{role}-1"
        fields = inspect(name, projection)
        if (len(fields) != 10 or fields[:3] != [role, project, "true"]
                or not re.fullmatch("[0-9a-f]{64}", fields[3]) or sorted(fields[4:]) != expected):
            return False
        if registry_hash(fields[3]) != plan["registry_sha256"]:
            return False
        checked[name] = fields
    # Reject a recreation or a name swap while the three files were being read.
    return all(inspect(name, projection) == fields for name, fields in checked.items())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["display", "postgres", "producers"])
    parser.add_argument("project")
    parser.add_argument("--volume")
    parser.add_argument("--phase", choices=("before", "after"))
    args = parser.parse_args()
    try:
        if args.mode == "producers":
            raw = sys.stdin.buffer.read(4097)
            ok = len(raw) <= 4096 and producers_ok(args.project, args.phase, json.loads(raw.decode("utf-8")))
        else:
            ok = display_ok(args.project) if args.mode == "display" else postgres_ok(args.project, args.volume)
    except (OSError, subprocess.SubprocessError, ValueError, RecursionError):
        ok = False
    if not ok:
        raise SystemExit("BLOCK: unverified overlay prerequisites")
    print("Matched existing container settings only. Release checks still required.")


if __name__ == "__main__":
    main()
