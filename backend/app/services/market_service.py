from __future__ import annotations

import logging
import math
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import Callable
from uuid import uuid4

from sqlalchemy import and_, case, delete, func, or_, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models import DailyBar, Instrument, QuoteSnapshot, SectorSnapshot
from app.providers.base import MarketProvider, ProviderError
from app.providers.composite import CompositeProvider, ProviderTrace
from app.services.audit_service import AuditTimer, record_provider_audit
from app.services.event_service import emit_event
from app.utils.hashing import stable_hash
from app.providers.data_contract import LEGACY_SOURCES, UNVERIFIED_UNIT_SOURCES, VERSION, HistoryContractError, row_units_verified

logger = logging.getLogger(__name__)


def _snapshot_provider_traces(provider) -> list | None:
    """Copy a composite provider's per-fetch trace as soon as the fetch finishes.

    Parallel workers reuse one thread-local provider for several instruments and
    CompositeProvider clears ``last_trace`` on every fetch, so the main-thread
    audit must use the snapshot taken inside the worker rather than the mutable
    attribute (which by then belongs to that worker's last fetch).
    """
    if isinstance(provider, CompositeProvider):
        return list(provider.last_trace)
    return None


def _history_recovery_candidate(provider, records, end_date, traces=None):
    if not isinstance(provider, CompositeProvider):
        return False
    traces = provider.last_trace if traces is None else traces
    denied = {"RATE_LIMITED", "PERMISSION_OR_CREDENTIALS_DENIED", "CREDENTIALS_MISSING",
              "ENDPOINT_UNAVAILABLE", "UPSTREAM_REJECTED", "UPSTREAM_HTTP_REJECTED",
              "INVALID_RESPONSE_SCHEMA", "RESPONSE_TOO_LARGE"}
    if any(trace.reason in denied for trace in traces):
        return False
    retryable = any(trace.operation == "fetch_daily_bars" and (
        trace.status == "failed" and trace.reason in {"ProviderError", "PROVIDER_DEADLINE_EXCEEDED"}
        or trace.status in {"partial", "fallback_partial"} and trace.reason == "target_date_missing"
    ) for trace in traces)
    if not retryable:
        return False
    quality, complete, _ = CompositeProvider._daily_candidate(records, end_date)
    return quality < 3 or not complete


def _daily_coverage_diagnostics(db, instruments, coverage, target):
    """Observe shared-history qualification without changing ingestion outcomes."""
    from app.providers.data_contract import assess_history, qualified_research_history
    returned = {item["ts_code"]: item for item in coverage}
    rows = []
    for item in instruments:
        received = returned.get(item.ts_code, {})
        rows.append({"ts_code": item.ts_code,
            "response_status": "validated" if received else "unavailable",
            "response_received_through": received.get("received_through"),
            "response_target_complete": received.get("complete") is True,
            "stored_qualified_through": None, "stored_qualified_target_complete": None,
            "stored_history_status": "unavailable"})
    active = bool(rows) and db.is_active and db.in_transaction()
    if active:
        db.flush()  # Core writes must fail outside optional diagnostic recovery.
        connection = db.connection()
        if connection.dialect.name == "sqlite":
            # A read-only SAVEPOINT must not become SQLite's outer transaction.
            active = connection.connection.driver_connection.in_transaction
    if active:
        savepoint = db.begin_nested()
        try:
            with savepoint:
                by_id = {item.id: [] for item in instruments}
                for row in db.scalars(select(DailyBar).where(DailyBar.instrument_id.in_(by_id)).order_by(
                        DailyBar.instrument_id, DailyBar.trade_date, DailyBar.adjust)):
                    by_id[row.instrument_id].append(row)
                stored = []
                for item in instruments:
                    through = None
                    state = "missing" if not by_id[item.id] else "unqualified"
                    selected, stale = qualified_research_history(by_id[item.id], item.ts_code)
                    if selected and selected[-1].trade_date <= target:
                        if not assess_history(selected):
                            through, state = selected[-1].trade_date, "qualified"
                        elif stale:
                            through, state = stale["qualified_through"], "stale_qualified_prefix"
                    stored.append({"stored_qualified_through": through.isoformat() if through is not None else None,
                        "stored_qualified_target_complete": through == target, "stored_history_status": state})
        except Exception:
            if (not db.is_active or not db.in_transaction() or connection.invalidated
                    or not connection.in_transaction()
                    or (connection.dialect.name == "sqlite"
                        and not connection.connection.driver_connection.in_transaction)):
                raise
        else:
            for row, observation in zip(rows, stored):
                row.update(observation)
    return {"coverage_diagnostics": {"basis": "validated_response_vs_stored_shared_history_v1", "rows": rows},
        "response_target_completed": sum(row["response_target_complete"] for row in rows),
        "stored_qualified_target_completed": (None if any(row["stored_history_status"] == "unavailable" for row in rows)
            else sum(row["stored_qualified_target_complete"] for row in rows))}


