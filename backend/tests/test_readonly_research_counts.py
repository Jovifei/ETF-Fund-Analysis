import importlib.util
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from app.workspace.local_stability import RESEARCH_TABLES, _cloud

spec = importlib.util.spec_from_file_location("readonly_probe", Path(__file__).parents[2] / "scripts" / "capture_research_counts_readonly.py")
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class Result:
    def __init__(self, value): self.value = value
    def scalar_one(self): return self.value
    def scalars(self): return iter(self.value)
    def one(self): return self.value


class Connection:
    def __init__(self): self.queries = []
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def execute(self, query, args=None):
        sql = str(query)
        self.queries.append((sql, args))
        if sql.startswith("SHOW transaction_read_only"): return Result("on")
        if sql.startswith("SHOW transaction_isolation"): return Result("repeatable read")
        if "SELECT oid" in sql: return Result(123)
        if "pg_postmaster_start_time" in sql: return Result(datetime(2026, 1, 1, tzinfo=timezone.utc))
        if "SELECT stats_reset" in sql: return Result(None)
        if "alembic_version" in sql: return Result(["abc"])
        if "pg_stat_user_tables" in sql: return Result((1, 2, 3, 4, 5))
        if sql.startswith("SELECT count(*)"): return Result(6)
        assert sql.startswith("SET ")
        return Result(None)


def test_probe_emits_fourteen_exact_aggregates_inside_readonly_transaction():
    connection = Connection()
    engine = SimpleNamespace(dialect=SimpleNamespace(name="postgresql"), connect=lambda: connection)
    result = probe.capture(engine)
    _cloud(result)
    assert set(probe.TABLES) == set(RESEARCH_TABLES)
    assert connection.queries[0][0] == "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"
    counts = [q for q, _ in connection.queries if q.startswith("SELECT count(*)")]
    assert counts == ['SELECT count(*) FROM public."' + name + '"' for name in RESEARCH_TABLES]
    stats = [args for q, args in connection.queries if "pg_stat_user_tables" in q]
    assert stats == [{"name": name} for name in RESEARCH_TABLES]


def test_probe_rejects_non_postgresql_without_connecting():
    engine = SimpleNamespace(dialect=SimpleNamespace(name="sqlite"), connect=lambda: pytest.fail("must not connect"))
    with pytest.raises(ValueError, match="postgresql_required"):
        probe.capture(engine)


def test_probe_rejects_missing_or_invalid_metrics():
    connection = Connection()
    execute = connection.execute
    def bad(query, args=None):
        if "pg_stat_user_tables" in str(query): return Result((1, None, 3, 4, 5))
        return execute(query, args)
    connection.execute = bad
    engine = SimpleNamespace(dialect=SimpleNamespace(name="postgresql"), connect=lambda: connection)
    with pytest.raises(ValueError, match="invalid_metric"):
        probe.capture(engine)
