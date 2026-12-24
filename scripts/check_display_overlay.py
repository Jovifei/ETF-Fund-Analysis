"""Read-only check for the two opt-in overlays. Does not authorize a release."""

import argparse
import subprocess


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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["display", "postgres"])
    parser.add_argument("project")
    parser.add_argument("--volume")
    args = parser.parse_args()
    try:
        ok = display_ok(args.project) if args.mode == "display" else postgres_ok(args.project, args.volume)
    except (OSError, subprocess.SubprocessError, UnicodeError):
        ok = False
    if not ok:
        raise SystemExit("BLOCK: unverified overlay prerequisites")
    print("Matched existing container settings only. Release checks still required.")


if __name__ == "__main__":
    main()
