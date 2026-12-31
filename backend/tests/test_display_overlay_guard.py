"""Read-only eligibility checks using synthetic Docker inspect projections."""
import pytest

from scripts import check_display_overlay as guard


@pytest.mark.parametrize("wrong", ["", "scheduler", "worker", "api"])
def test_requires_existing_passive_display_stack(monkeypatch, wrong):
    def inspect(name, projection):
        role = name.split("-")[1]
        assert name == f"demo-{role}-1"
        assert "SCHEDULER_ENABLED=false" in projection
        return [role, "demo", "true"] + (["display", "disabled"] if role != wrong else ["display"])

    monkeypatch.setattr(guard, "inspect", inspect)
    assert guard.display_ok("demo") is (not wrong)


@pytest.mark.parametrize("field,value", [
    (None, ""), (0, "worker"), (1, "other"), (2, "false"), (3, "postgres:15-alpine"),
    (4, "false"), (5, "other-volume"), (5, ""),
])
def test_rejects_wrong_database_or_custom_command(monkeypatch, field, value):
    def inspect(name, projection):
        assert name == "existing-db-1"
        assert ".Config.Cmd" in projection and ".Mounts" in projection
        fields = ["db", "existing", "true", "postgres:16-alpine", "true", "data"]
        if field is not None:
            fields[field] = value
        return fields

    monkeypatch.setattr(guard, "inspect", inspect)
    assert guard.postgres_ok("existing", "data") is (field is None)


def _plan():
    return {"status": "registry_matched", "registry_sha256": "d" * 64,
            "target": ["a" * 40, "b" * 64], "rollback": ["c" * 40, "f" * 64]}


@pytest.mark.parametrize("phase,change", [
    ("before", ""), ("after", ""), ("after", "worker_file"), ("before", "wrong_id"),
    ("after", "swapped"), ("after", "writable"), ("before", "missing_config"),
    ("after", "wrong_project"), ("before", "unknown"), ("after", "extra_replica"),
    ("before", "late_replica"), ("before", "changed_contents"), ("after", "conflict"),
    ("before", "missing_revision"), ("after", "duplicate_revision"),
])
def test_three_roles_must_match_the_selected_phase(monkeypatch, phase, change):
    plan = _plan()
    code, config = plan["rollback" if phase == "before" else "target"]
    seen = []
    ids = {"api": "1" * 64, "worker": "2" * 64, "scheduler": "3" * 64}

    def inspect(name, projection):
        role = name.split("-")[1]
        assert "GIT_COMMIT_SHA=" + code in projection
        assert "SHADOW_SYNC_CODE_SHA=" + code in projection
        assert "SHADOW_SYNC_CONFIG_HASH=" + config in projection
        assert "SHADOW_SYNC_ENABLED=true" in projection
        assert "bundle_identity_registry.json" in projection and ".RW" in projection
        fields = [role, "demo", "true", ids[role], "display", "disabled", "code", "config", "enabled", "readonly", "revision"]
        if role == "worker" and change == "missing_revision":
            fields.remove("revision")
        if role == "scheduler" and change == "duplicate_revision":
            fields.append("revision")
        if role == "api" and change == "wrong_id":
            fields.remove("code")
        if role == "worker" and change == "missing_config":
            fields.remove("config")
        if role == "api" and change == "wrong_project":
            fields[1] = "other"
        if role == "worker" and change == "swapped" and ids["worker"] in seen:
            fields[3] = "4" * 64
        if role == "scheduler" and change == "writable":
            fields.remove("readonly")
        if role == "scheduler" and change in ("unknown", "conflict"):
            fields.append(change)
        return fields

    def registry_hash(container):
        if change == "changed_contents" and container in seen:
            return "e" * 64
        seen.append(container)
        return "e" * 64 if container == ids["worker"] and change == "worker_file" else "d" * 64

    def running(project):
        assert project == "demo"
        extra = change == "extra_replica" or (change == "late_replica" and seen)
        return sorted([*ids.items(), *([("worker", "7" * 64)] if extra else [])])

    monkeypatch.setattr(guard, "running_roles", running, raising=False)

    monkeypatch.setattr(guard, "inspect", inspect)
    monkeypatch.setattr(guard, "registry_hash", registry_hash)
    assert guard.producers_ok("demo", phase, plan) is (not change)
    if not change:
        assert set(seen) == set(ids.values()) and len(seen) == 6


@pytest.mark.parametrize("change", ["status", "registry_sha256", "rollback", "target", "phase"])
def test_invalid_plan_never_calls_docker(monkeypatch, change):
    plan = _plan()
    if change != "phase":
        plan[change] = "untrusted"
    monkeypatch.setattr(guard, "inspect", lambda *args: pytest.fail("invalid plan used"))
    assert not guard.producers_ok("demo", None if change == "phase" else "before", plan)


