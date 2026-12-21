"""Atomic-refresh contract for the US markets research snapshot publisher.

The live snapshot is read by the bundle producer on every compute run, so a
failed or degraded refresh must never damage the previous good file. These
tests pin the fail-safe behaviour: build into a temporary directory, validate
through the real reader contract, then atomically replace — or keep the old
file and report failure.
"""
import importlib.util
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
import pytest

from app.us_markets_research import contracts

ROOT = Path(__file__).resolve().parents[2]


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@dataclass
class StubResult:
    part: dict
    history: pd.DataFrame = field(default_factory=lambda: pd.DataFrame({"series_id": [], "date": [], "close": []}))
    audit: list = field(default_factory=list)
    problems: list = field(default_factory=list)


def make_part(availability="available", as_of="2026-12-15"):
    return {
        "schema_version": contracts.SCHEMA_VERSION,
        "research_only": True,
        "actionable": False,
        "changes_grade": False,
        "calibration_status": "not_calibrated",
        "availability": availability,
        "as_of": as_of,
        "generated_at": "2026-12-16T00:00:00+00:00",
        "config_version": "us-markets-research-config-v1",
        "config_sha256": "0" * 64,
        "source": {"label": "stub", "version": "0", "provider": "stub", "note": "n"},
        "disclaimer": "research only",
        "price_policy": "provider_adjusted_daily_OHLC_only; provisional_excluded; no_factor_fill",
        "provisional_closes": [],
        "excluded_provisional_observations": [],
        "quality_audit": [],
        "failed_tickers": [],
        "groups": [],
        "series": [],
        "common_samples": {"available_series_level_overlap": {"first": None, "last": None, "n_sessions": 0},
                           "all_current_members_adjacent_return_overlap": {"first": None, "last": None, "n_sessions": 0},
                           "note": "stub"},
    }


@pytest.fixture()
def script(monkeypatch):
    module = load_script("refresh_us_markets_snapshot")
    monkeypatch.setattr(module.builder, "load_config", lambda *a, **k: {"stub": True})
    monkeypatch.setattr(module, "_default_provider", lambda: None)
    return module


def seed_old(snapshot_path: Path, as_of="2026-12-12"):
    snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    snapshot_path.write_bytes(json.dumps(make_part(as_of=as_of), ensure_ascii=False).encode("utf-8"))
    return json.loads(snapshot_path.read_text(encoding="utf-8"))["as_of"]


def test_success_replaces_snapshot_atomically(script, tmp_path, monkeypatch):
    target = tmp_path / "state" / "us-markets-snapshot" / "us_markets_research_snapshot.json"
    old_as_of = seed_old(target)
    monkey_target = StubResult(part=make_part(as_of="2026-12-15"))
    monkeypatch.setattr(script.builder, "build", lambda *a, **k: monkey_target)

    receipt = script.publish(snapshot_path=target)

    assert receipt["published"] is True
    assert receipt["availability"] == "available"
    new_part = json.loads(target.read_text(encoding="utf-8"))
    assert new_part["as_of"] == "2026-12-15" and old_as_of == "2026-12-12"
    assert json.loads(Path(receipt["files"]["snapshot"]).read_text(encoding="utf-8"))["as_of"] == "2026-12-15"
    # Temp working directory is cleaned up.
    assert not Path(receipt["work_dir"]).exists()
    # A refresh receipt is recorded next to the snapshot for diagnostics.
    assert json.loads((target.parent / "last_refresh.json").read_text(encoding="utf-8"))["published"] is True


def test_partial_availability_still_publishes(script, tmp_path, monkeypatch):
    target = tmp_path / "s" / "us_markets_research_snapshot.json"
    seed_old(target)
    monkeypatch.setattr(script.builder, "build", lambda *a, **k: StubResult(part=make_part(availability="partial")))

    receipt = script.publish(snapshot_path=target)
    assert receipt["published"] is True and receipt["availability"] == "partial"


def test_unavailable_keeps_previous_good_snapshot(script, tmp_path, monkeypatch):
    target = tmp_path / "s" / "us_markets_research_snapshot.json"
    seed_old(target)
    monkeypatch.setattr(script.builder, "build", lambda *a, **k: StubResult(part=make_part(availability="unavailable", as_of=None)))

    with pytest.raises(script.RefreshRefused):
        script.publish(snapshot_path=target)
    assert json.loads(target.read_text(encoding="utf-8"))["as_of"] == "2026-12-12"
    assert json.loads((target.parent / "last_refresh.json").read_text(encoding="utf-8"))["published"] is False


def test_build_problems_keep_previous_snapshot(script, tmp_path, monkeypatch):
    target = tmp_path / "s" / "us_markets_research_snapshot.json"
    seed_old(target)
    monkeypatch.setattr(script.builder, "build", lambda *a, **k: StubResult(part=make_part(), problems=["contract-violation"]))

    with pytest.raises(script.RefreshRefused):
        script.publish(snapshot_path=target)
    assert json.loads(target.read_text(encoding="utf-8"))["as_of"] == "2026-12-12"


def test_provider_exception_keeps_previous_snapshot(script, tmp_path, monkeypatch):
    target = tmp_path / "s" / "us_markets_research_snapshot.json"
    seed_old(target)

    def boom(*a, **k):
        raise OSError("network down")

    monkeypatch.setattr(script.builder, "build", boom)
    with pytest.raises(script.RefreshFailed):
        script.publish(snapshot_path=target)
    assert json.loads(target.read_text(encoding="utf-8"))["as_of"] == "2026-12-12"
    assert json.loads((target.parent / "last_refresh.json").read_text(encoding="utf-8"))["published"] is False


def test_contract_invalid_build_output_is_refused_before_replace(script, tmp_path, monkeypatch):
    target = tmp_path / "s" / "us_markets_research_snapshot.json"
    seed_old(target)
    bad_part = make_part()
    bad_part["actionable"] = True  # violates the reader contract on purpose
    monkeypatch.setattr(script.builder, "build", lambda *a, **k: StubResult(part=bad_part))

    with pytest.raises(script.RefreshRefused):
        script.publish(snapshot_path=target)
    assert json.loads(target.read_text(encoding="utf-8"))["as_of"] == "2026-12-12"


def test_cli_requires_explicit_snapshot_path(script, tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("US_MARKETS_RESEARCH_SNAPSHOT_PATH", raising=False)
    with pytest.raises(SystemExit) as exc:
        script.main([])
    assert exc.value.code == 2


def test_builder_build_patch_is_scoped_to_refresh_test(monkeypatch):
    module = load_script("refresh_us_markets_snapshot")
    original = module.builder.build
    replacement = lambda *a, **k: StubResult(part=make_part())

    with monkeypatch.context() as patch:
        patch.setattr(module.builder, "build", replacement)
        assert module.builder.build is replacement

    assert module.builder.build is original
