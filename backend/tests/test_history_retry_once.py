"""One opt-in per-code recovery preserves provider audit and quality gates."""
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.base import Base
from app.models import DailyBar, Instrument, ProviderAudit
from app.providers.base import CapabilityUnavailable, MarketProvider, ProviderError
from app.providers.composite import CompositeProvider
from app.providers.types import BarRecord
from app.services.market_service import MarketService
from app.services.task_outcome import normalize_outcome


class PublicAdapter(MarketProvider):
    def __init__(self, name, errors=(), price_only=False):
        self.name, self.errors, self.price_only, self.calls = name, list(errors), price_only, []
    def list_instruments(self, codes=None): return []
    def fetch_spot_quotes(self, codes): return []
    def fetch_daily_bars(self, code, start, end):
        self.calls.append((code, start, end))
        if self.errors:
            error = self.errors.pop(0)
            if error is not None: raise error
        return [BarRecord(ts_code=code, trade_date=end, open=1.2, high=1.3, low=1.1, close=1.2,
            volume=None if self.price_only else 1000, amount=None if self.price_only else 1200,
            source="akshare:sina:v101" if self.price_only else "tencent:stock_zh_a_hist_tx:v101")]


@pytest.fixture
def history_db(monkeypatch):
    monkeypatch.setattr("app.services.settlement.settled_session", lambda *a, **k: date(2026, 10, 15))
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(Instrument(ts_code="510300.SH", symbol="510300", name="synthetic")); db.flush()
        yield db
    engine.dispose()


def run(db, fallback, *, enabled=True, provider_name="public_composite", primary=True):
    adapters = ([PublicAdapter("akshare", price_only=True)] if primary else []) + [fallback]
    provider = CompositeProvider(adapters)
    result = MarketService(provider, Settings(_env_file=None, market_provider=provider_name)).refresh_daily_bars(
        db, codes=["510300.SH"], run_id="synthetic-retry", retry_history_once=enabled)
    return normalize_outcome(result), adapters


def test_one_retry_recovers_one_same_source_batch_and_preserves_first_audit(history_db):
    fallback = PublicAdapter("tencent", errors=[ProviderError("synthetic unavailable"), None])
    result, adapters = run(history_db, fallback)
    assert result["status"] == "succeeded" and result["price_only"] == 0
    assert len(fallback.calls) == 2 and fallback.calls[0] == fallback.calls[1]
    assert result["coverage"][0]["attempts"] == 2
    assert result["attempt_counts"] == [{"ts_code": "510300.SH", "attempts": 2}]
    assert history_db.scalar(select(DailyBar)).source == "tencent:stock_zh_a_hist_tx:v101"
    audits = history_db.scalars(select(ProviderAudit).order_by(ProviderAudit.id)).all()
    assert len(audits) == 4
    assert [(a.provider, a.status) for a in audits] == [("akshare", "partial"), ("tencent", "failed"),
        ("akshare", "quality_fallback"), ("tencent", "fallback_used")]


@pytest.mark.parametrize("reason", ["unsupported", "RATE_LIMITED", "PERMISSION_OR_CREDENTIALS_DENIED", "CREDENTIALS_MISSING"])
def test_explicit_restrictions_or_unsupported_do_not_retry(history_db, reason):
    error = CapabilityUnavailable("endpoint absent") if reason == "unsupported" else ProviderError("synthetic restriction", safe_code=reason)
    fallback = PublicAdapter("tencent", errors=[error, None])
    result, _ = run(history_db, fallback)
    assert len(fallback.calls) == 1 and result["status"] == "partial"
    assert result["attempt_counts"][0]["attempts"] == 1


@pytest.mark.parametrize("enabled,provider", [(False, "public_composite"), (True, "mock"), (True, "tushare")])
def test_no_retry_without_opt_in_or_outside_public_scope(history_db, enabled, provider):
    fallback = PublicAdapter("tencent", errors=[ProviderError("synthetic unavailable"), None])
    result, _ = run(history_db, fallback, enabled=enabled, provider_name=provider)
    assert len(fallback.calls) == 1


def test_pure_quantity_unknown_without_failed_trace_does_not_retry(history_db):
    fallback = PublicAdapter("tencent", price_only=True)
    result, _ = run(history_db, fallback)
    assert len(fallback.calls) == 1 and result["status"] == "partial"


