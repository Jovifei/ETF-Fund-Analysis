from copy import deepcopy
from datetime import date, datetime, timezone, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo
from tempfile import TemporaryDirectory
from pathlib import Path
from functools import lru_cache
import pytest

from app.workspace import display_scope
from app.workspace.local_stability import (
    RESEARCH_TABLES, assess_session, compare_cloud_captures,
    record_stability, summarize_stability, FULL_STAGES, FAST_STAGES, FULL_SLOTS,
    EXECUTION_LINEAGE_VERSION,
)
from app.workspace.shadow_bundle import digest


SHA = "a" * 40
CONFIG = "b" * 64
IMAGE = "sha256:" + "c" * 64
SLOTS = ("11:40", "13:55", "14:20", "14:30", "14:45", "14:50", "14:55", "15:00", "15:15", "16:10", "16:40", "17:40")
UNIVERSE = list(display_scope.approved_display_universe())
SCOPE = digest(sorted(UNIVERSE))


class Calendar:
    def decision(self, day):
        return SimpleNamespace(verified=True, is_trade_day=day.weekday() < 5,
                               source="verified-test-calendar")


def cloud(day="2026-10-16", when="13:45"):
    return {
        "captured_at": f"{day}T{when}:00+08:00",
        "transaction_read_only": "on", "transaction_isolation": "repeatable read",
        "database_oid": "123", "server_start": "2026-10-01T00:00:00Z",
        "stats_reset": "2026-10-01T00:00:00Z", "schema_heads": ["f0"],
        "tables": [{"table_name": table, "exact_count": 100, "n_tup_ins": 100,
                    "n_tup_upd": 0, "n_tup_del": 0, "heap_bytes": 8192,
                    "total_bytes": 16384} for table in RESEARCH_TABLES],
    }


def runtime(day="2026-10-16", when="13:45"):
    return {"captured_at": f"{day}T{when}:00+08:00", "source_sha": SHA,
            "services": [{"role": role, "image_id": IMAGE, "state": "running",
                          "health": "healthy" if role != "scheduler" else "disabled",
                          "restart_count": 0, "oom_killed": False,
                          "started_at": "2026-10-16T00:00:00Z",
                          "scheduler_enabled": False,
                          "workspace_research_source": "local_bundle"}
                         for role in ("api", "worker", "scheduler")]}


def populate_ledger(root, day="2026-10-16"):
    """Synthetic observer evidence through the real persistence/export APIs."""
    from app.workspace.local_job_ledger import LocalJobLedger
    from app.workspace.local_stability import SHANGHAI
    ledger = LocalJobLedger(root)
    identity = {"code_sha": SHA, "config_hash": CONFIG, "scope_hash": SCOPE}
    for sequence, slot in enumerate(SLOTS, 1):
        planned = datetime.fromisoformat(f"{day}T{slot}:00").replace(tzinfo=SHANGHAI)
        due = ledger.plan_due(planned, verified_trading=True, identity=identity, slots=SLOTS)
        attempt = ledger.claim(due["slot_id"], planned, identity=identity, lock_held=True)
        execution = {"execution_hash": digest({"fixture_execution": day}),
                     "config_file_hash": digest({"fixture_config": day})}
        ledger.record_job(attempt["attempt_id"], "execution_identity", status="succeeded",
                          required=False, now=planned, details=execution)
        mode = "full" if slot in FULL_SLOTS else "fast"
        stage_names = FULL_STAGES if mode == "full" else FAST_STAGES
        for stage in sorted(stage_names):
            closed = slot in {"16:10", "16:40", "17:40"} and stage == "refresh_quotes"
            ledger.record_job(attempt["attempt_id"], stage, status="partial" if closed else "succeeded",
                now=planned + timedelta(seconds=20), required=True,
                run_id=f"run_{sequence}_{stage}",
                details={"coverage_complete": not closed, "accepted_closed_session": closed})
        lineage = {"contract_version": EXECUTION_LINEAGE_VERSION, "mode": mode,
                   **execution,
                   "base_input_hash": digest({"fixture_base": slot}),
                   "quote_batch_hash": digest({"fixture_quotes": slot})}
        ledger.record_job(attempt["attempt_id"], "execution_contract", status="succeeded",
            now=planned + timedelta(seconds=30), required=False,
            details={"execution_mode": mode, **{key: value for key, value in lineage.items()
                                                if key not in {"contract_version", "mode"}}})
        manifest = {"contract_version": "local-display-v2", "sequence": sequence,
                    "code_sha": SHA, "config_hash": CONFIG, "universe": UNIVERSE,
                    "generated_at": (planned + timedelta(seconds=25)).isoformat(),
                    "expires_at": (planned + timedelta(hours=2)).isoformat(),
                    "execution_lineage": lineage}
        ledger.mark_export_intent(attempt["attempt_id"], manifest=manifest,
            bundle_file=f"bundle_{sequence}.json", now=planned + timedelta(seconds=30))
        ledger.mark_export(attempt["attempt_id"], manifest=manifest,
            bundle_file=f"bundle_{sequence}.json", now=planned + timedelta(seconds=35))
        ledger.record_job(attempt["attempt_id"], "upload_1", status="running",
                          now=planned + timedelta(seconds=40))
        receipt = {"bundle_id": digest(manifest), "manifest_hash": digest(manifest),
                   "sequence": sequence, "status": "accepted",
                   "received_at": (planned + timedelta(seconds=50)).isoformat()}
        ledger.mark_delivered(attempt["attempt_id"], manifest=manifest, receipt=receipt,
                              now=planned + timedelta(seconds=50))
        ledger.record_diagnostic(attempt["attempt_id"], "base_validation", status="succeeded",
                                 now=planned + timedelta(seconds=55), duration_seconds=1.25)
        ledger.record_diagnostic(attempt["attempt_id"], "projection_export", status="succeeded",
                                 now=planned + timedelta(seconds=56), duration_seconds=2.5)
        # A failed observation retained from a retried phase must stay visible
        # without turning a recovered delivery into a failure.
        ledger.record_diagnostic(attempt["attempt_id"], "upload_auth", status="failed",
                                 now=planned + timedelta(seconds=57), duration_seconds=0.5,
                                 error_type="ValueError", reason="upload_auth_failed")
    return ledger


@lru_cache(maxsize=3)
def _jobs_snapshot(day):
    with TemporaryDirectory(prefix="etf-stability-test-") as folder:
        return populate_ledger(Path(folder), day).summary(day)


def jobs(day="2026-10-16"):
    return deepcopy(_jobs_snapshot(day))


