"""Bounded rolling publication must reclaim only obsolete validated generations."""
from copy import deepcopy
import os

import pytest

from app.workspace.local_display_read import LocalDisplayStore
from app.workspace.shadow_bundle import canonical
from test_receiver_admission import candidate


# Synthetic capacity headroom for growing acceptance-history pointers and
# their temporary atomic replacements. Runtime quota/accounting is unchanged.
ROLLING_METADATA_HEADROOM = 8 * 1024


def watch_atomic_peak(domain, monkeypatch):
    peaks = []
    native = os.replace

    def replace(source, destination):
        peak = domain.used_bytes() + domain.held_bytes
        assert peak <= domain.max_bytes
        peaks.append(peak)
        return native(source, destination)

    monkeypatch.setattr(os, "replace", replace)
    return peaks


def test_single_request_keeps_rolling_under_fixed_peak_budget(tmp_path, monkeypatch):
    value = candidate()
    value["parts"]["overview"]["padding"] = "x" * 2048
    from app.workspace.local_display_contract import compute_parts_hashes
    value["manifest"]["parts_hashes"] = compute_parts_hashes(value["parts"])
    # Both committed pointers now carry bounded acceptance history. Reserve its
    # real temporary peak; the explicit generation cap still forces collection.
    store = LocalDisplayStore(tmp_path, max_bytes=3 * len(canonical(value)) + ROLLING_METADATA_HEADROOM,
                              max_generations=3)
    peaks = watch_atomic_peak(store.domain, monkeypatch)
    for sequence in range(1, 12):
        item = deepcopy(value)
        item["manifest"]["sequence"] = sequence
        assert store.publish(item)["status"] == "accepted"
        assert store.domain.used_bytes() + store.domain.held_bytes <= store.domain.max_bytes == store.max_bytes
        assert store.domain.held_bytes == 0
        assert store.load_bundle()["manifest"]["sequence"] == sequence
        if sequence > 1:
            assert store.load_bundle(sequence - 1) is not None
        if sequence > 3:
            assert store.load_bundle(sequence - 3) is None
        assert len(list(tmp_path.glob("bundle_*.json"))) == min(sequence, 3)
    assert len(peaks) >= 11


def test_interrupted_rolling_publish_keeps_current_previous_and_unknown_file(tmp_path, monkeypatch):
    value = candidate()
    store = LocalDisplayStore(tmp_path)
    for sequence in range(1, 6):
        item = deepcopy(value)
        item["manifest"]["sequence"] = sequence
        store.publish(item)
    unknown = tmp_path / "bundle_notes.json"
    unknown.write_text("keep synthetic unknown evidence")
    store.max_bytes = store.domain.used_bytes() + 16
    latest = store.latest_link.read_bytes()
    previous = store.previous_link.read_bytes()
    original = store._atomic
    def fail_latest(path, data):
        if path == store.latest_link:
            raise OSError("synthetic failed final switch")
        return original(path, data)
    monkeypatch.setattr(store, "_atomic", fail_latest)
    value["manifest"]["sequence"] = 6
    with pytest.raises(OSError):
        store.publish(value)
    assert store.latest_link.read_bytes() == latest
    assert store.previous_link.read_bytes() == previous
    assert store.load_bundle(5) is not None and store.load_bundle(4) is not None
    assert unknown.read_text() == "keep synthetic unknown evidence"
    assert store.domain.used_bytes() <= store.max_bytes


