"""Approved 34-code display scope gates: producer, receiver and readback."""
from __future__ import annotations

import importlib.util
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.workspace import display_scope
from app.workspace.local_display_contract import CONTRACT_VERSION, compute_parts_hashes
from app.workspace.local_display_read import LocalDisplayStore
from app.workspace.shadow_bundle import canonical, digest
from app.workspace.shadow_api import _publish_decoded

ROOT = Path(__file__).resolve().parents[2]
APPROVED = [
    "510300.SH", "512480.SH", "159995.SZ", "512760.SH", "515050.SH", "159819.SZ",
    "562500.SH", "159869.SZ", "515790.SH", "159870.SZ", "516160.SH", "159865.SZ",
    "512010.SH", "159928.SZ", "512690.SH", "159828.SZ", "512170.SH", "512880.SH",
    "512800.SH", "512200.SH", "512400.SH", "515220.SH", "516780.SH", "510880.SH",
    "512950.SH", "515080.SH", "518880.SH", "159934.SZ", "159920.SZ", "513050.SH",
    "513100.SH", "159915.SZ", "588000.SH", "510500.SH",
]
OUTSIDE = "588200.SH"
CODE_SHA = "a" * 40
CONFIG_HASH = "c" * 64


def load_cli():
    spec = importlib.util.spec_from_file_location("scope_gate_cli", ROOT / "scripts" / "run_local_compute.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_scope_script():
    spec = importlib.util.spec_from_file_location("scope_readback", ROOT / "scripts" / "check_display_scope.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_bundle(sequence, universe, *, now=None, generated_offset=-5):
    now = now or datetime.now(timezone.utc)
    codes = list(universe)
    parts = {
        "overview": {"rows": [{"ts_code": code, "actionable": False} for code in codes]},
        "details": {code: {"instrument": {"ts_code": code}, "actionable": False} for code in codes},
        "charts": {code: {"ts_code": code, "bars": [], "actionable": False} for code in codes},
        "sectors": {"sectors": []},
    }
    manifest = {
        "contract_version": CONTRACT_VERSION, "code_sha": CODE_SHA, "config_hash": CONFIG_HASH,
        "sequence": sequence, "generated_at": (now + timedelta(seconds=generated_offset)).isoformat(),
        "expires_at": (now + timedelta(hours=2)).isoformat(), "actionable": False,
        "data_origin": "local_research", "universe": codes, "parts_hashes": compute_parts_hashes(parts),
    }
    return {"manifest": manifest, "parts": parts}


def receiver_settings(tmp_path):
    return SimpleNamespace(
        local_display_v2_store_root=str(tmp_path / "v2"), local_display_v2_max_bytes=100_000_000,
        shadow_sync_code_sha=CODE_SHA, shadow_sync_config_hash=CONFIG_HASH, shadow_sync_max_generations=20,
    )


def cli_args(tmp_path, universe, *, profile="live"):
    marker = ".local-live" if profile == "live" else ".shadow-local"
    (tmp_path / marker).touch()
    database = tmp_path / "research.sqlite3"
    database.touch()
    config = tmp_path / "config" / "live.json"
    config.parent.mkdir(exist_ok=True)
    config.write_text(json.dumps({"universe": universe}), encoding="utf-8")
    return SimpleNamespace(
        root=str(tmp_path), db=str(database), config=str(config), profile=profile,
        provider="public_composite" if profile == "live" else "mock",
        expected_sha="b" * 40 if profile == "live" else None,
        private_research=profile == "live", closed_session_research=False,
        no_upload=True, compute_only=False, skip_trade_day_check=True, board_only=False,
        cadence_mode="full", prepare_base=False,
    )


# --- authoritative source ---------------------------------------------------

def test_approved_source_is_the_frozen_phase_a_34_code_scope():
    approved = display_scope.approved_display_universe()
    assert len(approved) == 34
    assert len(set(approved)) == 34
    assert set(approved) == set(APPROVED)  # pinned to docs/audits/LOCAL_LIVE_ENDPOINT_SCOPE.md section 4
    assert display_scope.APPROVED_SCOPE_PATH == ROOT / "config" / "local_compute.example.json"


@pytest.mark.parametrize("universe", [APPROVED[:33], APPROVED[:-1] + [OUTSIDE], APPROVED + [OUTSIDE], []])
def test_non_approved_sets_are_rejected(universe):
    with pytest.raises(display_scope.ApprovedScopeMismatch) as exc:
        display_scope.assert_approved_display_universe(universe)
    assert exc.value.code == "scope_mismatch"


def test_invalid_source_fails_closed(tmp_path, monkeypatch):
    source = tmp_path / "scope.json"
    source.write_text(json.dumps({"universe": APPROVED[:33]}), encoding="utf-8")
    monkeypatch.setattr(display_scope, "APPROVED_SCOPE_PATH", source)
    with pytest.raises(display_scope.ApprovedScopeSourceError):
        display_scope.approved_display_universe()
    source.unlink()
    with pytest.raises(display_scope.ApprovedScopeSourceError):
        display_scope.approved_display_universe()


# --- G1 producer ------------------------------------------------------------

def test_live_producer_exports_only_the_approved_34(tmp_path, monkeypatch):
    cli = load_cli()
    args = cli_args(tmp_path, APPROVED)
    monkeypatch.setattr(cli, "get_current_git_sha", lambda: "b" * 40)
    monkeypatch.setattr(cli, "compute_local", lambda *a, **k: [{"status": "succeeded"}])
    monkeypatch.setattr(cli, "export_local_v2", lambda *a, **k: {
        "manifest": {"sequence": k["sequence"], "universe": k["universe"]}})
    assert cli.cmd_run(args) == 0
    bundles = list((tmp_path / "outbox").glob("bundle_*.json"))
    assert len(bundles) == 1
    assert not (tmp_path / "outbox" / "last_export_error.json").exists()


@pytest.mark.parametrize("universe", [APPROVED[:33], APPROVED[:-1] + [OUTSIDE], APPROVED + [OUTSIDE]])
def test_live_producer_rejects_non_approved_scope_without_compute_or_export(tmp_path, monkeypatch, universe):
    cli = load_cli()
    args = cli_args(tmp_path, universe)
    monkeypatch.setattr(cli, "get_current_git_sha", lambda: "b" * 40)
    monkeypatch.setattr(cli, "compute_local", lambda *a, **k: pytest.fail("scope gate must run before compute"))
    monkeypatch.setattr(cli, "export_local_v2", lambda *a, **k: pytest.fail("scope gate must run before export"))
    assert cli.cmd_run(args) == 1
    assert not (tmp_path / "outbox" / "bundle_1.json").exists()
    diagnostic = json.loads((tmp_path / "outbox" / "last_export_error.json").read_text(encoding="utf-8"))
    assert diagnostic["status"] == "export_blocked"
    assert diagnostic["reason"] == "scope_mismatch"
    assert diagnostic["expected_count"] == 34 and diagnostic["actual_count"] == len(universe)


def test_live_producer_rejects_empty_universe_before_scope_gate(tmp_path, monkeypatch):
    cli = load_cli()
    args = cli_args(tmp_path, [])
    monkeypatch.setattr(cli, "get_current_git_sha", lambda: "b" * 40)
    with pytest.raises(ValueError, match="universe"):
        cli.cmd_run(args)


def test_producer_rejects_a_manifest_that_differs_from_the_configured_scope(tmp_path, monkeypatch):
    cli = load_cli()
    args = cli_args(tmp_path, APPROVED)
    monkeypatch.setattr(cli, "get_current_git_sha", lambda: "b" * 40)
    monkeypatch.setattr(cli, "compute_local", lambda *a, **k: [{"status": "succeeded"}])
    monkeypatch.setattr(cli, "export_local_v2", lambda *a, **k: {
        "manifest": {"sequence": k["sequence"], "universe": APPROVED[:33]}})
    assert cli.cmd_run(args) == 1
    assert not list((tmp_path / "outbox").glob("bundle_*.json"))
    diagnostic = json.loads((tmp_path / "outbox" / "last_export_error.json").read_text(encoding="utf-8"))
    assert diagnostic["reason"] == "scope_mismatch" and diagnostic["actual_count"] == 33


def test_mock_profile_keeps_the_existing_non_production_behavior(tmp_path, monkeypatch):
    cli = load_cli()
    args = cli_args(tmp_path, ["510300.SH", "512480.SH"], profile="mock")
    monkeypatch.setattr(cli, "get_current_git_sha", lambda: "b" * 40)
    monkeypatch.setattr(cli, "compute_local", lambda *a, **k: [{"status": "succeeded"}])
    monkeypatch.setattr(cli, "export_local_v2", lambda *a, **k: {
        "manifest": {"sequence": k["sequence"], "universe": k["universe"]}})
    assert cli.cmd_run(args) == 0
    assert len(list((tmp_path / "outbox").glob("bundle_*.json"))) == 1


def test_pending_replay_rejects_a_legacy_33_code_bundle(tmp_path):
    from app.workspace.local_dispatch import load_pending_bundle
    outbox = tmp_path / "outbox"
    outbox.mkdir()
    (outbox / "bundle_5.json").write_text(json.dumps(
        {"manifest": {"universe": APPROVED[:33]}}), encoding="utf-8")
    with pytest.raises(ValueError, match="scope_mismatch"):
        load_pending_bundle(tmp_path, {"bundle_file": "bundle_5.json"}, {}, now=datetime.now(timezone.utc))


# --- G2 receiver ------------------------------------------------------------

def test_receiver_accepts_and_reacks_the_approved_34(tmp_path):
    settings = receiver_settings(tmp_path)
    value = make_bundle(1, APPROVED)
    first = _publish_decoded(canonical(value), None, settings)
    assert first["status"] == "accepted" and first["sequence"] == 1
    again = _publish_decoded(canonical(value), None, settings)
    assert again["status"] == "already_accepted"
    assert again["bundle_id"] == first["bundle_id"]
    assert LocalDisplayStore(tmp_path / "v2").load_bundle()["manifest"]["sequence"] == 1


@pytest.mark.parametrize("universe", [
    APPROVED[:33], APPROVED[:-1] + [OUTSIDE], APPROVED + [OUTSIDE], [],
])
def test_receiver_rejects_non_approved_scope_and_keeps_generations(tmp_path, universe):
    settings = receiver_settings(tmp_path)
    _publish_decoded(canonical(make_bundle(1, APPROVED)), None, settings)
    _publish_decoded(canonical(make_bundle(2, APPROVED)), None, settings)
    before_latest = (tmp_path / "v2" / "latest.json").read_bytes()
    before_previous = (tmp_path / "v2" / "previous.json").read_bytes()
    before_files = sorted(p.name for p in (tmp_path / "v2").glob("bundle_*.json"))
    with pytest.raises(HTTPException) as exc:
        _publish_decoded(canonical(make_bundle(3, universe)), None, settings)
    assert exc.value.status_code == 409
    assert exc.value.detail == "scope_mismatch"
    assert (tmp_path / "v2" / "latest.json").read_bytes() == before_latest
    assert (tmp_path / "v2" / "previous.json").read_bytes() == before_previous
    assert sorted(p.name for p in (tmp_path / "v2").glob("bundle_*.json")) == before_files


def test_receiver_rejects_the_measured_33_33_99_self_consistent_shape(tmp_path):
    """The 2026-12-07 regression shape: coherent hashes, 33/33/99, still rejected."""
    from app.workspace.local_display_contract import verify_bundle_integrity
    settings = receiver_settings(tmp_path)
    codes = APPROVED[:33]
    parts = {
        "overview": {"rows": [{"ts_code": code, "actionable": False} for code in codes]},
        "details": {code: {"instrument": {"ts_code": code}, "actionable": False} for code in codes},
        "charts": {code: {"ts_code": code, "bars": [], "actionable": False} for code in codes},
        "chart_periods": {code: {"1w": {"interval": "1w", "bars": [], "actionable": False},
                                 "1mo": {"interval": "1mo", "bars": [], "actionable": False}}
                          for code in codes},
        "sectors": {"sectors": []},
    }
    now = datetime.now(timezone.utc)
    manifest = {
        "contract_version": CONTRACT_VERSION, "code_sha": CODE_SHA, "config_hash": CONFIG_HASH,
        "sequence": 7, "generated_at": (now - timedelta(seconds=5)).isoformat(),
        "expires_at": (now + timedelta(hours=2)).isoformat(), "actionable": False,
        "data_origin": "local_research", "universe": codes, "parts_hashes": compute_parts_hashes(parts),
    }
    value = {"manifest": manifest, "parts": parts}
    assert len(parts["overview"]["rows"]) == 33 and len(parts["details"]) == 33
    assert len(parts["charts"]) + 2 * len(parts["chart_periods"]) == 99
    assert verify_bundle_integrity(value, now=now)  # internally coherent, previously accepted
    with pytest.raises(HTTPException) as exc:
        _publish_decoded(canonical(value), None, settings)
    assert exc.value.status_code == 409 and exc.value.detail == "scope_mismatch"
    assert not (tmp_path / "v2").exists()


def test_receiver_keeps_pre_gate_accepted_generation_readable(tmp_path):
    store = LocalDisplayStore(tmp_path / "v2")
    legacy = make_bundle(1, APPROVED[:33])
    store.publish(legacy)
    assert store.load_bundle()["manifest"]["sequence"] == 1
    accepted = _publish_decoded(canonical(make_bundle(2, APPROVED)), None, receiver_settings(tmp_path))
    assert accepted["status"] == "accepted"
    assert store.load_previous_bundle()["manifest"]["sequence"] == 1
    assert store.load_previous_bundle()["manifest"]["universe"] == APPROVED[:33]


def test_concurrent_rejected_and_valid_receiver_publish_has_no_dirty_write(tmp_path):
    settings = receiver_settings(tmp_path)
    for sequence in (1, 2):
        assert _publish_decoded(canonical(make_bundle(sequence, APPROVED)), None, settings)["status"] == "accepted"
    bad = make_bundle(10, APPROVED[:33])
    good = make_bundle(3, APPROVED)

    def push(value):
        try:
            return ("accepted", _publish_decoded(canonical(value), None, settings))
        except HTTPException as exc:
            return ("rejected", exc.status_code, exc.detail)

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(push, bad) for _ in range(6)] + [pool.submit(push, good)]
        results = [future.result() for future in futures]
    accepted = [item for item in results if item[0] == "accepted"]
    rejected = [item for item in results if item[0] == "rejected"]
    assert len(accepted) == 1 and accepted[0][1]["status"] == "accepted"
    assert len(rejected) == 6
    assert all(item[1] == 409 and item[2] == "scope_mismatch" for item in rejected)
    store = LocalDisplayStore(tmp_path / "v2")
    assert store.load_bundle()["manifest"]["sequence"] == 3
    assert store.load_previous_bundle()["manifest"]["sequence"] == 2
    names = sorted(path.name for path in (tmp_path / "v2").glob("bundle_*.json"))
    assert len(names) == 3
    assert not any(digest(bad["manifest"])[:16] in name for name in names)


# --- G3 readback and stability ---------------------------------------------

def test_readback_script_passes_the_approved_generation(tmp_path, capsys):
    store = LocalDisplayStore(tmp_path / "v2")
    store.publish(make_bundle(1, APPROVED))
    script = load_scope_script()
    assert script.main(["--store", str(tmp_path / "v2")]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "ok" and payload["universe_count"] == 34
    assert payload["approved_count"] == 34


def test_readback_script_flags_a_legacy_33_code_generation(tmp_path, capsys):
    store = LocalDisplayStore(tmp_path / "v2")
    store.publish(make_bundle(1, APPROVED[:33]))
    script = load_scope_script()
    assert script.main(["--store", str(tmp_path / "v2")]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "scope_mismatch"
    assert payload["expected_count"] == 34 and payload["actual_count"] == 33
    assert payload["missing"] == ["510500.SH"]


def test_readback_script_reports_missing_store(tmp_path, capsys):
    script = load_scope_script()
    assert script.main(["--store", str(tmp_path / "absent")]) == 2
    assert json.loads(capsys.readouterr().out)["status"] == "unavailable"
