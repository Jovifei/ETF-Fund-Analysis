"""Local deterministic compute and export for local-display-v2 contract."""
from __future__ import annotations

import os
import json
import re
from functools import partial
from math import copysign, isfinite
import shutil
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from time import monotonic
from typing import Any
from uuid import uuid4

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import Instrument, QuoteSnapshot, SectorSnapshot, TaskRun
from app.services.decision_board_service import DecisionBoardService
from app.utils.hashing import stable_hash
from app.workspace.candle_periods import transform_chart
from app.workspace import display_scope
from app.workspace.read_model import chart_data, instrument_detail, latest_rows, market_time, overview, quote_view
from app.workspace.shadow_bundle import canonical_size, digest, part_digest, timestamp
from app.workspace.shadow_projection import levels, project_chart, studies

CONTRACT_VERSION = "local-display-v2"
ADMISSION_POLICY_VERSION = "private-research-execution-v1"
EXPORT_PROJECTION_VERSION = "local-display-projection-v1.2"
NUMBER_ENCODING_VERSION = "safe-integral-json-v1"
EXPORT_MAX_BYTES = 16 * 1024 * 1024
CLOSED_SESSION_INPUT_VERSION = "closed-session-input-v1.1.1"
OPTIONAL_TASK_PARTS = {"refresh_market_context": "market_context", "refresh_sector_snapshots": "sectors"}
# A market-context observation older than this is withheld (status + reason kept, values removed).
MARKET_CONTEXT_MAX_SOURCE_AGE = timedelta(days=7)
OPTIONAL_REASON_FAILED = "optional_refresh_failed"
OPTIONAL_REASON_NOT_TODAY = "not_refreshed_today"
OPTIONAL_REASON_CARRIED = "fast_slot_reuses_same_day_refresh"


def optional_result_available(result: dict) -> bool:
    """Whether an optional refresh stored publishable observations.

    Market context reports ``partial`` when some configured items have no
    observation. Each item in the latest view already carries its own status
    (stale / unavailable), so a partial refresh that observed real rows must
    not blank the whole panel. Sector snapshots stay all-or-nothing.
    """
    status = result.get("status")
    if status == "succeeded":
        return True
    observed = result.get("observed")
    return (result.get("task_name") == "refresh_market_context" and status == "partial"
            and type(observed) is int and observed > 0)


def _verified_breadth_run(db, task, result: dict, day: date) -> bool:
    """A pre-contract success (or a row overwritten later) cannot vouch for today's breadth."""
    from app.providers.types import BREADTH_CONTRACT, SectorRecord

    boards = result.get("boards")
    proof = boards.get("market") if isinstance(boards, dict) else None
    if (not isinstance(proof, dict) or proof.get("breadth_contract") != BREADTH_CONTRACT
            or proof.get("breadth_source") not in ("tencent", "sina")
            or type(proof.get("inserted")) is not int or proof["inserted"] != 1 or proof.get("error")
            or type(proof.get("total_count")) is not int or proof["total_count"] <= 0):
        return False
    row = db.scalar(select(SectorSnapshot).where(
        SectorSnapshot.board_type == "market", SectorSnapshot.sector_name == "全市场",
        SectorSnapshot.trade_date == day, SectorSnapshot.source == "akshare",
        SectorSnapshot.fetched_at.between(task.started_at, task.finished_at),
    ))
    if (row is None or row.total_count != proof["total_count"]
            or row.quality_hash != proof.get("quality_hash")):
        return False
    record = SectorRecord(
        sector_name=row.sector_name, trade_date=row.trade_date, source=row.source, board_type=row.board_type,
        up_count=row.up_count, down_count=row.down_count, flat_count=row.flat_count,
        total_count=row.total_count, pct_change=row.pct_change,
        breadth_source=proof["breadth_source"], breadth_contract=BREADTH_CONTRACT,
    )
    return row.quality_hash == stable_hash(record.to_dict())


def _same_day_optional_refresh(db, settings, task_name: str, now: datetime) -> dict | None:
    """Latest accepted optional refresh finished on the current Shanghai date.

    Fast slots do not call providers for optional context; they may re-publish
    the stored output of a same-day full refresh, labelled with its time.
    TaskRun times are stored as naive Asia/Shanghai wall time.
    """
    import json as _json
    from app.models import TaskRun
    local_now = now.astimezone(settings.timezone)
    day_start = datetime.combine(local_now.date(), datetime.min.time())
    statuses = ("succeeded", "partial") if task_name == "refresh_market_context" else ("succeeded",)
    rows = db.scalars(select(TaskRun).where(
        TaskRun.task_name == task_name, TaskRun.status.in_(statuses),
        TaskRun.finished_at.is_not(None), TaskRun.started_at >= day_start)
        .order_by(TaskRun.finished_at.desc(), TaskRun.id.desc()).limit(20)).all()
    for row in rows:
        finished = row.finished_at if row.finished_at.tzinfo is None else \
            row.finished_at.astimezone(settings.timezone).replace(tzinfo=None)
        if finished > local_now.replace(tzinfo=None):
            continue
        try:
            result = _json.loads(row.result_json) if isinstance(row.result_json, str) else dict(row.result_json or {})
        except (TypeError, ValueError):
            continue
        if not isinstance(result, dict):
            continue
        if (task_name == "refresh_sector_snapshots" and settings.market_provider != "mock"
                and not _verified_breadth_run(db, row, result, local_now.date())):
            continue
        if not optional_result_available({**result, "task_name": task_name, "status": row.status}):
            continue
        return {"run_id": row.run_id, "started_at": row.started_at, "finished_at": row.finished_at,
                "refreshed_at": finished.replace(tzinfo=settings.timezone).isoformat()}
    return None


def _market_item_too_old(row: dict, generated: datetime) -> bool:
    source = row.get("source_timestamp")
    if isinstance(source, str):
        try:
            source = datetime.fromisoformat(source)
        except ValueError:
            return False
    if not isinstance(source, datetime):
        return False
    if source.tzinfo is None:
        source = source.replace(tzinfo=timezone.utc)
    return generated - source > MARKET_CONTEXT_MAX_SOURCE_AGE

ROW_FIELDS_V2 = {
    "ts_code",
    "name",
    "kind",
    "grade",
    "grade_base",
    "grade_final",
    "adjustment",
    "qualification",
    "grade_reason",
    "freshness",
    "data_status",
    "price",
    "price_basis",
    "theme_l1",
    "theme_l2",
    "research_only",
    "actionable",
    "forecasts",
    "indicators",
    "structure_v1",
    "structure_shadow",
    "returns",
    "return_1d",
    "return_5d",
    "volume",
    "ma",
    "macd",
    "kdj",
    "rsi",
    "td",
    "sector",
    "chan",
    "quote",
    "support_resistance",
    "entry_exit_ref",
    "theme_relative_strength",
    "structure_v1",
    "structure_shadow",
}

BAR_FIELDS = {"date", "open", "high", "low", "close", "volume", "amount", "source"}


def _display_level(value):
    if type(value) in (int, float):
        if not isfinite(value):
            raise ValueError("non-finite display support level")
        return value
    projected = levels(value)
    if projected is not None:
        projected.update({key: value[key] for key in ("zone_low", "zone_high") if key in value})
    return projected


def _display_sr(value):
    if value is None:
        return None
    def study_level(item):
        item = _display_level(item)
        if type(item) in (int, float):
            return {"price": item}
        return item
    normalized = {**value, "levels": [study_level(item) for item in value.get("levels", [])]}
    for key in ("nearest_support", "nearest_resistance"):
        normalized[key] = study_level(value.get(key))
    projected = studies(normalized)
    projected["levels"] = [_display_level(item) for item in value.get("levels", [])]
    for key in ("nearest_support", "nearest_resistance"):
        projected[key] = _display_level(value.get(key))
    metadata = ("source_as_of_date", "snapshot_as_of_date", "as_of_date", "computed_at", "computed_by",
                "version", "indicator_version", "input_hash", "config_hash", "interval", "price_basis",
                "price_basis_id", "source", "evidence_time", "source_time", "snapshot_id", "method_version",
                "revision_id", "snapshot_source", "generated_at")
    projected.update({key: value[key] for key in metadata if key in value})
    return projected


def _display_row(row, *, history_source=None):
    if row is None:
        return None
    projected = {key: value for key, value in row.items() if key in ROW_FIELDS_V2}
    projected.update(research_only=True, actionable=False)
    if "grade_base" not in projected and "grade" in projected:
        projected["grade_base"] = row.get("grade_base", projected["grade"])
    if "grade_final" not in projected and "grade" in projected:
        projected["grade_final"] = row.get("grade_final", projected["grade"])
    if "adjustment" not in projected or projected["adjustment"] is None:
        struct_dec = row.get("structure_decision") or row.get("adjustment")
        if isinstance(struct_dec, dict):
            projected["adjustment"] = {
                "applied": bool(struct_dec.get("applied", False)),
                "shift": int(struct_dec.get("shift", 0)),
                "weight": float(struct_dec.get("weight", 0.0)),
                "base_grade": struct_dec.get("base_grade", projected.get("grade_base")),
                "final_grade": struct_dec.get("final_grade", projected.get("grade_final")),
                "reason": struct_dec.get("reason"),
                "score": struct_dec.get("score"),
                "signal": struct_dec.get("signal"),
                "rule_version": str(struct_dec.get("version", "structure_decision_v1")),
            }
        else:
            projected["adjustment"] = None
    if "qualification" not in projected:
        projected["qualification"] = row.get("qualification", "verified" if row.get("data_status") == "verified" else "UNKNOWN")
    projected["support_resistance"] = _display_sr(row.get("support_resistance"))
    history = (history_source or row).get("history") or []
    confirmed = [item for item in history if isinstance(item, dict)
                 and not any(item.get(flag) for flag in ("is_forecast", "is_provisional", "not_actual", "is_partial"))]
    projected["history"] = [{key: value for key, value in confirmed[-1].items()
                             if key in BAR_FIELDS | {"is_forecast", "is_provisional", "adjust"}}] if confirmed else []
    return projected


def _display_numbers(value):
    """Encode safe integral floats compactly; preserve every JSON numeric value."""
    if (type(value) is float and isfinite(value) and abs(value) <= 2**53 - 1
            and value.is_integer() and not (value == 0 and copysign(1, value) < 0)):
        return int(value)
    if isinstance(value, dict):
        return {key: _display_numbers(child) for key, child in value.items()}
    if isinstance(value, list):
        return [_display_numbers(child) for child in value]
    return value


def _project_unavailable_optional(parts, unavailable_parts, source_rows, at):
    """Suppress skipped corroboration at its actual consumer paths, not grades.

    SignalGradeService attaches sector breadth after classify_row. Grades and
    technical theme observations therefore do not depend on this optional block.
    Never mutate the persisted board or rebuild themes from the smaller export
    universe: the original all-enabled research background remains intact.
    """
    unavailable = set(unavailable_parts) & {"sectors", "market_context"}
    if not unavailable:
        return parts
    def row_projection(row):
        if not isinstance(row, dict) or "sectors" not in unavailable:
            return row
        previous = row.get("sector") or {}
        sector = {"label": "未验证 / 不可用", "status": "unavailable", "available": False,
                  "reason_code": "optional_not_refreshed", "up": None, "down": None,
                  "research_only": True, "actionable": False,
                  **{key: previous[key] for key in ("source_as_of", "source_time", "fetched_at", "trade_date")
                     if isinstance(previous, dict) and key in previous}}
        return {**row, "sector": sector}
    overview_part = parts["overview"]
    projected_overview = {**overview_part, "rows": [row_projection(row) for row in overview_part.get("rows", [])]}
    if "sectors" in unavailable:
        from app.utils.sector_timing import build_sector_timing_observation
        original_timing = overview_part.get("sector_timing") or {}
        timing = build_sector_timing_observation(source_rows, at=at, market_evidence=[],
                                                  slot_hint=original_timing.get("slot_hint"))
        for theme in timing["themes"]:
            theme["market_corroboration"]["reason_code"] = "optional_not_refreshed"
        timing["market_corroboration_status"] = "unavailable"
        projected_overview["sector_timing"] = timing
    details = {}
    for code, detail in parts["details"].items():
        explanation = detail.get("decision_explanation") or {}
        caveats = explanation.get("evidence_caveats") or []
        caveats = caveats if isinstance(caveats, list) else []
        details[code] = {**detail, "decision": row_projection(detail.get("decision")),
            "decision_explanation": {**explanation,
                "evidence_caveats": list(dict.fromkeys([*caveats,
                    *[f"{part}_optional_not_refreshed" for part in ("sectors", "market_context") if part in unavailable]])),
                "grade_basis": "quote_and_technical_indicators_not_optional_market_corroboration"}}
    return {**parts, "overview": projected_overview, "details": details}