def test_second_partial_stays_partial_and_no_third_attempt(history_db):
    fallback = PublicAdapter("tencent", errors=[ProviderError("synthetic one"), ProviderError("synthetic two"), None])
    result, _ = run(history_db, fallback)
    assert len(fallback.calls) == 2 and result["status"] == "partial" and result["price_only"] == 1
    assert history_db.scalar(select(DailyBar)).volume is None
    assert len(history_db.scalars(select(ProviderAudit)).all()) == 4


def test_whole_first_fetch_failure_can_recover_once(history_db):
    fallback = PublicAdapter("tencent", errors=[ProviderError("synthetic unavailable"), None])
    result, _ = run(history_db, fallback, primary=False)
    assert result["status"] == "succeeded" and len(fallback.calls) == 2
    assert [a.status for a in history_db.scalars(select(ProviderAudit).order_by(ProviderAudit.id))] == ["failed", "ok"]


def test_task_layer_forwards_only_explicit_retry_opt_in():
    from app.services.task_service import TaskService
    calls = []
    service = SimpleNamespace(_bind_runtime_provider=lambda *a: None, _ensure_instruments=lambda *a: None,
        market=SimpleNamespace(refresh_daily_bars=lambda *a, **k: calls.append(k) or {}))
    TaskService._execute(service, None, "refresh_bars", "synthetic", retry_history_once=True)
    assert calls[-1]["retry_history_once"] is True
    TaskService._execute(service, None, "refresh_bars", "synthetic")
    assert "retry_history_once" not in calls[-1]


def test_already_complete_same_source_material_does_not_retry(history_db):
    fallback = PublicAdapter("tencent")
    result, _ = run(history_db, fallback)
    assert result["status"] == "succeeded" and len(fallback.calls) == 1
    assert result["attempt_counts"][0]["attempts"] == 1


class DelayedHistory(PublicAdapter):
    def __init__(self, *, recovers):
        super().__init__("tencent")
        self.recovers = recovers

    def fetch_daily_bars(self, code, start, end):
        rows = super().fetch_daily_bars(code, start, end)
        if not self.recovers or len(self.calls) == 1:
            rows[0].trade_date = end - timedelta(days=1)
        return rows


def test_one_retry_recovers_missing_target_date_and_keeps_original_partial_audit(history_db):
    fallback = DelayedHistory(recovers=True)

    result, _ = run(history_db, fallback)

    assert result["status"] == "succeeded" and result["coverage_complete"] is True
    assert result["ingestion_policy"] == "daily-batch-v1.0.6-window-target-retry"
    assert len(fallback.calls) == 2 and fallback.calls[0] == fallback.calls[1]
    assert result["coverage"][0]["received_through"] == "2026-10-15"
    assert result["coverage"][0]["attempts"] == 2
    audits = history_db.scalars(select(ProviderAudit).order_by(ProviderAudit.id)).all()
    assert [(row.provider, row.status, row.reason) for row in audits] == [
        ("akshare", "quality_fallback", "price_only_units_unverified"),
        ("tencent", "fallback_partial", "target_date_missing"),
        ("akshare", "quality_fallback", "price_only_units_unverified"),
        ("tencent", "fallback_used", None),
    ]


def test_missing_target_after_retry_stays_failed_without_relabeling_old_bars(history_db):
    fallback = DelayedHistory(recovers=False)

    result, _ = run(history_db, fallback)

    assert result["status"] == "failed" and result["coverage_complete"] is False
    assert len(fallback.calls) == 2
    assert result["coverage"] == [{"ts_code": "510300.SH", "received_through": "2026-10-14",
                                   "complete": False, "attempts": 2}]
    assert [row.trade_date for row in history_db.scalars(select(DailyBar))] == [date(2026, 10, 14)]
    audits = history_db.scalars(select(ProviderAudit).order_by(ProviderAudit.id)).all()
    assert len(audits) == 4
    assert [row.reason for row in audits if row.provider == "tencent"] == ["target_date_missing"] * 2


@pytest.mark.parametrize("enabled,provider", [(False, "public_composite"), (True, "mock"), (True, "tushare")])
def test_missing_target_does_not_retry_without_existing_public_opt_in(history_db, enabled, provider):
    fallback = DelayedHistory(recovers=True)
    result, _ = run(history_db, fallback, enabled=enabled, provider_name=provider)
    assert len(fallback.calls) == 1
    assert result["status"] == "failed" and result["coverage_complete"] is False