def session(day="2026-10-16", **overrides):
    args = dict(session=date.fromisoformat(day), ledger_summary=jobs(day),
                cloud_before=cloud(day), cloud_after=cloud(day, "16:35"),
                runtime_before=runtime(day), runtime_after=runtime(day, "16:35"),
                expected_source_sha=SHA, expected_config_hash=CONFIG,
                expected_scope_hash=SCOPE,
                expected_image_id=IMAGE, calendar=Calendar(),
                as_of=datetime(2026, 10, 20, tzinfo=timezone.utc))
    args.update(overrides)
    return assess_session(**args)


def _slot_attempt(ledger, slot):
    return next(item for item in ledger["attempts"] if item["slot_id"].endswith(slot))


def _receipt_at(attempt, received_at, finished_at=None):
    attempt["receipt"]["received_at"] = received_at
    attempt["finished_at"] = finished_at or received_at


def _bind_attempt_manifest(attempt, sequence):
    attempt["manifest"]["sequence"] = attempt["sequence"] = sequence
    bundle_id = digest(attempt["manifest"])
    attempt["bundle_id"] = bundle_id
    attempt["receipt"].update(sequence=sequence, bundle_id=bundle_id, manifest_hash=bundle_id)


def _copy_attempt(ledger, original, sequence=None):
    retry = deepcopy(original)
    retry["attempt_id"] = original["attempt_id"] + "_retry"
    if sequence is not None:
        _bind_attempt_manifest(retry, sequence)
    ledger["attempts"].append(retry)
    for job in [item for item in ledger["jobs"] if item["attempt_id"] == original["attempt_id"]]:
        child = deepcopy(job)
        child["attempt_id"] = retry["attempt_id"]
        if child.get("run_id"):
            child["run_id"] += "_retry"
        ledger["jobs"].append(child)
    return retry


def _slot_result(ledger, slot, **overrides):
    report = session(ledger_summary=ledger, **overrides)
    return next(row for row in report["checks"]["delivery"]["slots"] if row["slot_id"].endswith(slot))


def test_stage2_r01_qualifies_each_attempt_before_selection_and_cross_slot_order():
    ledger = jobs()
    original = _slot_attempt(ledger, "14:20")
    retry = _copy_attempt(ledger, original)
    original["code_sha"] = "d" * 40
    _bind_attempt_manifest(original, 1000)
    _receipt_at(retry, "2026-10-16T14:21:00+08:00")
    row = _slot_result(ledger, "14:20")
    assert row["state"] == "PASS" and row["attempt_id"] == retry["attempt_id"]
    assert row["rejected_attempts"][0]["attempt_id"] == original["attempt_id"]
    assert _slot_result(ledger, "14:30")["state"] == "PASS"


def test_stage2_r02_selects_earlier_accepted_despite_later_exit():
    ledger = jobs()
    original = _slot_attempt(ledger, "14:20")
    retry = _copy_attempt(ledger, original, original["sequence"] + 1)
    _receipt_at(original, "2026-10-16T14:21:00+08:00", "2026-10-16T14:22:10+08:00")
    _receipt_at(retry, "2026-10-16T14:21:35+08:00", "2026-10-16T14:21:40+08:00")
    row = _slot_result(ledger, "14:20")
    assert row["state"] == "PASS" and row["attempt_id"] == original["attempt_id"]
    assert row["latency_seconds"] == 60 and row["selected_attempt_legacy_latency_seconds"] == 130
    assert row["finished_at"] == original["finished_at"]


def test_stage2_r03_finishing_before_receipt_cannot_make_late_acceptance_timely():
    ledger = jobs()
    attempt = _slot_attempt(ledger, "14:20")
    _receipt_at(attempt, "2026-10-16T14:22:10+08:00", "2026-10-16T14:21:00+08:00")
    row = _slot_result(ledger, "14:20")
    assert row["state"] == "FAIL" and row["latency_seconds"] == 130
    assert row["first_qualified_received_at"] == attempt["receipt"]["received_at"]
    assert row["finished_at"] == attempt["finished_at"]


@pytest.mark.parametrize(("time", "state"), [
    ("17:49:59.999999", "PASS"), ("17:50:00", "FAIL"), ("17:50:00.000001", "FAIL"),
])
def test_stage2_r04_settlement_excludes_the_cutoff(time, state):
    ledger = jobs()
    _receipt_at(_slot_attempt(ledger, "17:40"), f"2026-10-16T{time}+08:00")
    row = _slot_result(ledger, "17:40")
    assert row["state"] == state and row["deadline_exclusive"] is True


@pytest.mark.parametrize(("slot", "received", "state"), [
    ("14:20", "14:22:00", "PASS"), ("14:20", "14:22:00.000001", "FAIL"),
    ("13:55", "14:05:00", "PASS"), ("13:55", "14:05:00.000001", "FAIL"),
])
def test_stage2_r05_inclusive_deadline_stays_for_other_slots(slot, received, state):
    ledger = jobs()
    _receipt_at(_slot_attempt(ledger, slot), f"2026-10-16T{received}+08:00")
    row = _slot_result(ledger, slot)
    assert row["state"] == state and row["deadline_exclusive"] is False


@pytest.mark.parametrize(("received", "state"), [
    ("2026-10-16T14:19:59+08:00", "FAIL"),
    ("2026-10-16T14:20:20+08:00", "FAIL"),
    ("2026-10-16T14:21:00", "UNKNOWN"),
    ("2026-10-16T06:20:50+00:00", "PASS"),
    ("2026-10-20T15:00:00+08:00", "FAIL"),
])
def test_stage2_r06_checks_clock_evidence(received, state):
    ledger = jobs()
    _receipt_at(_slot_attempt(ledger, "14:20"), received, "2026-10-16T14:21:30+08:00")
    assert _slot_result(ledger, "14:20")["state"] == state


def test_stage2_r07_replay_cannot_replace_or_supply_a_first_receipt():
    ledger = jobs()
    original = _slot_attempt(ledger, "14:20")
    retry = _copy_attempt(ledger, original)
    retry["receipt"]["status"] = "already_accepted"
    _receipt_at(retry, "2026-10-16T14:23:14+08:00")
    row = _slot_result(ledger, "14:20")
    assert row["first_qualified_received_at"] == original["receipt"]["received_at"]
    assert row["state"] == "PASS"
    ledger["attempts"].remove(original)
    row = _slot_result(ledger, "14:20")
    assert row["state"] == "UNKNOWN" and row["reason"] == "first_receipt_not_proven"


