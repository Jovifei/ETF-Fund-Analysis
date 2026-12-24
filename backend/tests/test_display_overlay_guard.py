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
