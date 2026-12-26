"""Bundle parse cache: one parse per immutable file, invalidated on rewrite."""
from datetime import datetime, timezone
import json
import os
import threading

import pytest

from app.workspace import local_display_read as ldr
from app.workspace.local_display_contract import CONTRACT_VERSION, compute_parts_hashes
from app.workspace.local_display_read import LocalDisplayReader, LocalDisplayStore
from app.workspace.shadow_bundle import canonical, digest


def _bundle(seq=1):
    parts = {
        "overview": {"rows": [{"ts_code": "510300.SH", "name": "300ETF", "theme_l1": "x", "actionable": False}],
                     "total": 1, "snapshot_id": f"s{seq}", "generated_at": "2026-10-12T06:30:00Z"},
        "details": {}, "charts": {}, "sectors": {"sectors": []}, "market_context": {"items": []},
    }
    return {"manifest": {"contract_version": CONTRACT_VERSION, "code_sha": "a" * 40, "config_hash": "c" * 64,
                         "sequence": seq, "generated_at": "2026-10-12T06:30:00Z", "expires_at": "2026-10-12T08:30:00Z",
                         "actionable": False, "data_origin": "local_research", "universe": ["510300.SH"],
                         "parts_hashes": compute_parts_hashes(parts)}, "parts": parts}


def _count_parses(monkeypatch):
    calls = {"n": 0}
    real = ldr.json.loads

    def counting(data, *a, **k):
        if isinstance(data, (bytes, bytearray)) and len(data) > 1000:
            calls["n"] += 1
        return real(data, *a, **k)
    monkeypatch.setattr(ldr.json, "loads", counting)
    return calls


def _store(tmp_path):
    store = LocalDisplayStore(tmp_path / "store")
    store.publish(_bundle(), now=datetime(2026, 10, 12, 7, tzinfo=timezone.utc))
    return store