def test_stage2_r08_competing_first_receipts_fail_closed_regardless_of_order():
    ledger = jobs()
    original = _slot_attempt(ledger, "14:20")
    _copy_attempt(ledger, original, original["sequence"] + 1)
    one = _slot_result(ledger, "14:20")
    ledger["attempts"].reverse()
    two = _slot_result(ledger, "14:20")
    assert one == two
    assert one["state"] == "UNKNOWN" and one["reason"] == "ambiguous_first_qualified_receipt"


def test_stage2_r08_cross_slot_conflict_cannot_preempt_a_later_qualified_receipt():
    ledger = jobs()
    original = _slot_attempt(ledger, "14:20")
    retry = _copy_attempt(ledger, original)
    earlier_slot = _slot_attempt(ledger, "13:55")
    _bind_attempt_manifest(original, earlier_slot["sequence"])
    _receipt_at(original, "2026-10-16T14:20:40+08:00")
    _receipt_at(retry, "2026-10-16T14:21:00+08:00")
    row = _slot_result(ledger, "14:20")
    assert row["state"] == "PASS" and row["attempt_id"] == retry["attempt_id"]
    assert row["rejected_attempts"][0]["reason"] == "cross_slot_delivery_conflict"


def test_stage2_r09_terminal_label_without_original_receipt_is_unknown():
    ledger = jobs()
    _slot_attempt(ledger, "14:20")["receipt"] = None
    row = _slot_result(ledger, "14:20")
    assert row["state"] == "UNKNOWN" and row["reason"] == "receipt_missing"


def test_stage2_summary_retains_historical_result_without_counting_it():
    historical = session("2026-10-19")
    historical["report_version"] = "local-stability-v2"
    report = summarize_stability([session(), historical])
    assert report["state"] == "PARTIAL"
    assert report["legacy_sessions"] == {"2026-10-19": "PASS"}


def test_cloud_requires_every_metric_not_only_row_counts():
    before, after = cloud(), cloud(when="16:35")
    assert compare_cloud_captures(before, after)["state"] == "PASS"
    after["tables"][0]["n_tup_upd"] += 1
    assert compare_cloud_captures(before, after)["state"] == "FAIL"
    after = cloud(when="16:35")
    del after["tables"][0]["heap_bytes"]
    assert compare_cloud_captures(before, after)["state"] == "UNKNOWN"


def test_postgres_never_reset_null_identity_is_valid_but_missing_is_unknown():
    before, after = cloud(), cloud(when="16:35")
    before["stats_reset"] = after["stats_reset"] = None
    before["database_oid"] = after["database_oid"] = "16384"
    before["server_start"] = after["server_start"] = "2026-10-13T22:25:09.55433+08:00"
    assert compare_cloud_captures(before, after)["state"] == "PASS"
    del after["stats_reset"]
    assert compare_cloud_captures(before, after)["state"] == "UNKNOWN"


def test_cloud_reset_duplicate_missing_identity_or_time_is_unknown():
    for change in (lambda x: x.update(stats_reset="2026-10-16T15:00:00Z"),
                   lambda x: x.update(database_oid="999"),
                   lambda x: x.update(stats_reset=None),
                   lambda x: x["tables"].append(deepcopy(x["tables"][0])),
                   lambda x: x.update(captured_at="2026-10-16T13:00:00+08:00"),
                   lambda x: x.update(transaction_read_only="off")):
        after = cloud(when="16:35")
        change(after)
        assert compare_cloud_captures(cloud(), after)["state"] == "UNKNOWN"


def test_one_complete_verified_day_is_not_two_day_acceptance():
    report = session()
    assert report["state"] == "PASS"
    assert report["consumer_identity"]["state"] == "NOT_RUN"
    assert summarize_stability([report])["state"] == "PARTIAL"
    assert summarize_stability([report, report])["state"] == "PARTIAL"


def test_two_complete_distinct_trading_days_pass_only_operational_scope():
    report = summarize_stability([session(), session("2026-10-19")])
    assert report["state"] == "PASS"
    assert report["verified_trade_days"] == ["2026-10-16", "2026-10-19"]
    assert report["consumer_identity"]["state"] == "NOT_RUN"
    assert report["actionable"] is False


def test_short_window_or_unverified_day_cannot_pass():
    assert session(cloud_before=cloud(when="15:00"))["state"] == "PARTIAL"
    assert session(runtime_after=runtime(when="15:00"))["state"] == "PARTIAL"
    assert session("2026-10-17")["state"] == "UNKNOWN"
    class Unverified(Calendar):
        def decision(self, day):
            return SimpleNamespace(verified=False, is_trade_day=True, source="weekday")
    assert session(calendar=Unverified())["state"] == "UNKNOWN"


def test_missing_missed_late_unproven_or_mixed_identity_delivery_blocks_pass():
    cases = []
    missing = jobs(); missing["slots"].pop(); cases.append(missing)
    for changes in ({"status": "SUPERSEDED"}, {"status": "MISSED"},
                    {"code_sha": "e" * 40}, {"config_hash": "f" * 64},
                    {"receipt": None}):
        candidate = jobs()
        candidate["attempts"][0].update(changes)
        cases.append(candidate)
    late = jobs()
    _receipt_at(_slot_attempt(late, "11:40"), "2026-10-16T11:50:00.000001+08:00")
    cases.append(late)
    uncovered = jobs()
    next(job for job in uncovered["jobs"] if job["job_name"] in FULL_STAGES)["details"]["coverage_complete"] = False
    cases.append(uncovered)
    for candidate in cases:
        assert session(ledger_summary=candidate)["state"] != "PASS"


def test_cloud_writes_restart_or_config_drift_fails_session():
    after = cloud(when="16:35")
    after["tables"][0]["n_tup_ins"] += 1
    assert session(cloud_after=after)["state"] == "FAIL"
    running = runtime(when="16:35")
    running["services"][0]["restart_count"] = 1
    assert session(runtime_after=running)["state"] == "FAIL"
    running = runtime(when="16:35")
    running["services"][0]["scheduler_enabled"] = True
    assert session(runtime_after=running)["state"] == "FAIL"


def test_persisted_report_is_bounded_to_sanitized_results(tmp_path):
    report = session()
    record_stability(tmp_path, report)
    summary = summarize_stability(tmp_path)
    assert summary["state"] == "PARTIAL"
    assert len(list((tmp_path / "receipts" / "stability").glob("*.json"))) == 1


