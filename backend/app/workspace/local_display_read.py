"""Store and compatibility reader for local-display-v2 bundles."""
from __future__ import annotations

from app.utils.horizons import DEFAULT_RESEARCH_HORIZONS
from copy import deepcopy
import hashlib
import json
import os
import re
import threading
import uuid
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic
from typing import Any

from app.utils.numbers import is_finite_number
from app.workspace.local_display_contract import (
    CONTRACT_VERSION,
    MAX_BUNDLE_BYTES,
    _parse_iso,
    validate_bundle_manifest,
    verify_bundle_integrity,
)

from app.workspace.local_schedule import LocalRunLock
from app.workspace.shadow_bundle import digest, canonical

GEN_SEQ_RE = re.compile(r"^[0-9]+$")
GEN_HASH_RE = re.compile(r"^[0-9a-fA-F]{16,64}$")
ACCEPTANCE_HISTORY_VERSION = "local-acceptance-v1"
ACCEPTANCE_HISTORY_LIMIT = 256
CONSUMER_VERSION = "local-display-consumer-v1"
QUOTE_OBSERVATION_MAX_AGE_SECONDS = 600


def _input_observation_metadata(manifest: dict[str, Any]) -> dict[str, Any]:
    """Copy published input provenance without sharing the immutable cache."""
    observation = manifest.get("input_observation")
    return {"input_observation": deepcopy(observation)} if isinstance(observation, dict) else {}


def bundle_expired(bundle: dict[str, Any] | None, *, now: datetime | None = None) -> bool | None:
    """True/False for a stored generation; None when there is no bundle.

    An unreadable expiry fails closed (True) instead of raising: a stored bundle
    without a usable window cannot prove that its content is current.
    """
    if not bundle:
        return None
    try:
        manifest = bundle["manifest"]
        reference = now or datetime.now(timezone.utc)
        return not (_parse_iso(manifest["generated_at"]) <= reference < _parse_iso(manifest["expires_at"]))
    except (KeyError, TypeError, ValueError):
        return True


def bundle_is_stale(bundle: dict[str, Any] | None, *, now: datetime | None = None) -> bool:
    if not bundle:
        return True
    return bool(bundle.get("historical_identity")) or bool(bundle_expired(bundle, now=now))


def quote_display_state(raw: dict[str, Any], *, expired: bool, now: datetime | None = None) -> dict[str, Any]:
    """Single authority for whether a published quote is still an observation.

    Bundle expiry and per-quote source age are independent: a bundle can sit inside
    its publication window while every quote in it is hours old (weekend, halted
    upstream publication). Detail reads and personal pricing must not apply
    separate thresholds to the same quote.
    """
    reference = now or datetime.now(timezone.utc)
    source_time = None
    value = raw.get("source_time")
    try:
        if isinstance(value, str):
            source_time = _parse_iso(value)
        elif isinstance(value, datetime) and value.tzinfo is not None:
            source_time = value.astimezone(timezone.utc)
    except (TypeError, ValueError):
        source_time = None
    age = (reference - source_time).total_seconds() if source_time else None
    # Project legacy bundles without changing the signed, shared data.
    result = {**raw, "actionable": False, "is_realtime": False}
    status = raw.get("status")
    price = raw.get("price")
    if status == "missing" or (not status and price is None):
        status = "missing"
        result.update(price=None, change_ratio=None)
    elif status == "invalid" or not is_finite_number(price) or price <= 0:
        status = "invalid"
        result.update(price=None, change_ratio=None)
    elif status == "historical_close" or raw.get("price_basis") == "historical_close":
        result.update(price_basis="historical_close", change_ratio=None)
        if status != "stale":
            status = "historical_close"
    elif not status:
        # A legacy price alone establishes neither its baseline nor a live quote.
        status = "unverified"
        result["change_ratio"] = None
    else:
        if not is_finite_number(raw.get("change_ratio")):
            result["change_ratio"] = None
        if status == "observed":
            if age is None or age < 0 or age > QUOTE_OBSERVATION_MAX_AGE_SECONDS:
                status = "stale"
            elif not expired:
                result["is_realtime"] = raw.get("is_realtime") is True
    result["status"] = "stale" if expired else status
    return result

# Process-wide cache of validated, immutable bundle files.  A bundle is ~16 MB
# of JSON and ~70 MB once parsed; the overview page fires 5-8 reads at once,
# and parsing each one twice (pointer check + load) per request drove the API
# to ~600 MB and a host OOM kill on 2026-10-22.  Files are written once via
# os.replace, so (device, inode, size, mtime_ns, ctime_ns) identifies their content.
# Parsing is serialised under one lock so concurrent misses cost one parse.
# Cached values are shared and must be treated as read-only by callers.
def _cache_entries_from_env() -> int:
    try:
        return max(0, min(8, int(os.environ.get("LOCAL_DISPLAY_V2_CACHE_ENTRIES", "2"))))
    except ValueError:
        return 2


