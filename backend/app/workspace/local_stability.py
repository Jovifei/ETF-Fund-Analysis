"""Bounded operational soak evidence; never infer authenticated UI acceptance.

Inputs are sanitized captures made by an independently authorized observer.
This module opens no network/database connection and does not alter scheduling.
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from app.services.trading_calendar_service import TradingCalendarService
from app.workspace import display_scope
from app.workspace.local_atomic import write_json_atomic
from app.workspace.shadow_bundle import digest

SHANGHAI = ZoneInfo("Asia/Shanghai")
REPORT_VERSION = "local-stability-v3"
LEGACY_REPORT_VERSION = "local-stability-v2"
EXECUTION_LINEAGE_VERSION = "local-execution-lineage-v1"
RESEARCH_TABLES = (
    "daily_bars", "quote_snapshots", "indicator_snapshots", "forecast_snapshots",
    "sector_snapshots", "support_resistance_snapshots", "market_context_snapshots",
    "market_bars", "decision_board_snapshots", "signal_snapshots",
    "chan_research_observations", "chan_structure_revisions",
    "chan_observed_transitions", "chan_research_stream_heads",
)
METRICS = ("exact_count", "n_tup_ins", "n_tup_upd", "n_tup_del", "heap_bytes", "total_bytes")
SLOTS = ("11:40", "13:55", "14:20", "14:30", "14:45", "14:50", "14:55", "15:00", "15:15", "16:10", "16:40", "17:40")
# 11:40 is a fast slot but may fall back to a full run when the settled base is not yet current.
DEFAULT_DEADLINES = {slot: 600 if slot in {"11:40", "13:55", "15:15", "16:10", "16:40", "17:40"} else 120 for slot in SLOTS}
FULL_SLOTS = {"13:55", "15:15", "16:10", "16:40", "17:40"}
INTRADAY_SKIP_SLOTS = {"15:15", "16:10", "16:40"}
EXPECTED_SKIP_REASON = "upstream_daily_incomplete"
FAST_STAGES = {"refresh_quotes", "refresh_signals", "refresh_decision_board"}
FULL_STAGES = FAST_STAGES | {"refresh_bars", "refresh_indicators", "refresh_forecasts"}
OPTIONAL_STAGES = {"refresh_market_context", "refresh_sector_snapshots"}
EXECUTION_HASH_FIELDS = {"execution_hash", "config_file_hash", "base_input_hash", "quote_batch_hash"}


def _sha256(value) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _diagnostic_phases(items: list[dict]) -> list[dict]:
    """Bounded phase timings for measurement only; never acceptance evidence.

    The ledger keeps the first failed category even when a later retry
    succeeds, so these rows explain *why* a slot was slow or was retried.
    They must not change the delivery state: an examined failure that was
    recovered is still a valid delivery.
    """
    from math import isfinite

    from app.workspace.local_job_ledger import DIAGNOSTIC_PHASES

    phases = []
    for item in items:
        details = item.get("details")
        phase = item.get("phase")
        status = item.get("status")
        if (phase not in DIAGNOSTIC_PHASES or status not in {"succeeded", "failed"}
                or not isinstance(details, dict)
                or type(details.get("duration_seconds")) not in (int, float)
                or not isfinite(details["duration_seconds"])
                or details["duration_seconds"] < 0
                or type(details.get("observations")) is not int
                or details["observations"] < 1):
            continue
        phases.append({
            "phase": phase,
            "status": status,
            "duration_seconds": round(float(details["duration_seconds"]), 3),
            "observations": details["observations"],
            "error_type": details.get("error_type"),
            "reason": details.get("reason"),
        })
        for field in ("recorded_at", "updated_at"):
            if field in item:
                try:
                    phases[-1][field] = _time(item[field]).astimezone(timezone.utc).isoformat()
                except (TypeError, ValueError, OverflowError):
                    pass
    return sorted(phases, key=lambda row: row["phase"])


def _time(value: Any) -> datetime:
    if not isinstance(value, str):
        raise ValueError("missing timestamp")
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("invalid_timestamp") from None
    if result.tzinfo is None:
        raise ValueError("timestamp requires timezone")
    return result


def _cloud(value: dict) -> dict[str, dict]:
    if value.get("transaction_read_only") != "on" or value.get("transaction_isolation") != "repeatable read":
        raise ValueError("read_only_repeatable_read_required")
    _time(value.get("captured_at"))
    _time(value.get("server_start"))
    # PostgreSQL uses SQL NULL until an explicit statistics reset. Missing
    # evidence is different from this known, stable "never reset" identity.
    if "stats_reset" not in value:
        raise ValueError("stats_reset_identity_missing")
    if value["stats_reset"] is not None:
        _time(value["stats_reset"])
    oid = value.get("database_oid")
    if isinstance(oid, bool) or not str(oid).isdigit() or int(oid) <= 0:
        raise ValueError("database_identity_missing")
    heads = value.get("schema_heads")
    if not isinstance(heads, list) or not heads or any(not isinstance(v, str) or not v for v in heads):
        raise ValueError("schema_identity_missing")
    tables = value.get("tables")
    if not isinstance(tables, list) or len(tables) != len(RESEARCH_TABLES):
        raise ValueError("exact_14_tables_required")
    names = [row.get("table_name") for row in tables if isinstance(row, dict)]
    if len(names) != len(tables) or set(names) != set(RESEARCH_TABLES):
        raise ValueError("missing_or_duplicate_table")
    for row in tables:
        if any(type(row.get(key)) is not int or row[key] < 0 for key in METRICS):
            raise ValueError("metric_missing_or_invalid")
    return {row["table_name"]: row for row in tables}


def compare_cloud_captures(before: dict, after: dict) -> dict:
    """Reset/missing counters are UNKNOWN, never a fabricated zero-growth PASS."""
    try:
        left, right = _cloud(before), _cloud(after)
        if _time(after["captured_at"]) <= _time(before["captured_at"]):
            raise ValueError("non_monotonic_capture_time")
        for key in ("database_oid", "server_start", "stats_reset", "schema_heads"):
            if str(before[key]) != str(after[key]):
                raise ValueError("database_or_stats_identity_changed")
    except (ValueError, TypeError, KeyError, AttributeError) as error:
        return {"state": "UNKNOWN", "reason": str(error)}
    deltas = {table: {metric: right[table][metric] - left[table][metric] for metric in METRICS}
              for table in RESEARCH_TABLES}
    if any(deltas[table][metric] < 0 for table in RESEARCH_TABLES for metric in METRICS[1:4]):
        return {"state": "UNKNOWN", "reason": "write_counter_decreased", "deltas": deltas}
    changed = any(delta != 0 for row in deltas.values() for delta in row.values())
    return {"state": "FAIL" if changed else "PASS", "deltas": deltas,
            "scope": "exact_14_research_tables_only", "before_at": before["captured_at"],
            "after_at": after["captured_at"]}


def runtime_health_failures(services: list[dict], image_id: str) -> dict[str, list[str]]:
    """Call after role validation. Report only role and field names, never inspected values."""
    failures = {}
    for row in services:
        role = row["role"]
        expected_health = "disabled" if role == "scheduler" else "healthy"
        checks = {
            "image_id": row["image_id"] == image_id,
            "state": row["state"] == "running",
            "health": row["health"] == expected_health,
            "restart_count": type(row["restart_count"]) is int and row["restart_count"] == 0,
            "oom_killed": row["oom_killed"] is False,
            "scheduler_enabled": row["scheduler_enabled"] is False,
            "workspace_research_source": row["workspace_research_source"] == "local_bundle",
        }
        failed = [field for field, passed in checks.items() if not passed]
        if failed:
            failures[role] = failed
    return failures


def _runtime(before: dict, after: dict, source_sha: str, image_id: str,
             producer_source_sha: str | None = None, producer_config_hash: str | None = None, *,
             api_only: bool = False) -> dict:
    try:
        if _time(after["captured_at"]) <= _time(before["captured_at"]):
            raise ValueError("non_monotonic_runtime_capture")
        pairs = []
        for endpoint, capture in (("before", before), ("after", after)):
            services = capture.get("services")
            if capture.get("api_only", False) is not api_only:
                raise ValueError("runtime_topology_mismatch")
            if api_only and (not producer_source_sha or not producer_config_hash):
                raise ValueError("missing_producer_identity")
            roles = {"api"} if api_only else {"api", "worker", "scheduler"}
            if not isinstance(services, list) or len(services) != len(roles):
                raise ValueError("single_api_required" if api_only else "three_runtime_roles_required")
            by_role = {item["role"]: item for item in services}
            if set(by_role) != roles:
                raise ValueError("missing_runtime_role")
            if capture.get("source_sha") != source_sha:
                return {"state": "FAIL", "reason": "runtime_source_mismatch"}
            if producer_source_sha is not None and (capture.get("producer_source_sha") != producer_source_sha
                    or capture.get("producer_config_hash") != producer_config_hash):
                return {"state": "FAIL", "reason": "runtime_producer_identity_mismatch"}
            failures = {}
            for service in services:
                required = ("image_id", "state", "health", "restart_count", "oom_killed",
                            "started_at", "scheduler_enabled", "workspace_research_source")
                try:
                    if any(key not in service for key in required):
                        raise ValueError("runtime_metric_missing")
                    _time(service["started_at"])
                except ValueError:
                    # A later incomplete row cannot erase a failure already observed.
                    if failures:
                        break
                    raise
                failures.update(runtime_health_failures([service], image_id))
            if failures:
                return {"state": "FAIL", "reason": "unhealthy_or_changed_runtime",
                        "endpoint": endpoint, "runtime_failures": failures}
            pairs.append(by_role)
        if any(pairs[0][role]["started_at"] != pairs[1][role]["started_at"] for role in pairs[0]):
            raise ValueError("runtime_restart_boundary")
    except (ValueError, TypeError, KeyError, AttributeError) as error:
        return {"state": "UNKNOWN", "reason": str(error)}
    return {"state": "PASS", "scope": "two_endpoint_runtime_observations_not_continuous_uptime",
            "before_at": before["captured_at"], "after_at": after["captured_at"]}


def _execution_contract(slot: str, attempt: dict, jobs: list[dict]) -> dict:
    """Require actual stages, not merely all stages that happened to be listed."""
    job_names = [job.get("job_name") for job in jobs]
    if any(not isinstance(name, str) for name in job_names) or len(set(job_names)) != len(job_names):
        return {"state": "FAIL", "reason": "duplicate_or_invalid_job_name"}
    contexts = [job for job in jobs if job.get("job_name") == "execution_contract"]
    manifest = attempt.get("manifest")
    if len(contexts) != 1 or not isinstance(manifest, dict):
        return {"state": "UNKNOWN", "reason": "execution_context_or_manifest_missing"}
    context = contexts[0]
    details = context.get("details")
    lineage = manifest.get("execution_lineage")
    if (context.get("required") is not False or context.get("status") != "succeeded"
            or not isinstance(details, dict) or not isinstance(lineage, dict)):
        return {"state": "UNKNOWN", "reason": "execution_context_unverified"}
    if (set(lineage) != EXECUTION_HASH_FIELDS | {"mode", "contract_version"}
            or lineage.get("contract_version") != EXECUTION_LINEAGE_VERSION
            or any(not _sha256(lineage.get(key)) for key in EXECUTION_HASH_FIELDS)):
        return {"state": "UNKNOWN", "reason": "execution_lineage_incomplete"}
    mode = lineage.get("mode")
    if (mode not in {"full", "fast"} or details.get("execution_mode") != mode
            or any(details.get(key) != lineage[key] for key in EXECUTION_HASH_FIELDS)
            or (slot in FULL_SLOTS and mode != "full")):
        return {"state": "FAIL", "reason": "execution_mode_or_hash_mismatch"}
    identities = [job for job in jobs if job.get("job_name") == "execution_identity"]
    if len(identities) != 1:
        return {"state": "UNKNOWN", "reason": "execution_identity_missing"}
    identity = identities[0]
    identity_details = identity.get("details")
    identity_fields = {"execution_hash", "config_file_hash"}
    if (identity.get("required") is not False or identity.get("status") != "succeeded"
            or not isinstance(identity_details, dict) or set(identity_details) != identity_fields
            or any(not _sha256(identity_details[key]) for key in identity_fields)):
        return {"state": "UNKNOWN", "reason": "execution_identity_unverified"}
    if any(identity_details[key] != lineage[key] for key in identity_fields):
        return {"state": "FAIL", "reason": "execution_identity_hash_mismatch"}
    expected = FULL_STAGES if mode == "full" else FAST_STAGES
    stages = [job for job in jobs if job.get("job_name") in FULL_STAGES]
    names = [job["job_name"] for job in stages]
    if set(names) != expected or len(names) != len(expected) or any(job.get("required") is not True for job in stages):
        return {"state": "FAIL", "reason": "required_stage_set_missing_or_duplicate"}
    allowed = expected | {"execution_contract", "execution_identity"} | (OPTIONAL_STAGES if mode == "full" else set())
    uploads = [job for job in jobs if isinstance(job.get("job_name"), str)
               and re.fullmatch(r"upload(?:_[1-9][0-9]*)?", job["job_name"])]
    if any(job.get("job_name") not in allowed and job not in uploads for job in jobs):
        return {"state": "FAIL", "reason": "unexpected_execution_stage"}
    if any(job.get("required") is not False for job in jobs if job.get("job_name") in OPTIONAL_STAGES):
        return {"state": "FAIL", "reason": "optional_stage_marked_required"}
    run_ids = [job.get("run_id") for job in stages]
    if any(not isinstance(value, str) or re.fullmatch(r"[A-Za-z0-9_-]{1,100}", value) is None for value in run_ids):
        return {"state": "UNKNOWN", "reason": "stage_task_run_identity_missing"}
    if len(set(run_ids)) != len(run_ids):
        return {"state": "FAIL", "reason": "stage_task_run_identity_reused"}
    if not any(job.get("status") == "succeeded" for job in uploads):
        return {"state": "UNKNOWN", "reason": "successful_upload_job_missing"}
    if any(job.get("status") == "running" for job in jobs):
        return {"state": "UNKNOWN", "reason": "unfinished_job_after_delivery"}
    return {"state": "PASS", "mode": mode, "required_stages": sorted(expected), "run_ids": run_ids}


def _coverage_proof(slot, session, manifest, required, scope_hash):
    universe = manifest.get("universe")

    def closed_research(job):
        # The dispatch callback validates its database-bound proof before recording this flag.
        return (job.get("job_name") == "refresh_quotes"
                and slot in {"16:10", "16:40", "17:40"}
                and str(job.get("status")).lower() == "partial"
                and job.get("details", {}).get("coverage_complete") is False
                and job.get("details", {}).get("accepted_closed_session") is True)

    def settled_daily_research(job):
        details = job.get("details", {})
        observed = manifest.get("input_observation") or {}
        return (job.get("job_name") == "refresh_quotes"
                and slot in {"16:10", "16:40", "17:40"}
                and str(job.get("status")).lower() == "partial"
                and details.get("coverage_complete") is False
                and details.get("accepted_settled_daily") is True
                and details.get("accepted_closed_session") is False
                and details.get("input_basis") == "settled_daily_bars"
                and observed.get("contract_version") == "settled-daily-research-input-v1"
                and observed.get("basis") == "settled_daily_bars"
                and observed.get("is_realtime") is False
                and observed.get("scope_hash") == scope_hash
                and observed.get("source_session") == session.isoformat()
                and observed.get("daily_input_hash") == details.get("settled_daily_input_hash")
                and observed.get("quote_batch_hash") == details.get("settled_daily_quote_hash")
                and observed.get("quote_batch_hash") == (manifest.get("execution_lineage") or {}).get("quote_batch_hash"))

    def partial_settlement_bars(job):
        """17:40-only bars acceptance backed by stored 34/34 qualified bars."""
        details = job.get("details", {})
        coverage = manifest.get("settlement_coverage")
        if (slot != "17:40" or job.get("job_name") != "refresh_bars"
                or not isinstance(coverage, dict) or not isinstance(universe, list) or not universe
                or str(job.get("status")).lower() != "partial"
                or details.get("coverage_complete") is not False
                or details.get("accepted_partial_settlement") is not True
                or details.get("accepted_basis") != "stored_qualified_complete"
                or type(details.get("failed_count")) is not int or details["failed_count"] != 0
                or coverage.get("accepted_basis") != "stored_qualified_complete"
                or coverage.get("coverage_complete") is not False
                or coverage.get("slot_id") != f"{session.isoformat()} 17:40"
                or coverage.get("target_trade_date") != session.isoformat()
                or details.get("target_trade_date") != coverage["target_trade_date"]):
            return False
        # Equality alone admits absent pairs, booleans and integer-valued floats.
        for key in ("requested", "completed", "response_target_completed", "stored_qualified_target_completed"):
            if type(coverage.get(key)) is not int or type(details.get(key)) is not int or details[key] != coverage[key]:
                return False
        return (coverage["requested"] == len(universe)
                and 1 <= coverage["completed"] < coverage["requested"]
                and 0 <= coverage["response_target_completed"] <= coverage["requested"]
                and coverage["stored_qualified_target_completed"] == coverage["requested"])

    daily = [job for job in required if settled_daily_research(job)]
    closed = [job for job in required if closed_research(job)]
    bars_partial = [job for job in required if partial_settlement_bars(job)]
    raw_coverage = bool(required) and all(job.get("details", {}).get("coverage_complete") is True for job in required)
    coverage_ok = bool(required) and all(
        (job.get("details", {}).get("coverage_complete") is True
         and str(job.get("status")).lower() == "succeeded") or job in closed or job in daily or job in bars_partial
        for job in required)
    return {
        "coverage_complete": raw_coverage,
        "research_coverage_accepted": coverage_ok,
        "closed_research_jobs": len(closed),
        "settled_daily_research_jobs": len(daily),
        "partial_settlement_bars_jobs": len(bars_partial),
        "input_qualification": ("partial_settlement_research" if bars_partial else
                                "settled_daily_research" if daily
                                else "closed_non_realtime_research" if closed else "source_quality_not_promoted"),
    }


def _qualify_attempt(candidate, jobs, diagnostics, *, planned_at, source_sha, config_hash, scope_hash, as_of):
    attempt_id = candidate.get("attempt_id")
    result = {"attempt_id": None, "state": "UNKNOWN"}
    if not isinstance(attempt_id, str) or re.fullmatch(r"[A-Za-z0-9_-]{1,100}", attempt_id) is None:
        return {**result, "reason": "attempt_identity_missing"}
    result["attempt_id"] = attempt_id
    required = [job for job in jobs if job.get("required") is True
                and not (job.get("job_name") == "upload" or str(job.get("job_name", "")).startswith("upload_"))]
    try:
        slot = planned_at.strftime("%H:%M")
        receipt = candidate.get("receipt")
        if isinstance(receipt, dict):
            received_at = _time(receipt.get("received_at"))
            result["receipt_received_at"] = received_at.isoformat()
        execution = _execution_contract(slot, candidate, jobs)
        result["execution"] = execution
        if execution["state"] != "PASS":
            return {**result, "state": execution["state"], "reason": execution["reason"]}
        if not isinstance(receipt, dict):
            return {**result, "reason": "receipt_missing"}
        manifest = candidate["manifest"]
        finished_at = _time(candidate.get("finished_at"))
        generated_at = _time(manifest.get("generated_at"))
        sequence = candidate.get("sequence")
        bundle_id = candidate.get("bundle_id")
        receipt_ok = (receipt.get("status") in {"accepted", "already_accepted"}
                      and _sha256(bundle_id) and digest(manifest) == bundle_id
                      and receipt.get("bundle_id") == receipt.get("manifest_hash") == bundle_id
                      and type(sequence) is int and sequence > 0
                      and type(receipt.get("sequence")) is int and receipt["sequence"] == sequence
                      and type(manifest.get("sequence")) is int and manifest["sequence"] == sequence)
        universe = manifest.get("universe")
        try:
            display_scope.assert_approved_display_universe(universe)
            scope_approved = True
        except display_scope.ApprovedScopeError:
            scope_approved = False
        identities_ok = (candidate.get("code_sha") == source_sha and candidate.get("config_hash") == config_hash
                         and candidate.get("scope_hash") == scope_hash
                         and manifest.get("contract_version") == "local-display-v2"
                         and manifest.get("code_sha") == source_sha and manifest.get("config_hash") == config_hash
                         and scope_approved
                         and isinstance(universe, list) and bool(universe)
                         and all(isinstance(code, str) for code in universe) and len(set(universe)) == len(universe)
                         and digest(sorted(universe)) == scope_hash)
        input_window = (planned_at <= generated_at <= min(received_at, finished_at)
                        and received_at < _time(manifest.get("expires_at"))
                        and received_at <= as_of
                        and received_at.astimezone(SHANGHAI).date() == planned_at.date())
        result.update(receipt_matched=receipt_ok, identity_matched=identities_ok,
                      scope_approved=scope_approved,
                      input_window_valid=input_window,
                      bundle_id=bundle_id if _sha256(bundle_id) else None,
                      sequence=sequence if type(sequence) is int and sequence > 0 else None,
                      finished_at=finished_at.isoformat(),
                      failed_jobs=sum(str(job.get("status")).lower() in {"failed", "interrupted"} for job in jobs),
                      diagnostic_phases=_diagnostic_phases(diagnostics))
        if not receipt_ok:
            return {**result, "state": "FAIL", "reason": "receipt_mismatch"}
        if not scope_approved:
            return {**result, "state": "FAIL", "reason": "scope_mismatch"}
        if not identities_ok:
            return {**result, "state": "FAIL", "reason": "delivery_identity_mismatch"}
        if not required or any(type(job.get("details", {}).get("coverage_complete")) is not bool for job in required):
            return {**result, "reason": "coverage_evidence_missing"}
        result.update(_coverage_proof(slot, planned_at.date(), manifest, required, scope_hash))
        if not result["research_coverage_accepted"]:
            return {**result, "state": "FAIL", "reason": "research_coverage_incomplete"}
        # The current receiver timestamps its replay response at lookup time.
        if receipt["status"] != "accepted":
            return {**result, "reason": "first_receipt_not_proven"}
        if not input_window:
            return {**result, "state": "FAIL", "reason": "delivery_time_evidence_conflict"}
        return {**result, "state": "PASS", "first_qualified_received_at": received_at.isoformat()}
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
        return {**result, "reason": "invalid_or_unavailable_attempt_evidence"}


def receipt_is_on_time(slot: str, planned_at: datetime, received_at: datetime, budget_seconds: int) -> bool:
    elapsed = received_at - planned_at
    return (timedelta(0) <= elapsed <= timedelta(seconds=budget_seconds)
            and (slot != "17:40" or received_at < planned_at + timedelta(seconds=DEFAULT_DEADLINES[slot])))


def _expected_skip_evidence(slot: str, session: date, candidates: list[dict], jobs: list[dict]) -> dict:
    """Revalidate a terminal intraday skip without promoting it to delivery."""
    try:
        if slot not in INTRADAY_SKIP_SLOTS:
            return {"state": "FAIL", "reason": "expected_skip_outside_intraday_slots"}
        skips = [item for item in candidates if item.get("status") == "EXPECTED_SKIPPED"]
        if (len(candidates) != 1 or len(skips) != 1 or skips[0].get("attempt_no") != 1
                or skips[0].get("bundle_file") is not None or skips[0].get("sequence") is not None
                or skips[0].get("bundle_id") is not None or skips[0].get("receipt") is not None
                or skips[0].get("reason") != EXPECTED_SKIP_REASON):
            return {"state": "FAIL", "reason": "expected_skip_attempt_evidence_invalid"}
        attempt_id = skips[0].get("attempt_id")
        attempt_jobs = [job for job in jobs if job.get("attempt_id") == attempt_id]
        bars = [job for job in attempt_jobs if job.get("job_name") == "refresh_bars"]
        if (len(bars) != 1 or bars[0].get("required") is not True
                or str(bars[0].get("status")).lower() != "partial"):
            return {"state": "FAIL", "reason": "expected_skip_bars_job_invalid"}
        details = bars[0].get("details") or {}
        approved = len(display_scope.approved_display_universe())
        requested = details.get("requested")
        completed = details.get("completed")
        stored = details.get("stored_qualified_target_completed")
        failed = details.get("failed_count")
        if (details.get("coverage_complete") is not False
                or details.get("failure_stage") or details.get("error_type") or details.get("reason")
                or type(requested) is not int or requested != approved
                or type(completed) is not int or not 1 <= completed < requested
                or type(stored) is not int or not 0 <= stored < requested
                or type(failed) is not int or failed != 0
                or details.get("target_trade_date") != session.isoformat()):
            return {"state": "FAIL", "reason": "expected_skip_bars_facts_invalid"}
        if any(job.get("required") is True and job.get("job_name") != "refresh_bars" for job in attempt_jobs):
            return {"state": "FAIL", "reason": "expected_skip_hides_required_job"}
        if any(str(job.get("status")).lower() in {"failed", "running", "interrupted"}
               and job.get("job_name") not in {"refresh_bars", "refresh_market_context", "refresh_sector_snapshots"}
               for job in attempt_jobs):
            return {"state": "FAIL", "reason": "expected_skip_hides_failed_job"}
        return {"state": "EXPECTED_SKIPPED", "reason": EXPECTED_SKIP_REASON,
                "attempt_id": attempt_id, "target_trade_date": details.get("target_trade_date"),
                "requested": requested, "completed": completed,
                "stored_qualified_target_completed": stored}
    except (KeyError, TypeError, ValueError, AttributeError):
        return {"state": "FAIL", "reason": "expected_skip_evidence_unreadable"}


def _delivery(session: date, ledger: dict, source_sha: str, config_hash: str,
              scope_hash: str | None, deadlines: dict[str, int], *, as_of: datetime | None = None) -> dict:
    if ledger.get("ledger_version") != "local-job-ledger-v1.1" or not _sha256(scope_hash):
        return {"state": "UNKNOWN", "reason": "versioned_ledger_and_expected_scope_required", "slots": []}
    as_of = as_of or datetime.now(timezone.utc)
    slots = ledger.get("slots", [])
    attempts = ledger.get("attempts", [])
    jobs = ledger.get("jobs", [])
    diagnostics = ledger.get("diagnostics", [])
    observations = []
    seen_runs, seen_bundles, previous_sequence = set(), set(), 0
    for slot in SLOTS:
        slot_id = f"{session.isoformat()} {slot}"
        planned_at = datetime.combine(session, time.fromisoformat(slot), SHANGHAI)
        matches = [item for item in slots if item.get("slot_id") == slot_id]
        candidates = [item for item in attempts if item.get("slot_id") == slot_id]
        result = {"slot_id": slot_id, "state": "MISSING", "attempts": len(candidates),
                  "scheduled_at": planned_at.isoformat(), "deadline_seconds": deadlines.get(slot),
                  "deadline_exclusive": slot == "17:40",
                  "expectation": ("delivery_or_expected_skip" if slot in INTRADAY_SKIP_SLOTS else "delivery")}
        observations.append(result)
        if len(matches) != 1:
            continue
        result["ledger_state"] = matches[0].get("status")
        if matches[0].get("status") == "EXPECTED_SKIPPED":
            result.update(_expected_skip_evidence(slot, session, candidates, jobs))
            continue
        delivered = sorted((item for item in candidates if item.get("status") == "DELIVERED"),
                           key=lambda item: str(item.get("attempt_id")))
        if matches[0].get("status") != "DELIVERED" or not delivered:
            result["state"] = "MISSED_OR_PENDING"
            continue
        checked = []
        for candidate in delivered:
            attempt_id = candidate.get("attempt_id")
            observation = _qualify_attempt(
                candidate,
                [job for job in jobs if job.get("attempt_id") == attempt_id],
                [item for item in diagnostics if item.get("attempt_id") == attempt_id],
                planned_at=planned_at, source_sha=source_sha, config_hash=config_hash,
                scope_hash=scope_hash, as_of=as_of,
            )
            if observation["state"] == "PASS":
                run_ids = set(observation["execution"]["run_ids"])
                monotonic = (observation["sequence"] > previous_sequence
                             and observation["bundle_id"] not in seen_bundles
                             and not (run_ids & seen_runs))
                observation["monotonic_delivery"] = monotonic
                if not monotonic:
                    observation.pop("first_qualified_received_at")
                    observation.update(state="FAIL", reason="cross_slot_delivery_conflict")
            checked.append(observation)
        qualified = sorted((item for item in checked if item["state"] == "PASS"),
                           key=lambda item: (_time(item["first_qualified_received_at"]), str(item["attempt_id"])))
        result["rejected_attempts"] = [{key: item[key] for key in ("attempt_id", "state", "reason")}
                                       for item in checked if item["state"] != "PASS"]
        result["qualified_attempts"] = [{key: item[key] for key in ("attempt_id", "first_qualified_received_at", "sequence")}
                                        for item in qualified]
        if not qualified:
            result.update(next((item for item in checked if item["state"] == "FAIL"), checked[0]))
            continue
        first = qualified[0]
        accepted_at = _time(first["first_qualified_received_at"])
        same_time = {item["bundle_id"] for item in qualified
                     if _time(item["first_qualified_received_at"]) == accepted_at}
        if len(same_time) > 1:
            result.update(state="UNKNOWN", reason="ambiguous_first_qualified_receipt")
            continue
        result.update(first)
        previous_sequence = first["sequence"]
        seen_bundles.add(first["bundle_id"])
        seen_runs.update(first["execution"]["run_ids"])
        finished_at = _time(first["finished_at"])
        on_time = receipt_is_on_time(slot, planned_at, accepted_at, deadlines[slot])
        result.update(latency_seconds=(accepted_at - planned_at).total_seconds(),
                      selected_attempt_legacy_latency_seconds=(max(accepted_at, finished_at) - planned_at).total_seconds(),
                      on_time=on_time, state="PASS" if on_time else "FAIL")
        if not on_time:
            result["reason"] = "receipt_deadline_exceeded"
    delivery_ok = all(row["state"] == "PASS" for row in observations)
    # Jovi-approved per-slot expectation: only the three intraday slots may be
    # EXPECTED_SKIPPED, and only as revalidated first-attempt evidence. The
    # nine non-intraday slots must always be real on-time deliveries.
    schedule_ok = all(
        row["state"] == "PASS"
        or (row["slot_id"].rsplit(" ", 1)[-1] in INTRADAY_SKIP_SLOTS and row["state"] == "EXPECTED_SKIPPED")
        for row in observations)
    if any(row["state"] == "FAIL" for row in observations):
        state = "FAIL"
    elif any(row["state"] == "UNKNOWN" for row in observations):
        state = "UNKNOWN"
    elif schedule_ok:
        state = "PASS"
    else:
        state = "PARTIAL"
    return {"state": state, "slots": observations, "scope": "validated_delivery_not_authenticated_consumer",
            "schedule_12_of_12": schedule_ok, "delivery_12_of_12": delivery_ok,
            "delivered_slots": sum(row["state"] == "PASS" for row in observations),
            "expected_skipped_slots": [row["slot_id"] for row in observations
                                       if row["state"] == "EXPECTED_SKIPPED"],
            "expectation_scope": "intraday_expected_skip_allowed_schedule_strict_delivery"}


def assess_session(*, session: date, ledger_summary: dict, cloud_before: dict, cloud_after: dict,
                   runtime_before: dict, runtime_after: dict, expected_source_sha: str,
                   expected_config_hash: str, expected_image_id: str, expected_scope_hash: str | None = None,
                   calendar=None, deadlines: dict[str, int] | None = None,
                   as_of: datetime | None = None, expected_runtime_source_sha: str | None = None,
                   expected_runtime_project: str | None = None, api_only: bool = False,
                   expected_observation_end: datetime | None = None) -> dict:
    if (re.fullmatch(r"[0-9a-f]{40}", expected_source_sha) is None
            or re.fullmatch(r"[0-9a-f]{64}", expected_config_hash) is None
            or re.fullmatch(r"sha256:[0-9a-f]{64}", expected_image_id) is None
            or (expected_scope_hash is not None and re.fullmatch(r"[0-9a-f]{64}", expected_scope_hash) is None)
            or (expected_runtime_source_sha is not None and re.fullmatch(r"[0-9a-f]{40}", expected_runtime_source_sha) is None)):
        raise ValueError("exact source/config/image/scope identities required")
    if type(api_only) is not bool or (api_only and not expected_runtime_project):
        raise ValueError("single API requires a pinned runtime project")
    runtime_source = expected_runtime_source_sha or expected_source_sha
    if expected_runtime_project is not None and (re.fullmatch(r"etf-v1-0-[0-9]+-[0-9a-f]{8}", expected_runtime_project) is None
            or not expected_runtime_project.endswith("-" + runtime_source[:8])):
        raise ValueError("invalid runtime project identity")
    if deadlines is not None and (set(deadlines) != set(SLOTS)
            or any(type(value) is not int or value <= 0 for value in deadlines.values())):
        raise ValueError("positive deadline for every slot required")
    from app.core.config import Settings
    calendar = calendar or TradingCalendarService(Settings(_env_file=None))
    decision = calendar.decision(session)
    as_of = as_of or datetime.now(timezone.utc)
    if as_of.tzinfo is None:
        raise ValueError("observation cutoff requires timezone")
    report = {"report_version": REPORT_VERSION, "session": session.isoformat(),
              "generated_at": as_of.isoformat(), "state": "UNKNOWN",
              "calendar": {"verified": decision.verified, "is_trade_day": decision.is_trade_day,
                           "source": decision.source},
              "identity": {"source_sha": expected_source_sha, "config_hash": expected_config_hash,
                           "image_id": expected_image_id, "scope_hash": expected_scope_hash},
              "consumer_identity": {"state": "NOT_RUN", "reason": "accepted receipt is not authenticated page consumption"},
              "actionable": False, "calibration_status": "not_calibrated"}
    if runtime_source != expected_source_sha:
        report["identity"]["runtime_source_sha"] = runtime_source
    if expected_runtime_project is not None:
        report["identity"]["runtime_project"] = expected_runtime_project
    if api_only:
        report["identity"]["api_only"] = True
    if not decision.verified or not decision.is_trade_day:
        report["reason"] = "verified_trading_day_required"
        return report
    checks = {"cloud_zero_growth": compare_cloud_captures(cloud_before, cloud_after),
              "runtime": _runtime(runtime_before, runtime_after, runtime_source, expected_image_id,
                                  expected_source_sha if expected_runtime_project is not None else None,
                                  expected_config_hash if expected_runtime_project is not None else None,
                                  api_only=api_only),
              "delivery": _delivery(session, ledger_summary, expected_source_sha, expected_config_hash,
                                    expected_scope_hash, deadlines or DEFAULT_DEADLINES, as_of=as_of)}
    start = datetime.combine(session, time(13, 55), SHANGHAI)
    end = expected_observation_end or datetime.combine(session, time(16, 30), SHANGHAI)
    if end.tzinfo is None or end.astimezone(SHANGHAI).date() != session:
        raise ValueError("observation end requires session timezone")
    settlement_deadline = datetime.combine(session, time(17, 40), SHANGHAI) + timedelta(seconds=DEFAULT_DEADLINES["17:40"])
    if expected_observation_end is not None and end < settlement_deadline:
        raise ValueError("observation end precedes settlement deadline")
    try:
        window_ok = all(_time(value["captured_at"]).astimezone(SHANGHAI).date() == session
                        for value in (cloud_before, cloud_after, runtime_before, runtime_after))
        window_ok = window_ok and all(_time(value["captured_at"]) <= start for value in (cloud_before, runtime_before))
        window_ok = window_ok and all(_time(value["captured_at"]) >= end for value in (cloud_after, runtime_after))
        window_ok = window_ok and all(_time(value["captured_at"]) <= as_of
                                     for value in (cloud_before, cloud_after, runtime_before, runtime_after))
    except (ValueError, TypeError, KeyError):
        window_ok = False
    checks["observation_window"] = {"state": "PASS" if window_ok else "PARTIAL",
                                    "required_start": start.isoformat(), "required_end": end.isoformat()}
    report["checks"] = checks
    states = [item["state"] for item in checks.values()]
    report["state"] = "FAIL" if "FAIL" in states else ("UNKNOWN" if "UNKNOWN" in states else (
        "PASS" if all(state == "PASS" for state in states) else "PARTIAL"))
    return report


def stability_report_path(root: Path, session: date) -> Path:
    return root / "receipts" / "stability" / f"{session.isoformat()}.v3.json"


def record_stability(root: Path, report: dict) -> Path:
    """Store only the sanitized result, never raw provider or credential captures."""
    session = date.fromisoformat(report["session"])
    if report.get("report_version") != REPORT_VERSION:
        raise ValueError("unsupported stability report")
    path = stability_report_path(root, session)
    if path.exists():
        previous = json.loads(path.read_text(encoding="utf-8"))
        if previous.get("state") == "FAIL":
            raise ValueError("existing failed session retained; review evidence before a new acceptance run")
        if previous.get("state") == "PASS" and report.get("state") != "FAIL":
            return path
    write_json_atomic(path, report)
    return path


def summarize_stability(reports: list[dict] | Path) -> dict:
    if isinstance(reports, Path):
        reports = [json.loads(path.read_text(encoding="utf-8"))
                   for path in sorted((reports / "receipts" / "stability").glob("*.json"))]
    # Duplicate copies of one day do not create a second trading session.
    by_day = {item["session"]: item for item in reports if item.get("report_version") == REPORT_VERSION}
    historical = {item["session"]: item.get("state") for item in reports
                  if item.get("report_version") == LEGACY_REPORT_VERSION and isinstance(item.get("session"), str)}
    eligible = [item for item in by_day.values() if item.get("state") == "PASS"
                and item.get("calendar", {}).get("verified") is True
                and item.get("calendar", {}).get("is_trade_day") is True]
    identities = {json.dumps(item["identity"], sort_keys=True) for item in eligible}
    passed = len(eligible) >= 2 and len(identities) == 1
    return {"report_version": REPORT_VERSION, "state": "FAIL" if any(item.get("state") == "FAIL" for item in by_day.values())
            else "PASS" if passed else "PARTIAL",
            "verified_trade_days": sorted(item["session"] for item in eligible),
            "required_trade_days": 2, "sessions": {day: item.get("state") for day, item in sorted(by_day.items())},
            "legacy_sessions": historical,
            "scope": "scheduled_delivery_and_14_research_tables_zero_growth",
            "consumer_identity": {"state": "NOT_RUN"}, "actionable": False,
            "calibration_status": "not_calibrated"}