def test_failed_day_cannot_be_overwritten_by_later_pass(tmp_path):
    report = session()
    report["state"] = "FAIL"
    record_stability(tmp_path, report)
    with pytest.raises(ValueError, match="failed session retained"):
        record_stability(tmp_path, session())
    assert summarize_stability(tmp_path)["state"] == "FAIL"


def test_source_change_across_days_does_not_form_two_day_pass():
    first, second = session(), session("2026-10-19")
    second["identity"]["source_sha"] = "f" * 40
    assert summarize_stability([first, second])["state"] == "PARTIAL"


def test_runtime_restart_boundary_is_unknown_and_non_auth_proof_stays_unrun():
    after = runtime(when="16:35")
    after["services"][0]["started_at"] = "2026-10-16T07:00:00Z"
    assert session(runtime_after=after)["checks"]["runtime"]["state"] == "UNKNOWN"


def test_future_captures_running_jobs_and_deletions_do_not_pass():
    assert session(as_of=datetime(2026, 10, 16, 6, tzinfo=timezone.utc))["state"] == "FAIL"
    running = jobs()
    next(job for job in running["jobs"] if job["job_name"] in FULL_STAGES)["status"] = "RUNNING"
    assert session(ledger_summary=running)["state"] == "FAIL"
    after = cloud(when="16:35")
    after["tables"][0]["exact_count"] -= 1
    assert compare_cloud_captures(cloud(), after)["state"] == "FAIL"


def test_upload_retry_is_retained_but_not_collector_coverage():
    ledger = jobs()
    attempt_id = next(row["attempt_id"] for row in ledger["attempts"] if row["slot_id"].endswith("14:30"))
    ledger["jobs"] = [row for row in ledger["jobs"] if not (
        row["attempt_id"] == attempt_id and row["job_name"].startswith("upload_"))]
    ledger["jobs"].extend([
        {"attempt_id": attempt_id, "job_name": "upload_1", "required": True,
         "status": "failed", "details": {}},
        {"attempt_id": attempt_id, "job_name": "upload_2", "required": True,
         "status": "succeeded", "details": {}},
    ])
    result = session(ledger_summary=ledger)
    assert result["state"] == "PASS"
    assert result["checks"]["delivery"]["slots"][3]["failed_jobs"] == 1  # 14:30 (11:40 is index 0)
    del next(job for job in ledger["jobs"] if job["job_name"] in FULL_STAGES)["details"]["coverage_complete"]
    assert session(ledger_summary=ledger)["checks"]["delivery"]["state"] == "UNKNOWN"


def test_real_ledger_summary_contract_is_consumed(tmp_path):
    ledger = populate_ledger(tmp_path)
    report = session(ledger_summary=ledger.summary("2026-10-16"),
                     expected_scope_hash=SCOPE)
    assert report["state"] == "PASS"
    closed = report["checks"]["delivery"]["slots"][-1]
    assert closed["coverage_complete"] is False
    assert closed["research_coverage_accepted"] is True
    assert closed["input_qualification"] == "closed_non_realtime_research"


def test_closed_research_exception_is_only_for_explicit_partial_quote_proof():
    for changes in ({"job_name": "refresh_bars"}, {"status": "succeeded"},
                    {"details": {"coverage_complete": False}},
                    {"details": {"accepted_closed_session": True}}):
        ledger = jobs()
        quote = next(row for row in ledger["jobs"] if row["job_name"] == "refresh_quotes")
        quote.update(status="partial", details={"coverage_complete": False,
                                                "accepted_closed_session": True})
        quote.update(changes)
        assert session(ledger_summary=ledger)["state"] != "PASS"


def test_quote_only_is_not_a_complete_delivered_pipeline():
    ledger = jobs()
    ledger["jobs"] = [job for job in ledger["jobs"] if job["job_name"] == "refresh_quotes"]
    assert session(ledger_summary=ledger)["state"] != "PASS"


def test_missing_execution_context_cannot_pass():
    ledger = jobs()
    ledger["jobs"] = [job for job in ledger["jobs"] if job["job_name"] != "execution_contract"]
    assert session(ledger_summary=ledger)["state"] != "PASS"


def test_receipt_does_not_substitute_for_successful_upload_job():
    ledger = jobs()
    ledger["jobs"] = [job for job in ledger["jobs"] if not job["job_name"].startswith("upload")]
    assert session(ledger_summary=ledger)["state"] != "PASS"


@pytest.mark.parametrize("missing", ["refresh_signals", "refresh_decision_board", "refresh_bars", "refresh_forecasts"])
def test_missing_required_stage_blocks_full_delivery(missing):
    ledger = jobs()
    ledger["jobs"] = [job for job in ledger["jobs"] if job["job_name"] != missing]
    assert session(ledger_summary=ledger)["state"] != "PASS"


@pytest.mark.parametrize("change", ["absent", "duplicate_within_attempt", "reused_from_other_slot"])
def test_task_run_identity_is_required_unique_and_not_reused(change):
    ledger = jobs()
    stages = [job for job in ledger["jobs"] if job["job_name"] in FULL_STAGES]
    if change == "absent":
        stages[0].pop("run_id")
    elif change == "duplicate_within_attempt":
        stages[1]["run_id"] = stages[0]["run_id"]
    else:
        later = next(job for job in stages if job["attempt_id"] != stages[0]["attempt_id"])
        later["run_id"] = stages[0]["run_id"]
    assert session(ledger_summary=ledger)["state"] != "PASS"


def _rebind(attempt):
    """Adversarial in-memory rewrite also recomputes hashes; context must agree."""
    attempt["bundle_id"] = digest(attempt["manifest"])
    attempt["receipt"].update(bundle_id=attempt["bundle_id"], manifest_hash=attempt["bundle_id"],
                              sequence=attempt["manifest"]["sequence"])
    attempt["sequence"] = attempt["manifest"]["sequence"]


@pytest.mark.parametrize("change", ["missing_manifest", "manifest_tamper", "context_hash", "lineage_hash",
                                   "scope_tamper", "extra_lineage", "missing_context_hash", "backdated", "sequence_reuse"])