@pytest.mark.parametrize("reason", ["RATE_LIMITED", "PERMISSION_OR_CREDENTIALS_DENIED",
                                  "CREDENTIALS_MISSING", "INVALID_RESPONSE_SCHEMA"])
def test_missing_target_does_not_override_explicit_provider_restriction(history_db, reason):
    restricted = PublicAdapter("restricted-public", errors=[ProviderError("fixture", safe_code=reason)])
    stale = DelayedHistory(recovers=True)
    provider = CompositeProvider([restricted, stale])

    result = MarketService(provider, Settings(_env_file=None, market_provider="public_composite")).refresh_daily_bars(
        history_db, codes=["510300.SH"], retry_history_once=True)

    assert normalize_outcome(result)["status"] == "failed"
    assert result["coverage_complete"] is False
    assert len(restricted.calls) == len(stale.calls) == 1


@pytest.mark.parametrize("code", ["RATE_LIMITED", "PERMISSION_OR_CREDENTIALS_DENIED",
    "CREDENTIALS_MISSING", "ENDPOINT_UNAVAILABLE", "UPSTREAM_REJECTED", "UPSTREAM_HTTP_REJECTED",
    "INVALID_RESPONSE_SCHEMA", "RESPONSE_TOO_LARGE"])
def test_any_explicit_restriction_blocks_retry_even_with_another_generic_failure(history_db, code):
    restricted = PublicAdapter("restricted-public", errors=[ProviderError("synthetic", safe_code=code), None])
    generic = PublicAdapter("tencent", errors=[ProviderError("synthetic generic"), None])
    provider = CompositeProvider([PublicAdapter("akshare", price_only=True), restricted, generic])
    result = MarketService(provider, Settings(_env_file=None, market_provider="public_composite")).refresh_daily_bars(
        history_db, codes=["510300.SH"], retry_history_once=True)
    assert normalize_outcome(result)["status"] == "partial"
    assert len(restricted.calls) == len(generic.calls) == 1


@pytest.mark.parametrize("case,response_date,stored_date,status", [
    ("stale_response", "2026-10-14", "2026-10-15", "failed"),
    ("unverified_tail", "2026-10-15", "2026-10-14", "partial"),
    ("mixed_adjustment", "2026-10-15", None, "succeeded"),
    ("missing_quantity", "2026-10-14", None, "failed"),
    ("provider_failure", None, "2026-10-15", "failed"),
    ("invalid_response", None, "2026-10-15", "failed"),
    ("future_stored", "2026-10-15", None, "succeeded"),
])
def test_response_coverage_is_distinct_from_stored_shared_history(history_db, case, response_date, stored_date, status):
    target = date(2026, 10, 15)
    instrument = history_db.scalar(select(Instrument))
    seed_date = target - timedelta(days=1) if case in {"unverified_tail", "mixed_adjustment"} else target
    if case == "future_stored":
        seed_date = target + timedelta(days=1)
    history_db.add(DailyBar(instrument_id=instrument.id, trade_date=seed_date,
        adjust="qfq" if case == "mixed_adjustment" else "none", open=1.2, high=1.3, low=1.1,
        close=1.2, volume=None if case == "missing_quantity" else 1000, amount=1200,
        source="tencent:stock_zh_a_hist_tx:v101", quality_hash="a"*64))
    history_db.flush()
    if case == "provider_failure":
        adapter = PublicAdapter("tencent", errors=[ProviderError("private upstream detail")])
    elif case == "invalid_response":
        class InvalidHistory(PublicAdapter):
            def fetch_daily_bars(self, *args):
                rows = super().fetch_daily_bars(*args)
                rows[0].high = 0.5
                return rows
        adapter = InvalidHistory("tencent")
    elif case in {"stale_response", "missing_quantity"}:
        adapter = DelayedHistory(recovers=False)
    else:
        adapter = PublicAdapter("akshare", price_only=case == "unverified_tail")
    result, _ = run(history_db, adapter, enabled=False, primary=False)
    assert result["status"] == status
    assert len(adapter.calls) == 1
    assert result["response_target_completed"] == int(response_date == target.isoformat())
    assert result["stored_qualified_target_completed"] == int(stored_date == target.isoformat())
    diagnostics = result["coverage_diagnostics"]
    assert diagnostics["basis"] == "validated_response_vs_stored_shared_history_v1"
    row, = diagnostics["rows"]
    assert row["ts_code"] == "510300.SH"
    assert row["response_received_through"] == response_date
    assert row["response_status"] == ("validated" if response_date is not None else "unavailable")
    assert row["stored_qualified_through"] == stored_date
    assert row["response_target_complete"] is (response_date == target.isoformat())
    assert row["stored_qualified_target_complete"] is (stored_date == target.isoformat())
    assert "private" not in str(diagnostics)
    assert history_db.scalar(select(DailyBar).where(DailyBar.trade_date == seed_date,
        DailyBar.adjust == ("qfq" if case == "mixed_adjustment" else "none"))).quality_hash == "a"*64