def test_chunk_commit_reclaims_old_cache_without_discounting_staged_bytes(tmp_path, monkeypatch):
    import gzip
    import hashlib
    import json
    from app.workspace.local_display_contract import compute_parts_hashes
    from app.workspace.shadow_chunks import ChunkStaging
    from app.workspace.sync_domain import SyncDomain
    value = candidate()
    value["parts"]["overview"]["padding"] = "x" * 4096
    value["manifest"]["parts_hashes"] = compute_parts_hashes(value["parts"])
    domain = SyncDomain(tmp_path / "sync", roots=(tmp_path / "display",),
                        max_bytes=4 * len(canonical(value)) + ROLLING_METADATA_HEADROOM + 1024)
    store = LocalDisplayStore(tmp_path / "display", domain=domain, max_generations=3)
    peaks = watch_atomic_peak(domain, monkeypatch)
    for sequence in range(1, 4):
        item = deepcopy(value)
        item["manifest"]["sequence"] = sequence
        store.publish(item)
    value["manifest"]["sequence"] = 4
    data = canonical(value)
    uid = hashlib.sha256(data).hexdigest()
    stage = ChunkStaging(tmp_path / "sync", domain=domain)
    stage.put(uid, 0, 1, uid, gzip.compress(data))
    result = stage.commit(uid, 1, lambda body: store.publish(json.loads(body)))
    assert result["status"] == "accepted"
    assert store.load_bundle()["manifest"]["sequence"] == 4
    assert store.load_bundle(3) is not None  # previous pointer protected
    assert store.load_bundle(2) is not None  # retained validated generation
    assert store.load_bundle(1) is None
    assert len(list((tmp_path / "display").glob("bundle_*.json"))) == 3
    assert domain.held_bytes == 0  # 1024 B chunk-commit hold released
    assert domain.used_bytes() <= domain.max_bytes
    assert peaks


@pytest.mark.parametrize("limit,expected", [(20, [5, 4]), (5, [5, 4, 1])])
@pytest.mark.parametrize("entries", [0, 1, 2])
def test_budget_reads_only_protected_and_required_files(tmp_path, monkeypatch, limit, expected, entries):
    from app.workspace import local_display_read as ldr

    ldr.clear_bundle_cache()
    monkeypatch.setattr(ldr, "_BUNDLE_CACHE_MAX", entries)
    store = LocalDisplayStore(tmp_path, max_generations=limit)
    for number in range(1, 6):
        store.publish(candidate(number))
    loaded = []
    def observe(method):
        original = getattr(store, method)

        def record(path, *args, **kwargs):
            loaded.append(int(path.name.split("_")[1]))
            return original(path, *args, **kwargs)

        monkeypatch.setattr(store, method, record)

    observe("_load_file")
    if entries:
        # A warm proof reads the file to hash it, without parsing a second tree.
        # An unnecessary fallback would record the same generation twice.
        observe("_budget_manifest")
    assert store.publish(candidate(6))["status"] == "accepted"
    assert loaded == expected
    assert store.load_bundle(6) and store.load_bundle(5)


def test_cleanup_skips_invalid_oldest_and_future_and_refuses_broken_rollback(tmp_path):
    store = LocalDisplayStore(tmp_path, max_generations=5)
    for number in range(1, 6):
        store.publish(candidate(number))
    damaged, = tmp_path.glob("bundle_1_*.json")
    damaged.write_bytes(b"{}")
    future = tmp_path / ("bundle_99_" + "f" * 16 + ".json")
    future.write_bytes(b"{}")
    store.publish(candidate(6))
    assert damaged.read_bytes() == future.read_bytes() == b"{}"
    assert not store.load_bundle(2) and not store.load_bundle(3)
    assert all(store.load_bundle(n) for n in (4, 5, 6))
    latest = store.latest_link.read_bytes()
    previous, = tmp_path.glob("bundle_5_*.json")
    previous.write_bytes(b"{}")
    with pytest.raises(ValueError, match="previous generation"):
        store.publish(candidate(7))
    assert store.latest_link.read_bytes() == latest
    assert store.load_bundle(4) and store.load_bundle(6)


def test_single_entry_cache_releases_old_bundle_before_parsing_next(tmp_path, monkeypatch):
    from app.workspace import local_display_read as module

    monkeypatch.setattr(module, "_BUNDLE_CACHE_MAX", 1)
    store = LocalDisplayStore(tmp_path)
    for number in (1, 2):
        store.publish(candidate(number))
    module.clear_bundle_cache()
    assert store.load_bundle(1)
    original = module.json.loads
    observed = []

    def loads(raw, *args, **kwargs):
        if isinstance(raw, bytes) and b'"parts":' in raw:
            observed.append(len(module._BUNDLE_CACHE))
        return original(raw, *args, **kwargs)

    monkeypatch.setattr(module.json, "loads", loads)
    assert store.load_bundle(2)
    assert observed == [0]
    assert store.load_bundle(2)
    assert observed == [0]