def test_manifest_context_scope_receipt_and_order_must_all_agree(change):
    ledger = jobs()
    attempt = ledger["attempts"][2]  # 14:20 (11:40 is index 0)
    context = next(job for job in ledger["jobs"] if job["attempt_id"] == attempt["attempt_id"]
                   and job["job_name"] == "execution_contract")
    if change == "missing_manifest":
        attempt.pop("manifest")
    elif change == "manifest_tamper":
        attempt["manifest"]["sequence"] += 123
    elif change == "context_hash":
        context["details"]["execution_hash"] = "f" * 64
    elif change == "missing_context_hash":
        context["details"].pop("quote_batch_hash")
    else:
        if change == "lineage_hash":
            attempt["manifest"]["execution_lineage"]["execution_hash"] = "f" * 64
        elif change == "scope_tamper":
            attempt["manifest"]["universe"] = ["512480.SH"]
        elif change == "extra_lineage":
            attempt["manifest"]["execution_lineage"]["extra"] = "unsupported"
        elif change == "backdated":
            attempt["manifest"]["generated_at"] = "2026-10-16T13:55:10+08:00"
        elif change == "sequence_reuse":
            attempt["manifest"]["sequence"] = ledger["attempts"][0]["sequence"]
        _rebind(attempt)
    assert session(ledger_summary=ledger)["state"] != "PASS"


def test_non_approved_manifest_scope_marks_the_slot_scope_mismatch():
    ledger = jobs()
    attempt = ledger["attempts"][2]  # 14:20
    attempt["manifest"]["universe"] = UNIVERSE[:-1]  # 33 codes, still internally coherent
    _rebind(attempt)
    row = _slot_result(ledger, "14:20")
    assert row["state"] == "FAIL" and row["reason"] == "scope_mismatch"
    assert row["scope_approved"] is False
    assert row["rejected_attempts"][0]["reason"] == "scope_mismatch"


def test_actual_full_fallback_needs_full_stages_and_cannot_claim_fast():
    ledger = jobs()
    attempt = ledger["attempts"][2]  # 14:20 normally fast.
    context = next(job for job in ledger["jobs"] if job["attempt_id"] == attempt["attempt_id"]
                   and job["job_name"] == "execution_contract")
    for name in sorted(FULL_STAGES - FAST_STAGES):
        ledger["jobs"].append({"attempt_id": attempt["attempt_id"], "job_name": name,
            "run_id": f"fallback_{name}", "status": "succeeded", "required": True,
            "details": {"coverage_complete": True}})
    assert session(ledger_summary=ledger)["state"] == "FAIL"  # Six actual stages labeled fast.
    context["details"]["execution_mode"] = "full"
    attempt["manifest"]["execution_lineage"]["mode"] = "full"
    _rebind(attempt)
    assert session(ledger_summary=ledger)["state"] == "PASS"
    first = ledger["attempts"][1]  # 13:55 must never be marked fast.
    context = next(job for job in ledger["jobs"] if job["attempt_id"] == first["attempt_id"]
                   and job["job_name"] == "execution_contract")
    context["details"]["execution_mode"] = "fast"
    first["manifest"]["execution_lineage"]["mode"] = "fast"
    _rebind(first)
    assert session(ledger_summary=ledger)["state"] == "FAIL"


def test_unknown_scope_duplicate_stage_and_legacy_acceptance_cannot_pass():
    assert session(expected_scope_hash=None)["state"] == "UNKNOWN"
    ledger = jobs()
    ledger["jobs"].append(deepcopy(ledger["jobs"][0]))
    assert session(ledger_summary=ledger)["state"] == "FAIL"
    legacy = session()
    legacy["report_version"] = "local-stability-v1"
    assert summarize_stability([legacy, legacy])["state"] == "PARTIAL"


def test_real_dispatch_execution_identity_closes_the_stability_contract(tmp_path):
    """Use the deployed dispatcher protocol, including execution=, end to end."""
    from app.workspace.local_dispatch import dispatch_once
    from app.workspace.local_execution import execution_identity
    from app.workspace.local_job_ledger import LocalJobLedger
    from app.workspace.local_stability import SHANGHAI
    from app.workspace.local_atomic import write_json_atomic

    database = tmp_path / "research.sqlite3"
    database.touch()
    execution = execution_identity(b'{"universe":["510300.SH"]}', database=database,
        profile="live", provider="public_composite", private_research=True,
        closed_session_research=True, sync_url="https://etf.joviluma.com/api/shadow/sync")
    identity = {"code_sha": SHA, "config_hash": CONFIG, "scope_hash": SCOPE}
    for sequence, slot in enumerate(SLOTS, 1):
        planned = datetime.fromisoformat(f"2026-10-16T{slot}:00").replace(tzinfo=SHANGHAI)
        clock = [planned]
        def run_job(mode, **hooks):
            hooks["on_diagnostic"]("base_validation", status="succeeded", duration_seconds=0.25)
            names = FULL_STAGES if mode == "full" else FAST_STAGES
            for stage in sorted(names):
                run_id = f"dispatch_{sequence}_{stage}"
                hooks["on_task"](stage, None, run_id)
                clock[0] += timedelta(seconds=1)
                hooks["on_task"](stage, {"status": "succeeded", "run_id": run_id,
                                        "coverage_complete": True}, run_id)
            lineage = {"contract_version": EXECUTION_LINEAGE_VERSION, "mode": mode,
                       **execution, "base_input_hash": digest({"fixture_base": slot}),
                       "quote_batch_hash": digest({"fixture_quotes": slot})}
            manifest = {"contract_version": "local-display-v2", "sequence": sequence,
                "code_sha": SHA, "config_hash": CONFIG, "universe": UNIVERSE,
                "generated_at": clock[0].isoformat(),
                "expires_at": (planned + timedelta(hours=2)).isoformat(), "execution_lineage": lineage}
            bundle = {"manifest": manifest}
            path = tmp_path / "outbox" / f"bundle_{sequence}.json"
            hooks["on_export_intent"](bundle, path)
            write_json_atomic(path, bundle)
            hooks["on_export"](bundle, path)
            clock[0] = planned + timedelta(seconds=50)
            receipt = {"status": "accepted", "sequence": sequence, "bundle_id": digest(manifest),
                       "manifest_hash": digest(manifest), "received_at": clock[0].isoformat()}
            hooks["on_receipt"](manifest, receipt)
            return 0
        assert dispatch_once(tmp_path, identity, calendar=Calendar(), run_job=run_job,
                             replay=None, execution=execution, now=lambda: clock[0]) == 0
    summary = LocalJobLedger(tmp_path).summary("2026-10-16")
    assert sum(job["job_name"] == "execution_identity" for job in summary["jobs"]) == len(SLOTS)
    assert len(summary["diagnostics"]) == len(SLOTS)
    assert session(ledger_summary=summary)["state"] == "PASS"


@pytest.mark.parametrize("change", ["missing", "duplicate", "failed", "required", "missing_hash", "invalid_hash",
                                   "execution_hash", "config_file_hash", "rewritten_lineage"])