def test_task_run_persists_daily_observations_without_promoting_failed_refresh(history_db):
    from app.models import TaskRun
    from app.services.execution_policy import TaskExecutionPolicy
    from app.services.task_service import TaskService
    instrument = history_db.scalar(select(Instrument))
    history_db.add(DailyBar(instrument_id=instrument.id, trade_date=date(2026, 10, 15), adjust="none",
        open=1.2, high=1.3, low=1.1, close=1.2, volume=1000, amount=1200,
        source="tencent:stock_zh_a_hist_tx:v101", quality_hash="a"*64))
    history_db.flush()
    adapter = DelayedHistory(recovers=False)
    service = TaskService(Settings(_env_file=None, market_provider="public_composite"),
        provider=CompositeProvider([adapter]), execution_policy=TaskExecutionPolicy(resolve_runtime_provider=False))
    try:
        result = service.run(history_db, "refresh_bars", run_id="daily-observation", codes=["510300.SH"])
        history_db.commit()
        task = history_db.scalar(select(TaskRun).where(TaskRun.run_id == "daily-observation"))
        assert task.status == result["status"] == "failed"
        assert task.result_json["coverage_complete"] is False
        assert task.result_json["response_target_completed"] == 0
        assert task.result_json["stored_qualified_target_completed"] == 1
        assert task.result_json["coverage_diagnostics"] == result["coverage_diagnostics"]
        assert len(adapter.calls) == 1
    finally:
        service.close()


def test_stored_qualification_error_remains_unknown_instead_of_zero(history_db, monkeypatch):
    def unavailable(*args, **kwargs):
        raise ValueError("private stored history detail")
    monkeypatch.setattr("app.providers.data_contract.qualified_research_history", unavailable)
    result, _ = run(history_db, PublicAdapter("tencent"), enabled=False, primary=False)
    assert result["status"] == "succeeded" and result["coverage_complete"] is True
    assert result["response_target_completed"] == 1
    assert result["stored_qualified_target_completed"] is None
    row, = result["coverage_diagnostics"]["rows"]
    assert row["stored_history_status"] == "unavailable" and row["stored_qualified_through"] is None
    assert row["stored_qualified_target_complete"] is None
    assert "private" not in str(result["coverage_diagnostics"])


@pytest.mark.parametrize("failure", ["query", "qualification"])
def test_optional_daily_diagnostic_failure_does_not_break_core_commit(history_db, monkeypatch, failure):
    from sqlalchemy import event, func
    from app.models import TaskRun
    from app.services.execution_policy import TaskExecutionPolicy
    from app.services.task_service import TaskService
    history_db.commit()
    adapter = PublicAdapter("tencent")
    service = TaskService(Settings(_env_file=None, market_provider="public_composite"),
        provider=CompositeProvider([adapter]), execution_policy=TaskExecutionPolicy(resolve_runtime_provider=False))
    rolled_back = []
    engine = history_db.get_bind()
    def query_error(state):
        if "ORDER BY daily_bars.instrument_id" in str(state.statement):
            state.session.connection().exec_driver_sql("SELECT * FROM unavailable_diagnostic_fixture")
    def qualification_error(*args, **kwargs):
        raise RuntimeError("private qualification detail")
    def rollback_savepoint(conn, name, context):
        rolled_back.append(name)
    if failure == "query":
        event.listen(history_db, "do_orm_execute", query_error)
    else:
        monkeypatch.setattr("app.providers.data_contract.qualified_research_history", qualification_error)
    event.listen(engine, "rollback_savepoint", rollback_savepoint)
    try:
        result = service.run(history_db, "refresh_bars", run_id="core-commit-survives", codes=["510300.SH"])
        history_db.commit()
        assert result["status"] == "succeeded" and result["coverage_complete"] is True
        assert result["response_target_completed"] == 1
        assert result["stored_qualified_target_completed"] is None
        row, = result["coverage_diagnostics"]["rows"]
        assert row["stored_history_status"] == "unavailable"
        assert row["stored_qualified_target_complete"] is None
        assert len(rolled_back) == 1
        with Session(engine) as committed:
            assert committed.scalar(select(func.count()).select_from(DailyBar)) == 1
            tasks = committed.scalars(select(TaskRun).where(TaskRun.run_id == "core-commit-survives")).all()
            assert len(tasks) == 1 and tasks[0].status == "succeeded"
            assert tasks[0].result_json["stored_qualified_target_completed"] is None
            assert "private" not in str(tasks[0].result_json)
            assert "unavailable_diagnostic_fixture" not in str(tasks[0].result_json)
        assert len(adapter.calls) == 1
    finally:
        if failure == "query":
            event.remove(history_db, "do_orm_execute", query_error)
        event.remove(engine, "rollback_savepoint", rollback_savepoint)
        service.close()