_BUNDLE_CACHE_MAX = _cache_entries_from_env()
_BUNDLE_CACHE: "OrderedDict[tuple, dict[str, Any]]" = OrderedDict()
_GENERATION_PROOFS: OrderedDict[tuple[str, bytes], tuple[str, int, str, str]] = OrderedDict()
_BUNDLE_CACHE_LOCK = threading.Lock()
_LAST_SINGLE_READ = 0.0


def clear_bundle_cache() -> None:
    with _BUNDLE_CACHE_LOCK:
        _BUNDLE_CACHE.clear()
        _GENERATION_PROOFS.clear()



def release_idle_display_cache(store_dir: str | Path, idle_seconds: int) -> None:
    """Best effort on health probes. Never queue behind a load or touch disk."""
    if _BUNDLE_CACHE_MAX != 1 or idle_seconds <= 0 or not _BUNDLE_CACHE_LOCK.acquire(blocking=False):
        return
    try:
        if _BUNDLE_CACHE and monotonic() - _LAST_SINGLE_READ >= idle_seconds:
            key = next(iter(_BUNDLE_CACHE))
            if Path(key[0]).parent == Path(store_dir):
                # Retain a local reference until the cache lock is released.
                _evicted = _BUNDLE_CACHE.pop(key)
    finally:
        _BUNDLE_CACHE_LOCK.release()


def release_single_entry_for_upload(store_dir: str | Path) -> None:
    """Drop only an idle reference. Active readers and byte proofs remain valid."""
    if _BUNDLE_CACHE_MAX != 1:
        return
    with _BUNDLE_CACHE_LOCK:
        key = next(iter(_BUNDLE_CACHE), None)
        if key is not None and Path(key[0]).parent == Path(store_dir):
            del _BUNDLE_CACHE[key]