def test_execution_identity_must_be_unique_successful_and_bind_both_hashes(change):
    ledger = jobs()
    identity = next(job for job in ledger["jobs"] if job["job_name"] == "execution_identity")
    if change == "missing":
        ledger["jobs"].remove(identity)
    elif change == "duplicate":
        ledger["jobs"].append(deepcopy(identity))
    elif change == "failed":
        identity["status"] = "failed"
    elif change == "required":
        identity["required"] = True
    elif change == "missing_hash":
        identity["details"].pop("config_file_hash")
    elif change == "invalid_hash":
        identity["details"]["execution_hash"] = "not-a-hash"
    elif change == "rewritten_lineage":
        attempt = next(row for row in ledger["attempts"] if row["attempt_id"] == identity["attempt_id"])
        context = next(job for job in ledger["jobs"] if job["job_name"] == "execution_contract"
                       and job["attempt_id"] == identity["attempt_id"])
        context["details"]["execution_hash"] = "f" * 64
        attempt["manifest"]["execution_lineage"]["execution_hash"] = "f" * 64
        _rebind(attempt)
    else:
        identity["details"][change] = "f" * 64
    assert session(ledger_summary=ledger)["state"] != "PASS"


def test_evening_settlement_slots_have_full_deadlines():
    from app.workspace import local_stability as ls
    assert ls.DEFAULT_DEADLINES["16:40"] == 600
    assert ls.DEFAULT_DEADLINES["17:40"] == 600
    assert {"16:40", "17:40"} <= ls.FULL_SLOTS
    assert {"16:40", "17:40"} <= set(ls.SLOTS)


def test_diagnostic_phases_are_visible_but_never_change_delivery_state():
    report = session()
    row = next(item for item in report["checks"]["delivery"]["slots"]
               if item["slot_id"].endswith("14:30"))
    assert row["state"] == "PASS"
    assert [item["phase"] for item in row["diagnostic_phases"]] == [
        "base_validation", "projection_export", "upload_auth"]
    phases = {item["phase"]: item for item in row["diagnostic_phases"]}
    assert phases["base_validation"]["duration_seconds"] == 1.25
    assert phases["projection_export"]["observations"] == 1
    # A recovered failure stays visible as first-failure evidence.
    assert phases["upload_auth"]["status"] == "failed"
    assert phases["upload_auth"]["error_type"] == "ValueError"
    assert report["state"] == "PASS"


def test_foreign_or_malformed_diagnostic_rows_are_ignored():
    ledger = jobs()
    attempt_id = next(row["attempt_id"] for row in ledger["attempts"]
                      if row["slot_id"].endswith("14:30"))
    ledger["diagnostics"].extend([
        {"attempt_id": attempt_id, "phase": "unknown_phase", "status": "succeeded",
         "details": {"duration_seconds": 1.0, "observations": 1}},
        {"attempt_id": attempt_id, "phase": "projection_export", "status": "succeeded",
         "details": {"duration_seconds": -1.0, "observations": 1}},
        {"attempt_id": attempt_id, "phase": "bundle_write", "status": "succeeded",
         "details": {"duration_seconds": float("nan"), "observations": 1}},
        {"attempt_id": attempt_id, "phase": "transport_receipt", "status": "unknown",
         "details": {"duration_seconds": 1.0, "observations": 1}},
    ])
    report = session(ledger_summary=ledger)
    row = next(item for item in report["checks"]["delivery"]["slots"]
               if item["slot_id"].endswith("14:30"))
    phases = {item["phase"]: item for item in row["diagnostic_phases"]}
    assert "unknown_phase" not in phases
    assert "bundle_write" not in phases
    assert "transport_receipt" not in phases
    assert phases["projection_export"]["duration_seconds"] == 2.5  # valid fixture row retained
    assert report["state"] == "PASS"


def test_runtime_source_can_differ_from_producer_while_each_remains_checked():
    site = "d" * 40
    before, after = runtime(), runtime(when="17:50")
    before["source_sha"] = after["source_sha"] = site
    result = session(runtime_before=before, runtime_after=after, expected_runtime_source_sha=site)
    assert result["state"] == "PASS"
    assert result["identity"]["source_sha"] == SHA
    assert result["identity"]["runtime_source_sha"] == site
    assert session(runtime_before=before, runtime_after=after, expected_runtime_source_sha="e" * 40)["state"] != "PASS"


def test_explicit_daily_observation_end_cannot_precede_settlement_deadline():
    early = datetime(2026, 10, 16, 16, 35, tzinfo=ZoneInfo("Asia/Shanghai"))
    with pytest.raises(ValueError, match="settlement deadline"):
        session(expected_observation_end=early)


# ---------------------------------------------- expected intraday skip -----