def test_core_daily_flush_failure_still_fails_and_rolls_back(history_db):
    from sqlalchemy import event, func
    from app.models import EventLog, TaskRun
    from app.services.execution_policy import TaskExecutionPolicy
    from app.services.task_service import TaskExecutionError, TaskService
    history_db.commit()
    service = TaskService(Settings(_env_file=None, market_provider="public_composite"),
        provider=CompositeProvider([PublicAdapter("tencent")]),
        execution_policy=TaskExecutionPolicy(resolve_runtime_provider=False))
    def core_failure(db, context, instances):
        if any(isinstance(item, EventLog) and item.event_type == "bars.updated" for item in db.new):
            raise RuntimeError("private core flush detail")
    event.listen(history_db, "before_flush", core_failure)
    try:
        with pytest.raises(TaskExecutionError):
            service.run(history_db, "refresh_bars", run_id="core-flush-fails", codes=["510300.SH"])
        with Session(history_db.get_bind()) as committed:
            assert committed.scalar(select(func.count()).select_from(DailyBar)) == 0
            task = committed.scalar(select(TaskRun).where(TaskRun.run_id == "core-flush-fails"))
            assert task is not None and task.status == "failed"
            assert "private" not in str(task.result_json)
    finally:
        event.remove(history_db, "before_flush", core_failure)
        service.close()


def test_daily_diagnostic_does_not_start_sqlite_outer_transaction(history_db):
    from sqlalchemy import event
    from app.services.market_service import _daily_coverage_diagnostics
    history_db.commit()
    instrument = history_db.scalar(select(Instrument))
    native = history_db.connection().connection.driver_connection
    assert history_db.in_transaction() and not native.in_transaction
    savepoints = []
    def started(conn, name):
        savepoints.append(name)
    event.listen(history_db.get_bind(), "savepoint", started)
    try:
        result = _daily_coverage_diagnostics(history_db, [instrument], [], date(2026, 10, 15))
        assert result["response_target_completed"] == 0
        assert result["stored_qualified_target_completed"] is None
        assert savepoints == [] and not native.in_transaction
    finally:
        event.remove(history_db.get_bind(), "savepoint", started)


def test_daily_diagnostic_savepoint_does_not_commit_outer_writes(history_db):
    from app.services.market_service import _daily_coverage_diagnostics
    history_db.commit()
    instrument = history_db.scalar(select(Instrument))
    instrument.name = "uncommitted fixture"
    history_db.flush()
    result = _daily_coverage_diagnostics(history_db, [instrument], [], date(2026, 10, 15))
    assert result["stored_qualified_target_completed"] == 0
    history_db.rollback()
    with Session(history_db.get_bind()) as committed:
        assert committed.scalar(select(Instrument.name)) == "synthetic"


