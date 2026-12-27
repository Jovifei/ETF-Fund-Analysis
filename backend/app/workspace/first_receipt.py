"""One bounded, authenticated copy of the current generation's original receipt."""
import base64
import hmac
import json
import logging
from datetime import datetime

from app.workspace.shadow_bundle import canonical, digest


HEADER = "X-ETF-First-Receipt"
_LIMIT = 1024
_CONTEXT = b"local-display-v2:first-receipt:v1\0"
_log = logging.getLogger(__name__)


def _tag(key: str, payload: bytes) -> bytes:
    if not isinstance(key, str) or len(key) < 32:
        raise ValueError("receipt verification unavailable")
    return hmac.digest(key.encode("utf-8"), _CONTEXT + payload, "sha256")


def _seal(receipt: dict, key: str) -> bytes:
    payload = canonical(receipt)
    return base64.b64encode(_tag(key, payload) + payload)


def recover_first(proof: str, manifest: dict, repeat: dict, key: str) -> dict:
    """A duplicate alone, or the time of a retry, never supplies the original time."""
    if not isinstance(proof, str) or not 0 < len(proof) <= _LIMIT:
        raise ValueError("invalid original receipt size")
    raw = base64.b64decode(proof, validate=True)
    tag, payload = raw[:32], raw[32:]
    if base64.b64encode(raw).decode("ascii") != proof or not hmac.compare_digest(tag, _tag(key, payload)):
        raise ValueError("invalid original receipt authentication")
    original = json.loads(payload)
    identity = digest(manifest)
    if (not isinstance(original, dict) or repeat.get("status") != "already_accepted"
            or repeat.get("bundle_id") != identity or repeat.get("manifest_hash") != identity
            or type(repeat.get("sequence")) is not int or repeat["sequence"] != manifest["sequence"]
            or not isinstance(original.get("received_at"), str)
            or payload != canonical({**repeat, "status": "accepted", "received_at": original["received_at"]})):
        raise ValueError("original receipt identity mismatch")
    first = datetime.fromisoformat(original["received_at"])
    generated = datetime.fromisoformat(manifest["generated_at"])
    expires = datetime.fromisoformat(manifest["expires_at"])
    repeated = datetime.fromisoformat(repeat["received_at"])
    if (any(t.utcoffset() is None for t in (generated, first, expires, repeated))
            or not generated <= first < expires or first > repeated):
        raise ValueError("invalid original receipt time")
    return original


def current_proof(store, manifest: dict, receipt: dict, key: str) -> str | None:
    """Called after publication under the API's sync-domain writer lock."""
    path = store.store_dir / "first-receipt.v1"
    try:
        if path.is_symlink():
            raise ValueError("unsafe original receipt path")
        if receipt["status"] == "accepted":
            proof = _seal(receipt, key)
            if len(proof) > _LIMIT:
                raise ValueError("original receipt too large")
            # The existing atomic writer reserves the temporary copy, including
            # the old file in the domain budget. Never write on a replay.
            store._atomic(path, proof)
        elif receipt["status"] == "already_accepted" and path.is_file():
            with path.open("rb") as handle:
                value = handle.read(_LIMIT + 1).decode("ascii")
            recover_first(value, manifest, receipt, key)
            return value
    except (OSError, ValueError) as exc:
        # The generation is already committed. Keep the real response, never
        # turn a missing or unusable proof into an invented first timestamp.
        _log.warning("original receipt unavailable for local-display retry (%s)", type(exc).__name__)
    return None