def populate_ledger_with_skips(root, day="2026-10-16", skip_slots=("15:15", "16:10", "16:40"),
                               partial_settlement_slot=None, receipt_seconds=50):
    """Nine real deliveries plus clean first-attempt intraday skips."""
    from app.workspace.local_job_ledger import LocalJobLedger
    from app.workspace.local_stability import SHANGHAI
    ledger = LocalJobLedger(root)
    identity = {"code_sha": SHA, "config_hash": CONFIG, "scope_hash": SCOPE}
    for sequence, slot in enumerate(SLOTS, 1):
        planned = datetime.fromisoformat(f"{day}T{slot}:00").replace(tzinfo=SHANGHAI)
        due = ledger.plan_due(planned, verified_trading=True, identity=identity, slots=SLOTS)
        attempt = ledger.claim(due["slot_id"], planned, identity=identity, lock_held=True)
        if slot in skip_slots:
            ledger.record_job(attempt["attempt_id"], "refresh_bars", status="partial",
                now=planned + timedelta(seconds=20), run_id=f"run_skip_{sequence}",
                details={"coverage_complete": False, "requested": len(UNIVERSE),
                         "completed": 20, "response_target_completed": 20,
                         "stored_qualified_target_completed": 20, "failed_count": 0,
                         "target_trade_date": day})
            ledger.mark_expected_skip(attempt["attempt_id"], now=planned + timedelta(seconds=25),
                                      universe_size=len(UNIVERSE))
            continue
        execution = {"execution_hash": digest({"fixture_execution": day}),
                     "config_file_hash": digest({"fixture_config": day})}
        ledger.record_job(attempt["attempt_id"], "execution_identity", status="succeeded",
                          required=False, now=planned, details=execution)
        mode = "full" if slot in FULL_SLOTS else "fast"
        stage_names = FULL_STAGES if mode == "full" else FAST_STAGES
        coverage = None
        for stage in sorted(stage_names):
            if stage == "refresh_bars" and slot == partial_settlement_slot:
                coverage = {"slot_id": f"{day} {slot}", "target_trade_date": day,
                            "requested": len(UNIVERSE), "completed": 20,
                            "response_target_completed": 20,
                            "stored_qualified_target_completed": len(UNIVERSE),
                            "coverage_complete": False,
                            "accepted_basis": "stored_qualified_complete"}
                ledger.record_job(attempt["attempt_id"], stage, status="partial",
                    now=planned + timedelta(seconds=20), required=True,
                    run_id=f"run_{sequence}_{stage}",
                    details={key: value for key, value in coverage.items() if key != "slot_id"}
                            | {"failed_count": 0, "accepted_partial_settlement": True})
                continue
            closed = slot in {"16:10", "16:40", "17:40"} and stage == "refresh_quotes"
            ledger.record_job(attempt["attempt_id"], stage, status="partial" if closed else "succeeded",
                now=planned + timedelta(seconds=20), required=True,
                run_id=f"run_{sequence}_{stage}",
                details={"coverage_complete": not closed, "accepted_closed_session": closed})
        lineage = {"contract_version": EXECUTION_LINEAGE_VERSION, "mode": mode,
                   **execution,
                   "base_input_hash": digest({"fixture_base": slot}),
                   "quote_batch_hash": digest({"fixture_quotes": slot})}
        ledger.record_job(attempt["attempt_id"], "execution_contract", status="succeeded",
            now=planned + timedelta(seconds=30), required=False,
            details={"execution_mode": mode, **{key: value for key, value in lineage.items()
                                                if key not in {"contract_version", "mode"}}})
        manifest = {"contract_version": "local-display-v2", "sequence": sequence,
                    "code_sha": SHA, "config_hash": CONFIG, "universe": UNIVERSE,
                    "generated_at": (planned + timedelta(seconds=25)).isoformat(),
                    "expires_at": (planned + timedelta(hours=2)).isoformat(),
                    "execution_lineage": lineage}
        if coverage is not None:
            manifest["settlement_coverage"] = coverage
        ledger.mark_export_intent(attempt["attempt_id"], manifest=manifest,
            bundle_file=f"bundle_{sequence}.json", now=planned + timedelta(seconds=30))
        ledger.mark_export(attempt["attempt_id"], manifest=manifest,
            bundle_file=f"bundle_{sequence}.json", now=planned + timedelta(seconds=35))
        ledger.record_job(attempt["attempt_id"], "upload_1", status="running",
                          now=planned + timedelta(seconds=40))
        offset = receipt_seconds if slot == partial_settlement_slot else 50
        receipt = {"bundle_id": digest(manifest), "manifest_hash": digest(manifest),
                   "sequence": sequence, "status": "accepted",
                   "received_at": (planned + timedelta(seconds=offset)).isoformat()}
        ledger.mark_delivered(attempt["attempt_id"], manifest=manifest, receipt=receipt,
                              now=planned + timedelta(seconds=offset))
    return ledger


def _skip_summary(tmp_path, **kwargs):
    return populate_ledger_with_skips(tmp_path, **kwargs).summary("2026-10-16")


def test_three_intraday_skips_satisfy_schedule_but_not_delivery(tmp_path):
    report = session(ledger_summary=_skip_summary(tmp_path))
    delivery = report["checks"]["delivery"]
    assert report["state"] == "PASS"
    assert delivery["state"] == "PASS"
    assert delivery["schedule_12_of_12"] is True
    assert delivery["delivery_12_of_12"] is False
    assert delivery["delivered_slots"] == 9
    assert delivery["expected_skipped_slots"] == [
        "2026-10-16 15:15", "2026-10-16 16:10", "2026-10-16 16:40"]
    by_slot = {row["slot_id"]: row for row in delivery["slots"]}
    assert by_slot["2026-10-16 15:15"]["state"] == "EXPECTED_SKIPPED"
    assert by_slot["2026-10-16 15:15"]["requested"] == len(UNIVERSE)


def test_all_delivered_session_keeps_both_strict_flags():
    delivery = session()["checks"]["delivery"]
    assert delivery["schedule_12_of_12"] is True and delivery["delivery_12_of_12"] is True
    assert delivery["expected_skipped_slots"] == []


def test_expected_skip_outside_the_three_intraday_slots_fails(tmp_path):
    summary = _skip_summary(tmp_path)
    attempt = _slot_attempt(summary, "14:50")
    attempt.update(status="EXPECTED_SKIPPED", reason="upstream_daily_incomplete",
                   bundle_file=None, sequence=None, bundle_id=None, receipt=None, manifest=None)
    next(row for row in summary["slots"] if row["slot_id"] == "2026-10-16 14:50")["status"] = "EXPECTED_SKIPPED"
    delivery = session(ledger_summary=summary)["checks"]["delivery"]
    by_slot = {row["slot_id"]: row for row in delivery["slots"]}
    assert by_slot["2026-10-16 14:50"]["state"] == "FAIL"
    assert delivery["schedule_12_of_12"] is False and delivery["delivery_12_of_12"] is False
    assert session(ledger_summary=summary)["state"] == "FAIL"


def test_expected_skip_with_bundle_evidence_is_rejected(tmp_path):
    summary = _skip_summary(tmp_path)
    _slot_attempt(summary, "15:15")["bundle_file"] = "bundle_9.json"
    delivery = session(ledger_summary=summary)["checks"]["delivery"]
    by_slot = {row["slot_id"]: row for row in delivery["slots"]}
    assert by_slot["2026-10-16 15:15"]["state"] == "FAIL"
    assert by_slot["2026-10-16 15:15"]["reason"] == "expected_skip_attempt_evidence_invalid"


def test_expected_skip_with_incomplete_bars_facts_is_rejected(tmp_path):
    summary = _skip_summary(tmp_path)
    attempt_id = _slot_attempt(summary, "15:15")["attempt_id"]
    bars = next(job for job in summary["jobs"]
                if job["attempt_id"] == attempt_id and job["job_name"] == "refresh_bars")
    bars["details"] = {**bars["details"], "completed": len(UNIVERSE)}
    delivery = session(ledger_summary=summary)["checks"]["delivery"]
    by_slot = {row["slot_id"]: row for row in delivery["slots"]}
    assert by_slot["2026-10-16 15:15"]["state"] == "FAIL"
    assert by_slot["2026-10-16 15:15"]["reason"] == "expected_skip_bars_facts_invalid"