def test_diagnostic_does_not_hide_loss_of_the_core_transaction(history_db):
    from sqlalchemy import event
    from sqlalchemy.exc import SQLAlchemyError
    history_db.commit()
    def lost_transaction(state):
        if "ORDER BY daily_bars.instrument_id" in str(state.statement):
            state.session.connection().connection.driver_connection.rollback()
            raise RuntimeError("private core transaction lost")
    event.listen(history_db, "do_orm_execute", lost_transaction)
    try:
        with pytest.raises((RuntimeError, SQLAlchemyError)):
            run(history_db, PublicAdapter("tencent"), enabled=False, primary=False)
    finally:
        event.remove(history_db, "do_orm_execute", lost_transaction)


@pytest.mark.parametrize("recover", [True, False])
def test_parallel_retry_waits_for_first_pass_and_preserves_both_audits(history_db, recover):
    import threading
    from collections import Counter
    from sqlalchemy import event

    db = history_db
    codes = ("510300.SH", "510500.SH", "510900.SH")
    for code in codes[1:]:
        db.add(Instrument(ts_code=code, symbol=code[:6], name="synthetic"))
    db.flush()
    owner = threading.get_ident()
    main_sql = []
    counts = Counter()
    second_workers = set()
    lock = threading.Lock()
    second = threading.Barrier(2, timeout=5)
    first_done = set()
    premature = []

    class Wave(PublicAdapter):
        def __init__(self):
            super().__init__("tencent")
            self.thread = threading.get_ident()

        def fetch_daily_bars(self, code, start, end):
            with lock:
                counts[code] += 1
                attempt = counts[code]
                if attempt == 1:
                    first_done.add(code)
                else:
                    if first_done != set(codes):
                        premature.append(code)
                    second_workers.add(threading.get_ident())
            assert self.thread == threading.get_ident() != owner
            if code == codes[-1]:
                raise ProviderError("do not retry", safe_code="RATE_LIMITED")
            if attempt == 2:
                second.wait()
            rows = super().fetch_daily_bars(code, start, end)
            if attempt == 1 or not recover:
                rows[0].trade_date = end - timedelta(days=1)
            return rows

    def sql_owner(*args):
        main_sql.append(threading.get_ident())

    settings = Settings(_env_file=None, market_provider="public_composite").model_copy(
        update={"local_bars_fetch_workers": 2})
    service = MarketService(CompositeProvider([PublicAdapter("tencent")]), settings,
                            provider_factory=lambda: CompositeProvider([Wave()]))
    event.listen(db.get_bind(), "before_cursor_execute", sql_owner)
    try:
        result = service.refresh_daily_bars(db, codes=list(codes), retry_history_once=True)
    finally:
        event.remove(db.get_bind(), "before_cursor_execute", sql_owner)
    assert set(main_sql) == {owner}
    assert not premature and len(second_workers) == 2 and owner not in second_workers
    assert counts == dict(zip(codes, (2, 2, 1)))
    assert result["attempt_counts"] == [{"ts_code": c, "attempts": counts[c]} for c in codes]
    assert result["completed"] == (2 if recover else 0)
    assert result["coverage_complete"] is False
    dates = db.scalars(select(DailyBar.trade_date)).all()
    assert dates == [date(2026, 10, 15 if recover else 14)] * 2
    audits = db.scalars(select(ProviderAudit).order_by(ProviderAudit.id)).all()
    first = ("partial", "target_date_missing")
    final = ("ok", None) if recover else first
    assert [(row.status, row.reason) for row in audits] == [
        first, final, first, final, ("failed", "RATE_LIMITED")]


def test_parallel_eligibility_exception_is_contained_and_workers_close(history_db, monkeypatch):
    from app.services import market_service

    db = history_db
    db.add(Instrument(ts_code="510500.SH", symbol="510500", name="synthetic"))
    db.flush()
    created = []
    closed = []

    def factory():
        provider = CompositeProvider([PublicAdapter("tencent")])
        created.append(provider)
        provider.close = lambda: closed.append(provider)
        return provider

    def eligibility(provider, records, end_date, traces=None):
        if records[0].ts_code == "510300.SH":
            raise ValueError("malformed data")
        return False

    monkeypatch.setattr(market_service, "_history_recovery_candidate", eligibility)
    settings = Settings(_env_file=None, market_provider="public_composite").model_copy(
        update={"local_bars_fetch_workers": 2})
    service = MarketService(CompositeProvider([PublicAdapter("tencent")]), settings,
                            provider_factory=factory)
    result = service.refresh_daily_bars(db, retry_history_once=True)
    assert result["failures"] == [{"ts_code": "510300.SH", "error": "ValueError"}]
    assert result["completed"] == 1
    assert db.scalar(select(Instrument.ts_code).join(DailyBar)) == "510500.SH"
    assert created and closed == created