def _checked_export(bundle):
    if canonical_size(bundle) > EXPORT_MAX_BYTES:
        raise ValueError("producer export budget exceeded (canonical 16 MiB); no scope or bar truncation applied")
    return bundle


class _ClosedSessionQuoteResult(dict):
    """In-process proof type: a JSON accepted flag alone cannot open the gate."""
    def __init__(self, result, evidence, *, origin, capture):
        super().__init__({**result, "accepted_for_closed_research": True, "closed_session_research": evidence})
        self.evidence_hash = digest(evidence)
        self.origin = origin
        self.capture = capture


class _CapturedQuoteResult(dict):
    """Control evidence attached in memory; raw TaskRun fields stay unchanged."""
    def __init__(self, result, proof):
        super().__init__(result)
        self.raw_keys = tuple(sorted(result))
        self.proof = {**proof, "result_hash": digest(result)}
        self.proof_hash = digest(self.proof)


def quote_control_coverage(result, *, scope_hash, run_id):
    """Only a locally validated new batch can supplement ledger coverage."""
    if type(result) is not _CapturedQuoteResult:
        return None
    proof = result.proof
    if (digest(proof) != result.proof_hash or proof["scope_hash"] != scope_hash or proof["run_id"] != run_id
            or result.get("status") != "succeeded" or result.get("run_id") != run_id
            or set(result) - set(result.raw_keys) - {"task_name", "required"}
            or digest({key: result[key] for key in result.raw_keys}) != proof["result_hash"]):
        return None
    return {"coverage_complete": True, "requested": proof["size"], "completed": proof["size"],
            "scope_hash": proof["scope_hash"]}