def test_expected_skip_hiding_a_required_job_is_rejected(tmp_path):
    summary = _skip_summary(tmp_path)
    attempt_id = _slot_attempt(summary, "15:15")["attempt_id"]
    summary["jobs"].append({"attempt_id": attempt_id, "job_name": "refresh_quotes",
                            "status": "succeeded", "required": True, "details": {}, "run_id": "run_q"})
    delivery = session(ledger_summary=summary)["checks"]["delivery"]
    by_slot = {row["slot_id"]: row for row in delivery["slots"]}
    assert by_slot["2026-10-16 15:15"]["state"] == "FAIL"
    assert by_slot["2026-10-16 15:15"]["reason"] == "expected_skip_hides_required_job"


# --------------------------------------- partial settlement acceptance -----


def _partial_summary(tmp_path, **kwargs):
    kwargs.setdefault("skip_slots", ())
    kwargs.setdefault("partial_settlement_slot", "17:40")
    return populate_ledger_with_skips(tmp_path, **kwargs).summary("2026-10-16")


def test_partial_settlement_bars_make_1740_a_real_delivery(tmp_path):
    report = session(ledger_summary=_partial_summary(tmp_path))
    delivery = report["checks"]["delivery"]
    assert report["state"] == "PASS"
    assert delivery["schedule_12_of_12"] is True
    assert delivery["delivery_12_of_12"] is True
    assert delivery["delivered_slots"] == 12 and delivery["expected_skipped_slots"] == []
    row = {item["slot_id"]: item for item in delivery["slots"]}["2026-10-16 17:40"]
    assert row["state"] == "PASS"
    assert row["input_qualification"] == "partial_settlement_research"
    assert row["partial_settlement_bars_jobs"] == 1
    assert row["latency_seconds"] == 50


@pytest.mark.parametrize("seconds,state", [(599.999, "PASS"), (600.0, "FAIL")])
def test_partial_settlement_delivery_uses_strict_1750_deadline(tmp_path, seconds, state):
    delivery = session(ledger_summary=_partial_summary(tmp_path, receipt_seconds=seconds))["checks"]["delivery"]
    row = {item["slot_id"]: item for item in delivery["slots"]}["2026-10-16 17:40"]
    assert row["state"] == state
    if state == "FAIL":
        assert row["reason"] == "receipt_deadline_exceeded"
        assert delivery["schedule_12_of_12"] is False
    else:
        assert delivery["schedule_12_of_12"] is True


@pytest.mark.parametrize(("field", "invalid", "where"), [
    ("response_target_completed", None, "both"),
    ("response_target_completed", True, "both"),
    ("response_target_completed", -1, "both"),
    ("response_target_completed", len(UNIVERSE) + 1, "both"),
    ("response_target_completed", 20.0, "job"),
    ("stored_qualified_target_completed", float(len(UNIVERSE)), "both"),
    ("stored_qualified_target_completed", float(len(UNIVERSE)), "manifest"),
    ("requested", float(len(UNIVERSE)), "job"),
    ("completed", 20.0, "job"),
    ("failed_count", False, "job"),
])
def test_partial_settlement_rejects_invalid_counts(tmp_path, field, invalid, where):
    summary = _partial_summary(tmp_path)
    attempt = _slot_attempt(summary, "17:40")
    bars = next(job for job in summary["jobs"]
                if job["attempt_id"] == attempt["attempt_id"] and job["job_name"] == "refresh_bars")
    for side, facts in [("job", bars["details"]), ("manifest", attempt["manifest"]["settlement_coverage"])]:
        if where in ("both", side):
            if invalid is None:
                facts.pop(field)
            else:
                facts[field] = invalid
    attempt["bundle_id"] = digest(attempt["manifest"])
    attempt["receipt"].update(bundle_id=attempt["bundle_id"], manifest_hash=attempt["bundle_id"])
    delivery = session(ledger_summary=summary)["checks"]["delivery"]
    row = next(item for item in delivery["slots"] if item["slot_id"] == "2026-10-16 17:40")
    assert row["state"] == "FAIL" and row["reason"] == "research_coverage_incomplete"
    assert delivery["delivery_12_of_12"] is False


def test_manifest_coverage_must_equal_recorded_bars_facts(tmp_path):
    summary = _partial_summary(tmp_path)
    attempt = _slot_attempt(summary, "17:40")
    attempt["manifest"]["settlement_coverage"]["completed"] = 19
    attempt["bundle_id"] = digest(attempt["manifest"])
    attempt["receipt"].update(bundle_id=attempt["bundle_id"], manifest_hash=attempt["bundle_id"])
    report = session(ledger_summary=summary)
    delivery = report["checks"]["delivery"]
    row = {item["slot_id"]: item for item in delivery["slots"]}["2026-10-16 17:40"]
    assert row["state"] == "FAIL"
    assert row["reason"] == "research_coverage_incomplete"
    assert delivery["delivery_12_of_12"] is False
    assert report["state"] == "FAIL"


def test_partial_settlement_bars_are_not_accepted_at_intraday_slots(tmp_path):
    delivery = session(ledger_summary=_partial_summary(
        tmp_path, partial_settlement_slot="16:40"))["checks"]["delivery"]
    row = {item["slot_id"]: item for item in delivery["slots"]}["2026-10-16 16:40"]
    assert row["state"] == "FAIL"
    assert row["reason"] == "research_coverage_incomplete"
    assert delivery["schedule_12_of_12"] is False


@pytest.mark.parametrize("side", ["before", "after"])
def test_runtime_failure_keeps_original_verdict_and_identifies_endpoint(side):
    sample = runtime(when="13:45" if side == "before" else "16:35")
    sample["services"][0].update(oom_killed=True, restart_count=4)
    sample["services"][2]["health"] = "hidden-value"
    result = session(**{"runtime_" + side: sample})["checks"]["runtime"]
    assert result["state"] == "FAIL"
    assert result["reason"] == "unhealthy_or_changed_runtime"
    assert result["endpoint"] == side
    assert result["runtime_failures"] == {"api": ["restart_count", "oom_killed"], "scheduler": ["health"]}
    assert "hidden-value" not in str(result)


@pytest.mark.parametrize("broken", ["missing", "time"])
def test_first_unhealthy_service_still_fails_before_incomplete_later_service(broken):
    sample = runtime(when="13:45")
    sample["services"][0]["oom_killed"] = True
    if broken == "missing":
        del sample["services"][1]["state"]
    else:
        sample["services"][1]["started_at"] = "bad"
    result = session(runtime_before=sample)["checks"]["runtime"]
    assert result["state"] == "FAIL"
    assert result["runtime_failures"] == {"api": ["oom_killed"]}