@pytest.mark.parametrize("entries", [1, 2])
def test_receiver_checks_disk_without_retaining_old_trees(tmp_path, monkeypatch, entries):
    from types import SimpleNamespace
    from app.workspace import local_display_read as module
    from app.workspace.shadow_api import _publish_decoded

    monkeypatch.setattr(module, "_BUNDLE_CACHE_MAX", entries)
    module.clear_bundle_cache()
    store = LocalDisplayStore(tmp_path)
    settings = SimpleNamespace(local_display_v2_store_root=tmp_path, shadow_sync_code_sha="a" * 40,
                               shadow_sync_config_hash="c" * 64)
    calls = []
    original = LocalDisplayStore._load_file

    def watch(self, path, **kwargs):
        calls.append(path.name)
        return original(self, path, **kwargs)

    monkeypatch.setattr(LocalDisplayStore, "_load_file", watch)
    bodies = [canonical(candidate(i)) for i in range(1, 5)]
    for body in bodies:
        assert _publish_decoded(body, None, settings)["status"] == "accepted"
        assert _publish_decoded(body, None, settings)["status"] == "already_accepted"
    assert calls == []
    assert not module._BUNDLE_CACHE

    # Cold restart: validate the actual bytes once, even on a retry.
    module.clear_bundle_cache()
    assert _publish_decoded(bodies[-1], None, settings)["status"] == "already_accepted"
    assert len(calls) == 1
    assert not module._BUNDLE_CACHE
    assert _publish_decoded(bodies[-1], None, settings)["status"] == "already_accepted"
    assert len(calls) == 1
    assert store.load_bundle()["manifest"]["sequence"] == 4
    assert store.load_previous_bundle()["manifest"]["sequence"] == 3


def test_receiver_rejects_corrupt_hot_latest_before_any_publication(tmp_path, monkeypatch):
    from app.workspace import local_display_read as module

    monkeypatch.setattr(module, "_BUNDLE_CACHE_MAX", 1)
    module.clear_bundle_cache()
    store = LocalDisplayStore(tmp_path)
    store.publish(candidate(1))
    second = candidate(2)
    store.publish(second)
    assert store.load_bundle()["manifest"]["sequence"] == 2
    before = (store.latest_link.read_bytes(), store.previous_link.read_bytes())
    path, = tmp_path.glob("bundle_2_*.json")
    data = path.read_bytes()
    altered = data.replace(b'"price":4.12', b'"price":9.12')
    assert len(altered) == len(data) and altered != data
    path.write_bytes(altered)
    for payload in (second, candidate(3)):
        with pytest.raises(ValueError, match="invalid latest generation"):
            store.publish(payload)
    assert before == (store.latest_link.read_bytes(), store.previous_link.read_bytes())
    assert path.read_bytes() == altered
    assert not list(tmp_path.glob("bundle_3_*.json"))


@pytest.mark.parametrize("entries,other", [(1, False), (2, False), (1, True)])
def test_decode_releases_only_this_single_entry_and_keeps_live_reader(tmp_path, monkeypatch, entries, other):
    from types import SimpleNamespace
    from app.workspace import local_display_read as module
    from app.workspace.shadow_api import _publish_decoded

    module.clear_bundle_cache()
    monkeypatch.setattr(module, "_BUNDLE_CACHE_MAX", entries)
    root = tmp_path / "v2"
    store = LocalDisplayStore(tmp_path / "other" if other else root)
    first = candidate(1)
    store.publish(first)
    active = store.load_bundle()
    proof_keys = set(module._GENERATION_PROOFS)
    assert active == first and len(module._BUNDLE_CACHE) == 1 and proof_keys
    settings = SimpleNamespace(local_display_v2_store_root=root, workspace_research_source="local_bundle",
                               shadow_sync_code_sha="a" * 40, shadow_sync_config_hash="c" * 64)
    raw = canonical(candidate(2))
    original = module.json.loads
    counts = []

    def spy(data, *args, **kwargs):
        if data is raw:
            counts.append(len(module._BUNDLE_CACHE))
        return original(data, *args, **kwargs)

    monkeypatch.setattr(module.json, "loads", spy)
    assert _publish_decoded(raw, None, settings)["status"] == "accepted"
    assert counts == [int(entries != 1 or other)]
    assert proof_keys <= set(module._GENERATION_PROOFS)
    assert active == first
    if not other:
        assert store.load_previous_bundle()["manifest"]["sequence"] == 1