class LocalDisplayStore:
    """Immutable v2 generations with validation on every read and bounded publication."""
    FILE_RE = re.compile(r"bundle_([1-9][0-9]*)_([0-9a-f]{16})\.json")

    def __init__(self, store_dir: Path | str, *, max_bytes: int | None = None, domain=None, max_generations: int = 20):
        self.store_dir = Path(store_dir)
        if self.store_dir.is_symlink():
            raise ValueError("symlink store rejected")
        self.max_bytes = MAX_BUNDLE_BYTES if max_bytes is None else max_bytes
        if type(self.max_bytes) is not int or self.max_bytes <= 0:
            raise ValueError("invalid store budget")
        if type(max_generations) is not int or max_generations < 2 or max_generations > 100:
            raise ValueError("invalid max_generations")
        self.max_generations = max_generations
        self.store_dir.mkdir(parents=True, exist_ok=True)
        self.latest_link = self.store_dir / "latest.json"
        self.previous_link = self.store_dir / "previous.json"
        self.lock_file = self.store_dir / ".publish.lock"
        from app.workspace.sync_domain import SyncDomain
        self._own_domain = domain is None
        self.domain = domain or SyncDomain(self.store_dir, max_bytes=self.max_bytes)

    def _load_file(self, path: Path, *, expected_id: str | None = None,
                   force_disk: bool = False) -> dict[str, Any] | None:
        global _LAST_SINGLE_READ
        match = self.FILE_RE.fullmatch(path.name)
        if not match or path.parent != self.store_dir or path.is_symlink():
            return None
        try:
            st = path.stat()
            if st.st_size > self.max_bytes:
                return None
            key = (str(path), st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
            with _BUNDLE_CACHE_LOCK:
                if force_disk:
                    # A failed byte proof overrides even a matching stat tuple.
                    _BUNDLE_CACHE.pop(key, None)
                cached = _BUNDLE_CACHE.get(key) if _BUNDLE_CACHE_MAX else None
                if cached is not None:
                    _BUNDLE_CACHE.move_to_end(key)
                    value, identity = cached
                else:
                    raw = path.read_bytes()
                    after = path.stat()
                    if path.is_symlink() or (after.st_dev, after.st_ino, after.st_size,
                                            after.st_mtime_ns, after.st_ctime_ns) != key[1:]:
                        return None
                    # In one-entry mode avoid holding two parsed generations
                    # during a miss. Only the in-memory copy is evicted.
                    if _BUNDLE_CACHE_MAX == 1:
                        _BUNDLE_CACHE.clear()
                    checksum = hashlib.sha256(raw).digest() if force_disk and _BUNDLE_CACHE_MAX else None
                    value = json.loads(raw)
                    del raw
                    if not verify_bundle_integrity(value):
                        return None
                    manifest = value["manifest"]
                    identity = digest(manifest)
                    if str(manifest["sequence"]) != match[1] or identity[:16] != match[2]:
                        return None
                    if checksum is not None:
                        # A writer only needs metadata. Keep the byte proof, not a
                        # second parsed tree alongside the incoming generation.
                        self._remember_locked(path, checksum, manifest, identity)
                    elif _BUNDLE_CACHE_MAX:
                        for stale in [k for k in _BUNDLE_CACHE if k[0] == key[0]]:
                            del _BUNDLE_CACHE[stale]
                        _BUNDLE_CACHE[key] = (value, identity)
                        while len(_BUNDLE_CACHE) > _BUNDLE_CACHE_MAX:
                            _BUNDLE_CACHE.popitem(last=False)
                if _BUNDLE_CACHE_MAX == 1 and not force_disk:
                    _LAST_SINGLE_READ = monotonic()
            if expected_id is not None and identity != expected_id:
                return None
            return value
        except (OSError, ValueError, TypeError, KeyError, RecursionError):
            return None

    @staticmethod
    def _acceptance_history(pointer: dict[str, Any]) -> list[dict[str, Any]]:
        """Proof is committed atomically with latest, never inferred from old files.

        Legacy pointers prove only their own identity. The bounded history is
        NOT a permanent audit archive: a pruned identity cannot be restored.
        """
        own = {"sequence": pointer["sequence"], "bundle_id": pointer["bundle_id"]}
        if type(own["sequence"]) is not int or own["sequence"] <= 0:
            raise ValueError("invalid acceptance sequence")
        if "acceptance_history_version" not in pointer and "accepted" not in pointer:
            return [own]
        if pointer.get("acceptance_history_version") != ACCEPTANCE_HISTORY_VERSION:
            raise ValueError("invalid acceptance history version")
        records = pointer.get("accepted")
        if not isinstance(records, list) or not 1 <= len(records) <= ACCEPTANCE_HISTORY_LIMIT:
            raise ValueError("invalid acceptance history")
        last = 0
        for record in records:
            if (not isinstance(record, dict) or set(record) != {"sequence", "bundle_id"}
                    or type(record["sequence"]) is not int or record["sequence"] <= last
                    or not isinstance(record["bundle_id"], str)
                    or not re.fullmatch(r"[0-9a-f]{64}", record["bundle_id"])):
                raise ValueError("invalid acceptance identity")
            last = record["sequence"]
        if records[-1] != own:
            raise ValueError("acceptance history does not match pointer")
        return records

    @staticmethod
    def _remember_locked(path: Path, checksum: bytes, manifest: dict, identity: str) -> None:
        """Caller holds _BUNDLE_CACHE_LOCK and has validated the exact bytes."""
        key = (str(path), checksum)
        _GENERATION_PROOFS[key] = (identity, manifest["sequence"], manifest["generated_at"], manifest["expires_at"])
        _GENERATION_PROOFS.move_to_end(key)
        while len(_GENERATION_PROOFS) > 100:
            _GENERATION_PROOFS.popitem(last=False)

    def _budget_manifest(self, path: Path, expected_id: str | None = None) -> dict | None:
        """Recheck exact on-disk bytes before protecting or evicting a generation."""
        if not self.FILE_RE.fullmatch(path.name) or path.parent != self.store_dir or path.is_symlink():
            return None
        if _BUNDLE_CACHE_MAX:
            try:
                before = path.stat()
                if before.st_size > self.max_bytes or not path.is_file():
                    return None
                with path.open("rb") as handle:
                    checksum = hashlib.file_digest(handle, "sha256").digest()
                with _BUNDLE_CACHE_LOCK:
                    proof = _GENERATION_PROOFS.get((str(path), checksum))
                # Recheck after any wait for the shared cache lock.
                after = path.stat()
                if (path.is_symlink() or not os.path.samestat(before, after)
                        or before.st_size != after.st_size or before.st_mtime_ns != after.st_mtime_ns
                        or before.st_ctime_ns != after.st_ctime_ns):
                    return None
            except OSError:
                return None
            if proof is not None:
                identity, sequence, generated, expires = proof
                if expected_id is not None and identity != expected_id:
                    return None
                return {"sequence": sequence, "generated_at": generated, "expires_at": expires}
        # Restart, cache miss or changed bytes: apply all original checks.
        value = self._load_file(path, expected_id=expected_id, force_disk=True)
        return value["manifest"] if value is not None else None

    def _load_pointer(self, path: Path, *, for_budget: bool = False,
                      expected_id: str | None = None) -> dict[str, Any] | None:
        try:
            if path.is_symlink() or path.stat().st_size > 65536:
                return None
            pointer = json.loads(path.read_bytes())
            if not isinstance(pointer, dict):
                return None
            name = pointer.get("bundle_file")
            identity = pointer.get("bundle_id")
            if not isinstance(name, str) or not self.FILE_RE.fullmatch(name):
                return None
            if not isinstance(identity, str) or not re.fullmatch(r"[0-9a-f]{64}", identity):
                return None
            # A different ID is enough to rule out the current generation. A match
            # still needs the complete pointer, content and history checks below.
            if expected_id is not None and identity != expected_id:
                return None
            if for_budget:
                manifest = self._budget_manifest(self.store_dir / name, identity)
            else:
                value = self._load_file(self.store_dir / name, expected_id=identity)
                manifest = value["manifest"] if value is not None else None
            if manifest is None:
                return None
            if any(pointer.get(key) != manifest[key] for key in ("sequence", "generated_at", "expires_at")):
                return None
            self._acceptance_history(pointer)
            return pointer
        except (OSError, ValueError, TypeError, KeyError):
            return None

    def _atomic(self, path: Path, data: bytes) -> None:
        if self.domain is not None:
            self.domain.reserve(len(data))
        temp = self.store_dir / f".pending-{uuid.uuid4().hex}"
        try:
            with temp.open("xb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)

    @staticmethod
    def _discard_obsolete(evictions: list[tuple[Path, os.stat_result]]) -> None:
        for path, expected in evictions:
            actual = path.lstat()
            if (path.is_symlink() or not os.path.samestat(actual, expected)
                    or actual.st_size != expected.st_size or actual.st_mtime_ns != expected.st_mtime_ns
                    or actual.st_ctime_ns != expected.st_ctime_ns):
                raise ValueError("generation changed during reclamation")
            path.unlink()

    def _budget_plan(self, target: Path, size: int, current: dict | None,
                     extra: int) -> list[tuple[Path, os.stat_result]]:
        files = [p for p in self.store_dir.glob("bundle_*.json") if self.FILE_RE.fullmatch(p.name)]
        if any(p.is_symlink() for p in files):
            raise ValueError("symlink generation rejected")
        previous = self._load_pointer(self.previous_link, for_budget=True) if self.previous_link.exists() else None
        if self.previous_link.exists() and previous is None:
            raise ValueError("invalid previous generation pointer")
        protected = {target.name}
        for pointer in (current, previous):
            if pointer:
                protected.add(pointer["bundle_file"])
        cutoff = min((p["sequence"] for p in (current, previous) if p), default=0)
        # Only complete, validated cache generations older than BOTH rollback pointers
        # are reclaimable. Unknown files, orphan future candidates and evidence remain.
        total = self.domain.used_bytes() + self.domain.held_bytes + extra
        count = len(files) + (0 if target.exists() else 1)
        evict = []
        # Keep enough generations for a full trading day of slots (~12–20).
        max_keep = getattr(self, "max_generations", 20)
        for path in sorted(files, key=lambda p: int(self.FILE_RE.fullmatch(p.name)[1])):
            if total <= self.domain.max_bytes and count <= max_keep:
                break
            if path.name in protected or int(self.FILE_RE.fullmatch(path.name)[1]) >= cutoff:
                continue
            # The name only determines inspection order. Never evict by name alone.
            snapshot = path.lstat()
            if self._budget_manifest(path) is None:
                continue
            total -= snapshot.st_size
            count -= 1
            evict.append((path, snapshot))
        if size > self.max_bytes or total > self.domain.max_bytes:
            raise ValueError("store capacity exceeded")
        return evict

    @staticmethod
    def _receipt(manifest: dict, identity: str, status: str) -> dict[str, Any]:
        return {"bundle_id": identity, "manifest_hash": identity, "status": status,
                "sequence": manifest["sequence"], "received_at": datetime.now(timezone.utc).isoformat()}

    def publish(self, bundle: dict[str, Any], *, now: datetime | None = None) -> dict[str, Any]:
        if self._own_domain:
            self.domain.max_bytes = self.max_bytes
        with self.domain.locked():
            return self._publish(bundle, now=now)

    def _publish(self, bundle: dict[str, Any], *, now: datetime | None = None) -> dict[str, Any]:
        if not isinstance(bundle, dict):
            raise ValueError("invalid bundle")
        lock = LocalRunLock(self.lock_file)
        if not lock.acquire(reclaim_stale=False):
            import time
            for _ in range(20):
                time.sleep(0.05)
                if lock.acquire(reclaim_stale=False):
                    break
            else:
                raise ValueError("publish lock contention timeout")
        try:
            if any(path.is_symlink() for path in (self.latest_link, self.previous_link)):
                raise ValueError("symlink publication path rejected")
            current = self._load_pointer(self.latest_link, for_budget=True) if self.latest_link.exists() else None
            if self.latest_link.exists() and current is None:
                raise ValueError("invalid latest generation pointer")
            if current is None and self.previous_link.exists():
                raise ValueError("latest generation pointer missing from established store")
            history = self._acceptance_history(current) if current else []
            if current and "acceptance_history_version" not in current and self.previous_link.exists():
                # Upgrade only validated pointer evidence; orphan cache files prove nothing.
                previous = self._load_pointer(self.previous_link, for_budget=True)
                if previous is None:
                    raise ValueError("invalid previous generation pointer")
                if previous["sequence"] < current["sequence"]:
                    history = [{"sequence": previous["sequence"], "bundle_id": previous["bundle_id"]}, *history]
            # Validate the caller's object only after both locks and potentially
            # blocking pointer reads. The request owns this object. Freeze any
            # bytes to be written now, before further filesystem operations.
            manifest = validate_bundle_manifest(bundle.get("manifest", {}))
            if not verify_bundle_integrity(bundle):
                raise ValueError("bundle parts integrity verification failed")
            manifest_dict = bundle["manifest"]
            identity = digest(manifest_dict)
            target = self.store_dir / f"bundle_{manifest.sequence}_{identity[:16]}.json"
            if target.is_symlink():
                raise ValueError("symlink publication path rejected")
            if current is not None:
                if manifest.sequence < current["sequence"]:
                    if {"sequence": manifest.sequence, "bundle_id": identity} not in history:
                        raise ValueError("historical identity was not accepted or proof was pruned")
                    # Only an exact receiver-accepted identity may be restored. Expiry
                    # does not revoke historical evidence; neither pointer is promoted.
                    if target.exists():
                        existing = self._load_file(target, expected_id=identity)
                        if existing is None or digest(existing["manifest"]) != identity:
                            raise ValueError("immutable bundle collision")
                        return self._receipt(manifest_dict, identity, "already_accepted")
                    # Structural-only check: expiry is irrelevant for historical evidence.
                    data = canonical(bundle)
                    extra = len(data)
                    evict = self._budget_plan(target, len(data), current, extra)
                    self._discard_obsolete(evict)
                    self.domain.reserve(extra)
                    try:
                        self._atomic(target, data)
                    except OSError:
                        target.unlink(missing_ok=True)
                        raise
                    return self._receipt(manifest_dict, identity, "already_accepted")
                if manifest.sequence == current["sequence"]:
                    if identity == current["bundle_id"]:
                        return self._receipt(manifest_dict, identity, "already_accepted")
                    raise ValueError("bundle sequence already accepted with different identity")
            # A same-identity retry above is only a receipt lookup. Every new activation
            # uses receiver time; stored expired generations remain readable as STALE.
            activation_time = now or datetime.now(timezone.utc)
            if not manifest.valid_at(activation_time):
                raise ValueError("bundle expired or generated in future")
            data = canonical(bundle)
            if target.exists() and target.read_bytes() != data:
                raise ValueError("immutable bundle collision")
            old_latest = self.latest_link.read_bytes() if self.latest_link.exists() else None
            old_previous = self.previous_link.read_bytes() if self.previous_link.exists() else None
            created = not target.exists()
            accepted = [*history, {"sequence": manifest.sequence, "bundle_id": identity}]
            pointer = {"bundle_file": target.name, "bundle_id": identity, "sequence": manifest.sequence,
                       "generated_at": manifest.generated_at, "expires_at": manifest.expires_at,
                       "acceptance_history_version": ACCEPTANCE_HISTORY_VERSION,
                       "accepted": accepted[-ACCEPTANCE_HISTORY_LIMIT:]}
            pointer_data = canonical(pointer)
            if len(pointer_data) > 65536:
                raise ValueError("acceptance history exceeds pointer limit")
            extra = ((len(data) if created else 0) + len(pointer_data)
                     + (len(canonical(current)) if current else 0))
            evict = self._budget_plan(target, len(data), current, extra)
            # GC precedes the new temporary file: no transient budget overdraft.
            # On later publication failure only obsolete caches may be gone; the
            # pre-existing current/previous pair remains intact and recoverable.
            self._discard_obsolete(evict)
            self.domain.reserve(extra)
            try:
                if created:
                    self._atomic(target, data)
                if current is not None:
                    self._atomic(self.previous_link, canonical(current))
                self._atomic(self.latest_link, pointer_data)
            except OSError:
                for path, payload in ((self.previous_link, old_previous), (self.latest_link, old_latest)):
                    if payload is None:
                        path.unlink(missing_ok=True)
                    elif not path.exists() or path.read_bytes() != payload:
                        self._atomic(path, payload)
                if created:
                    target.unlink(missing_ok=True)
                raise
            if _BUNDLE_CACHE_MAX:
                checksum = hashlib.sha256(data).digest()
                with _BUNDLE_CACHE_LOCK:
                    self._remember_locked(target, checksum, pointer, identity)
            return self._receipt(manifest_dict, identity, "accepted")
        finally:
            lock.release()

    def load_previous_bundle(self) -> dict[str, Any] | None:
        if self.latest_link.is_symlink():
            return None
        pointer = self._load_pointer(self.previous_link)
        if pointer:
            bundle = self._load_file(self.store_dir / pointer["bundle_file"], expected_id=pointer["bundle_id"])
            if bundle:
                return {**bundle, "historical_identity": True}
        return None

    def load_current(self, *, expected_id: str | None = None) -> dict[str, Any] | None:
        pointer = self._load_pointer(self.latest_link, expected_id=expected_id)
        if pointer is None:
            return None
        return self._load_file(self.store_dir / pointer["bundle_file"], expected_id=pointer["bundle_id"])

    def load_bundle(self, generation: str | int | None = None) -> dict[str, Any] | None:
        if generation is None:
            return self.load_current()
        text = str(generation).strip()
        sequence_alias = bool(GEN_SEQ_RE.fullmatch(text))
        hash_alias = type(generation) is not int and bool(GEN_HASH_RE.fullmatch(text))
        if not sequence_alias and not hash_alias:
            return None
        # Decimal sequences have no hash-width limit. A numeric string can be
        # both a sequence and a hash alias (even at 64 digits); reject ambiguity
        # after validating both candidates. Explicit integers select only sequences.
        matches = []
        for path in self.store_dir.glob("bundle_*.json"):
            name = self.FILE_RE.fullmatch(path.name)
            # Filenames select candidates only. Content, full identity and
            # alias ambiguity still require verification.
            if name is None or not (
                (sequence_alias and name[1] == text)
                or (hash_alias and name[2] == text[:16].lower())
            ):
                continue
            value = self._load_file(path)
            if value is None:
                continue
            manifest = value["manifest"]
            identity = digest(manifest)
            matched = ((sequence_alias and str(manifest["sequence"]) == text)
                       or (hash_alias and identity.startswith(text.lower())))
            if matched:
                matches.append(value)
        # Sequence and short hash aliases must be unambiguous. No fallback to latest.
        return matches[0] if len(matches) == 1 else None


class LocalDisplayReader:
    CONTEXT_READ_VERSION = "local-display-context-read-v1"

    def __init__(self, store: LocalDisplayStore, *, code_sha: str | None = None, config_hash: str | None = None):
        self.store = store
        self.code_sha, self.config_hash = code_sha, config_hash

    def _is_current(self, manifest: dict[str, Any]) -> bool:
        identity = digest(manifest)
        if isinstance(self.store, LocalDisplayStore):
            current = self.store.load_current(expected_id=identity)
        else:
            current = self.store.load_bundle(None)
        return (current is not None and not current.get("historical_identity")
                and digest(current["manifest"]) == identity)

    def load_bundle(self, generation, *, recover: bool = True):
        bundle = self.store.load_bundle(generation)
        if bundle is None and generation is None and recover:
            bundle = self.store.load_previous_bundle()
        if bundle is not None and generation is not None and not self._is_current(bundle["manifest"]):
            bundle = {**bundle, "historical_identity": True}
        if bundle is not None and self.code_sha is not None:
            manifest = bundle.get("manifest", {})
            matched = (manifest.get("code_sha") == self.code_sha and manifest.get("config_hash") == self.config_hash
                       and bool(self.code_sha) and bool(self.config_hash))
            if not matched:
                if generation is None:
                    return None
                bundle = {**bundle, "historical_identity": True}
        return bundle

    def read_overview(
        self,
        horizon: int = 1,
        offset: int = 0,
        limit: int = 100,
        theme: str | None = None,
        generation: str | int | None = None,
    ) -> dict[str, Any]:
        if horizon not in DEFAULT_RESEARCH_HORIZONS:
            raise ValueError("unsupported horizon")
        bundle = self.load_bundle(generation)
        if not bundle:
            return {
                "rows": [],
                "total": 0,
                "as_of": datetime.now(timezone.utc).isoformat(),
                "snapshot_id": None,
                "read_model_version": CONTRACT_VERSION,
                "contains_mock": False,
                "is_stale": True,
                "research_source": "local_bundle",
                "index_history_available": False,
                "consumer_contract_version": CONSUMER_VERSION,
                "reason": "local_display_generation_unavailable",
            }

        manifest = bundle.get("manifest", {})
        is_stale = bundle_is_stale(bundle)

        ov_part = bundle.get("parts", {}).get("overview", {})
        rows = [dict(row) for row in ov_part.get("rows", [])]
        if theme:
            rows = [r for r in rows if r.get("theme_l1") == theme or r.get("theme_l2") == theme]

        total = len(rows)
        sliced_rows = rows[offset : offset + limit]

        return {
            "rows": sliced_rows,
            "total": total,
            "as_of": ov_part.get("generated_at"),
            "generated_at": manifest.get("generated_at"),
            "offset": offset,
            "limit": limit,
            "themes": sorted({str(row["theme_l1"]) for row in rows if row.get("theme_l1")}),
            "snapshot_id": ov_part.get("snapshot_id"),
            "read_model_version": CONTRACT_VERSION,
            "contains_mock": ov_part.get("contains_mock", False),
            "sector_timing": ov_part.get("sector_timing", {}),
            "generation": manifest.get("sequence"),
            "is_stale": is_stale,
            "research_source": "local_bundle",
            "index_history_available": False,
            "consumer_contract_version": CONSUMER_VERSION,
            **_input_observation_metadata(manifest),
        }

    def read_decision_board(
        self,
        horizon: int = 1,
        snapshot_id: str | None = None,
        generation: str | int | None = None,
    ) -> dict[str, Any] | None:
        if horizon not in DEFAULT_RESEARCH_HORIZONS:
            raise ValueError("unsupported horizon")
        bundle = self.load_bundle(generation)
        if not bundle:
            return None

        manifest = bundle.get("manifest", {})
        is_stale = bundle_is_stale(bundle)

        ov_part = bundle.get("parts", {}).get("overview", {})
        if snapshot_id is not None and str(ov_part.get("snapshot_id")) != snapshot_id:
            return None
        captured_horizon = ov_part.get("horizon", 1)
        rows = [{**row, "forecast": (row.get("forecasts") or {}).get(str(horizon)),
                 "grade": row.get("grade", "数据异常") if horizon == captured_horizon else "数据异常",
                 "grade_reason": row.get("grade_reason") if horizon == captured_horizon else "selected_horizon_grade_not_published"}
                for row in ov_part.get("rows", [])]
        generated_at = ov_part.get("generated_at") or manifest.get("generated_at")
        trade_date = ov_part.get("target_trade_date")
        if not trade_date and generated_at:
            trade_date = generated_at[:10]

        counts: dict[str, int] = {}
        for r in rows:
            g = r.get("grade", "数据异常")
            counts[g] = counts.get(g, 0) + 1

        return {
            "snapshot_id": ov_part.get("snapshot_id") or str(manifest.get("sequence")),
            "generated_at": generated_at,
            "target_trade_date": trade_date,
            "generation": manifest.get("sequence"),
            "selected_horizon": horizon,
            "decision_horizon": captured_horizon,
            "horizons": list(DEFAULT_RESEARCH_HORIZONS),
            "as_of": generated_at,
            "freshness": "stale" if is_stale else "fresh",
            "data_status": {"freshness": "stale" if is_stale else "fresh"},
            "source_status": {"freshness": "stale" if is_stale else "fresh", "actionable": False},
            "read_model_version": CONTRACT_VERSION,
            "current_board_read_contract": "local-display-v2",
            "read_contract": "historical_identity" if bundle.get("historical_identity") else "version_matched",
            "counts": counts,
            "rows": rows,
            "sector_timing": ov_part.get("sector_timing", {}),
            "research_only": True,
            "actionable": False,
            "automatic_orders": False,
            **_input_observation_metadata(manifest),
        }

    def read_instrument_detail(
        self,
        code: str,
        user_id: int | None = None,
        generation: str | int | None = None,
        *,
        now: datetime | None = None,
    ) -> dict[str, Any] | None:
        bundle = self.load_bundle(generation)
        if not bundle:
            return None

        details = bundle.get("parts", {}).get("details", {})
        detail = details.get(code.upper())
        if not detail:
            return None

        # Clean detail of any private holding/avg_cost info before return
        clean_detail = {k: v for k, v in detail.items() if k not in {"avg_cost", "trades", "account_id", "input_observation"}}
        now = now or datetime.now(timezone.utc)
        stale = bundle_is_stale(bundle, now=now)
        if isinstance(clean_detail.get("quote"), dict):
            clean_detail["quote"] = quote_display_state(clean_detail["quote"], expired=stale, now=now)
        return {
            **clean_detail,
            "generation": bundle.get("manifest", {}).get("sequence"),
            "is_stale": stale,
            "research_source": "local_bundle",
            "consumer_contract_version": CONSUMER_VERSION,
            "read_model_version": CONTRACT_VERSION,
            **_input_observation_metadata(bundle.get("manifest", {})),
        }

    def read_index_chart(
        self,
        context_id: str,
        interval: str = "1d",
        limit: int = 500,
        generation: str | int | None = None,
    ) -> dict[str, Any] | None:
        bundle = self.load_bundle(generation)
        if not bundle:
            return None
        idx_charts = bundle.get("parts", {}).get("index_charts", {})
        from app.providers.index_history import INDEX_CODES
        candidates = [
            context_id,
            context_id.upper(),
            INDEX_CODES.get(context_id),
            INDEX_CODES.get(context_id.lower()),
        ]
        chart = None
        for cand in candidates:
            if cand and cand in idx_charts:
                chart = idx_charts[cand]
                break
        if not chart:
            return None
        chart_copy = dict(chart)
        bars = chart_copy.get("bars", [])
        if len(bars) > limit:
            bars = bars[-limit:]
        return {
            **chart_copy,
            "interval": interval,
            "bars": bars,
            "generation": bundle.get("manifest", {}).get("sequence"),
            "read_model_version": CONTRACT_VERSION,
            "provider_called": False,
            "actionable": False,
            "research_only": True,
        }

    def read_chart_data(
        self,
        code: str,
        interval: str = "1d",
        limit: int = 250,
        generation: str | int | None = None,
        as_of: str | datetime | None = None,
    ) -> dict[str, Any] | None:
        if interval not in {"1d", "1w", "1mo", "30m", "60m"}:
            raise ValueError("unsupported_chart_interval")

        bundle = self.load_bundle(generation)
        if not bundle:
            return None

        charts = bundle.get("parts", {}).get("charts", {})
        chart = charts.get(code.upper())
        if not chart:
            return None

        chart_copy = dict(chart)
        captured_at = bundle.get("manifest", {}).get("generated_at")
        if as_of is not None and _parse_iso(str(as_of)) != _parse_iso(captured_at):
            raise ValueError("generation_time_mismatch")
        # Aggregation belongs to the producer; absent periods are explicitly unavailable.
        if interval != "1d":
            chart_copy = bundle.get("parts", {}).get("chart_periods", {}).get(code.upper(), {}).get(interval)
            if not isinstance(chart_copy, dict):
                return None

        bars = chart_copy.get("bars", [])
        if len(bars) > limit:
            bars = bars[-limit:]

        return {
            **chart_copy,
            "interval": interval,
            "bars": bars,
            "generation": bundle.get("manifest", {}).get("sequence"),
            "read_model_version": CONTRACT_VERSION,
        }

    @staticmethod
    def _panel_metadata(bundle: dict[str, Any] | None) -> dict[str, Any]:
        return {"generation": bundle["manifest"]["sequence"] if bundle else None,
                "research_source": "local_bundle", "consumer_contract_version": CONSUMER_VERSION,
                "is_stale": bundle_is_stale(bundle), "actionable": False}

    def read_sectors(self, generation: str | int | None = None) -> dict[str, Any]:
        bundle = self.load_bundle(generation)
        if not bundle:
            return {**self._panel_metadata(None), "sectors": [], "boards": [], "available": False,
                    "availability": "unavailable", "reason": "local_display_generation_unavailable"}
        part = bundle.get("parts", {}).get("sectors", {})
        rows = part.get("sectors", [])
        result = {
            **self._panel_metadata(bundle), "sectors": rows,
            "boards": [{**row, "sector_pct_change": row.get("pct_change"),
                        "source_as_of": row.get("source_as_of") or row.get("trade_date"),
                        "breadth": row.get("breadth") or {name: row.get(field) for name, field in
                            (("up", "up_count"), ("down", "down_count"), ("flat", "flat_count"), ("total", "total_count"))}}
                       for row in rows],
            "available": part.get("availability") != "unavailable" and bool(rows),
            "availability": part.get("availability", "available" if rows else "unavailable"),
        }
        for key in ("reason", "refreshed_at", "refreshed_in_slot", "source_as_of"):
            if key in part:
                result[key] = part[key]
        return result

    def read_market_context(self, generation: str | int | None = None) -> list[dict[str, Any]] | None:
        bundle = self.load_bundle(generation, recover=False)
        if not bundle:
            return None
        part = bundle.get("parts", {}).get("market_context")
        if not part or not isinstance(part.get("items"), list) or not part["items"]:
            return None
        return list(part["items"])

    def read_us_markets_research_view(
        self, generation: str | int | None = None, *, now: datetime | None = None,
    ) -> dict[str, Any]:
        """Research-only US markets block published in the pinned bundle (never a provider call)."""
        from app.us_markets_research.store import read_envelope
        now = now or datetime.now(timezone.utc)
        bundle = self.load_bundle(generation)
        manifest = bundle.get("manifest", {}) if bundle else {}
        part = bundle.get("parts", {}).get("us_markets_research") if bundle else None
        if not bundle:
            reason = "local_display_generation_unavailable" if generation is not None else "local_bundle_unavailable"
        elif not isinstance(part, dict):
            reason = "us_markets_research_not_published"
        else:
            reason = None
        expired = bundle_expired(bundle, now=now)
        historical = bool(bundle and bundle.get("historical_identity"))
        return read_envelope(part if isinstance(part, dict) else None, reason, now=now, extra={
            "generation": manifest.get("sequence"), "requested_generation": generation,
            "generated_at": manifest.get("generated_at"), "expires_at": manifest.get("expires_at"),
            "is_expired": expired, "historical_identity": historical,
            "is_stale": not bundle or historical or bool(expired),
            "research_source": "local_bundle", "read_model_version": CONTRACT_VERSION})

    def read_market_context_view(
        self, generation: str | int | None = None, *, now: datetime | None = None,
    ) -> dict[str, Any]:
        """Versioned read envelope; publication state and expiry are independent.

        ``as_of`` is the captured bundle time, while ``read_at`` is the read clock.
        No read-time label changes source observations or their qualification.
        The legacy list method remains available for existing callers.
        """
        now = now or datetime.now(timezone.utc)
        bundle = self.load_bundle(generation)
        manifest = bundle.get("manifest", {}) if bundle else {}
        part = bundle.get("parts", {}).get("market_context") if bundle else None
        items = [dict(row) for row in part.get("items", []) if isinstance(row, dict)] if isinstance(part, dict) else []
        if not bundle:
            availability, reason = "unavailable", "local_display_generation_unavailable" if generation is not None else "local_bundle_unavailable"
        elif not isinstance(part, dict):
            availability, reason = "unpublished", "market_context_not_published"
        else:
            availability = part.get("availability") or ("available" if items else "unavailable")
            reason = part.get("reason") or (None if items else "market_context_empty")
        historical = bool(bundle and bundle.get("historical_identity"))
        expired = bundle_expired(bundle, now=now)
        stale = not bundle or historical or bool(expired)
        return {
            "items": items,
            "available": bool(items) and availability not in {"unavailable", "unpublished"},
            "availability": availability,
            "reason": reason,
            **{key: part.get(key) if isinstance(part, dict) else None
               for key in ("source_as_of", "refreshed_at", "refreshed_in_slot")},
            "generation": manifest.get("sequence"),
            "requested_generation": generation,
            "as_of": manifest.get("generated_at"),
            "generated_at": manifest.get("generated_at"),
            "expires_at": manifest.get("expires_at"),
            "read_at": now.isoformat(),
            "is_stale": stale,
            "is_expired": expired,
            "historical_identity": historical,
            "read_model_version": CONTRACT_VERSION,
            "read_contract": self.CONTEXT_READ_VERSION,
            "research_source": "local_bundle",
            "index_history_available": False,
            "provider_called": False,
            "actionable": False,
            "research_only": True,
            "calibration_status": "not_calibrated",
        }