def test_repeated_and_concurrent_reads_parse_once(tmp_path, monkeypatch):
    ldr.clear_bundle_cache()
    store = _store(tmp_path)
    ldr.clear_bundle_cache()
    calls = _count_parses(monkeypatch)
    reader = LocalDisplayReader(store, code_sha="a" * 40, config_hash="c" * 64)
    results = []
    threads = [threading.Thread(target=lambda: results.append(reader.read_overview(1)["total"])) for _ in range(8)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert results == [1] * 8
    assert calls["n"] == 1


def test_rewritten_file_is_revalidated(tmp_path):
    ldr.clear_bundle_cache()
    store = _store(tmp_path)
    assert store.load_bundle(None) is not None
    path = next((tmp_path / "store").glob("bundle_*.json"))
    raw = json.loads(path.read_bytes())
    raw["parts"]["overview"]["rows"][0]["name"] = "tampered"
    tmp = path.with_name(".tmp-rewrite")
    tmp.write_bytes(json.dumps(raw).encode())
    os.replace(tmp, path)
    assert store.load_bundle(None) is None


def test_cache_disabled_when_zero(tmp_path, monkeypatch):
    ldr.clear_bundle_cache()
    store = _store(tmp_path)
    monkeypatch.setattr(ldr, "_BUNDLE_CACHE_MAX", 0)
    calls = _count_parses(monkeypatch)
    store.load_bundle(None)
    store.load_bundle(None)
    assert calls["n"] == 4
    assert len(ldr._BUNDLE_CACHE) == 0


@pytest.mark.parametrize("alias", ["sequence", "integer", "full_hash", "short_hash"])
def test_pinned_reads_do_not_parse_unrelated_retained_generations(tmp_path, monkeypatch, alias):
    """A pinned page must not revalidate a whole day's 20 retained bundles."""
    ldr.clear_bundle_cache()
    store = LocalDisplayStore(tmp_path / "store")
    for sequence in range(1, 21):
        bundle = _bundle(sequence)
        identity = digest(bundle["manifest"])
        (store.store_dir / f"bundle_{sequence}_{identity[:16]}.json").write_bytes(canonical(bundle))
    generation = {"sequence": "20", "integer": 20, "full_hash": identity,
                  "short_hash": identity[:16]}[alias]
    calls = _count_parses(monkeypatch)
    reader = LocalDisplayReader(store)
    # The same generation powers overview, sectors, context and decision-board.
    assert reader.read_overview(generation=generation)["generation"] == 20
    assert reader.read_sectors(generation=generation)["generation"] == 20
    assert reader.read_decision_board(generation=generation)["generation"] == 20
    assert calls["n"] == 1


def test_missing_pinned_generation_does_not_parse_retained_bundles(tmp_path, monkeypatch):
    ldr.clear_bundle_cache()
    store = _store(tmp_path)
    ldr.clear_bundle_cache()
    calls = _count_parses(monkeypatch)
    assert store.load_bundle("2") is None
    assert calls["n"] == 0


def test_publication_validates_once_and_retries_skip_full_serialization(tmp_path, monkeypatch):
    ldr.clear_bundle_cache()
    store = LocalDisplayStore(tmp_path / "store")
    value = _bundle()
    calls = []
    native_verify, native_pack = ldr.verify_bundle_integrity, ldr.canonical

    def verify(candidate, **kwargs):
        if candidate is value:
            calls.append("verify")
        return native_verify(candidate, **kwargs)

    def pack(candidate):
        if candidate is value:
            calls.append("pack")
        return native_pack(candidate)

    monkeypatch.setattr(ldr, "verify_bundle_integrity", verify)
    monkeypatch.setattr(ldr, "canonical", pack)
    now = datetime(2026, 10, 12, 7, tzinfo=timezone.utc)
    assert store.publish(value, now=now)["status"] == "accepted"
    assert calls == ["verify", "pack"]
    calls.clear()
    assert store.publish(value, now=now)["status"] == "already_accepted"
    assert calls == ["verify"]
    value["parts"]["overview"]["total"] = 55
    with pytest.raises(ValueError, match="integrity"):
        store.publish(value, now=now)


def test_single_entry_budget_checks_keep_latest_hot_and_detect_byte_changes(tmp_path, monkeypatch):
    monkeypatch.setattr(ldr, "_BUNDLE_CACHE_MAX", 1)
    ldr.clear_bundle_cache()
    now = datetime(2026, 10, 12, 7, tzinfo=timezone.utc)
    store = LocalDisplayStore(tmp_path / "store", max_generations=3)
    for seq in [1, 2, 3]:
        store.publish(_bundle(seq), now=now)
        assert store.load_bundle()["manifest"]["sequence"] == seq
    calls = _count_parses(monkeypatch)
    store.publish(_bundle(4), now=now)
    assert calls["n"] == 0  # no full parse of previous or reclaimed generation
    assert not list(store.store_dir.glob("bundle_1_*.json"))
    previous = next(store.store_dir.glob("bundle_3_*.json"))
    original = previous.read_bytes()
    previous.write_bytes(original.replace(b"300ETF", b"000ETF"))
    with pytest.raises(ValueError, match="previous generation"):
        store.publish(_bundle(5), now=now)
    assert store.load_bundle()["manifest"]["sequence"] == 4
    previous.write_bytes(original)
    old = next(store.store_dir.glob("bundle_2_*.json"))
    old.write_bytes(previous.read_bytes())  # valid content under the wrong name
    store.publish(_bundle(5), now=now)
    assert old.exists()
    assert store.load_previous_bundle()["manifest"]["sequence"] == 4
    ldr.clear_bundle_cache()


def test_missing_generation_during_proof_lookup_is_not_reclaimed(tmp_path, monkeypatch):
    monkeypatch.setattr(ldr, "_BUNDLE_CACHE_MAX", 1)
    ldr.clear_bundle_cache()
    store = _store(tmp_path)
    path = next(store.store_dir.glob("bundle_1_*.json"))

    class ConcurrentRemoval(dict):
        def get(self, key, default=None):
            path.unlink()
            return super().get(key, default)

    monkeypatch.setattr(ldr, "_GENERATION_PROOFS", ConcurrentRemoval(ldr._GENERATION_PROOFS))
    assert store._budget_manifest(path) is None