def test_failed_incoming_decode_preserves_published_generation(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from app.workspace import local_display_read as module
    from app.workspace.shadow_api import _publish_decoded

    module.clear_bundle_cache()
    monkeypatch.setattr(module, "_BUNDLE_CACHE_MAX", 1)
    store = LocalDisplayStore(tmp_path)
    value = candidate()
    store.publish(value)
    assert store.load_bundle() == value
    pointer = store.latest_link.read_bytes()
    settings = SimpleNamespace(local_display_v2_store_root=tmp_path, workspace_research_source="local_bundle")
    with pytest.raises(ValueError):
        _publish_decoded(b'{"parts":', None, settings)
    assert store.latest_link.read_bytes() == pointer
    assert store.load_bundle() == value


def test_concurrent_release_cannot_forget_proofs_or_invalidate_a_reader(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from app.workspace import local_display_read as module

    monkeypatch.setattr(module, "_BUNDLE_CACHE_MAX", 1)
    module.clear_bundle_cache()
    store = LocalDisplayStore(tmp_path)
    store.publish(candidate(1))
    active = store.load_bundle()
    gate = Barrier(2, timeout=10)

    def release():
        for _ in range(8):
            gate.wait()
            module.release_single_entry_for_upload(tmp_path)
            gate.wait()

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(release)
        for sequence in range(2, 10):
            gate.wait()
            store.publish(candidate(sequence))
            gate.wait()
            assert len(module._GENERATION_PROOFS) == sequence
            assert active["manifest"]["sequence"] == 1
            assert store.load_bundle()["manifest"]["sequence"] == sequence
        future.result(timeout=10)
    assert store.load_previous_bundle()["manifest"]["sequence"] == 8


@pytest.mark.parametrize("case", ["before", "boundary", "reset", "wrong_root", "off", "database", "two", "busy"])
def test_idle_health_releases_only_unused_display_tree(tmp_path, monkeypatch, case):
    from unittest.mock import Mock

    from app.api.router import health
    from app.core.config import Settings
    from app.workspace import local_display_read as m

    m.clear_bundle_cache()
    monkeypatch.setattr(m, "_BUNDLE_CACHE_MAX", 2 if case == "two" else 1)
    clock = [100.]
    monkeypatch.setattr(m, "monotonic", lambda: clock[0])
    settings = Settings(_env_file=None, workspace_research_source="database" if case == "database" else "local_bundle",
                        local_display_v2_store_root=str(tmp_path / "other" if case == "wrong_root" else tmp_path),
                        local_display_v2_cache_idle_seconds=0 if case == "off" else 300)
    store = LocalDisplayStore(tmp_path)
    first, second = candidate(1), candidate(2)
    store.publish(first)
    store.publish(second)
    active = store.load_current()
    assert active == second and len(m._BUNDLE_CACHE) == 1
    before = {p: p.read_bytes() for p in tmp_path.iterdir() if p.is_file()}
    proofs = dict(m._GENERATION_PROOFS)
    assert proofs
    clock[0] += 299
    if case == "reset":
        assert store.load_current() is active
    if case != "before":
        clock[0] += 1
    db = Mock()
    if case == "busy":
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=1) as pool:
            with m._BUNDLE_CACHE_LOCK:
                assert pool.submit(health, db, settings).result(timeout=3)["status"] == "ok"
    else:
        assert health(db, settings)["status"] == "ok"
    assert len(m._BUNDLE_CACHE) == (0 if case == "boundary" else 1)
    assert before == {p: p.read_bytes() for p in tmp_path.iterdir() if p.is_file()}
    assert proofs == dict(m._GENERATION_PROOFS) and active == second
    assert store.load_current() == second and store.load_previous_bundle()["manifest"] == first["manifest"]
    assert store.publish(second)["status"] == "already_accepted"
    m.clear_bundle_cache()


def test_idle_expiration_default_off():
    from app.core.config import Settings
    assert Settings(_env_file=None).local_display_v2_cache_idle_seconds == 0
