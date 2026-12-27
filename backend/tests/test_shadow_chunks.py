"""Chunked local-display-v2 delivery: each request <=chunk limit, atomic commit, fail-closed."""
import gzip
import hashlib
from datetime import datetime, timedelta, timezone
from contextlib import contextmanager
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.workspace import shadow_api, shadow_chunks
from app.workspace import display_scope
from app.workspace.local_display_contract import CONTRACT_VERSION, compute_parts_hashes
from app.workspace.shadow_auth import signed_headers
from app.workspace.shadow_bundle import canonical

CHUNK = 4096


def _bundle(seq=1, pad=10000):
    parts = {
        "overview": {"rows": [{"ts_code": "510300.SH", "price": 4.12}], "note": "x" * pad},
        "details": {"510300.SH": {"quote": {"price": 4.12}}},
        "charts": {"510300.SH": {"bars": []}},
        "sectors": {"sectors": []},
    }
    return {
        "manifest": {
            "contract_version": CONTRACT_VERSION, "code_sha": "a" * 40, "config_hash": "c" * 64,
            "sequence": seq, "generated_at": (datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat(),
            "expires_at": (datetime.now(timezone.utc)+timedelta(hours=1)).isoformat(),
            "actionable": False, "data_origin": "local_research",
            "universe": list(display_scope.approved_display_universe()),
            "parts_hashes": compute_parts_hashes(parts),
        },
        "parts": parts,
    }


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(shadow_chunks, "CHUNK_MAX_DECODED_BYTES", CHUNK)
    monkeypatch.setattr(shadow_chunks, "CHUNK_MAX_WIRE_BYTES", CHUNK)
    monkeypatch.setattr(shadow_chunks, "MAX_TOTAL_DECODED_BYTES", CHUNK * 4)
    settings = SimpleNamespace(
        shadow_sync_enabled=True, shadow_sync_root=str(tmp_path / "sync"), shadow_sync_code_sha="a" * 40,
        shadow_sync_config_hash="c" * 64, shadow_sync_producer_token=SecretStr("x" * 32),
        shadow_sync_active_key_id="test-1", shadow_sync_signing_secret=SecretStr("s" * 32),
        shadow_sync_max_bytes=33554432, shadow_sync_max_generations=20, shadow_sync_max_request_bytes=CHUNK,
        workspace_research_source="local_bundle", local_display_v2_store_root=str(tmp_path / "v2"),
        local_display_v2_max_decompressed_bytes=CHUNK * 4,
    )
    monkeypatch.setattr(shadow_api, "get_settings", lambda: settings)
    monkeypatch.setenv("SHADOW_PRODUCER_TOKEN", "x" * 32)
    monkeypatch.setenv("SHADOW_SIGNING_KEY_ID", "test-1")
    monkeypatch.setenv("SHADOW_SIGNING_SECRET", "s" * 32)
    app = FastAPI(); app.include_router(shadow_api.router)
    client = TestClient(app)
    sent = []

    def opener(request, **kwargs):
        path = request.full_url.split("etf.example", 1)[1]
        sent.append((path, len(request.data)))
        res = client.post(path, content=request.data, headers=dict(request.header_items()))

        @contextmanager
        def ctx():
            from email.message import Message
            headers = Message()
            for key, value in res.headers.multi_items():
                headers[key] = value
            yield SimpleNamespace(status=res.status_code, read=lambda n: res.content, headers=headers)
        return ctx()

    return SimpleNamespace(client=client, opener=opener, sent=sent, settings=settings, tmp=tmp_path)


def _chunk_headers(upload_id, index, total, part, wire, secret="s" * 32):
    sha = hashlib.sha256(part).hexdigest()
    h = {"Authorization": "Bearer " + "x" * 32, "X-Chunk-Upload-Id": upload_id, "X-Chunk-Index": str(index),
         "X-Chunk-Total": str(total), "X-Chunk-Sha256": sha}
    h.update(signed_headers(shadow_chunks.chunk_meta(upload_id, index, total, sha) + b"\n" + wire, "test-1", secret,
                            path="/api/shadow/sync/chunk"))
    return h


def _commit_headers(body):
    return {"Authorization": "Bearer " + "x" * 32, **signed_headers(body, "test-1", "s" * 32, path="/api/shadow/sync/commit")}


def test_chunked_upload_every_request_bounded_and_receipt_v2(env):
    from app.workspace.shadow_client import upload_bundle_auto
    bundle = _bundle()
    assert len(canonical(bundle)) > CHUNK
    receipt = upload_bundle_auto("https://etf.example/api/shadow/sync", bundle, opener=env.opener, chunk_size=CHUNK)
    assert receipt["status"] == "accepted" and receipt["sequence"] == 1
    assert set(receipt) == {"bundle_id", "manifest_hash", "status", "sequence", "received_at"}
    chunk_posts = [s for s in env.sent if s[0] == "/api/shadow/sync/chunk"]
    assert len(chunk_posts) >= 2 and all(size <= CHUNK for _, size in chunk_posts)
    assert env.sent[-1][0] == "/api/shadow/sync/commit"
    assert not list((env.tmp / "sync" / "chunks").glob("*/*.part"))  # only bounded retry receipt retained
    # Duplicate delivery of the same immutable bundle with new nonces does not re-activate.
    again = upload_bundle_auto("https://etf.example/api/shadow/sync", bundle, opener=env.opener, chunk_size=CHUNK)
    assert again["bundle_id"] == receipt["bundle_id"] and again["status"] in {"accepted", "already_accepted"}


def test_small_bundle_keeps_single_request_path(env):
    from app.workspace.shadow_client import upload_bundle_auto
    receipt = upload_bundle_auto("https://etf.example/api/shadow/sync", _bundle(pad=10), opener=env.opener, chunk_size=CHUNK)
    assert receipt["status"] == "accepted"
    assert [p for p, _ in env.sent] == ["/api/shadow/sync"]


def test_out_of_order_chunks_commit_atomically_and_nothing_visible_before_commit(env):
    body = canonical(_bundle(seq=2))
    parts = shadow_chunks.split_canonical(body, chunk_size=CHUNK)
    uid = hashlib.sha256(body).hexdigest()
    for index in reversed(range(len(parts))):
        wire = gzip.compress(parts[index])
        r = env.client.post("/api/shadow/sync/chunk", content=wire, headers=_chunk_headers(uid, index, len(parts), parts[index], wire))
        assert r.status_code == 200, r.text
    assert not (env.tmp / "v2").exists() or not any((env.tmp / "v2").rglob("*.json"))
    cbody = shadow_chunks.commit_body(uid, len(parts))
    r = env.client.post("/api/shadow/sync/commit", content=cbody, headers=_commit_headers(cbody))
    assert r.status_code == 200 and r.json()["sequence"] == 2


def test_interrupted_upload_missing_chunk_rejected_and_staging_retained(env):
    body = canonical(_bundle(seq=3))
    parts = shadow_chunks.split_canonical(body, chunk_size=CHUNK)
    uid = hashlib.sha256(body).hexdigest()
    wire = gzip.compress(parts[0])
    assert env.client.post("/api/shadow/sync/chunk", content=wire, headers=_chunk_headers(uid, 0, len(parts), parts[0], wire)).status_code == 200
    cbody = shadow_chunks.commit_body(uid, len(parts))
    assert env.client.post("/api/shadow/sync/commit", content=cbody, headers=_commit_headers(cbody)).status_code == 422
    assert (env.tmp / "sync" / "chunks" / uid / "0.part").exists()
    assert not (env.tmp / "v2" / "latest.json").exists()


def test_corrupt_tampered_oversized_and_busy_chunks_rejected(env):
    body = canonical(_bundle(seq=4))
    parts = shadow_chunks.split_canonical(body, chunk_size=CHUNK)
    uid = hashlib.sha256(body).hexdigest()
    wire = gzip.compress(parts[0])
    # tampered index after signing -> signature mismatch
    h = _chunk_headers(uid, 0, len(parts), parts[0], wire); h["X-Chunk-Index"] = "1"
    assert env.client.post("/api/shadow/sync/chunk", content=wire, headers=h).status_code == 401
    # wrong secret
    assert env.client.post("/api/shadow/sync/chunk", content=wire, headers=_chunk_headers(uid, 0, len(parts), parts[0], wire, secret="t" * 32)).status_code == 401
    # declared digest does not match decoded bytes
    other = b"y" * 100; owire = gzip.compress(other)
    h = _chunk_headers(uid, 0, len(parts), other, owire); 
    bad = dict(h); bad_sha = hashlib.sha256(b"z").hexdigest()
    bad["X-Chunk-Sha256"] = bad_sha
    bad.update(signed_headers(shadow_chunks.chunk_meta(uid, 0, len(parts), bad_sha) + b"\n" + owire, "test-1", "s" * 32, path="/api/shadow/sync/chunk"))
    assert env.client.post("/api/shadow/sync/chunk", content=owire, headers=bad).status_code == 422
    # decoded chunk larger than limit (gzip bomb style)
    big = b"0" * (CHUNK + 1); bwire = gzip.compress(big)
    assert env.client.post("/api/shadow/sync/chunk", content=bwire, headers=_chunk_headers(uid, 0, len(parts), big, bwire)).status_code == 422
    # too many chunks declared
    assert env.client.post("/api/shadow/sync/chunk", content=wire, headers=_chunk_headers(uid, 0, 5, parts[0], wire)).status_code == 422
    # a second concurrent upload id is refused while one is staging
    assert env.client.post("/api/shadow/sync/chunk", content=wire, headers=_chunk_headers(uid, 0, len(parts), parts[0], wire)).status_code == 200
    other_uid = "f" * 64
    assert env.client.post("/api/shadow/sync/chunk", content=wire, headers=_chunk_headers(other_uid, 0, len(parts), parts[0], wire)).status_code == 409
    # unauthenticated
    assert env.client.post("/api/shadow/sync/chunk", content=wire).status_code == 401


def test_assembled_digest_mismatch_rejected(env):
    body = canonical(_bundle(seq=5))
    parts = shadow_chunks.split_canonical(body, chunk_size=CHUNK)
    uid = hashlib.sha256(b"different").hexdigest()
    for index, part in enumerate(parts):
        wire = gzip.compress(part)
        assert env.client.post("/api/shadow/sync/chunk", content=wire, headers=_chunk_headers(uid, index, len(parts), part, wire)).status_code == 200
    cbody = shadow_chunks.commit_body(uid, len(parts))
    assert env.client.post("/api/shadow/sync/commit", content=cbody, headers=_commit_headers(cbody)).status_code == 422


def test_split_rejects_over_domain_budget(monkeypatch):
    monkeypatch.setattr(shadow_chunks, "MAX_TOTAL_DECODED_BYTES", 10)
    with pytest.raises(ValueError):
        shadow_chunks.split_canonical(b"0" * 11, chunk_size=4)


def test_legacy_signature_domain_unchanged():
    from app.workspace.shadow_auth import DOMAIN, message
    assert message(b"b", "k", "t", "n") == DOMAIN + b"k\x00t\x00n\x00" + hashlib.sha256(b"b").digest()
    with pytest.raises(ValueError):
        message(b"b", "k", "t", "n", "/api/other")


@pytest.mark.parametrize("encoding", ["gzip", "xz"])
def test_single_v2_one_pack_per_attempt_and_stable_receipt(env, monkeypatch, encoding):
    import lzma
    from app.workspace import shadow_client

    value = _bundle(pad=10)
    calls, sent = [], []

    def pack(item):
        calls.append(item is value)
        return canonical(item)

    def send(request, **kwargs):
        wire = request.data
        method = request.get_header("Content-encoding")
        sent.append(method)
        assert (lzma.decompress(wire) if method == "xz" else gzip.decompress(wire)) == canonical(value)
        return env.opener(request, **kwargs)

    monkeypatch.setattr(shadow_client, "canonical", pack)
    monkeypatch.delenv("SHADOW_SYNC_COMPRESSION", raising=False)
    if encoding == "xz":
        monkeypatch.setenv("SHADOW_SYNC_COMPRESSION", "xz")
    url = "https://etf.example/api/shadow/sync"
    first = shadow_client.upload_bundle_auto(url, value, opener=send)
    assert first["status"] == "accepted"
    monkeypatch.setenv("SHADOW_SYNC_COMPRESSION", "gzip")
    again = shadow_client.upload_bundle_auto(url, value, opener=send)
    assert again["status"] == "already_accepted"
    assert again["bundle_id"] == first["bundle_id"]
    assert calls == [True, True] and sent == [encoding, "gzip"]


def test_unknown_compression_does_not_send(env, monkeypatch):
    from app.workspace.shadow_client import upload_bundle_auto

    monkeypatch.setenv("SHADOW_SYNC_COMPRESSION", "xy")
    with pytest.raises(ValueError, match="compression"):
        upload_bundle_auto("https://etf.example/api/shadow/sync", _bundle(pad=10), opener=env.opener)
    assert env.sent == []


def test_xz_does_not_change_chunk_protocol(env, monkeypatch):
    from app.workspace.shadow_client import upload_bundle_auto

    monkeypatch.setenv("SHADOW_SYNC_COMPRESSION", "xz")
    result = upload_bundle_auto("https://etf.example/api/shadow/sync", _bundle(), opener=env.opener)
    assert result["status"] == "accepted"
    assert env.sent[-1][0] == "/api/shadow/sync/commit"


def test_xz_bounded_single_stream_and_auth_before_decoder(env, monkeypatch):
    import lzma

    raw = canonical(_bundle(pad=10))
    good = lzma.compress(raw)
    path = "/api/shadow/sync"

    def post(wire, encoding="xz", signed=None):
        headers = {"Authorization": "Bearer " + "x" * 32, "Content-Encoding": encoding,
                   **signed_headers(wire if signed is None else signed, "test-1", "s" * 32)}
        return env.client.post(path, content=wire, headers=headers).status_code

    with monkeypatch.context() as patch:
        patch.setattr(lzma, "LZMADecompressor", lambda **kw: pytest.fail("unauthenticated decode"))
        assert post(good, signed=b"other") == 401
    assert post(good, "br") == 415
    assert post(good, "gzip, xz") == 415
    assert post(good + b"trailing") == 400
    assert post(good + good) == 400
    assert post(good[:-1]) == 400
    assert post(lzma.compress(raw, filters=[{"id": lzma.FILTER_LZMA2, "dict_size": 16 << 20}])) == 400
    assert post(lzma.compress(b"x" * (CHUNK + 1))) == 413
    env.settings.local_display_v2_max_decompressed_bytes = len(raw) - 1
    assert post(good) == 413
    assert not (env.tmp / "v2" / "latest.json").exists()
    env.settings.local_display_v2_max_decompressed_bytes = len(raw)
    assert post(good) == 200


def test_malformed_xz_envelope_and_duplicate_encoding_are_rejected(env):
    import lzma

    def post(raw, *, duplicate=False):
        wire = lzma.compress(raw)
        headers = [("Authorization", "Bearer " + "x" * 32),
                   ("Content-Encoding", "xz"), *signed_headers(wire, "test-1", "s" * 32).items()]
        if duplicate:
            headers.append(("Content-Encoding", "xz"))
        return env.client.post("/api/shadow/sync", content=wire, headers=headers)

    assert post(b"{").status_code == 409
    assert post(b"\xff").status_code == 409
    assert post(canonical(_bundle(pad=10)), duplicate=True).status_code == 415
    assert not (env.tmp / "v2" / "latest.json").exists()


def test_signed_timeout_never_falls_back_or_changes_the_first_acceptance(env, monkeypatch):
    from app.workspace.shadow_client import upload_bundle_auto

    value = _bundle(pad=10)
    url = "https://etf.example/api/shadow/sync"
    monkeypatch.setenv("SHADOW_SYNC_COMPRESSION", "xz")

    def lose_receipt(request, **kwargs):
        assert request.get_header("Content-encoding") == "xz"
        with env.opener(request, **kwargs) as response:
            assert response.status == 200
        raise TimeoutError("lost acknowledgment")

    with pytest.raises(TimeoutError):
        upload_bundle_auto(url, value, opener=lose_receipt)
    assert len(env.sent) == 1
    latest = env.tmp / "v2" / "latest.json"
    original = latest.read_bytes()
    monkeypatch.setenv("SHADOW_SYNC_COMPRESSION", "gzip")
    assert upload_bundle_auto(url, value, opener=env.opener)["status"] == "already_accepted"
    assert latest.read_bytes() == original


@pytest.mark.parametrize("fmt", ["identity", "gzip", "xz"])
def test_single_request_enforces_protocol_ceiling_over_server_settings(fmt):
    from types import SimpleNamespace
    from fastapi import HTTPException
    from app.workspace.shadow_api import _decode_single
    from app.workspace.shadow_chunks import CHUNK_MAX_DECODED_BYTES
    import gzip
    import lzma

    encode = {"identity": lambda data: data, "gzip": gzip.compress, "xz": lzma.compress}[fmt]
    cap = CHUNK_MAX_DECODED_BYTES
    settings = SimpleNamespace(shadow_sync_max_request_bytes=2 * cap, local_display_v2_max_decompressed_bytes=2 * cap)
    assert len(_decode_single(encode(b"x" * cap), fmt, settings)) == cap
    with pytest.raises(HTTPException) as exc:
        _decode_single(encode(b"x" * (cap + 1)), fmt, settings)
    assert exc.value.status_code == 413


def test_chunk_upload_shares_one_budget_including_commit(env, monkeypatch):
    from app.workspace import shadow_client

    now = [0.0]
    monkeypatch.setattr(shadow_client, "monotonic", lambda: now[0], raising=False)
    budgets = []

    def slow(request, **kwargs):
        budgets.append(kwargs["timeout"])
        result = env.opener(request, **kwargs)
        now[0] += 31
        return result

    with pytest.raises(TimeoutError):
        shadow_client.upload_bundle_auto("https://etf.example/api/shadow/sync", _bundle(),
                                         opener=slow, chunk_size=CHUNK)
    assert budgets == [60, 29]
    assert not any(p.endswith("/commit") for p, _ in env.sent)


def test_retry_recovers_original_receipt_without_changing_repeat_body(env, monkeypatch):
    from app.workspace.shadow_client import upload_bundle_auto

    value = _bundle(pad=12)
    url = "https://etf.example/api/shadow/sync"
    lost = []
    recovered = []

    def drop_response(request, **kwargs):
        import json
        with env.opener(request, **kwargs) as resp:
            assert resp.status == 200
            lost.append(json.loads(resp.read(4096)))
        raise TimeoutError("acknowledgment lost")

    with pytest.raises(TimeoutError):
        upload_bundle_auto(url, value, opener=drop_response)
    assert len(lost) == 1 and lost[0]["status"] == "accepted"
    latest = env.tmp / "v2" / "latest.json"
    before = latest.read_bytes()
    monkeypatch.setenv("SHADOW_SYNC_COMPRESSION", "xz")
    retry = upload_bundle_auto(url, value, opener=env.opener, on_first=recovered.append)
    assert recovered == lost
    assert retry["status"] == "already_accepted" and set(retry) == set(lost[0])
    assert retry["received_at"] >= lost[0]["received_at"]
    assert latest.read_bytes() == before and len(env.sent) == 2


@pytest.mark.parametrize("case", ["missing", "corrupt", "swapped", "oversize"])
def test_unproven_origin_cannot_be_recovered(env, case):
    from app.workspace.shadow_client import upload_bundle_auto

    url = "https://etf.example/api/shadow/sync"
    value = _bundle(pad=12)
    upload_bundle_auto(url, value, opener=env.opener)
    record = env.tmp / "v2" / "first-receipt.v1"
    old = record.read_bytes()
    if case == "missing":
        record.unlink()
    elif case == "corrupt":
        record.write_bytes(old[:-1] + (b"0" if old[-1:] != b"0" else b"1"))
    elif case == "oversize":
        record.write_bytes(b"x" * 1025)
    else:
        value = _bundle(seq=2, pad=12)
        upload_bundle_auto(url, value, opener=env.opener)
        record.write_bytes(old)
    recovered = []
    response = upload_bundle_auto(url, value, opener=env.opener, on_first=recovered.append)
    assert not recovered and response["status"] == "already_accepted"


@pytest.mark.parametrize("defect", ["early", "expired", "later", "reissued", "wrong_status",
                                     "rotation", "manifest", "sequence", "invalid_text", "naive"])
def test_reject_receipt_not_bound_to_original_delivery(defect):
    import secrets
    from app.workspace.first_receipt import _seal, recover_first
    from app.workspace.shadow_bundle import digest

    key = secrets.token_hex(32)
    manifest = _bundle(pad=1)["manifest"]
    now = datetime.now(timezone.utc)
    receipt = {"received_at": now.isoformat(), "sequence": manifest["sequence"], "status": "accepted",
               "bundle_id": digest(manifest), "manifest_hash": digest(manifest)}
    duplicate = {**receipt, "status": "already_accepted", "received_at": (now + timedelta(seconds=3)).isoformat()}
    if defect == "naive":
        receipt["received_at"] = now.replace(tzinfo=None).isoformat()
    elif defect == "early":
        receipt["received_at"] = (now - timedelta(days=1)).isoformat()
    elif defect == "expired":
        receipt["received_at"] = duplicate["received_at"] = manifest["expires_at"]
    elif defect == "later":
        receipt["received_at"] = (now + timedelta(minutes=1)).isoformat()
    elif defect == "reissued":
        duplicate["status"] = "accepted"
    elif defect == "wrong_status":
        receipt["status"] = "already_accepted"
    elif defect == "manifest":
        manifest["code_sha"] = "b" * 40
    elif defect == "sequence":
        receipt["sequence"] = True
    proof = _seal(receipt, key).decode()
    if defect == "rotation":
        key = secrets.token_hex(32)
    if defect == "invalid_text":
        proof = "?"
    with pytest.raises(ValueError):
        recover_first(proof, manifest, duplicate, key)


@pytest.mark.parametrize("damage", ["write", "space"])
def test_missing_copy_never_replaces_success_or_fabricates_first(env, monkeypatch, damage, caplog):
    from app.workspace.local_display_read import LocalDisplayStore
    from app.workspace.shadow_client import upload_bundle_auto

    original = LocalDisplayStore._atomic
    seen = []

    def fail_evidence(self, path, data):
        if path.name == "first-receipt.v1":
            seen.append(len(data))
            if damage == "write":
                raise OSError("storage unavailable")
            # Same reservation logic as a full volume, scoped to this write.
            with self.domain.hold(self.domain.max_bytes - self.domain.used_bytes()):
                return original(self, path, data)
        return original(self, path, data)

    monkeypatch.setattr(LocalDisplayStore, "_atomic", fail_evidence)
    value = _bundle(pad=12)
    url = "https://etf.example/api/shadow/sync"
    first = upload_bundle_auto(url, value, opener=env.opener)
    assert first["status"] == "accepted"
    assert len(seen) == 1 and 0 < seen[0] <= 1024
    assert "original receipt unavailable" in caplog.text
    assert not (env.tmp / "v2" / "first-receipt.v1").exists()
    calls = []
    retry = upload_bundle_auto(url, value, opener=env.opener, on_first=calls.append)
    assert retry["status"] == "already_accepted" and not calls and len(seen) == 1


def test_first_copy_is_bounded_to_current_generation(env):
    from app.workspace.shadow_client import upload_bundle_auto

    url = "https://etf.example/api/shadow/sync"
    previous = _bundle(pad=12)
    current = _bundle(seq=2, pad=12)
    upload_bundle_auto(url, previous, opener=env.opener)
    accepted = upload_bundle_auto(url, current, opener=env.opener)
    record = env.tmp / "v2" / "first-receipt.v1"
    saved = record.read_bytes()
    recovered = []
    old = upload_bundle_auto(url, previous, opener=env.opener, on_first=recovered.append)
    assert old["status"] == "already_accepted" and not recovered
    retry = upload_bundle_auto(url, current, opener=env.opener, on_first=recovered.append)
    assert retry["status"] == "already_accepted" and recovered == [accepted]
    assert saved == record.read_bytes() and len(saved) <= 1024


@pytest.mark.parametrize("case", ["twice", "tamper", "omitted"])
def test_repeated_response_must_have_one_intact_original_or_stay_unknown(env, case):
    from app.workspace.first_receipt import HEADER
    from app.workspace.shadow_client import upload_bundle_auto

    url = "https://etf.example/api/shadow/sync"
    value = _bundle(pad=3)
    upload_bundle_auto(url, value, opener=env.opener)
    recovered = []

    @contextmanager
    def change_header(request, **kwargs):
        with env.opener(request, **kwargs) as response:
            proof = response.headers[HEADER]
            assert proof
            if case == "twice":
                response.headers[HEADER] = proof
            elif case == "tamper":
                response.headers.replace_header(HEADER, "!" + proof[1:])
            else:
                del response.headers[HEADER]
            yield response

    if case == "omitted":
        ack = upload_bundle_auto(url, value, opener=change_header, on_first=recovered.append)
        assert ack["status"] == "already_accepted"
    else:
        with pytest.raises(ValueError):
            upload_bundle_auto(url, value, opener=change_header, on_first=recovered.append)
    assert not recovered


def test_duplicate_waits_for_original_evidence_commit(env, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from app.workspace.local_display_read import LocalDisplayStore
    from app.workspace.shadow_client import upload_bundle_auto
    from app.workspace.sync_domain import LocalRunLock

    writing, blocked, release = Event(), Event(), Event()
    atomic, acquire = LocalDisplayStore._atomic, LocalRunLock.acquire

    def pause(self, path, data):
        if path.name == "first-receipt.v1":
            writing.set()
            assert release.wait(10)
        return atomic(self, path, data)

    def observe(self, *args, **kwargs):
        ok = acquire(self, *args, **kwargs)
        if not ok and writing.is_set():
            blocked.set()
        return ok

    monkeypatch.setattr(LocalDisplayStore, "_atomic", pause)
    monkeypatch.setattr(LocalRunLock, "acquire", observe)
    url, value = "https://etf.example/api/shadow/sync", _bundle(pad=3)
    recovered = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        original = pool.submit(upload_bundle_auto, url, value, opener=env.opener)
        try:
            assert writing.wait(10)
            again = pool.submit(upload_bundle_auto, url, value, opener=env.opener, on_first=recovered.append)
            assert blocked.wait(10) and not again.done()
        finally:
            release.set()
        first = original.result(timeout=10)
        assert again.result(timeout=10)["status"] == "already_accepted"
    assert first["status"] == "accepted" and recovered == [first]


def test_proof_path_never_follows_links(tmp_path, monkeypatch, caplog):
    from pathlib import Path
    from app.workspace.first_receipt import current_proof

    linked = Path.is_symlink
    monkeypatch.setattr(Path, "is_symlink", lambda path: path.name == "first-receipt.v1" or linked(path))
    store = SimpleNamespace(store_dir=tmp_path)
    for status in ("accepted", "already_accepted"):
        assert current_proof(store, {}, {"status": status}, "") is None
    assert caplog.text.count("original receipt unavailable") == 2
    assert not list(tmp_path.iterdir())
