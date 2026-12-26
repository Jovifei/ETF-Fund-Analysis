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
    ("after", "wrong_project"), ("before", "unknown"),
])
def test_three_roles_must_match_the_selected_phase(monkeypatch, phase, change):
    plan = _plan()
    code, config = plan["rollback" if phase == "before" else "target"]
    seen = []
    ids = {"api": "1" * 64, "worker": "2" * 64, "scheduler": "3" * 64}

    def inspect(name, projection):
        role = name.split("-")[1]
        assert "SHADOW_SYNC_CODE_SHA=" + code in projection
        assert "SHADOW_SYNC_CONFIG_HASH=" + config in projection
        assert "SHADOW_SYNC_ENABLED=true" in projection
        assert "bundle_identity_registry.json" in projection and ".RW" in projection
        fields = [role, "demo", "true", ids[role], "display", "disabled", "code", "config", "enabled", "readonly"]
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
        if role == "scheduler" and change == "unknown":
            fields.append("extra")
        return fields

    def registry_hash(container):
        seen.append(container)
        return "e" * 64 if container == ids["worker"] and change == "worker_file" else "d" * 64

    monkeypatch.setattr(guard, "inspect", inspect)
    monkeypatch.setattr(guard, "registry_hash", registry_hash)
    assert guard.producers_ok("demo", phase, plan) is (not change)
    if not change:
        assert set(seen) == set(ids.values())


@pytest.mark.parametrize("change", ["status", "registry_sha256", "rollback", "target", "phase"])
def test_invalid_plan_never_calls_docker(monkeypatch, change):
    plan = _plan()
    if change != "phase":
        plan[change] = "untrusted"
    monkeypatch.setattr(guard, "inspect", lambda *args: pytest.fail("invalid plan used"))
    assert not guard.producers_ok("demo", None if change == "phase" else "before", plan)