def _captured_quote_result(db, settings, *, universe, result, raw_result, run_id,
                           after_id, started_at, finished_at):
    """Check actual TaskRun and fresh scoped rows, without changing qualification."""
    from app.services.snapshot_contract import _normalize_time, quote_issues
    if (not universe or len(set(universe)) != len(universe) or type(after_id) is not int or after_id < 0
            or result.get("status") != "succeeded"
            or raw_result.get("run_id") != run_id or db.get_bind().dialect.name != "sqlite"):
        return result
    size = len(universe)
    expected = {"requested": size, "received": size, "inserted": size, "realtime": size,
                "raw_realtime": size, "missing": 0, "degraded": 0}
    if (raw_result.get("missing_codes") != [] or any(type(raw_result.get(key)) is not int
            or raw_result[key] != value for key, value in expected.items())):
        return result
    start, end = _normalize_time(started_at, settings), _normalize_time(finished_at, settings)
    run = db.scalar(select(TaskRun).where(TaskRun.run_id == run_id, TaskRun.task_name == "refresh_quotes"))
    if (start is None or end is None or start > end or run is None or run.status != "succeeded"
            or run.finished_at is None or run.started_at is None
            or not start <= _normalize_time(run.started_at, settings) <= _normalize_time(run.finished_at, settings) <= end
            or digest(run.result_json) != digest(raw_result)):
        return result
    rows = db.execute(select(QuoteSnapshot, Instrument.ts_code).join(
        Instrument, Instrument.id == QuoteSnapshot.instrument_id).where(QuoteSnapshot.id > after_id)).all()
    if len(rows) != size or {code for _, code in rows} != set(universe):
        return result
    for quote, _ in rows:
        fetched = _normalize_time(quote.fetched_at, settings)
        if (fetched is None or not start <= fetched <= end or quote_issues(quote, settings, at=end)
                or quote.is_realtime is not True or quote.timestamp_verified is not True or quote.degraded_reason
                or not isinstance(quote.source, str) or not quote.source.strip() or "mock" in quote.source.lower()
                or type(quote.price) not in (int, float) or not isfinite(quote.price) or quote.price <= 0
                or not isinstance(quote.quality_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", quote.quality_hash)):
            return result
    selected = _selected_quotes(db, universe)
    if {quote.id for quote in selected.values()} != {quote.id for quote, _ in rows}:
        return result
    origin = _closed_database_identity(db)
    if origin[0] != "sqlite-file":
        return result
    return _CapturedQuoteResult(result, {"run_id": run_id, "scope_hash": digest(sorted(universe)), "size": size,
        "database_hash": digest(origin), "quote_batch_hash": _quote_batch_hash(selected, settings),
        "task_hash": digest({"run_id": run_id, "result": raw_result})})


def closed_session_result_accepted(result):
    return (type(result) is _ClosedSessionQuoteResult and result.get("status") == "partial"
            and result.get("accepted_for_closed_research") is True
            and digest(result.get("closed_session_research")) == result.evidence_hash)


class _SettledDailyQuoteResult(dict):
    def __init__(self, result, context):
        super().__init__({**result, "settled_daily_research": context.observation})
        self.context = context
        self.result_hash = digest(dict(self))
        self.full_base = None
        self.full_base_hash = None
        self.board_hash = None


def settled_daily_result_accepted(result):
    return (type(result) is _SettledDailyQuoteResult and result.get("status") == "partial"
            and digest({key: value for key, value in result.items() if key not in {"task_name", "required"}})
                == result.result_hash
            and result.get("settled_daily_research") == result.context.observation)


def _previous_session_research(result, at, settings):
    if settled_daily_result_accepted(result):
        session = result.context.base["target_trade_date"]
    elif closed_session_result_accepted(result):
        session = result["closed_session_research"]["source_session"]
    else:
        return False
    from app.services.snapshot_contract import _normalize_time
    return session != _normalize_time(at, settings).date().isoformat()


def settled_daily_control(result, *, scope_hash, run_id):
    if (not settled_daily_result_accepted(result) or result.context.run_id != run_id
            or result.context.observation["scope_hash"] != scope_hash):
        return None
    return {"accepted_settled_daily": True, "input_basis": "settled_daily_bars",
            "settled_daily_input_hash": result.context.base["input_hash"],
            "settled_daily_quote_hash": result.context.quote_hash}


def _settled_receipt_hash(context):
    return digest({"base": context.base, "quote_hash": context.quote_hash, "task_hash": context.task_hash,
        "run_id": context.run_id, "after_id": context.after_id,
        "started_at": context.started_at.isoformat(), "finished_at": context.finished_at.isoformat()})


def _latest_board_hash(db):
    from app.models import DecisionBoardSnapshot
    row = db.scalar(select(DecisionBoardSnapshot).order_by(
        DecisionBoardSnapshot.generated_at.desc(), DecisionBoardSnapshot.id.desc()
    ).limit(1))
    return stable_hash({c.name: getattr(row, c.name) for c in DecisionBoardSnapshot.__table__.columns}) if row else None


def _settled_quote_capture(db, settings, context):
    from app.services.snapshot_contract import _normalize_time
    size = len(context.base["target_codes"])
    run = db.scalar(select(TaskRun).where(TaskRun.run_id == context.run_id, TaskRun.task_name == "refresh_quotes"))
    if (run is None or run.status != "partial" or run.finished_at is None
            or not context.started_at <= _normalize_time(run.started_at, settings)
                <= _normalize_time(run.finished_at, settings) <= context.finished_at
            or stable_hash({c.name: getattr(run, c.name) for c in TaskRun.__table__.columns}) != context.task_hash):
        raise ValueError("settled-daily quote task changed")
    raw = run.result_json or {}
    if (raw.get("status") != "partial" or raw.get("coverage_complete") is not False
            or raw.get("missing_codes") != [] or raw.get("missing") != 0
            or any(type(raw.get(key)) is not int or raw[key] != size for key in ("requested", "received", "inserted"))):
        raise ValueError("settled-daily complete display quote batch required")
    rows = db.scalars(select(QuoteSnapshot).where(QuoteSnapshot.id > context.after_id)).all()
    selected = _selected_quotes(db, context.base["target_codes"])
    if (len(rows) != size or {q.id for q in rows} != {q.id for q in selected.values()}
            or _quote_batch_hash(selected, settings) != context.quote_hash):
        raise ValueError("settled-daily quote batch changed")
    for quote in rows:
        fetched, source = _normalize_time(quote.fetched_at, settings), _normalize_time(quote.quote_time, settings)
        if (fetched is None or source is None or source > fetched or source.date().isoformat() > context.base["target_trade_date"]
                or not context.started_at <= fetched <= context.finished_at
                or not isinstance(quote.source, str) or not quote.source.strip() or "mock" in quote.source.lower()
                or type(quote.price) not in (int, float) or not isfinite(quote.price) or quote.price <= 0
                or not isinstance(quote.quality_hash, str) or not re.fullmatch(r"[0-9a-f]{64}", quote.quality_hash)):
            raise ValueError("settled-daily invalid display quote input")
    return selected


def _revalidate_settled_daily_input(db, settings, context, now, *, codes=None,
                                    partial_settlement_coverage=None):
    from app.services.snapshot_contract import _normalize_time
    if (_settled_receipt_hash(context) != context.receipt_hash
            or _normalize_time(now, settings) < context.finished_at
            or str(_closed_research_session(now, settings)) != context.base["target_trade_date"]
            or codes is not None and sorted(codes) != context.base["target_codes"]):
        raise ValueError("settled-daily receipt scope/time mismatch")
    current = _base_state(settings, context.base["target_codes"], context.base["code_sha"], now,
                          _bars_only=True, _db=db,
                          partial_settlement_coverage=partial_settlement_coverage)
    if current != context.base:
        raise ValueError("settled-daily database/session/input changed")
    return _settled_quote_capture(db, settings, context)


def _settled_daily_quote_result(db, settings, *, universe, result, after_id, started_at,
                                finished_at, private_research, enabled,
                                partial_settlement_coverage=None):
    from dataclasses import replace
    from app.services.settled_daily_input import SettledDailyInput
    from app.services.snapshot_contract import _normalize_time
    if (not enabled or not private_research or settings.market_provider not in {"public_composite", "akshare"}
            or result.get("status") != "partial" or not universe):
        return result
    try:
        start, end = _normalize_time(started_at, settings), _normalize_time(finished_at, settings)
        if start is None or end is None or start > end or _closed_research_session(end, settings) is None:
            return result
        base = _base_state(settings, universe, os.environ.get("GIT_COMMIT_SHA"), end, _bars_only=True, _db=db,
                           partial_settlement_coverage=partial_settlement_coverage)
        run = db.scalar(select(TaskRun).where(TaskRun.run_id == result.get("run_id"), TaskRun.task_name == "refresh_quotes"))
        if run is None:
            return result
        context = SettledDailyInput(base=base, quote_hash=_quote_batch_hash(_selected_quotes(db, universe), settings),
            task_hash=stable_hash({c.name: getattr(run, c.name) for c in TaskRun.__table__.columns}),
            run_id=run.run_id, after_id=after_id, started_at=start, finished_at=end, receipt_hash="")
        context = replace(context, receipt_hash=_settled_receipt_hash(context))
        _revalidate_settled_daily_input(db, settings, context, end, codes=universe,
                                        partial_settlement_coverage=partial_settlement_coverage)
        return _SettledDailyQuoteResult(result, context)
    except (ValueError, TypeError):
        return result


def _closed_database_identity(db):
    if db.get_bind().dialect.name != "sqlite":
        raise ValueError("closed-session evidence requires owned SQLite")
    database = next(row[2] for row in db.connection().exec_driver_sql("PRAGMA database_list") if row[1] == "main")
    if not database:
        return ("sqlite-memory", db.connection().connection.dbapi_connection)
    path = Path(database).resolve()
    stat = path.stat()
    return ("sqlite-file", os.path.normcase(str(path)), stat.st_dev, stat.st_ino)


def _closed_research_session(at, settings, calendar=None):
    from app.services.snapshot_contract import _normalize_time
    from app.services.trading_calendar_service import TradingCalendarService
    local = _normalize_time(at, settings)
    if local is None or settings.timezone_name != "Asia/Shanghai":
        return None
    calendar = calendar or TradingCalendarService(settings)
    decision = calendar.decision(local.date())
    if not decision.verified or not decision.is_trade_day:
        return None
    wall = local.time().replace(tzinfo=None)
    if wall >= time(16):
        return local.date()
    if wall >= time(9):
        return None
    day = local.date()
    for _ in range(30):
        day -= timedelta(days=1)
        decision = calendar.decision(day)
        if not decision.verified:
            return None
        if decision.is_trade_day:
            return day
    return None


def _closing_selection_matches(result, selected):
    return {quote.id for quote in selected.values()} == set(result.capture["quote_ids"])


def _rejected_closing_batch(result, reason):
    return {**result, "accepted_for_closed_research": False, "closed_session_research": {
        "contract_version": CLOSED_SESSION_INPUT_VERSION, "accepted": False, "reason": reason}}


def _revalidate_closed_session_capture(db, settings, result, universe, now):
    from app.services.snapshot_contract import _normalize_time
    error = "closed-session evidence database/scope/captured input mismatch"
    if (not closed_session_result_accepted(result) or result.origin != _closed_database_identity(db)
            or tuple(sorted(universe or ())) != result.capture["universe"]
            or settings.market_provider != result.capture["provider"]
            or _normalize_time(now, settings) < result.capture["finished_at"]
            or str(_closed_research_session(now, settings)) != result["closed_session_research"]["source_session"]):
        raise ValueError(error)
    fresh = _closed_session_quote_result(db, settings, universe=universe, result=dict(result),
        after_id=result.capture["after_id"], started_at=result.capture["started_at"],
        finished_at=result.capture["finished_at"], private_research=True, enabled=True)
    if (not closed_session_result_accepted(fresh) or fresh.evidence_hash != result.evidence_hash
            or fresh.capture["quote_ids"] != result.capture["quote_ids"]):
        raise ValueError(error)
    instruments = list(db.scalars(select(Instrument).where(Instrument.ts_code.in_(universe))))
    # This is the exact selector used by instrument_detail: source time, then ID.
    selected = latest_rows(db, QuoteSnapshot, [row.id for row in instruments], QuoteSnapshot.quote_time.desc())
    if not _closing_selection_matches(result, selected):
        raise ValueError("closed-session evidence is not the actual detail quote selection")
    return {row.ts_code: selected[row.id] for row in instruments}


def _closed_session_quote_result(db, settings, *, universe, result, after_id, started_at,
                                 finished_at, private_research, enabled, calendar=None):
    """Validate only this newly fetched batch; never update quote or task status."""
    from app.services.snapshot_contract import _normalize_time
    if not enabled:
        return result
    def reject(reason):
        return _rejected_closing_batch(result, reason)
    if not private_research or settings.market_provider not in {"public_composite", "akshare"}:
        return reject("private_public_source_scope_required")
    start, end = _normalize_time(started_at, settings), _normalize_time(finished_at, settings)
    if (settings.timezone_name != "Asia/Shanghai" or start is None or end is None or start > end
            or start.date() != end.date()):
        return reject("closed_session_window_required")
    target_session = _closed_research_session(end, settings, calendar)
    if target_session is None or _closed_research_session(start, settings, calendar) != target_session:
        return reject("verified_closed_trade_session_required")
    size = len(universe or [])
    expected_counts = {"requested": size, "received": size, "inserted": size, "realtime": 0,
                       "raw_realtime": size, "degraded": size, "missing": 0}
    if (not size or len(set(universe)) != size or type(after_id) is not int or after_id < 0
            or result.get("status") != "partial" or result.get("coverage_complete") is not False
            or result.get("missing_codes") != [] or not isinstance(result.get("run_id"), str) or not result["run_id"]
            or any(type(result.get(key)) is not int or result[key] != value for key, value in expected_counts.items())):
        return reject("complete_current_quote_batch_required")
    run = db.scalar(select(TaskRun).where(TaskRun.run_id == result["run_id"], TaskRun.task_name == "refresh_quotes"))
    if (run is None or run.status != "partial" or run.finished_at is None
            or not start <= _normalize_time(run.started_at, settings) <= _normalize_time(run.finished_at, settings) <= end
            or any((run.result_json or {}).get(key) != result.get(key) for key in expected_counts)):
        return reject("current_quote_task_identity_mismatch")
    rows = db.execute(select(QuoteSnapshot, Instrument.ts_code).join(
        Instrument, Instrument.id == QuoteSnapshot.instrument_id).where(QuoteSnapshot.id > after_id)).all()
    if len(rows) != size or {code for _, code in rows} != set(universe):
        return reject("new_quote_scope_mismatch")
    identities = []
    source_times = []
    expected_reason = ("quote source timestamp is stale" if target_session == end.date()
                       else "quote source date is not today")
    for quote, code in rows:
        if (quote.source != "sina:hq_sinajs:v1" or quote.is_realtime is not False
                or quote.timestamp_verified is not False
                or quote.degraded_reason != expected_reason
                or isinstance(quote.price, bool) or not isinstance(quote.price, (float, int))
                or not isfinite(quote.price) or quote.price <= 0
                or not isinstance(quote.quality_hash, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", quote.quality_hash)
                or not isinstance(quote.quote_time, datetime) or not isinstance(quote.fetched_at, datetime)):
            return reject("only_phase_specific_closing_timestamp_reason_allowed")
        source, fetched = _normalize_time(quote.quote_time, settings), _normalize_time(quote.fetched_at, settings)
        if (source.date() != target_session or not time(15) <= source.time().replace(tzinfo=None) <= time(16)
                or not start <= fetched <= end or source > fetched):
            return reject("quote_source_or_fetch_window_mismatch")
        source_times.append(source.isoformat())
        identity = {column.name: getattr(quote, column.name) for column in QuoteSnapshot.__table__.columns}
        identity.update(ts_code=code, quote_time=source.isoformat(), fetched_at=fetched.isoformat())
        identities.append(identity)
    evidence = {"contract_version": CLOSED_SESSION_INPUT_VERSION, "accepted": True,
        "mode": "closed_session_nonrealtime", "source_session": target_session.isoformat(),
        "source_degraded_reason": expected_reason,
        "quote_count": size, "run_id": result["run_id"], "source_time_min": min(source_times),
        "source_time_max": max(source_times), "fetch_window_start": start.isoformat(),
        "fetch_window_end": end.isoformat(), "input_hash": stable_hash(sorted(identities, key=lambda row: row["ts_code"])),
        "is_realtime": False, "actionable": False, "research_only": True,
        "qualification": "UNKNOWN", "calibration_status": "not_calibrated"}
    capture = {"universe": tuple(sorted(universe)), "quote_ids": tuple(sorted(quote.id for quote, _ in rows)),
               "after_id": after_id, "started_at": start, "finished_at": end, "provider": settings.market_provider}
    return _ClosedSessionQuoteResult(result, evidence, origin=_closed_database_identity(db), capture=capture)


def local_settings(
    root: Path | str,
    database: Path | str,
    profile: str = "live",
    market_provider: str | None = None,
) -> Settings:
    original_root = Path(root)
    original_database = Path(database)
    if original_root.is_symlink() or original_database.is_symlink():
        raise ValueError("symlink database rejected")
    root_resolved = original_root.resolve()
    db_resolved = original_database.resolve()

    marker_name = ".local-live" if profile == "live" else ".shadow-local"
    if not (root_resolved / marker_name).is_file():
        raise ValueError(f"local ownership marker required: {marker_name}")
    if any((root_resolved / child).is_symlink() for child in (marker_name, "outbox", "receipts", "config")):
        raise ValueError("symlink local output/config path rejected")
    if db_resolved.name != "research.sqlite3":
        raise ValueError("dedicated existing local SQLite database required")
    if (
        root_resolved == root_resolved.parent
        or root_resolved not in db_resolved.parents
        or db_resolved.suffix != ".sqlite3"
        or not db_resolved.exists()
    ):
        raise ValueError("dedicated existing local SQLite database required")

    provider = market_provider or ("akshare" if profile == "live" else "mock")
    if profile == "live" and provider == "mock":
        raise ValueError("live profile rejects mock provider")

    os.environ["WORKSPACE_BRIDGE_ENABLED"] = "false"
    os.environ["WORKSPACE_DAILY_REVIEW_ENABLED"] = "false"

    return Settings(
        _env_file=None,
        app_env="test",
        market_provider=provider,
        allow_mock_fallback=False,
        auto_create_schema=False,
        database_url=f"sqlite:///{db_resolved.as_posix()}",
        auth_enabled=False,
        llm_enabled=False,
        analysis_enabled=False,
        ocr_mode="disabled",
        workspace_research_source="database",
        scheduler_enabled=False,
    )


def load_local_config(root: Path, config: Path | None = None, *, content: bytes | None = None) -> dict:
    path = config or root / "config" / "live.json"
    if not path.is_file() or path.is_symlink():
        raise ValueError("local config file required")
    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate config field")
            result[key] = value
        return result
    def reject_constant(_value):
        raise ValueError("nonfinite config number")
    try:
        raw = path.read_bytes() if content is None else content
        if not isinstance(raw, bytes):
            raise ValueError("config bytes required")
        value = json.loads(raw, object_pairs_hook=unique_object, parse_constant=reject_constant)
    except (ValueError, OSError):
        raise ValueError("invalid local config JSON") from None
    universe = value.get("universe") if isinstance(value, dict) else None
    if (not isinstance(universe, list) or not universe
            or any(not isinstance(code, str) or not re.fullmatch(r"\d{6}\.(SH|SZ)", code) for code in universe)
            or len(set(universe)) != len(universe)):
        raise ValueError("config requires a nonempty unique ETF universe")
    return value


def validate_provider_admission(
    market_provider: str, profile: str = "live", *, evidence: dict | None = None,
    purpose: str = "export", now: datetime | None = None, private_research: bool = False,
) -> dict[str, Any]:
    if profile == "live" and market_provider == "mock":
        raise ValueError("mock provider not permitted in live profile")

    if purpose not in {"compute", "export"}:
        raise ValueError("unknown admission purpose")
    now = now or datetime.now(timezone.utc)
    evidence = evidence if isinstance(evidence, dict) else {}
    issues = []
    def explicitly_restricted(value):
        if isinstance(value, dict):
            return any((key in {"status", "license_status"} and isinstance(item, str)
                        and item.strip().upper() in {"DENIED", "REVOKED", "EXPIRED"})
                       or explicitly_restricted(item) for key, item in value.items())
        if isinstance(value, list):
            return any(explicitly_restricted(item) for item in value)
        return False
    restricted = explicitly_restricted(evidence)
    if evidence.get("schema") != "provider-admission-evidence-v1" or evidence.get("provider") != market_provider:
        issues.append("provider_evidence_missing_or_mismatched")
    rows = evidence.get("interfaces") or []
    rows = rows if isinstance(rows, list) else []
    by_name = {r.get("name"): r for r in rows if isinstance(r, dict)}
    if len(by_name) != len(rows):
        issues.append("invalid_or_duplicate_interfaces")
    for name in ("daily_bars", "quotes", "sector_snapshots", "market_context"):
        row = by_name.get(name, {})
        try:
            expiry = timestamp(row.get("valid_until"))
        except ValueError:
            expiry = None
        if expiry is None or expiry <= now:
            issues.append(f"{name}:evidence_expired_or_missing")
        if expiry is not None and expiry <= now:
            restricted = True
        for permission in (("acquire", "store", "display") if purpose == "export" else ("acquire", "store")):
            item = row.get(permission) or {}
            if (not isinstance(item, dict) or item.get("status") != "VERIFIED"
                    or item.get("evidence_type") != "upstream_terms_or_license"
                    or not isinstance(item.get("evidence_ref"), str) or not item["evidence_ref"].strip()
                    or item["evidence_ref"].lower().startswith("owner-approval:")):
                issues.append(f"{name}:{permission}_UNKNOWN")
        if purpose == "export":
            units = row.get("units") or {}
            adjustment = row.get("adjustment_basis") or {}
            source_time = row.get("source_timestamp_quality") or {}
            if not (isinstance(units, dict) and units.get("volume") == "shares"
                    and units.get("amount") == "CNY" and units.get("return") == "fraction"
                    and units.get("evidence_ref")):
                issues.append(f"{name}:units_UNKNOWN")
            if not (isinstance(adjustment, dict) and adjustment.get("value") in {"raw", "qfq"}
                    and adjustment.get("evidence_ref")):
                issues.append(f"{name}:adjustment_UNKNOWN")
            if not (isinstance(source_time, dict) and source_time.get("status") == "VERIFIED"
                    and source_time.get("evidence_ref")):
                issues.append(f"{name}:source_time_UNKNOWN")
    admitted = not issues and market_provider != "mock" and not restricted and not private_research
    owner_scope = (private_research is True and profile == "live"
                   and market_provider in {"public_composite", "akshare"} and not restricted)
    return {
        "provider": market_provider,
        "profile": profile,
        "admitted": admitted,
        "operation_permitted": admitted or owner_scope,
        "usage_scope": "owner_private_research" if owner_scope else "documented_provider_use",
        "admission_policy_version": ADMISSION_POLICY_VERSION,
        "source_qualification": "UNKNOWN",
        "restrictions_present": restricted,
        "license_status": "evidence_verified" if admitted else "UNKNOWN",
        "source_timestamp_quality": "evidence_verified" if admitted and purpose == "export" else "UNKNOWN",
        "purpose": purpose,
        "issues": issues,
        "actionable": False,
        "research_only": True,
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }


def doctor_check(root: Path | str, database: Path | str, profile: str = "live") -> dict[str, Any]:
    r = Path(root)
    d = Path(database)
    root_exists = r.exists() and r.is_dir()
    marker_name = ".local-live" if profile == "live" else ".shadow-local"
    marker_exists = (r / marker_name).is_file()
    db_exists = d.exists() and d.is_file()

    disk_free_gb = 0.0
    if root_exists:
        try:
            total, used, free = shutil.disk_usage(r)
            disk_free_gb = round(free / (1024**3), 2)
        except OSError:
            pass

    provider = "akshare" if profile == "live" else "mock"
    prov_adm = {}
    try:
        prov_adm = validate_provider_admission(provider, profile=profile)
    except Exception as exc:
        prov_adm = {"error": str(exc), "admitted": False}

    return {
        "profile": profile,
        "root_path": str(r),
        "root_exists": root_exists,
        "marker_exists": marker_exists,
        "database_path": str(d),
        "database_exists": db_exists,
        "disk_free_gb": disk_free_gb,
        "disk_sufficient": disk_free_gb >= 2.0,
        "provider_status": prov_adm,
        "contract_version": CONTRACT_VERSION,
    }


def _quote_retry_open(settings: Settings, started: datetime, slot_id: str | None,
                      universe: list[str] | None, closed_research: bool, requested: list[str]) -> bool:
    """Recheck the actual batch and remaining window after a typed timeout."""
    from app.services.trading_calendar_service import TradingCalendarService
    from app.workspace.local_stability import DEFAULT_DEADLINES
    from app.workspace.refresh_policy import session_quote_window_open

    approved = _approved_universe(universe)
    if (not approved or settings.timezone_name != "Asia/Shanghai" or started.tzinfo is None
            or len(requested) != len(approved) or set(requested) != set(approved)):
        return False
    if not TradingCalendarService(settings).actionable_day(started.date()):
        return False
    now = datetime.now(settings.timezone)
    if now < started or now.date() != started.date():
        return False
    if closed_research is True and started.hour >= 16:
        # Keep the same verified session and reserve one full Sina request budget.
        if (_closed_research_session(started, settings) != started.date()
                or _closed_research_session(now, settings) != started.date()):
            return False
        if now - started > timedelta(seconds=30):
            return False
        latest = now + timedelta(seconds=6)
        if slot_id is None:
            return latest.date() == started.date()
        return (_settlement_slot_eligible(slot_id, started, settings)
                and _settlement_slot_eligible(slot_id, latest, settings))
    if (started.hour < 12 <= now.hour
            or not session_quote_window_open(started, is_trade_day=True)
            or not session_quote_window_open(now, is_trade_day=True)):
        return False
    if slot_id is None:
        return True
    if not isinstance(slot_id, str):
        return False
    slot = slot_id.rsplit(" ", 1)[-1]
    if slot not in DEFAULT_DEADLINES or slot_id != f"{started.date()} {slot}":
        return False
    planned = datetime.combine(started.date(), time.fromisoformat(slot), tzinfo=settings.timezone)
    return planned <= started and now < planned + timedelta(seconds=DEFAULT_DEADLINES[slot])


def _settlement_slot_eligible(slot_id: str | None, now: datetime, settings: Settings) -> bool:
    if settings.timezone_name != "Asia/Shanghai" or not isinstance(slot_id, str) or now.tzinfo is None:
        return False
    local_now = now.astimezone(settings.timezone)
    if slot_id != f"{local_now.date().isoformat()} 17:40":
        return False
    start = local_now.replace(hour=17, minute=40, second=0, microsecond=0)
    return start <= local_now < start + timedelta(minutes=10)


PARTIAL_SETTLEMENT_BASIS = "stored_qualified_complete"
EXPECTED_SKIP_REASON = "upstream_daily_incomplete"
INTRADAY_SKIP_SLOTS = ("15:15", "16:10", "16:40")


def _approved_universe(universe) -> tuple[str, ...] | None:
    """The single approved scope authority; never accept a reduced universe."""
    if not isinstance(universe, (list, tuple)) or not universe:
        return None
    try:
        return display_scope.assert_approved_display_universe(list(universe))
    except display_scope.ApprovedScopeError:
        return None


def _bars_coverage_rows(result: dict, universe, *, require_stored_complete: bool) -> list[dict] | None:
    diagnostics = result.get("coverage_diagnostics")
    rows = diagnostics.get("rows") if isinstance(diagnostics, dict) else None
    if not isinstance(rows, list) or not isinstance(universe, (list, tuple)) or len(rows) != len(universe):
        return None
    if any(not isinstance(row, dict) for row in rows):
        return None
    codes = {row.get("ts_code") for row in rows}
    if codes != set(universe):
        return None
    if any(row.get("stored_history_status") == "unavailable" for row in rows):
        return None
    if require_stored_complete and any(row.get("stored_qualified_target_complete") is not True for row in rows):
        return None
    return rows


def partial_settlement_bars_coverage(result, *, universe, slot_id, now, settings) -> dict | None:
    """Qualify the 17:40 partial-settlement basis from stored-qualified daily bars.

    The response may be missing target-date rows, but the local database must
    already hold every approved code's qualified bar for the settled session.
    This is an input-acceptance proof only; it never relaxes the delivery
    deadline or the approved 34-code display scope.
    """
    if (not isinstance(result, dict) or not isinstance(slot_id, str) or not isinstance(now, datetime)
            or now.tzinfo is None):
        return None
    if not _settlement_slot_eligible(slot_id, now, settings):
        return None
    approved = _approved_universe(universe)
    if approved is None or len(approved) != len(universe):
        return None
    if result.get("status") != "partial" or result.get("coverage_complete") is not False:
        return None
    if result.get("failure_stage") or result.get("error_type") or result.get("reason"):
        return None
    requested = result.get("requested")
    completed = result.get("completed")
    response_completed = result.get("response_target_completed", completed)
    stored = result.get("stored_qualified_target_completed")
    failed = result.get("failed_count")
    if type(requested) is not int or requested != len(approved):
        return None
    if type(completed) is not int or not 1 <= completed < requested:
        return None
    if type(response_completed) is not int or not 0 <= response_completed <= requested:
        return None
    if type(stored) is not int or stored != requested:
        return None
    if type(failed) is not int or failed != 0:
        return None
    from app.services.settlement import settled_session
    local_now = now.astimezone(settings.timezone)
    target = result.get("target_trade_date")
    if not isinstance(target, str) or target != settled_session(settings, local_now).isoformat():
        return None
    if _bars_coverage_rows(result, approved, require_stored_complete=True) is None:
        return None
    return {
        "slot_id": slot_id,
        "target_trade_date": target,
        "requested": requested,
        "completed": completed,
        "response_target_completed": response_completed,
        "stored_qualified_target_completed": stored,
        "coverage_complete": False,
        "accepted_basis": PARTIAL_SETTLEMENT_BASIS,
        "evaluated_at": local_now.isoformat(),
    }


def partial_settlement_result_accepted(result, *, settings, universe, slot_id=None, now=None) -> bool:
    """Re-run the full acceptance gate; a marker alone is never trusted."""
    if not isinstance(result, dict) or result.get("accepted_partial_settlement") is not True:
        return False
    coverage = result.get("settlement_coverage")
    if not isinstance(coverage, dict):
        return False
    if slot_id is None:
        slot_id = coverage.get("slot_id")
    if now is None:
        evaluated = coverage.get("evaluated_at")
        if not isinstance(evaluated, str):
            return False
        try:
            now = datetime.fromisoformat(evaluated)
        except ValueError:
            return False
    if not isinstance(now, datetime) or now.tzinfo is None:
        return False
    recomputed = partial_settlement_bars_coverage(
        result, universe=universe, slot_id=slot_id, now=now, settings=settings)
    return recomputed is not None and recomputed == coverage


def partial_settlement_lineage_accepted(result, *, universe, base_manifest) -> bool:
    """Lineage-time revalidation without pretending the decision clock is now.

    The 17:40 window was already proven when the marker was written; lineage
    re-checks every data/scope claim plus the settled target date.
    """
    if not isinstance(result, dict) or result.get("accepted_partial_settlement") is not True:
        return False
    coverage = result.get("settlement_coverage")
    if not isinstance(coverage, dict) or not isinstance(base_manifest, dict):
        return False
    approved = _approved_universe(universe)
    if approved is None or len(approved) != len(universe):
        return False
    target = base_manifest.get("target_trade_date")
    slot_id = coverage.get("slot_id")
    if (not isinstance(slot_id, str) or not isinstance(target, str)
            or slot_id != f"{target} 17:40"):
        return False
    requested = coverage.get("requested")
    completed = coverage.get("completed")
    stored = coverage.get("stored_qualified_target_completed")
    if (coverage.get("accepted_basis") != PARTIAL_SETTLEMENT_BASIS
            or coverage.get("coverage_complete") is not False
            or type(requested) is not int or requested != len(approved)
            or type(completed) is not int or not 1 <= completed < requested
            or type(stored) is not int or stored != requested
            or coverage.get("target_trade_date") != target):
        return False
    if (result.get("status") != "partial" or result.get("coverage_complete") is not False
            or result.get("completed") != completed
            or result.get("stored_qualified_target_completed") != stored
            or result.get("failed_count") != 0
            or result.get("failure_stage") or result.get("error_type") or result.get("reason")):
        return False
    return _bars_coverage_rows(result, approved, require_stored_complete=True) is not None


def _stored_partial_bars_accepted(result, *, universe, target, coverage) -> bool:
    """Accept a stored partial refresh_bars TaskRun only from the same proof.

    TaskRun.result_json is the durable record; the in-process marker is not
    persisted into research tables. The validated coverage proof is the only
    authority that may relax the stored bars stage to partial.
    """
    if settlement_coverage_for_export(coverage, universe=universe, target_trade_date=target) is None:
        return False
    failed = result.get("failed_count")
    if failed is None:
        failures = result.get("failures")
        failed = len(failures) if isinstance(failures, list) else None
    if (result.get("status") != "partial" or result.get("coverage_complete") is not False
            or result.get("failure_stage") or result.get("error_type") or result.get("reason")
            or result.get("completed") != coverage.get("completed")
            or result.get("stored_qualified_target_completed") != coverage.get("stored_qualified_target_completed")
            or type(failed) is not int or failed != 0
            or result.get("target_trade_date") != target):
        return False
    return _bars_coverage_rows(result, universe, require_stored_complete=True) is not None


def expected_intraday_skip(result_or_results, *, slot_id, universe, now, settings) -> dict | None:
    """First-attempt intraday upstream-incomplete terminal candidate.

    Only the three intraday slots qualify, only when the daily refresh itself
    reports a clean partial response and the stored qualified history is still
    incomplete. The ledger revalidates attempt facts before making it terminal.
    """
    if not isinstance(now, datetime) or now.tzinfo is None or not isinstance(slot_id, str):
        return None
    approved = _approved_universe(universe)
    if approved is None or len(approved) != len(universe):
        return None
    parts = slot_id.split()
    if len(parts) != 2 or parts[1] not in INTRADAY_SKIP_SLOTS:
        return None
    try:
        session = date.fromisoformat(parts[0])
    except ValueError:
        return None
    local_now = now.astimezone(settings.timezone)
    if local_now.date() != session:
        return None
    planned = datetime.combine(session, time.fromisoformat(parts[1])).replace(tzinfo=settings.timezone)
    if not planned <= local_now < planned + timedelta(minutes=10):
        return None
    results = result_or_results if isinstance(result_or_results, list) else [result_or_results]
    if not isinstance(results, list) or not results or any(not isinstance(item, dict) for item in results):
        return None
    required = [item for item in results if item.get("task_name") not in OPTIONAL_TASK_PARTS]
    if len(required) != 1 or required[0].get("task_name") != "refresh_bars":
        return None
    bars = required[0]
    if bars.get("status") != "partial" or bars.get("coverage_complete") is not False:
        return None
    if bars.get("failure_stage") or bars.get("error_type") or bars.get("reason"):
        return None
    requested = bars.get("requested")
    completed = bars.get("completed")
    response_completed = bars.get("response_target_completed", completed)
    stored = bars.get("stored_qualified_target_completed")
    failed = bars.get("failed_count")
    if type(requested) is not int or requested != len(approved):
        return None
    if type(completed) is not int or not 1 <= completed < requested:
        return None
    if type(response_completed) is not int or not 0 <= response_completed <= requested:
        return None
    if type(stored) is not int or not 0 <= stored < requested:
        return None
    if type(failed) is not int or failed != 0:
        return None
    from app.services.settlement import settled_session
    target = bars.get("target_trade_date")
    if not isinstance(target, str) or target != settled_session(settings, local_now).isoformat():
        return None
    if _bars_coverage_rows(bars, approved, require_stored_complete=False) is None:
        return None
    return {
        "slot_id": slot_id,
        "reason": EXPECTED_SKIP_REASON,
        "target_trade_date": target,
        "requested": requested,
        "completed": completed,
        "response_target_completed": response_completed,
        "stored_qualified_target_completed": stored,
        "failed_count": 0,
    }


def compute_local(settings: Settings, universe: list[str] | None = None, *, admission: dict | None = None,
                  private_research: bool = False, closed_session_research: bool = False,
                  on_task=None, settlement_slot_id: str | None = None,
                  execution_hash: str | None = None) -> list[dict[str, Any]]:
    if settings.market_provider == "mock" and settings.app_env == "local_research":
        raise ValueError("live profile rejects mock provider")

    if settings.market_provider != "mock" and not validate_provider_admission(
        settings.market_provider, evidence=admission, purpose="compute", private_research=private_research
    )["operation_permitted"]:
        raise ValueError("provider acquisition/storage admission UNKNOWN")
    from app.services.task_service import TaskService
    from app.services.execution_policy import TaskExecutionPolicy
    from app.workspace.local_job_ledger import public_error_type

    if private_research:
        settings = settings.model_copy(update={"tushare_token": "", "ftshare_enabled": False})
    engine = create_engine(settings.database_url)
    service = (TaskService(settings, execution_policy=TaskExecutionPolicy(resolve_runtime_provider=False))
               if private_research else TaskService(settings))
    results = []
    research_input = None
    quote_proof = None
    partial_bars_coverage = None
    try:
        task_names = [
            "refresh_market_context",
            "refresh_bars",
            "refresh_quotes",
            "refresh_sector_snapshots",
            "refresh_indicators",
            "refresh_forecasts",
            "refresh_signals",
            "refresh_decision_board",
        ]

        for task in task_names:
            # Live breadth endpoints stamp undated data with the collection day.
            # A previous-session quote proof cannot authorize today's sectors.
            if task == "refresh_sector_snapshots" and _previous_session_research(
                    quote_proof, datetime.now(settings.timezone), settings):
                continue
            required = task not in OPTIONAL_TASK_PARTS
            run_id = uuid4().hex
            if on_task is not None:
                on_task(task, None, run_id)
            phase = "compute_transaction_start"
            try:
                with Session(engine) as db, db.begin():
                    if engine.dialect.name == 'sqlite':
                        db.connection().exec_driver_sql('BEGIN')
                    phase = "compute_input_validation"
                    kwargs: dict[str, Any] = {}
                    if task == "refresh_bars":
                        kwargs["lookback_days"] = 420
                        if private_research:
                            kwargs["retry_history_once"] = True
                    if universe and task in {"refresh_bars", "refresh_quotes", "refresh_indicators",
                                             "refresh_forecasts", "refresh_signals", "refresh_decision_board"}:
                        kwargs["codes"] = universe
                    before_quote_id = ((db.scalar(select(func.max(QuoteSnapshot.id))) or 0)
                                       if task == "refresh_quotes" else 0)
                    started = datetime.now(settings.timezone)
                    if (task == "refresh_quotes" and private_research is True
                            and settings.market_provider == "public_composite"):
                        kwargs["quote_retry_guard"] = partial(
                            _quote_retry_open, settings, started, settlement_slot_id, universe, closed_session_research)
                    if (task == "refresh_quotes" and private_research and closed_session_research
                            and _settlement_slot_eligible(settlement_slot_id, started, settings)
                            and _closed_research_session(started, settings) is not None):
                        from app.providers.tencent import TencentProvider
                        service.provider._settlement_quote_session = started.date()
                        service.provider._settlement_quote_at = started
                        for provider in getattr(service.provider, "providers", ()):
                            if type(provider) is TencentProvider:
                                provider._enable_settlement_quote_fallback(settlement_slot_id)
                    if research_input is not None and task in {"refresh_signals", "refresh_decision_board"}:
                        kwargs["research_input"] = research_input
                    phase = "compute_service_call"
                    result = dict(service.run(db, task, run_id=run_id, **kwargs))
                    if task == "refresh_bars":
                        # The ledger records this scalar; the predicate requires
                        # an explicit zero rather than an absent counter.
                        if isinstance(result.get("failures"), list):
                            result["failed_count"] = len(result["failures"])
                        if private_research and settlement_slot_id is not None:
                            coverage = partial_settlement_bars_coverage(
                                result, universe=universe, slot_id=settlement_slot_id,
                                now=datetime.now(settings.timezone), settings=settings)
                            if coverage is not None:
                                result["accepted_partial_settlement"] = True
                                result["settlement_coverage"] = coverage
                                partial_bars_coverage = coverage
                    if task == "refresh_quotes":
                        raw_result = result
                        phase = "compute_settled_quote_validation"
                        result = _settled_daily_quote_result(db, settings, universe=universe, result=result,
                            after_id=before_quote_id, started_at=started, finished_at=datetime.now(settings.timezone),
                            private_research=private_research, enabled=closed_session_research,
                            partial_settlement_coverage=partial_bars_coverage)
                        if not settled_daily_result_accepted(result):
                            phase = "compute_closed_quote_validation"
                            result = _closed_session_quote_result(db, settings, universe=universe, result=result,
                                after_id=before_quote_id, started_at=started, finished_at=datetime.now(settings.timezone),
                                private_research=private_research, enabled=closed_session_research)
                            if closed_session_result_accepted(result):
                                # An older fetch can still have a later source time and win the detail read.
                                selected = _selected_quotes(db, universe)
                                if not _closing_selection_matches(result, selected):
                                    result = _rejected_closing_batch(raw_result, "detail_quote_selection_mismatch")
                        if settled_daily_result_accepted(result):
                            research_input = result.context
                        quote_proof = result
                        phase = "compute_capture_validation"
                        result = _captured_quote_result(db, settings, universe=universe, result=result,
                            raw_result=raw_result, run_id=run_id, after_id=before_quote_id, started_at=started,
                            finished_at=datetime.now(settings.timezone))
                    phase = "compute_commit"
            except Exception as exc:
                if on_task is not None:
                    on_task(task, {"status": "failed", "error_type": public_error_type(exc),
                                  "failure_stage": phase, "reason": f"{phase}_failed"}, run_id)
                if required:
                    raise
                result = {"status": "unavailable", "error_type": public_error_type(exc)}
            else:
                if on_task is not None:
                    on_task(task, result, run_id)
            result.update(task_name=task, required=required)
            if not required and not optional_result_available(result):
                result["availability"] = "unavailable"
            results.append(result)
            if (required and result.get("status") != "succeeded" and not closed_session_result_accepted(result)
                    and not settled_daily_result_accepted(result)
                    and not partial_settlement_result_accepted(
                        result, settings=settings, universe=universe or [])):
                break
        if research_input is not None and results[-1].get("task_name") == "refresh_decision_board" and results[-1].get("status") == "succeeded":
            proof = next(item for item in results if settled_daily_result_accepted(item))
            proof.full_base = create_base_manifest(settings, universe, code_sha=research_input.base["code_sha"],
                                                   execution_hash=execution_hash,
                                                   partial_settlement_coverage=partial_bars_coverage)
            proof.full_base_hash = digest(proof.full_base)
            with Session(engine) as db:
                proof.board_hash = _latest_board_hash(db)
    finally:
        service.close()
        engine.dispose()
    return results


SETTLED_BASE_VERSION = "local-settled-base-v1"


def _analyze_base_history(settings, instruments, target_ids, bars_by_instrument, strategy):
    from app.providers.data_contract import assess_history, trailing_unverified_history
    from app.providers.corporate_action_contract import research_history_rows
    from app.utils.input_lineage import history_digest, calculation_digest

    quality = {}
    history_hashes = {"indicator": {}, "forecast": {}}
    minimums = (("indicator", 30), ("forecast", int(strategy["forecast"].get("min_history", 180))))
    for item in instruments:
        raw = bars_by_instrument[item.id]
        research = raw if settings.market_provider == "mock" else research_history_rows(raw, item.ts_code)
        # The same rows must drive the history check and the panel digest.
        if settings.market_provider != "mock" and (issues := assess_history(research)):
            if item.id in target_ids:
                raise ValueError("base target history unqualified")
            quality[item.id] = issues[0]
        stale = trailing_unverified_history(research) if item.id in quality else None
        if item.id in quality and stale is None:
            continue
        if stale:
            research = [row for row in research if row.trade_date <= stale["qualified_through"]]
        if len(research) >= min(minimum for _, minimum in minimums):
            research_hash = history_digest(research)
            for kind, minimum in minimums:
                if len(research) >= minimum:
                    history_hashes[kind][item.id] = research_hash
    panel_hashes = {kind: calculation_digest(values, strategy, f"{kind}-panel-v2")
                    for kind, values in history_hashes.items()}
    return quality, history_hashes, panel_hashes


def _base_state(settings, universe, code_sha, now, *, _bars_only=False, _db=None,
                partial_settlement_coverage=None, _history_cache=None):
    """Read actual immutable daily inputs; never hash mutable signal/board tables."""
    from app.models import DailyBar, ForecastSnapshot, IndicatorSnapshot, UnitCertificationEvidence
    from app.services.execution_scope import target_instruments, execution_scope
    from app.services.settlement import settled_session
    from app.services.snapshot_contract import snapshot_issues, formal_forecast_horizons, _normalize_time
    from app.services.trading_calendar_service import TradingCalendarService
    from app.providers.corporate_action_contract import official_corporate_actions
    if not isinstance(code_sha, str) or not re.fullmatch(r"[0-9a-f]{40}", code_sha) or set(code_sha) == {"0"}:
        raise ValueError("base requires fixed code identity")
    if settings.workspace_research_source != "database" or settings.timezone_name != "Asia/Shanghai":
        raise ValueError("base requires local research database")
    local = _normalize_time(now, settings)
    calendar = TradingCalendarService(settings)
    decision = calendar.decision(local.date())
    if not decision.verified or not decision.is_trade_day:
        raise ValueError("base requires verified trading day")
    target = settled_session(settings, local)
    target_decision = calendar.decision(target)
    if not target_decision.verified or not target_decision.is_trade_day:
        raise ValueError("base requires verified settled session")
    from contextlib import nullcontext
    engine = create_engine(settings.database_url) if _db is None else None
    try:
        with (Session(engine) if _db is None else nullcontext(_db)) as db:
            if _db is None:
                db.connection().exec_driver_sql("BEGIN")
            identity = _closed_database_identity(db)
            if identity[0] != "sqlite-file":
                raise ValueError("base requires owned file database")
            instruments = db.scalars(select(Instrument).where(Instrument.enabled.is_(True)).order_by(Instrument.id)).all()
            targets = target_instruments(instruments, universe)
            if universe is None:
                raise ValueError("base requires explicit target scope")
            ids, target_ids = [i.id for i in instruments], [i.id for i in targets]
            scope = execution_scope(instruments, universe)
            def columns(row):
                return {c.name: getattr(row, c.name) for c in row.__table__.columns}
            inputs = {"instruments": [columns(i) for i in instruments],
                      "corporate_actions": {i.ts_code: [str(e) for e in official_corporate_actions(i.ts_code)]
                                            for i in instruments}}
            query = select(DailyBar).where(DailyBar.instrument_id.in_(ids)).order_by(
                DailyBar.instrument_id, DailyBar.trade_date, DailyBar.id)
            if _db is None:
                # Read and hash every column on each check, even on a cache hit.
                fields = tuple(DailyBar.__table__.columns)
                names = tuple(c.name for c in fields)
                rows = db.connection().execute(query.with_only_columns(*fields))
                records = [dict(zip(names, row, strict=True)) for row in rows]
            else:
                # A shared transaction may already own pending or loaded rows.
                bars = db.scalars(query).all()
                records = [columns(row) for row in bars]
            if any(row["trade_date"] > target for row in records):
                raise ValueError("base contains unsettled history")
            inputs["daily_bars"] = stable_hash(records)
            strategy = settings.load_strategy()
            settled_ids = {row["instrument_id"] for row in records if row["trade_date"] == target}
            # Share derived history only between independent reads of identical inputs.
            key = None
            if _history_cache is not None and _db is None:
                key = (identity, settings.market_provider, target, tuple(target_ids),
                       stable_hash(inputs), stable_hash(strategy))
            analysis = _history_cache.get(key) if key is not None else None
            if analysis is None:
                if _db is None:
                    from types import SimpleNamespace
                    bars = (SimpleNamespace(**record) for record in records)
                bars_by_instrument = {item.id: [] for item in instruments}
                for row in bars:
                    bars_by_instrument[row.instrument_id].append(row)
                analysis = _analyze_base_history(
                    settings, instruments, target_ids, bars_by_instrument, strategy)
            del records
            if not settled_ids.issuperset(target_ids):
                raise ValueError("base target history session incomplete")
            if key is not None and key not in _history_cache:
                _history_cache.clear()
                _history_cache[key] = analysis
            inputs["quality"], history_hashes, panel_hashes = analysis
            inputs["unit_evidence"] = stable_hash([columns(row) for row in db.scalars(
                select(UnitCertificationEvidence).order_by(UnitCertificationEvidence.id))])
            tasks = []
            accepted_coverage = None
            for name in (("refresh_bars",) if _bars_only else ("refresh_bars", "refresh_indicators", "refresh_forecasts")):
                run = db.scalar(select(TaskRun).where(TaskRun.task_name == name).order_by(
                    TaskRun.started_at.desc(), TaskRun.id.desc()).limit(1))
                result = run.result_json if run is not None else {}
                coverage = result.get("coverage") or []
                partial_bars_accepted = (
                    name == "refresh_bars"
                    and partial_settlement_coverage is not None
                    and _stored_partial_bars_accepted(
                        result, universe=universe, target=target.isoformat(),
                        coverage=partial_settlement_coverage))
                if partial_bars_accepted:
                    # P1-A: never skip base. A partial response is usable only
                    # because every approved code's stored target bar is
                    # qualified; the real manifest/lineage still gets built.
                    scope_ok = _bars_coverage_rows(result, universe, require_stored_complete=True) is not None
                    status_ok = run is not None and run.status in {"succeeded", "partial"}
                    coverage_ok = (result.get("coverage_complete") is False
                                   and result.get("stored_qualified_target_completed") == len(universe))
                    accepted_coverage = dict(partial_settlement_coverage)
                else:
                    scope_ok = (isinstance(coverage, list) and len(coverage) == len(universe)
                        and all(isinstance(row, dict) and row.get("complete") is True
                                and row.get("received_through") == target.isoformat() for row in coverage)
                        and {row.get("ts_code") for row in coverage} == set(universe)) if name == "refresh_bars" else result.get("execution_scope") == scope
                    status_ok = run is not None and run.status == "succeeded"
                    coverage_ok = result.get("coverage_complete") is True
                if (not status_ok or run.finished_at is None
                        or _normalize_time(run.finished_at, settings) > local
                        or not coverage_ok
                        or result.get("target_trade_date") != target.isoformat()
                        or not scope_ok):
                    raise ValueError("base successful scoped stages required")
                tasks.append(columns(run))
            if not _bars_only:
                snapshots = []
                horizons = formal_forecast_horizons(settings.load_strategy())
                for item in targets:
                    indicator = db.scalar(select(IndicatorSnapshot).where(IndicatorSnapshot.instrument_id == item.id)
                        .order_by(IndicatorSnapshot.as_of_date.desc(), IndicatorSnapshot.generated_at.desc(), IndicatorSnapshot.id.desc()).limit(1))
                    selected = [(indicator, "indicator")]
                    for horizon in horizons:
                        row = db.scalar(select(ForecastSnapshot).where(ForecastSnapshot.instrument_id == item.id,
                            ForecastSnapshot.horizon == horizon).order_by(ForecastSnapshot.as_of_date.desc(),
                            ForecastSnapshot.generated_at.desc(), ForecastSnapshot.id.desc()).limit(1))
                        selected.append((row, "forecast"))
                    for row, kind in selected:
                        if (snapshot_issues(row, settings, target, kind=kind, at=local)
                                or row.git_commit_sha != code_sha
                                or row.input_hash != stable_hash({"panel": panel_hashes[kind], "instrument_id": item.id,
                                                                  "local": history_hashes[kind].get(item.id)})):
                            raise ValueError("base snapshot identity invalid")
                        snapshots.append(columns(row))
                inputs["snapshots"] = stable_hash(snapshots)
            inputs["tasks"] = stable_hash(tasks)
            value = {"contract_version": SETTLED_BASE_VERSION, "code_sha": code_sha,
                "database_identity": list(identity), "provider": settings.market_provider,
                "config_hash": stable_hash(settings.load_strategy()), "target_codes": sorted(universe),
                "background_count": len(instruments), "target_trade_date": target.isoformat(),
                "input_hash": stable_hash(inputs), "actionable": False, "calibration_status": "not_calibrated"}
            if accepted_coverage is not None:
                value["settlement_coverage"] = accepted_coverage
            return value
    finally:
        if engine is not None:
            engine.dispose()


def _require_hash(value, name):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError(f"invalid {name} hash")
    return value


def _base_core(value):
    """Base input identity; execution hash is bound separately by lineage/proof."""
    return ({key: item for key, item in value.items() if key != "execution_hash"}
            if isinstance(value, dict) else value)


def create_base_manifest(settings, universe, *, code_sha, now=None, execution_hash=None,
                         partial_settlement_coverage=None, _history_cache=None):
    """Create a local-only receipt after successful settled base computation."""
    if execution_hash is not None:
        _require_hash(execution_hash, "execution")
    value = _base_state(settings, universe, code_sha, now or datetime.now(settings.timezone),
                        partial_settlement_coverage=partial_settlement_coverage, _history_cache=_history_cache)
    if execution_hash is not None:
        value["execution_hash"] = execution_hash
    return value


def validate_base_manifest(settings, universe, base, *, code_sha, now=None, execution_hash=None,
                           partial_settlement_coverage=None, _history_cache=None):
    if not isinstance(base, dict) or base.get("contract_version") != SETTLED_BASE_VERSION:
        raise ValueError("base manifest missing")
    current = create_base_manifest(settings, universe, code_sha=code_sha, now=now,
                                   execution_hash=execution_hash,
                                   partial_settlement_coverage=partial_settlement_coverage, _history_cache=_history_cache)
    if current != base:
        raise ValueError("base input identity changed")
    return base


def _selected_quotes(db, universe):
    instruments = db.scalars(select(Instrument).where(Instrument.ts_code.in_(universe))).all()
    quotes = latest_rows(db, QuoteSnapshot, [i.id for i in instruments], QuoteSnapshot.quote_time.desc())
    if len(quotes) != len(universe):
        raise ValueError("quote batch coverage incomplete")
    return quotes


def _quote_batch_hash(quotes, settings):
    from app.services.snapshot_contract import _normalize_time
    identities = []
    for quote in sorted(quotes.values(), key=lambda q: q.instrument_id):
        row = {c.name: getattr(quote, c.name) for c in QuoteSnapshot.__table__.columns}
        row.update(quote_time=_normalize_time(quote.quote_time, settings),
                   fetched_at=_normalize_time(quote.fetched_at, settings))
        identities.append(row)
    return stable_hash(identities)


def _fast_quote_reasons(settings, quote, at):
    """8-minute rule, except today's 11:30 morning-close quote for the 11:40 lunch slot."""
    from app.services.qualification_gate import quote_reasons
    from app.workspace.refresh_policy import lunch_close_quote_fresh
    reasons = quote_reasons(settings, quote, at, 8)
    if "quote_stale" in reasons and lunch_close_quote_fresh(getattr(quote, "quote_time", None), at):
        reasons = [reason for reason in reasons if reason != "quote_stale"]
    return reasons


def _fast_quotes(db, settings, universe, at, *, quote_ids=None, input_hash=None):
    from app.services.snapshot_contract import quote_issues
    from app.services.qualification_gate import quote_reasons
    quotes = _selected_quotes(db, universe)
    if (len(quotes) != len(universe)
            or any(quote_issues(q, settings, at=at) or _fast_quote_reasons(settings, q, at) for q in quotes.values())
            or (quote_ids is not None and {q.id for q in quotes.values()} != set(quote_ids))):
        raise ValueError("fast quotes incomplete changed or stale")
    actual = _quote_batch_hash(quotes, settings)
    if input_hash is not None and actual != input_hash:
        raise ValueError("fast captured quote content changed")
    return quotes, actual


def validate_fast_result(settings, universe, results, *, now=None):
    """Recheck the exact observation immediately before export and upload."""
    proof = results[-1].get("fast_input") if results else None
    if not isinstance(proof, dict) or proof.get("target_codes") != sorted(universe):
        raise ValueError("fast observation proof missing")
    engine = create_engine(settings.database_url)
    try:
        with Session(engine) as db:
            _fast_quotes(db, settings, universe, now or datetime.now(settings.timezone),
                         quote_ids=proof.get("quote_ids"), input_hash=proof.get("input_hash"))
    finally:
        engine.dispose()


def compute_local_fast(settings, universe, *, base_manifest, code_sha, admission=None,
                       private_research=False, now=None, on_task=None, execution_hash=None,
                       _history_cache=None):
    """Refresh current observations without fetching history or retraining forecasts."""
    from app.models import DecisionBoardProvisionalInput
    from app.services.execution_policy import TaskExecutionPolicy
    from app.services.task_service import TaskService
    from app.workspace.local_job_ledger import public_error_type
    initial = now or datetime.now(settings.timezone)
    history_cache = {} if _history_cache is None else _history_cache

    def check_base(at):
        validate_base_manifest(settings, universe, base_manifest, code_sha=code_sha, now=at,
                               execution_hash=execution_hash, _history_cache=history_cache)

    check_base(initial)
    if not validate_provider_admission(settings.market_provider, evidence=admission, purpose="compute",
                                       private_research=private_research)["operation_permitted"]:
        raise ValueError("fast provider admission blocked")
    if private_research:
        settings = settings.model_copy(update={"tushare_token": "", "ftshare_enabled": False})
    engine = create_engine(settings.database_url)
    service = TaskService(settings, execution_policy=TaskExecutionPolicy(resolve_runtime_provider=not private_research))
    if private_research and settings.market_provider == "public_composite":
        from app.providers.composite import CompositeProvider
        if isinstance(getattr(service, "provider", None), CompositeProvider):
            service.provider.retry_sina_timeout_once = True
    results = []
    quote_ids = None
    quote_hash = None
    def reference():
        return now or datetime.now(settings.timezone)
    def check_quotes(db, at):
        return _fast_quotes(db, settings, universe, at, quote_ids=quote_ids, input_hash=quote_hash)
    try:
        for task in ("refresh_quotes", "refresh_signals", "refresh_decision_board"):
            run_id = uuid4().hex
            if on_task is not None:
                on_task(task, None, run_id)
            phase = "compute_base_validation"
            try:
                check_base(reference())
                phase = "compute_transaction_start"
                with Session(engine) as db, db.begin():
                    if engine.dialect.name == 'sqlite':
                        db.connection().exec_driver_sql('BEGIN')
                    phase = "compute_input_validation"
                    before_quote_id = db.scalar(select(func.max(QuoteSnapshot.id))) or 0
                    if quote_ids is not None:
                        check_quotes(db, reference())
                    started = reference()
                    phase = "compute_service_call"
                    result = dict(service.run(db, task, codes=universe, run_id=run_id))
                    if task == "refresh_quotes" and result.get("status") == "succeeded":
                        phase = "compute_quote_validation"
                        quotes, quote_hash = check_quotes(db, reference())
                        phase = "compute_new_batch"
                        if any(q.id <= before_quote_id for q in quotes.values()):
                            raise ValueError("fast requires newly captured quote batch")
                        quote_ids = {q.id for q in quotes.values()}
                        phase = "compute_revision_validation"
                        for ident, quote in quotes.items():
                            existing = db.scalar(select(DecisionBoardProvisionalInput).where(
                                DecisionBoardProvisionalInput.instrument_id == ident,
                                DecisionBoardProvisionalInput.observed_at == quote.quote_time,
                                DecisionBoardProvisionalInput.source == quote.source))
                            values = {"open_price": quote.open, "high_price": quote.high, "low_price": quote.low,
                                      "last_price": quote.price, "volume": quote.volume, "amount": quote.amount,
                                      "pct_change_percent_points": quote.pct_change,
                                      "timestamp_verified": bool(quote.timestamp_verified)}
                            if existing is not None:
                                if any(getattr(existing, key) != value for key, value in values.items()):
                                    raise ValueError("fast conflicting same-time provisional revision")
                            else:
                                db.add(DecisionBoardProvisionalInput(instrument_id=ident,
                                    observed_at=quote.quote_time, source=quote.source, **values))
                        db.flush()
                        phase = "compute_capture_validation"
                        result = _captured_quote_result(db, settings, universe=universe, result=result,
                            raw_result=result, run_id=run_id, after_id=before_quote_id, started_at=started,
                            finished_at=reference())
                    if quote_ids is not None:
                        phase = "compute_quote_validation"
                        check_quotes(db, reference())
                    phase = "compute_commit"
            except Exception as exc:
                if on_task is not None:
                    on_task(task, {"status": "failed", "error_type": public_error_type(exc),
                                  "failure_stage": phase, "reason": f"{phase}_failed"}, run_id)
                raise
            result.update(task_name=task, required=True)
            results.append(result)
            if on_task is not None:
                on_task(task, result, run_id)
            if result.get("status") != "succeeded":
                break
        check_base(reference())
        if len(results) == 3 and all(row.get("status") == "succeeded" for row in results):
            results[-1]["fast_input"] = {"target_codes": sorted(universe), "quote_ids": sorted(quote_ids),
                                          "input_hash": quote_hash, "actionable": False}
            validate_fast_result(settings, universe, results, now=reference())
        return results
    finally:
        service.close()
        engine.dispose()


EXECUTION_LINEAGE_VERSION = "local-execution-lineage-v1"
_LINEAGE_HASHES = ("execution_hash", "config_file_hash", "base_input_hash", "quote_batch_hash")


def _validate_execution_lineage(value):
    if (not isinstance(value, dict)
            or set(value) != {"contract_version", "mode", *_LINEAGE_HASHES}
            or value.get("contract_version") != EXECUTION_LINEAGE_VERSION
            or value.get("mode") not in {"full", "fast"}):
        raise ValueError("invalid execution lineage contract")
    for key in _LINEAGE_HASHES:
        _require_hash(value[key], key)
    return dict(value)


def build_execution_lineage(settings, universe, results, *, base_manifest, execution_hash,
                            config_file_hash, mode, now=None, base_verified=False):
    """Bind local execution inputs without publishing configuration or paths."""
    _require_hash(execution_hash, "execution")
    _require_hash(config_file_hash, "config_file")
    if mode not in {"full", "fast"} or not isinstance(base_manifest, dict) or not isinstance(results, list):
        raise ValueError("execution lineage requires full or fast base")
    if base_verified is True:
        # C3: the caller has just created/validated this manifest in this run.
        # One final _base_state review is retained in export_local_v2.
        if base_manifest.get("contract_version") != SETTLED_BASE_VERSION:
            raise ValueError("execution lineage requires current base")
    else:
        validate_base_manifest(settings, universe, base_manifest, code_sha=base_manifest.get("code_sha"),
                               execution_hash=execution_hash, now=now)
    _require_hash(base_manifest.get("input_hash"), "base_input")
    required = {"refresh_quotes", "refresh_signals", "refresh_decision_board"}
    if mode == "full":
        required |= {"refresh_bars", "refresh_indicators", "refresh_forecasts"}
    selected = [item for item in results if isinstance(item, dict) and item.get("task_name") in required]
    def stage_accepted(item):
        if item.get("status") == "succeeded":
            return True
        if mode != "full":
            return False
        if item.get("task_name") == "refresh_quotes" and (
                closed_session_result_accepted(item) or settled_daily_result_accepted(item)):
            return True
        if item.get("task_name") == "refresh_bars":
            return partial_settlement_lineage_accepted(item, universe=universe, base_manifest=base_manifest)
        return False
    if (len(selected) != len(required) or {item["task_name"] for item in selected} != required
            or any(not stage_accepted(item) for item in selected)):
        raise ValueError("execution lineage requires successful current stages")
    if mode == "fast":
        validate_fast_result(settings, universe, results, now=now)
        quote_hash = results[-1]["fast_input"]["input_hash"]
    else:
        engine = create_engine(settings.database_url)
        try:
            with Session(engine) as db:
                quote_hash = _quote_batch_hash(_selected_quotes(db, universe), settings)
        finally:
            engine.dispose()
    return _validate_execution_lineage({"contract_version": EXECUTION_LINEAGE_VERSION, "mode": mode,
        "execution_hash": execution_hash, "config_file_hash": config_file_hash,
        "base_input_hash": base_manifest["input_hash"], "quote_batch_hash": quote_hash})


from contextlib import contextmanager


@contextmanager
def local_session(settings: Settings):
    """Short-lived session on the owned local research DB only."""
    engine = create_engine(settings.database_url)
    try:
        with Session(engine) as db:
            yield db
    finally:
        engine.dispose()


def compute_board_only(settings: Settings, universe: list[str] | None = None) -> list[dict[str, Any]]:
    """Local refresh-then-sync target path: rebuild only the decision board from
    stored local rows (no market collection), so a READ_MODEL change can be
    published without any cloud-side compute."""
    from app.services.task_service import TaskService

    if getattr(settings, "workspace_research_source", "database") != "database":
        raise ValueError("local refresh requires the local database research source")
    engine = create_engine(settings.database_url)
    service = TaskService(settings)
    try:
        with Session(engine) as db, db.begin():
            if engine.dialect.name == 'sqlite':
                db.connection().exec_driver_sql('BEGIN')
            kwargs: dict[str, Any] = {"codes": universe} if universe else {}
            result = service.run(db, "refresh_decision_board", **kwargs)
            return [{**result, "task_name": "refresh_decision_board"}]
    finally:
        service.close()
        engine.dispose()


def settlement_coverage_for_export(coverage, *, universe, target_trade_date) -> dict | None:
    """Validate the additive manifest field against the approved scope."""
    if not isinstance(coverage, dict) or not isinstance(target_trade_date, str):
        return None
    approved = _approved_universe(universe)
    if approved is None or len(approved) != len(universe):
        return None
    requested = coverage.get("requested")
    completed = coverage.get("completed")
    response_completed = coverage.get("response_target_completed")
    stored = coverage.get("stored_qualified_target_completed")
    if (coverage.get("accepted_basis") != PARTIAL_SETTLEMENT_BASIS
            or coverage.get("coverage_complete") is not False
            or coverage.get("target_trade_date") != target_trade_date
            or coverage.get("slot_id") != f"{target_trade_date} 17:40"
            or type(requested) is not int or requested != len(approved)
            or type(completed) is not int or not 1 <= completed < requested
            or type(response_completed) is not int or not 0 <= response_completed <= requested
            or type(stored) is not int or stored != requested):
        return None
    return dict(coverage)


def export_local_v2(
    settings: Settings,
    *,
    sequence: int,
    code_sha: str,
    universe: list[str] | None = None,
    now: datetime | None = None,
    admission: dict | None = None,
    private_research: bool = False,
    unavailable_parts: list[str] | None = None,
    closed_session_result: dict | None = None,
    settled_daily_result: dict | None = None,
    execution_lineage: dict | None = None,
    settlement_coverage: dict | None = None,
    carry_optional: bool = False,
    projection_seconds: dict[str, float] | None = None,
) -> dict[str, Any]:
    def measure(phase, operation, *args, **kwargs):
        if projection_seconds is None:
            return operation(*args, **kwargs)
        started = monotonic()
        try:
            return operation(*args, **kwargs)
        finally:
            projection_seconds[phase] = projection_seconds.get(phase, 0.0) + (monotonic() - started)

    now = now or datetime.now(timezone.utc)
    lineage = _validate_execution_lineage(execution_lineage) if execution_lineage is not None else None
    if settlement_coverage is not None and lineage is None:
        raise ValueError("partial settlement coverage requires execution lineage")
    validated_coverage = None
    if settlement_coverage is not None:
        from app.services.settlement import settled_session
        from app.services.snapshot_contract import _normalize_time
        validated_coverage = settlement_coverage_for_export(
            settlement_coverage, universe=universe,
            target_trade_date=settled_session(settings, _normalize_time(now, settings)).isoformat())
        if validated_coverage is None:
            raise ValueError("partial settlement coverage does not match settled base")
    if closed_session_result is not None and (not private_research or not closed_session_result_accepted(closed_session_result)):
        raise ValueError("validated in-process closed-session evidence required")
    if settled_daily_result is not None and (not private_research or not settled_daily_result_accepted(settled_daily_result)):
        raise ValueError("validated in-process settled-daily evidence required")
    if settings.market_provider != "mock" and not validate_provider_admission(
        settings.market_provider, evidence=admission, now=now, private_research=private_research
    )["operation_permitted"]:
        raise ValueError("provider display/quality admission UNKNOWN")
    engine = create_engine(settings.database_url)
    try:
        with Session(engine) as db, db.begin():
            db.connection().exec_driver_sql("BEGIN")
            # C3: exactly one final full base review per export; reuse it for
            # both the lineage and settled-daily input comparisons.
            final_base = (_base_state(settings, universe, code_sha, now, _db=db,
                                      partial_settlement_coverage=validated_coverage)
                          if lineage is not None or settled_daily_result is not None else None)
            if validated_coverage is not None and (
                    not isinstance(final_base, dict)
                    or final_base.get("target_trade_date") != validated_coverage["target_trade_date"]):
                raise ValueError("partial settlement coverage does not match settled base")
            if lineage is not None:
                if final_base["input_hash"] != lineage["base_input_hash"]:
                    raise ValueError("execution lineage base input changed")
            captured_quotes = (_revalidate_closed_session_capture(db, settings, closed_session_result, universe, now)
                               if closed_session_result is not None else None)
            if settled_daily_result is not None:
                proof = settled_daily_result
                selected = _revalidate_settled_daily_input(
                    db, settings, proof.context, now, codes=universe,
                    partial_settlement_coverage=validated_coverage)
                proof_base = proof.full_base
                if (isinstance(proof_base, dict) and "execution_hash" in proof_base
                        and lineage is not None
                        and proof_base["execution_hash"] != lineage["execution_hash"]):
                    raise ValueError("settled-daily execution identity changed")
                if (proof_base is None or digest(proof_base) != proof.full_base_hash
                        or _base_core(final_base) != _base_core(proof_base)
                        or proof.board_hash != _latest_board_hash(db)):
                    raise ValueError("settled-daily completed base changed or unavailable")
                codes_by_id = dict(db.execute(select(Instrument.id, Instrument.ts_code)).all())
                captured_quotes = {codes_by_id[key]: value for key, value in selected.items()}
            if lineage is not None:
                selected_quotes = _selected_quotes(db, universe)
                if _quote_batch_hash(selected_quotes, settings) != lineage["quote_batch_hash"]:
                    raise ValueError("execution lineage quote batch changed")
                if lineage["mode"] == "fast":
                    _fast_quotes(db, settings, universe, now, input_hash=lineage["quote_batch_hash"])
                elif captured_quotes is None and any(
                        not q.is_realtime or not q.timestamp_verified or q.degraded_reason for q in selected_quotes.values()):
                    raise ValueError("execution lineage requires validated closed-session evidence")
            original = DecisionBoardService(settings).read_latest(db) or {}
            generated = timestamp(original.get("generated_at")) or now
            if captured_quotes is not None:
                from app.services.snapshot_contract import _normalize_time
                if settled_daily_result is not None:
                    context = settled_daily_result.context
                    if (original.get("input_observation") != context.observation
                            or original.get("target_trade_date") != context.base["target_trade_date"]
                            or not context.finished_at <= generated <= now):
                        raise ValueError("settled-daily evidence does not match board generation")
                elif (str(_closed_research_session(generated, settings)) != closed_session_result["closed_session_research"]["source_session"]
                        or generated < closed_session_result.capture["finished_at"] or generated > now):
                    raise ValueError("closed-session evidence does not match board generation")

            # 1. Overview part
            view = measure("projection_overview", overview, db, settings, limit=1000)
            original_rows = {row["ts_code"]: row for row in original.get("rows", [])
                             if isinstance(row, dict) and row.get("ts_code")}
            rows = []
            for row in view.get("rows", []):
                if universe and row.get("ts_code") not in universe:
                    continue
                row_clean = _display_row(row, history_source=original_rows.get(row.get("ts_code")))
                if captured_quotes is not None:
                    captured = captured_quotes.get(row["ts_code"])
                    observed = row_clean.get("quote") or {}
                    if (captured is None or observed.get("source") != captured.source
                            or _normalize_time(market_time(observed.get("source_time")), settings)
                                != _normalize_time(captured.quote_time, settings)):
                        raise ValueError("closed-session evidence does not match overview quote")
                rows.append(row_clean)

            target_trade_date = original.get("target_trade_date") or view.get("target_trade_date") or generated.strftime("%Y-%m-%d")
            overview_part = {
                "rows": rows,
                "snapshot_id": view.get("snapshot_id"),
                "generated_at": view.get("generated_at", generated.isoformat()),
                "target_trade_date": target_trade_date,
                "contains_mock": view.get("contains_mock", False),
                "sector_timing": original.get("sector_timing", {}),
                "actionable": False,
                "research_only": True,
            }

            # 2. Detail & Chart parts
            detail_parts: dict[str, Any] = {}
            chart_parts: dict[str, Any] = {}
            chart_periods: dict[str, Any] = {}
            selected_codes = universe or [r["ts_code"] for r in rows[:100]]
            # C4: one batched history qualification read and an in-process
            # projection cache shared by every code in this export. Disabled
            # outside private research so the public path keeps its old reads.
            projection_cache = {} if private_research else None
            if projection_cache is not None and selected_codes:
                from app.providers.data_contract import history_issues
                id_by_code = dict(db.execute(select(Instrument.ts_code, Instrument.id).where(
                    Instrument.ts_code.in_(selected_codes), Instrument.kind.in_(("ETF", "LOF")))).all())
                instrument_ids = [id_by_code[code] for code in selected_codes if code in id_by_code]
                prefetched = history_issues(db, settings, instrument_ids) if instrument_ids else {}
                for code in selected_codes:
                    instrument_id = id_by_code.get(code)
                    if instrument_id is not None:
                        projection_cache[("history_issue", instrument_id)] = prefetched.get(instrument_id)

            indicator_config = settings.load_strategy().get("indicator", {})
            for code in selected_codes:
                c_data = measure("projection_charts", chart_data, db, settings, code, "1d", 250, as_of=generated,
                                 _cache=projection_cache)
                # Detail (Fix-2: provide complete consumer contract for Detail.vue)
                det = measure("projection_details", instrument_detail, db, settings, code, user_id=None,
                              as_of=generated, _display_chart=c_data, include_holding=False,
                              _cache=projection_cache)
                read_as_of_val = generated.isoformat()
                if captured_quotes is not None and (not det or det.get("quote") != quote_view(captured_quotes[code], settings, as_of=generated)):
                    raise ValueError("closed-session evidence does not match actual detail quote")

                if det:
                    detail_parts[code] = {

                        "instrument": det.get("instrument"),
                        "decision": _display_row(det.get("decision")),
                        "snapshot_id": det.get("snapshot_id"),
                        "decision_time": det.get("decision_time"),
                        "quote": det.get("quote"),
                        "availability": det.get("availability"),
                        "availability_contract_version": det.get("availability_contract_version"),
                        "decision_explanation": det.get("decision_explanation"),
                        "snapshot_issues": det.get("snapshot_issues"),
                        "read_as_of": read_as_of_val,
                        "daily_as_of": det.get("daily_as_of"),
                        "target_trade_date": det.get("target_trade_date"),
                        "history_issue": det.get("history_issue"),
                        "indicator_basis": det.get("indicator_basis"),
                        "indicator_input_hash": det.get("indicator_input_hash"),
                        "chart_series_id": det.get("chart_series_id"),
                        "indicator_values": det.get("indicator_values") or {},
                        "indicator_version": det.get("indicator_version"),
                        "indicator_as_of": det.get("indicator_as_of"),
                        "forecasts": det.get("forecasts") or {},
                        "support_resistance": _display_sr(det.get("support_resistance")),
                        "forecast_scenario": det.get("forecast_scenario"),
                        "holding": None,  # Public bundle strictly isolates private user holdings
                        "actionable": False,
                        "research_only": True,
                    }

                # Chart (1d primary, max 250 bars; ensure as_of matches read_as_of for Detail.vue query match)
                if c_data:
                    transformed = measure("projection_charts", transform_chart, c_data, "1d",
                                          indicator_config, limit=250, now=generated)
                    projected = project_chart(transformed)
                    projected["as_of"] = read_as_of_val
                    chart_parts[code] = projected
                    chart_periods[code] = {}
                    for period in ("1w", "1mo"):
                        transformed = measure("projection_charts", transform_chart, c_data, period,
                                              indicator_config, limit=250, now=generated)
                        periodic = project_chart(transformed)
                        periodic["as_of"] = read_as_of_val
                        periodic["interval"] = period
                        periodic["unsupported_intervals"] = ["5m", "15m"]
                        chart_periods[code][period] = periodic
                    if getattr(settings, "minute_bars_enabled", False):
                        for min_period in ("30m", "60m"):
                            try:
                                m_data = chart_data(db, settings, code, min_period, limit=120, as_of=generated,
                                                    _cache=projection_cache)
                                if m_data and m_data.get("available") and m_data.get("bars"):
                                    m_proj = project_chart(m_data)
                                    m_proj["as_of"] = read_as_of_val
                                    m_proj["interval"] = min_period
                                    chart_periods[code][min_period] = m_proj
                            except Exception:
                                pass

            # 3. Sectors part
            unavailable = set(unavailable_parts or ())
            reasons = {part: OPTIONAL_REASON_FAILED for part in unavailable}
            # Also suppress cached rows and their corroboration when exporting
            # a previous session directly, without the compute task list.
            if _previous_session_research(settled_daily_result or closed_session_result, now, settings):
                unavailable.add("sectors")
                reasons["sectors"] = OPTIONAL_REASON_NOT_TODAY
            carried: dict[str, dict] = {}
            if carry_optional:
                for task_name, part in OPTIONAL_TASK_PARTS.items():
                    if part in unavailable:
                        continue
                    evidence = _same_day_optional_refresh(db, settings, task_name, now)
                    if evidence is None:
                        unavailable.add(part)
                        reasons[part] = OPTIONAL_REASON_NOT_TODAY
                    else:
                        carried[part] = evidence
            sector_snaps = []
            try:
                with db.begin_nested():
                    sector_query = select(SectorSnapshot)
                    if "sectors" in carried:
                        # Only rows written by the accepted same-day run, never a later failed one.
                        sector_query = sector_query.where(
                            SectorSnapshot.fetched_at >= carried["sectors"]["started_at"],
                            SectorSnapshot.fetched_at <= carried["sectors"]["finished_at"])
                    sector_rows = [] if "sectors" in unavailable else db.scalars(
                        sector_query.order_by(SectorSnapshot.fetched_at.desc()).limit(100)).all()
            except Exception:
                sector_rows = []
                unavailable.add("sectors")
                reasons["sectors"] = OPTIONAL_REASON_FAILED
            if "sectors" in carried and not sector_rows and "sectors" not in unavailable:
                unavailable.add("sectors")
                reasons["sectors"] = OPTIONAL_REASON_NOT_TODAY
            for s in sector_rows:
                sector_snaps.append({
                    "sector_name": s.sector_name,
                    "board_type": s.board_type,
                    "trade_date": s.trade_date.isoformat() if s.trade_date else None,
                    "pct_change": s.pct_change,
                    "up_count": s.up_count,
                    "down_count": s.down_count,
                    "flat_count": s.flat_count,
                    "total_count": s.total_count,
                })
            sectors_part = {"sectors": sector_snaps}

            if universe and (set(selected_codes) != {r["ts_code"] for r in rows}
                    or set(detail_parts) != set(selected_codes) or set(chart_parts) != set(selected_codes)
                    or any(not chart_parts[code].get("bars") for code in selected_codes)):
                raise ValueError("required universe display coverage incomplete")

            # 4. Market context part
            market_context_items = []
            try:
                from app.services.market_context_service import MarketContextService
                with db.begin_nested():
                    mc_rows = [] if "market_context" in unavailable else MarketContextService(provider=None, settings=settings).latest_view(db)
                for row in mc_rows:
                    r_clean = dict(row)
                    if _market_item_too_old(r_clean, generated):
                        r_clean.update(status="unavailable", freshness="unavailable", degraded=True,
                                       degraded_reason="source_older_than_7_days",
                                       observed_value=None, today_pct_change=None, price=None)
                        if isinstance(r_clean.get("observation"), dict):
                            r_clean["observation"] = {**r_clean["observation"], "observed_value": None,
                                                      "today_pct_change": None, "price": None,
                                                      "freshness": "unavailable"}
                    if isinstance(r_clean.get("source_timestamp"), datetime):
                        r_clean["source_timestamp"] = r_clean["source_timestamp"].isoformat()
                    if isinstance(r_clean.get("fetched_at"), datetime):
                        r_clean["fetched_at"] = r_clean["fetched_at"].isoformat()
                    obs = r_clean.get("observation")
                    if isinstance(obs, dict):
                        obs_clean = dict(obs)
                        if isinstance(obs_clean.get("source_timestamp"), datetime):
                            obs_clean["source_timestamp"] = obs_clean["source_timestamp"].isoformat()
                        if isinstance(obs_clean.get("fetched_at"), datetime):
                            obs_clean["fetched_at"] = obs_clean["fetched_at"].isoformat()
                        obs_clean["actionable"] = False
                        r_clean["observation"] = obs_clean
                    r_clean["actionable"] = False
                    market_context_items.append(r_clean)
            except Exception:
                market_context_items = []
                unavailable.add("market_context")
                reasons["market_context"] = OPTIONAL_REASON_FAILED
            market_context_part = {"items": market_context_items}
            if sector_snaps and "sectors" not in unavailable:
                trade_dates = [s["trade_date"] for s in sector_snaps if s.get("trade_date")]
                sectors_part["source_as_of"] = max(trade_dates) if trade_dates else None
            for part, holder in (("sectors", sectors_part), ("market_context", market_context_part)):
                if part in carried and part not in unavailable:
                    holder.update(availability="carried_forward", reason=OPTIONAL_REASON_CARRIED,
                                  refreshed_in_slot=False, refreshed_at=carried[part]["refreshed_at"])
            if "sectors" in unavailable:
                sectors_part = {"sectors": [], "availability": "unavailable",
                                "reason": reasons.get("sectors", OPTIONAL_REASON_FAILED)}
            if "market_context" in unavailable:
                market_context_part = {"items": [], "availability": "unavailable",
                                       "reason": reasons.get("market_context", OPTIONAL_REASON_FAILED)}

            # 2.6 Optional index charts part (P3)
            from app.workspace import index_history
            from app.providers.index_history import INDEX_CODES
            index_charts: dict[str, Any] = {}
            for ctx_id, norm_code in INDEX_CODES.items():
                try:
                    idx_data = index_history.read(db, settings, ctx_id, limit=250)
                    if idx_data and idx_data.get("available") and idx_data.get("bars"):
                        proj_idx = project_chart(idx_data)
                        proj_idx["as_of"] = read_as_of_val
                        proj_idx["actionable"] = False
                        proj_idx["research_only"] = True
                        index_charts[norm_code] = proj_idx
                except Exception:
                    pass

            # Construct parts dictionary
            parts = {
                "overview": overview_part,
                "details": detail_parts,
                "charts": chart_parts,
                "sectors": sectors_part,
                "market_context": market_context_part,
                "chart_periods": chart_periods,
                "index_charts": index_charts,
            }
            # Optional research-only block; absent unless US_MARKETS_RESEARCH_SNAPSHOT_PATH is set.
            from app.us_markets_research.store import load_for_bundle as _us_markets_part
            _us_part = _us_markets_part()
            if _us_part is not None:
                parts["us_markets_research"] = _us_part
            # Carried-forward panels are display context only: row-level corroboration and
            # grades keep the not-refreshed projection, exactly as before for fast slots.
            parts = _project_unavailable_optional(parts, unavailable | set(carried), original.get("rows", []), generated)

            # Numeric encoding is lossless and precedes all content hashes.
            parts = measure("projection_digest", _display_numbers, parts)
            parts_hashes = {key: measure("projection_digest", part_digest, value) for key, value in parts.items()}
            config_hash = stable_hash(settings.load_strategy())
            manifest = {
                "contract_version": CONTRACT_VERSION,
                "code_sha": code_sha,
                "config_hash": config_hash,
                "sequence": sequence,
                "generated_at": generated.isoformat(),
                "expires_at": (generated + timedelta(hours=2)).isoformat(),
                "actionable": False,
                "data_origin": "local_research",
                "research_only": True,
                "universe": list(selected_codes),
                "parts_hashes": parts_hashes,
                "usage_scope": "owner_private_research" if private_research else "documented_provider_use",
                "source_qualification": "UNKNOWN",
                "license_status": "UNKNOWN",
                "calibration_status": "not_calibrated",
                "admission_policy_version": ADMISSION_POLICY_VERSION,
                "export_projection_version": EXPORT_PROJECTION_VERSION,
                "number_encoding_version": NUMBER_ENCODING_VERSION,
            }
            if closed_session_result is not None:
                manifest["input_observation"] = dict(closed_session_result["closed_session_research"])
            if settled_daily_result is not None:
                manifest["input_observation"] = settled_daily_result.context.observation
            if lineage is not None:
                manifest["execution_lineage"] = lineage
            if validated_coverage is not None:
                manifest["settlement_coverage"] = validated_coverage

            if private_research:
                def unqualified_copy(value):
                    if isinstance(value, dict):
                        return {key: "not_calibrated" if key == "calibration_status" else unqualified_copy(item)
                                for key, item in value.items()}
                    if isinstance(value, list):
                        return [unqualified_copy(item) for item in value]
                    return value
                parts = measure("projection_digest", unqualified_copy, parts)
                manifest["parts_hashes"] = {
                    key: measure("projection_digest", part_digest, value) for key, value in parts.items()
                }
            return measure("projection_digest", _checked_export, {
                "manifest": manifest,
                "parts": parts,
            })
    finally:
        engine.dispose()