class MarketService:
    def __init__(
        self,
        provider: MarketProvider,
        settings: Settings | None = None,
        *,
        persist_provider_audits: bool = True,
        provider_factory: Callable[[], MarketProvider] | None = None,
    ) -> None:
        self.provider = provider
        self.settings = settings or get_settings()
        self.persist_provider_audits = persist_provider_audits
        # Only the task layer that owns the provider passes a factory. An
        # injected provider (tests, scripts) keeps the sequential path so
        # provider trace and audit behaviour stay exactly reproducible.
        self.provider_factory = provider_factory

    @staticmethod
    def quote_operational_grade(verified: bool, reason: str | None) -> dict:
        """Timestamp-verified quotes can be operational-grade; they are never production-qualified."""

        return {
            "operational_grade": bool(verified),
            "visible": True,
            "production_qualified": False,
            "reason": reason,
        }

    @staticmethod
    def _qualify_quote_timestamp(item, fetched_at: datetime) -> tuple[bool, str | None]:
        source_time = getattr(item, "quote_time", None)
        if source_time is None:
            return False, "quote source timestamp missing"
        if source_time.tzinfo is None:
            source_time = source_time.replace(tzinfo=fetched_at.tzinfo)
        if fetched_at.tzinfo is None and source_time.tzinfo is not None:
            fetched_at = fetched_at.replace(tzinfo=source_time.tzinfo)
        age = fetched_at - source_time
        source = str(item.source or "").lower()
        provider_timestamp_capable = (
            (source.startswith("tushare:") and "fund_daily" not in source)
            or source == "sina:hq_sinajs:v1"
        )
        verified = bool(
            item.is_realtime
            and provider_timestamp_capable
            and source_time.date() == fetched_at.date()
            and timedelta(minutes=-5) <= age <= timedelta(minutes=20)
        )
        if verified:
            return True, None
        if not item.is_realtime:
            return False, item.degraded_reason or "provider marked quote non-realtime"
        if not provider_timestamp_capable:
            return False, "quote source timestamp has not completed provider qualification"
        if source_time.date() != fetched_at.date():
            return False, "quote source date is not today"
        if age < timedelta(minutes=-5):
            return False, "quote source timestamp is in the future"
        return False, "quote source timestamp is stale"

    def sync_instruments(self, db: Session, codes: list[str] | None = None, run_id: str | None = None) -> dict:
        from app.services.research_write_guard import require_research_write
        require_research_write(self.settings, "MarketService.sync_instruments")
        run_id = run_id or uuid4().hex
        timer = AuditTimer()
        error: Exception | None = None
        records = []
        try:
            records = self.provider.list_instruments(codes)
        except Exception as exc:
            error = exc
            raise
        finally:
            if self.persist_provider_audits:
                record_provider_audit(
                    db,
                    run_id=run_id,
                    operation="list_instruments",
                    provider=self.provider,
                    result=records,
                    error=error,
                    latency_ms=timer.elapsed_ms,
                )
        created = 0
        updated = 0
        for item in records:
            row = db.scalar(select(Instrument).where(Instrument.ts_code == item.ts_code))
            if row is None:
                row = Instrument(ts_code=item.ts_code, symbol=item.symbol, name=item.name)
                db.add(row)
                created += 1
            else:
                updated += 1
            row.symbol = item.symbol
            row.name = item.name
            row.kind = item.kind
            row.exchange = item.exchange
            row.theme_l1 = item.theme_l1
            row.theme_l2 = item.theme_l2
            row.benchmark = item.benchmark
            row.enabled = item.enabled
            row.metadata_json = {**(row.metadata_json or {}), **item.metadata}
        db.flush()
        emit_event(db, "instruments.updated", {"created": created, "updated": updated, "run_id": run_id})
        return {"run_id": run_id, "created": created, "updated": updated, "total": len(records)}

    def _parallel_fetch_eligible(self, instrument_count: int) -> bool:
        workers = int(getattr(self.settings, "local_bars_fetch_workers", 1) or 1)
        return (
            self.provider_factory is not None
            and self.settings.market_provider != "mock"
            and workers > 1
            and instrument_count > 1
        )

    def _prefetch_daily_bars(self, instruments, plan, end_date, *, allow_retry):
        """Fetch daily bars concurrently; never touches the DB inside workers.

        Each worker thread owns its provider stack (a fresh provider built by
        the factory) so CompositeProvider.last_trace is never shared between
        threads. Freeze each trace before reusing a provider. Finish the entire
        first pass before scheduling eligible retries in the same bounded pool.
        """
        workers = max(1, min(8, int(self.settings.local_bars_fetch_workers), len(instruments)))
        local = threading.local()
        created: list = []
        lock = threading.Lock()

        def worker_provider():
            provider = getattr(local, "provider", None)
            if provider is None:
                provider = self.provider_factory()
                local.provider = provider
                with lock:
                    created.append(provider)
            return provider

        def fetch(code, start_date):
            provider = worker_provider()
            timer = AuditTimer()
            records: list = []
            error: Exception | None = None
            try:
                records = list(provider.fetch_daily_bars(code, start_date, end_date))
            except Exception as exc:  # provider failure is data, not a crash
                error = exc
            return {"provider": provider, "records": records, "error": error, "timer": timer,
                    "traces": _snapshot_provider_traces(provider)}

        def fetch_pass(executor, requests):
            futures = {code: executor.submit(fetch, code, start) for code, start in requests.items()}
            batch = {}
            for code, future in futures.items():
                try:
                    batch[code] = future.result()
                except Exception as exc:
                    # Construction failure has no trace. Never borrow the parent trace.
                    batch[code] = {"provider": self.provider, "records": [], "error": exc,
                                   "timer": AuditTimer(), "traces": []}
            return batch

        requests = {item.ts_code: plan[item.id][0] for item in instruments}
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="daily-bars-fetch") as executor:
            results = fetch_pass(executor, requests)
            if allow_retry:
                pending = {}
                for code, first in results.items():
                    try:
                        if _history_recovery_candidate(first["provider"], first["records"], end_date,
                                                       traces=first["traces"]):
                            pending[code] = requests[code]
                    except Exception as exc:
                        # Keep malformed input local to this instrument, as in serial mode.
                        first["error"] = exc
                for code, second in fetch_pass(executor, pending).items():
                    results[code]["retry"] = second
        return results, created

    @staticmethod
    def _close_providers(providers) -> None:
        for provider in providers:
            close = getattr(provider, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:  # closing must never mask a data result
                    logger.warning("failed to close worker provider", exc_info=True)

    def refresh_daily_bars(
        self,
        db: Session,
        lookback_days: int = 900,
        codes: list[str] | None = None,
        run_id: str | None = None,
        mock_settled_date: date | None = None,
        retry_history_once: bool = False,
    ) -> dict:
        from app.services.research_write_guard import require_research_write
        require_research_write(self.settings, "MarketService.refresh_daily_bars")
        if mock_settled_date is not None:
            from app.services.settlement import settled_session
            from app.services.trading_calendar_service import TradingCalendarService
            if (self.settings.market_provider != "mock"
                    or type(mock_settled_date) is not date
                    or not TradingCalendarService(self.settings).decision(mock_settled_date).actionable
                    or mock_settled_date > settled_session(self.settings, datetime.now(self.settings.timezone))):
                raise ValueError("mock_settled_date_requires_verified_settled_mock_session")
        run_id = run_id or uuid4().hex
        instruments = db.scalars(
            select(Instrument).where(Instrument.enabled.is_(True)).order_by(Instrument.ts_code)
        ).all()
        if codes:
            wanted = {code.upper() for code in codes}
            instruments = [item for item in instruments if item.ts_code.upper() in wanted or item.symbol in wanted]
        end_date = mock_settled_date or datetime.now(self.settings.timezone).date()
        if self.settings.market_provider != "mock":
            from app.services.trading_calendar_service import TradingCalendarService
            now = datetime.now(self.settings.timezone)
            from app.services.settlement import settled_session
            end_date = settled_session(self.settings, now)
        totals = {"inserted": 0, "updated": 0, "unchanged": 0, "instruments": 0, "price_only": 0, "failures": []}
        if retry_history_once is True:
            totals["attempt_counts"] = []
        coverage = []
        plan: dict[int, tuple[date, int]] = {}
        for instrument in instruments:
            start_date = end_date - timedelta(days=lookback_days)
            earliest, latest, legacy_count = db.execute(
                select(func.min(DailyBar.trade_date), func.max(DailyBar.trade_date), func.sum(case((or_(DailyBar.source.in_(LEGACY_SOURCES + UNVERIFIED_UNIT_SOURCES)), 1), else_=0)))
                .where(DailyBar.instrument_id == instrument.id)
            ).one()
            if legacy_count:
                start_date = min(start_date, earliest)
            elif earliest is not None and latest is not None and earliest <= start_date:
                # Keep a correction overlap; extending history still backfills.
                start_date = max(start_date, latest - timedelta(days=7))
            plan[instrument.id] = (start_date, legacy_count)
        prefetched = None
        worker_providers: list = []
        allow_retry = retry_history_once is True and self.settings.market_provider in {"public_composite", "akshare"}
        if self._parallel_fetch_eligible(len(instruments)):
            prefetched, worker_providers = self._prefetch_daily_bars(
                instruments, plan, end_date, allow_retry=allow_retry)
        for instrument in instruments:
            start_date, legacy_count = plan[instrument.id]
            timer = AuditTimer()
            error: Exception | None = None
            records = []
            attempts = 1
            fetch_provider = self.provider
            audit_traces = None
            try:
                if prefetched is not None:
                    fetched = prefetched[instrument.ts_code]
                    if "retry" in fetched:
                        if self.persist_provider_audits:
                            record_provider_audit(
                                db, run_id=run_id, operation="fetch_daily_bars", provider=fetched["provider"],
                                result=fetched["records"], error=fetched["error"],
                                latency_ms=fetched["timer"].elapsed_ms, traces=fetched["traces"])
                        attempts, fetched = 2, fetched["retry"]
                    records = fetched["records"]
                    fetch_error = fetched["error"]
                    timer = fetched["timer"]
                    fetch_provider = fetched["provider"]
                    audit_traces = fetched["traces"]
                else:
                    fetch_error = None
                    try:
                        records = list(fetch_provider.fetch_daily_bars(instrument.ts_code, start_date, end_date))
                    except Exception as exc:
                        fetch_error = exc
                if (prefetched is None and allow_retry
                        and _history_recovery_candidate(fetch_provider, records, end_date, traces=audit_traces)):
                    if self.persist_provider_audits:
                        # Stage attempt-one audit before its Composite trace is overwritten.
                        record_provider_audit(db, run_id=run_id, operation="fetch_daily_bars", provider=fetch_provider,
                                              result=records, error=fetch_error, latency_ms=timer.elapsed_ms,
                                              traces=audit_traces)
                    attempts, records, fetch_error, timer = 2, [], None, AuditTimer()
                    try:
                        records = list(fetch_provider.fetch_daily_bars(instrument.ts_code, start_date, end_date))
                    finally:
                        # The retry ran in the main thread on the same provider;
                        # its own trace is now current and must feed the final audit.
                        audit_traces = _snapshot_provider_traces(fetch_provider)
                elif fetch_error is not None:
                    raise fetch_error
                if not records:
                    raise ProviderError("empty_history_no_refresh")
                # Validate the complete batch before touching persisted history.
                # Exact duplicates are idempotent; conflicting duplicates are
                # not silently selected by whichever record happens to be last.
                batch = self._validated_bar_batch(records, instrument.ts_code, start_date, end_date)
                first_day = min(day for day, _ in batch)
                counts = {"inserted": 0, "updated": 0, "unchanged": 0}
                with db.begin_nested():
                    existing = {
                        (row.trade_date, row.adjust): row
                        for row in db.scalars(select(DailyBar).where(
                            DailyBar.instrument_id == instrument.id,
                            DailyBar.trade_date >= start_date, DailyBar.trade_date <= end_date,
                        ))
                    }
                    if legacy_count:
                        old_keys = {key for key, value in existing.items() if value.source in LEGACY_SOURCES + UNVERIFIED_UNIT_SOURCES}
                        if not old_keys.issubset(batch) or any(value[0].source in LEGACY_SOURCES for value in batch.values()):
                            raise HistoryContractError("legacy_refetch_incomplete_no_partial_unit_upgrade")
                    for key, (item, content_hash) in batch.items():
                        row = existing.get(key)
                        if row is not None and (
                            row.quality_hash == content_hash
                            or (item.trade_date == first_day and self._window_lost_previous_close(row, item))
                        ):
                            counts["unchanged"] += 1
                            continue
                        # A lower-quality Sina fallback may fill a new date, but
                        # must not replace an overlapping current-contract row
                        # whose volume is already verified. Preserve the whole
                        # existing row; never merge fields across sources.
                        if (
                            row is not None
                            and item.source == "akshare:sina:v101"
                            and item.volume is None
                            and row.source not in LEGACY_SOURCES
                            and "mock" not in row.source.lower()
                            and row.volume is not None
                            and row.volume >= 0
                        ):
                            counts["unchanged"] += 1
                            continue
                        if row is None:
                            row = DailyBar(instrument_id=instrument.id, trade_date=item.trade_date,
                                           adjust=item.adjust)
                            db.add(row)
                            existing[key] = row
                            counts["inserted"] += 1
                        else:
                            counts["updated"] += 1
                        for field in ("open", "high", "low", "close", "pre_close", "volume", "amount", "pct_change", "source"):
                            setattr(row, field, getattr(item, field))
                        row.quality_hash = content_hash
                        row.fetched_at = datetime.now(self.settings.timezone)
                    db.flush()
                totals["instruments"] += 1
                latest_received = max(key[0] for key in batch)
                coverage.append({"ts_code": instrument.ts_code, "received_through": latest_received.isoformat(),
                                 "complete": latest_received == end_date,
                                 **({"attempts": attempts} if retry_history_once is True else {})})
                totals["price_only"] += int(any(item.source == "akshare:sina:v101" and item.volume is None for item, _ in batch.values()))
                for key in counts:
                    totals[key] += counts[key]
            except Exception as exc:
                error = exc
                totals["failures"].append({"ts_code": instrument.ts_code, "error": type(exc).__name__})
            finally:
                if retry_history_once is True:
                    totals["attempt_counts"].append({"ts_code": instrument.ts_code, "attempts": attempts})
                if self.persist_provider_audits:
                    record_provider_audit(
                        db,
                        run_id=run_id,
                        operation="fetch_daily_bars",
                        provider=fetch_provider,
                        result=records,
                        error=error,
                        latency_ms=timer.elapsed_ms,
                        traces=audit_traces,
                    )
        self._close_providers(worker_providers)
        db.flush()
        emit_event(db, "bars.updated", {**totals, "run_id": run_id})
        from app.services.task_outcome import coverage_outcome
        outcome = coverage_outcome(len(instruments), sum(item["complete"] for item in coverage),
            target_trade_date=end_date.isoformat(), coverage=coverage, **totals)
        policy = ("daily-batch-v1.0.6-window-target-retry" if retry_history_once is True
                  else "daily-batch-v1.0.6-window")
        return {"run_id": run_id, "ingestion_policy": policy, "data_contract": VERSION, **outcome,
                **_daily_coverage_diagnostics(db, instruments, coverage, end_date)}

    @staticmethod
    def _window_lost_previous_close(row, item) -> bool:
        # Tencent derives pre_close from the preceding bar *within* a response.
        # A shorter window can drop that bar. Keep the entire verified record
        # only if the missing value alone explains the original source digest.
        from app.providers.tencent import TencentProvider

        if (item.source != TencentProvider.source or row.source != item.source
                or item.adjust != "none" or item.pre_close is not None
                or row.pre_close is None or not math.isfinite(row.pre_close) or row.pre_close <= 0):
            return False
        if any(getattr(row, key) != getattr(item, key)
               for key in ("open", "high", "low", "close", "volume", "amount", "pct_change")):
            return False
        return stable_hash({**item.to_dict(), "pre_close": row.pre_close}) == row.quality_hash

    @staticmethod
    def _validated_bar_batch(records, ts_code: str, start_date: date, end_date: date) -> dict:
        """Bound and validate provider records without changing price/indicator formulas."""
        if len(records) > 50_000:
            raise ProviderError("daily history batch exceeds the bounded record limit")
        batch = {}
        for item in records:
            if item.ts_code != ts_code or not isinstance(item.trade_date, date) or isinstance(item.trade_date, datetime):
                raise ProviderError("daily history identity mismatch")
            if not start_date <= item.trade_date <= end_date:
                raise ProviderError("daily history outside requested window")
            if not isinstance(item.adjust, str) or not item.adjust or len(item.adjust) > 8:
                raise ProviderError("daily history adjustment is invalid")
            if not isinstance(item.source, str) or not item.source or len(item.source) > 32:
                raise ProviderError("daily history source is invalid")
            prices = [item.open, item.high, item.low, item.close]
            if any(isinstance(v, bool) or v is None or not math.isfinite(float(v)) or float(v) <= 0 for v in prices):
                raise ProviderError("daily history price is invalid")
            if not item.low <= min(item.open, item.close) <= max(item.open, item.close) <= item.high:
                raise ProviderError("daily history OHLC bounds are inconsistent")
            for name in ("pre_close", "volume", "amount", "pct_change"):
                value = getattr(item, name)
                if value is not None and (isinstance(value, bool) or not math.isfinite(float(value))
                                          or (name != "pct_change" and float(value) < 0)):
                    raise ProviderError("daily history numeric field is invalid")
            key, digest = (item.trade_date, item.adjust), stable_hash(item.to_dict())
            if key in batch and batch[key][1] != digest:
                raise ProviderError("daily history contains conflicting duplicate observations")
            batch[key] = (item, digest)
        return batch

    def refresh_quotes(
        self,
        db: Session,
        codes: list[str] | None = None,
        run_id: str | None = None,
        *,
        quote_retry_guard: Callable[[list[str]], bool] | None = None,
    ) -> dict:
        from app.services.research_write_guard import require_research_write
        require_research_write(self.settings, "MarketService.refresh_quotes")
        run_id = run_id or uuid4().hex
        instruments = db.scalars(
            select(Instrument).where(Instrument.enabled.is_(True)).order_by(Instrument.ts_code)
        ).all()
        if codes:
            wanted = {code.upper() for code in codes}
            instruments = [item for item in instruments if item.ts_code.upper() in wanted or item.symbol in wanted]
        by_code = {item.ts_code: item for item in instruments}
        requested_codes = list(by_code)
        timer = AuditTimer()
        error: Exception | None = None
        records = []
        try:
            if quote_retry_guard is not None and isinstance(self.provider, CompositeProvider):
                batch = self.provider.fetch_spot_quotes(list(by_code), quote_retry_guard=quote_retry_guard)
            else:
                batch = self.provider.fetch_spot_quotes(list(by_code))
            records = self._validated_quote_batch(batch, set(by_code))
        except Exception as exc:
            error = exc
            raise
        finally:
            if self.persist_provider_audits:
                record_provider_audit(
                    db,
                    run_id=run_id,
                    operation="fetch_spot_quotes",
                    provider=self.provider,
                    result=records,
                    error=error,
                    latency_ms=timer.elapsed_ms,
                )
        received_codes = {item.ts_code for item in records if item.ts_code in by_code}
        missing_codes = [code for code in requested_codes if code not in received_codes]
        inserted = 0
        realtime = 0
        raw_realtime = 0
        degraded = 0
        fetched_at = datetime.now(self.settings.timezone)
        for item in records:
            instrument = by_code.get(item.ts_code)
            if not instrument:
                continue
            timestamp_verified, timestamp_reason = self._qualify_quote_timestamp(item, fetched_at)
            effective_realtime = bool(item.is_realtime and timestamp_verified and not item.degraded_reason)
            effective_degraded_reason = item.degraded_reason or timestamp_reason
            stored_quote_time = item.quote_time if getattr(item, "quote_time", None) is not None else fetched_at
            db.add(
                QuoteSnapshot(
                    instrument_id=instrument.id,
                    quote_time=stored_quote_time,
                    fetched_at=fetched_at,
                    timestamp_verified=timestamp_verified,
                    price=item.price,
                    open=item.open,
                    high=item.high,
                    low=item.low,
                    pre_close=item.pre_close,
                    pct_change=item.pct_change,
                    volume=item.volume,
                    amount=item.amount,
                    premium_rate=item.premium_rate,
                    iopv=getattr(item, "iopv", None),
                    latest_shares=getattr(item, "latest_shares", None),
                    main_net_inflow=getattr(item, "main_net_inflow", None),
                    super_large_net_inflow=getattr(item, "super_large_net_inflow", None),
                    large_net_inflow=getattr(item, "large_net_inflow", None),
                    medium_net_inflow=getattr(item, "medium_net_inflow", None),
                    small_net_inflow=getattr(item, "small_net_inflow", None),
                    flow_contract=getattr(item, "flow_contract", None),
                    source=item.source,
                    is_realtime=effective_realtime,
                    degraded_reason=effective_degraded_reason,
                    quality_hash=stable_hash(item.to_dict()),
                )
            )
            inserted += 1
            raw_realtime += int(item.is_realtime)
            realtime += int(effective_realtime)
            degraded += int(bool(effective_degraded_reason))
        db.flush()
        emit_event(
            db,
            "quotes.updated",
            {
                "inserted": inserted,
                "realtime": realtime,
                "raw_realtime": raw_realtime,
                "degraded": degraded,
                "requested": len(requested_codes),
                "received": len(received_codes),
                "missing": len(missing_codes),
                "missing_codes": missing_codes,
                "run_id": run_id,
            },
        )
        return {
            "run_id": run_id,
            "inserted": inserted,
            "realtime": realtime,
            "raw_realtime": raw_realtime,
            "degraded": degraded,
            "requested": len(requested_codes),
            "received": len(received_codes),
            "missing": len(missing_codes),
            "missing_codes": missing_codes,
        }

    @staticmethod
    def _validated_quote_batch(records, wanted: set[str]):
        if len(records) > 20_000:
            raise ProviderError("quote_batch_too_large")
        seen = {}
        for item in records:
            if item.ts_code not in wanted:
                continue
            if not isinstance(item.quote_time, datetime):
                raise ProviderError("quote_timestamp_missing")
            values = [item.price, item.open, item.high, item.low, item.pre_close]
            if item.price is None or any(v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0) for v in values):
                raise ProviderError("quote_price_invalid")
            if item.high is not None and item.low is not None and item.high < item.low:
                raise ProviderError("quote_range_invalid")
            if any(v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0) for v in (item.volume, item.amount)):
                raise ProviderError("quote_amount_invalid")
            if any(v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)) for v in (item.pct_change, item.premium_rate)):
                raise ProviderError("quote_ratio_invalid")
            for name, nonnegative, positive in (
                ("iopv", False, True),
                ("latest_shares", True, False),
                ("main_net_inflow", False, False),
                ("super_large_net_inflow", False, False),
                ("large_net_inflow", False, False),
                ("medium_net_inflow", False, False),
                ("small_net_inflow", False, False),
            ):
                value = getattr(item, name, None)
                if value is None:
                    continue
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                    raise ProviderError("quote_flow_invalid")
                if nonnegative and value < 0:
                    raise ProviderError("quote_flow_invalid")
                if positive and value <= 0:
                    raise ProviderError("quote_flow_invalid")
            contract = getattr(item, "flow_contract", None)
            if contract is not None and (not isinstance(contract, str) or not 1 <= len(contract) <= 32):
                raise ProviderError("quote_flow_invalid")
            if not isinstance(item.source, str) or not 1 <= len(item.source) <= 32:
                raise ProviderError("quote_source_invalid")
            if item.ts_code in seen and seen[item.ts_code].to_dict() != item.to_dict():
                raise ProviderError("quote_duplicate_conflict")
            seen[item.ts_code] = item
        return list(seen.values())

    def purge_old_quotes(self, db: Session, keep_days: int = 45) -> int:
        from app.services.research_write_guard import require_research_write
        require_research_write(self.settings, "MarketService.purge_old_quotes")
        cutoff = datetime.now(self.settings.timezone) - timedelta(days=keep_days)
        result = db.execute(delete(QuoteSnapshot).where(QuoteSnapshot.quote_time < cutoff))
        return int(result.rowcount or 0)

    def _fetch_sector_boards(self, board_specs):
        """Fetch independently. Only the caller validates and persists the ordered results."""
        composite = isinstance(self.provider, CompositeProvider)
        parallel = (
            composite and self.settings.market_provider == "public_composite"
            and self._parallel_fetch_eligible(len(board_specs))
        )
        if composite:
            self.provider.last_trace = []

        def fetch(spec):
            method, _, single = spec
            timer = AuditTimer()
            try:
                provider = self.provider_factory() if parallel else self.provider
            except Exception as exc:
                trace = ProviderTrace(method, "composite", "failed", timer.elapsed_ms, 0, "provider_init_failed")
                return [], type(exc).__name__, [trace]
            try:
                if not hasattr(provider, method):
                    raise ProviderError("unsupported board method")
                result = getattr(provider, method)()
                traces = _snapshot_provider_traces(provider) or []
                if single and result is None and traces:
                    # A breadth response can be empty without raising a provider error.
                    traces[-1] = replace(traces[-1], status="empty", record_count=0,
                                         reason="empty_response", quality_hash=None)
                records = [result] if single and result is not None else (result or [])
                return records, None, traces
            except Exception as exc:
                return [], type(exc).__name__, _snapshot_provider_traces(provider) or []
            finally:
                if parallel:
                    self._close_providers([provider])

        if parallel:
            workers = min(len(board_specs), self.settings.local_bars_fetch_workers)
            with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="sector-fetch") as executor:
                batches = list(executor.map(fetch, board_specs))
        else:
            batches = [fetch(spec) for spec in board_specs]
        if composite:
            # The normal audit writer and task rollback both consume last_trace.
            self.provider.last_trace = [trace for _, _, traces in batches for trace in traces]
        return batches

    def refresh_sector_snapshots(self, db: Session, run_id: str | None = None) -> dict:
        """回填行业 / 概念板块涨跌家数与全市场宽度快照（K线企稳看板用）。

        三类数据分别取自 provider 的：
          - fetch_sector_snapshots   → board_type="industry"（行业板块）
          - fetch_concept_snapshots  → board_type="concept"（概念板块）
          - fetch_market_breadth     → board_type="market"（全市场宽度，单条）

        任一类接口不可达（如网络受限）时仅该类别降级为空并告警，不抛出阻断主流程；
        由调用方在消费侧决定对应列显示 "—"。
        """
        from app.services.research_write_guard import require_research_write
        require_research_write(self.settings, "MarketService.refresh_sector_snapshots")
        run_id = run_id or uuid4().hex
        timer = AuditTimer()

        # (method_name, board_type, is_single) —— is_single: market_breadth 返回单条而非列表
        board_specs = [
            ("fetch_sector_snapshots", "industry", False),
            ("fetch_concept_snapshots", "concept", False),
            ("fetch_market_breadth", "market", True),
        ]

        per_board: dict[str, dict[str, int | str | None]] = {}
        inserted = 0
        duplicate_records = 0
        conflict_keys = 0
        errors: list[str] = []
        batches = self._fetch_sector_boards(board_specs)
        for (_, board_type, _), (records, error, _) in zip(board_specs, batches, strict=True):
            if error:
                errors.append(f"{board_type}:{error}")
                logger.warning("sector snapshot refresh [%s] failed (degraded to empty): %s", board_type, error)
                per_board[board_type] = {
                    "inserted": 0, "error": error,
                    "duplicate_records": 0, "conflict_keys": 0,
                }
                continue

            if not records:
                errors.append(f"{board_type}:empty_response")
                per_board[board_type] = {
                    "inserted": 0, "error": "empty_response",
                    "duplicate_records": 0, "conflict_keys": 0,
                }
                continue

            grouped: dict[tuple, list] = {}
            for item in records:
                key = (item.sector_name, item.trade_date, item.source, item.board_type)
                grouped.setdefault(key, []).append(item)
            normalized = []
            board_duplicates = 0
            board_conflicts = 0
            for values in grouped.values():
                first = values[0]
                if all(item.to_dict() == first.to_dict() for item in values[1:]):
                    normalized.append(first)
                    board_duplicates += len(values) - 1
                else:
                    board_conflicts += 1
            if board_conflicts:
                errors.append(f"{board_type}:conflicting_duplicate_keys")
            records = normalized
            duplicate_records += board_duplicates
            conflict_keys += board_conflicts
            board_inserted = 0
            for item in records:
                existing = db.scalar(
                    select(SectorSnapshot).where(
                        SectorSnapshot.sector_name == item.sector_name,
                        SectorSnapshot.trade_date == item.trade_date,
                        SectorSnapshot.source == item.source,
                        SectorSnapshot.board_type == item.board_type,
                    )
                )
                if existing:
                    existing.up_count = item.up_count
                    existing.down_count = item.down_count
                    existing.flat_count = item.flat_count
                    existing.total_count = item.total_count
                    existing.pct_change = item.pct_change
                    existing.board_type = item.board_type
                    existing.fetched_at = datetime.now(self.settings.timezone)
                    existing.quality_hash = stable_hash(item.to_dict())
                else:
                    db.add(
                        SectorSnapshot(
                            sector_name=item.sector_name,
                            trade_date=item.trade_date,
                            up_count=item.up_count,
                            down_count=item.down_count,
                            flat_count=item.flat_count,
                            total_count=item.total_count,
                            pct_change=item.pct_change,
                            source=item.source,
                            board_type=item.board_type,
                            fetched_at=datetime.now(self.settings.timezone),
                            quality_hash=stable_hash(item.to_dict()),
                        )
                    )
                board_inserted += 1
            inserted += board_inserted
            per_board[board_type] = {
                "inserted": board_inserted,
                "error": "conflicting_duplicate_keys" if board_conflicts else None,
                "duplicate_records": board_duplicates,
                "conflict_keys": board_conflicts,
            }
            if board_type == "market" and len(records) == 1 and records[0].breadth_contract:
                row = records[0]
                per_board[board_type].update(
                    breadth_contract=row.breadth_contract, breadth_source=row.breadth_source,
                    total_count=row.total_count, quality_hash=stable_hash(row.to_dict()),
                )

        db.flush()
        emit_event(
            db,
            "sector_snapshots.updated",
            {"inserted": inserted, "run_id": run_id, "boards": per_board},
        )
        if self.persist_provider_audits:
            record_provider_audit(
                db,
                run_id=run_id,
                operation="refresh_sector_snapshots",
                provider=self.provider,
                result={"inserted": inserted, "boards": per_board},
                error=(errors[0] if errors else None),
                latency_ms=timer.elapsed_ms,
            )
        return {
            "run_id": run_id,
            "inserted": inserted,
            "duplicate_records": duplicate_records,
            "conflict_keys": conflict_keys,
            "boards": per_board,
            "error": (errors[0] if errors else None),
            "status": "partial" if errors else "succeeded",
        }