def _window_day(day, previous):
    from app.providers.tencent import TencentProvider
    return BarRecord(ts_code="510300.SH", trade_date=day, open=1.2, high=1.3, low=1.1, close=1.2,
                     pre_close=previous, source=TencentProvider.source, volume=1000.0, amount=1200.0,
                     raw_volume=1000.0, raw_amount=1200.0, volume_raw_unit="shares", amount_raw_unit="cny",
                     source_upstream="tencent", endpoint_version="stock_zh_a_hist_tx:v101")


@pytest.mark.parametrize("enabled", [True, False])
def test_shorter_tencent_window_keeps_complete_first_row(history_db, enabled):
    db = history_db
    end = date(2026, 10, 15)
    first = end - timedelta(days=1)
    adapter = PublicAdapter("tencent")
    batch = [_window_day(first, 1.19), _window_day(end, 1.2)]
    adapter.fetch_daily_bars = lambda *args, **kwargs: list(batch)
    run(db, adapter, enabled=enabled, primary=False)
    row = db.scalar(select(DailyBar).where(DailyBar.trade_date == first))
    before = row.quality_hash, row.fetched_at
    batch[:] = [_window_day(end, 1.2), _window_day(first, None)]
    result, _ = run(db, adapter, enabled=enabled, primary=False)
    assert row.pre_close == 1.19
    assert (row.quality_hash, row.fetched_at) == before
    assert result["unchanged"] == 2 and not result["updated"] and result["completed"] == 1
    assert result["ingestion_policy"].startswith("daily-batch-v1.0.6-")


@pytest.mark.parametrize("case", [
    "different_source", "revised_close", "revised_pre_close", "revised_amount", "revised_unit",
    "bad_digest", "stored_field_changed", "not_first", "no_previous",
    "adjusted", "bad_previous",
])
def test_window_guard_never_splices_or_masks_corrections(history_db, case):
    db = history_db
    day = date(2026, 10, 15)
    adapter = PublicAdapter("tencent")
    batch = [_window_day(day, 1.19)]
    if case == "adjusted":
        batch[0].adjust = "qfq"
    elif case == "bad_previous":
        batch[0].pre_close = 0.0
    adapter.fetch_daily_bars = lambda *args, **kwargs: list(batch)
    if case != "no_previous":
        run(db, adapter, primary=False)
    row = db.scalar(select(DailyBar).where(DailyBar.trade_date == day))
    current = _window_day(day, None)
    batch[:] = [current]
    if case == "adjusted":
        current.adjust = "qfq"
    elif case == "different_source":
        current.source = "akshare:em:v101"
    elif case == "revised_close":
        current.close = 1.21
    elif case == "revised_pre_close":
        current.pre_close = 1.18
    elif case == "revised_amount":
        current.amount = current.raw_amount = 1210.0
    elif case == "revised_unit":
        current.volume_raw_unit = "lots"
    elif case == "bad_digest":
        row.quality_hash = "b" * 64
    elif case == "stored_field_changed":
        row.close = 1.21
    elif case == "not_first":
        batch.append(_window_day(day - timedelta(days=1), None))
    result, _ = run(db, adapter, primary=False)
    assert not result["failures"]
    row = db.scalar(select(DailyBar).where(DailyBar.trade_date == day))
    assert (row.source, row.pre_close, row.close, row.amount) == (
        current.source, current.pre_close, current.close, current.amount)
    from app.utils.hashing import stable_hash
    assert row.quality_hash == stable_hash(current.to_dict())


def test_longer_window_can_restore_missing_previous_close(history_db):
    end = date(2026, 10, 15)
    adapter = PublicAdapter("tencent")
    batch = [_window_day(end, None)]
    adapter.fetch_daily_bars = lambda *args, **kwargs: list(batch)
    run(history_db, adapter, primary=False)
    row = history_db.scalar(select(DailyBar).where(DailyBar.trade_date == end))
    assert row.pre_close is None
    batch[:] = [_window_day(end - timedelta(days=1), None), _window_day(end, 1.2)]
    result, _ = run(history_db, adapter, primary=False)
    assert row.pre_close == 1.2
    assert (result["inserted"], result["updated"]) == (1, 1)