def test_execution_revalidates_both_identities_plan_digest_and_duplicate_keys(tmp_path):
    import hashlib
    import json
    from app.workspace.bundle_identity import DEFAULT_REGISTRY

    raw = DEFAULT_REGISTRY.read_bytes()
    path = tmp_path / "reviewed.json"
    path.write_bytes(raw)
    target, rollback = json.loads(raw)["identities"][-2:]
    plan = {"status": "registry_matched", "registry_sha256": hashlib.sha256(raw).hexdigest(),
            "target": [target["code_sha"], target["config_hash"]],
            "rollback": [rollback["code_sha"], rollback["config_hash"]]}
    data = json.dumps(plan).encode()
    pin = hashlib.sha256(data).hexdigest()
    assert guard.checked_plan(data, pin, path) == plan
    for supplied_pin, registry in ((pin, None), (None, path)):
        with pytest.raises(ValueError):
            guard.checked_plan(data, supplied_pin, registry)
    for wrong in ("target", "rollback", "registry_sha256"):
        changed = {**plan, wrong: "f" * 64 if wrong == "registry_sha256" else ["a" * 40, "b" * 64]}
        bad = json.dumps(changed).encode()
        with pytest.raises(ValueError):
            guard.checked_plan(bad, hashlib.sha256(bad).hexdigest(), path)
    duplicate = b'{"status":"fake",' + data[1:]
    with pytest.raises(ValueError):
        guard.checked_plan(duplicate, hashlib.sha256(duplicate).hexdigest(), path)
    switched = json.dumps({**plan, "target": plan["rollback"], "rollback": plan["target"]}).encode()
    with pytest.raises(ValueError):
        guard.checked_plan(switched, pin, path)
    path.write_bytes(raw + b"\n")
    with pytest.raises(ValueError):
        guard.checked_plan(data, pin, path)


def test_running_roles_uses_only_project_service_labels(monkeypatch):
    from types import SimpleNamespace

    def docker(args, **kwargs):
        assert "label=com.docker.compose.project=demo" in args
        assert "--no-trunc" in args and "--all" not in args
        return SimpleNamespace(stdout=b"api|a\nworker|b\nworker|c\nscheduler|s\ndb|d\n")

    monkeypatch.setattr(guard.subprocess, "run", docker)
    assert guard.running_roles("demo") == [("api", "a"), ("scheduler", "s"), ("worker", "b"), ("worker", "c")]


def test_every_monitored_environment_key_emits_unexpected_value_marker():
    projection = guard.producer_projection("a" * 40, "b" * 64)
    for key in ("GIT_COMMIT_SHA", "SHADOW_SYNC_CODE_SHA", "SHADOW_SYNC_CONFIG_HASH", "SHADOW_SYNC_ENABLED",
                "SCHEDULER_ENABLED", "WORKSPACE_RESEARCH_SOURCE"):
        assert f'upper (index (split . "=") 0)) "{key}"' in projection
    assert "|conflict" in projection


@pytest.mark.parametrize("defect", ["", "worker", "scheduler", "replica", "changed", "conflict", "writable", "missing_revision"])
def test_explicit_api_topology_rejects_residual_or_changed_roles(monkeypatch, defect):
    data = _plan()
    cid = "a" * 64
    fields = ["api", "demo", "true", cid, "code", "config", "disabled", "display", "enabled", "readonly", "revision"]
    if defect == "missing_revision":
        fields.remove("revision")
    if defect == "conflict":
        fields.append("conflict")
    if defect == "writable":
        fields.remove("readonly")
    members = [("api", cid)]
    if defect in ("worker", "scheduler", "replica"):
        members.append(("api" if defect == "replica" else defect, "b" * 64))
    monkeypatch.setattr(guard, "running_roles", lambda project: members)
    monkeypatch.setattr(guard, "inspect", lambda *args: fields)
    values = iter([data["registry_sha256"], "c"*64 if defect == "changed" else data["registry_sha256"]])
    monkeypatch.setattr(guard, "registry_hash", lambda c: next(values))
    assert guard.producers_ok("demo", "after", data, api_only=True) is (not defect)


@pytest.mark.parametrize("residual", [False, True])
def test_display_single_api_rechecks_project(monkeypatch, residual):
    cid = "a" * 64
    initial = [("api", cid)]
    captures = iter([initial, initial + ([("worker", "b" * 64)] if residual else [])])
    monkeypatch.setattr(guard, "running_roles", lambda project: next(captures))
    monkeypatch.setattr(guard, "inspect", lambda *args: ["api", "demo", "true", "disabled", "display", cid])
    assert guard.display_ok("demo", api_only=True) is not residual
