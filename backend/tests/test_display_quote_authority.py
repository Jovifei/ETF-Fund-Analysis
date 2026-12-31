"""One authority for published-quote freshness across every local-bundle consumer.

Every case derives its clock inside the test: a module-level timestamp would age past
the 600-second observation window while the full suite is still running.
"""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.core.config import Settings
from app.workspace import read_model
from app.workspace.local_display_contract import compute_parts_hashes
from app.workspace.local_display_read import LocalDisplayReader, LocalDisplayStore, quote_display_state


def bundle(now, sequence, quote, *, expires_in=timedelta(hours=1)):
    parts = {
        "overview": {"rows": [], "generated_at": now.isoformat()},
        "details": {"510300.SH": {"quote": quote}},
        "charts": {},
        "sectors": {"sectors": []},
        "market_context": {"items": [], "availability": "unavailable", "reason": "optional_refresh_failed"},
    }
    return {"manifest": {"contract_version": "local-display-v2", "code_sha": "a" * 40,
                         "config_hash": "b" * 64, "sequence": sequence,
                         "generated_at": now.isoformat(), "expires_at": (now + expires_in).isoformat(),
                         "actionable": False, "universe": ["510300.SH"],
                         "parts_hashes": compute_parts_hashes(parts)}, "parts": parts}


def settings_for(root):
    return Settings(_env_file=None, workspace_research_source="local_bundle", market_provider="mock",
                    local_display_v2_store_root=str(root), local_display_v2_max_bytes=64 * 1024 * 1024,
                    shadow_sync_code_sha="a" * 40, shadow_sync_config_hash="b" * 64)


def quote(now, *, age):
    return {"status": "observed", "is_realtime": True, "price": 3.5,
            "source_time": (now - age).isoformat(), "actionable": False}


def test_detail_and_pricing_agree_when_quote_outlives_the_observation_window(tmp_path):
    """A bundle inside its publication TTL can still hold hours-old quotes (weekend).

    The detail page and the watchlist/holdings pricing path must reach the same
    verdict from one threshold instead of two independent ones.
    """
    now = datetime.now(timezone.utc)
    LocalDisplayStore(tmp_path).publish(bundle(now, 1, quote(now, age=timedelta(hours=5))), now=now)
    reader = LocalDisplayReader(LocalDisplayStore(tmp_path), code_sha="a" * 40, config_hash="b" * 64)
    detail = reader.read_instrument_detail("510300.SH")
    _, quotes, generation = read_model.local_bundle_pricing(settings_for(tmp_path))
    assert generation == 1
    assert quotes["510300.SH"]["status"] == "stale"
    assert detail["quote"]["status"] == quotes["510300.SH"]["status"] == "stale"
    assert detail["quote"]["is_realtime"] is False


def test_detail_and_pricing_keep_a_fresh_quote_observed(tmp_path):
    now = datetime.now(timezone.utc)
    LocalDisplayStore(tmp_path).publish(bundle(now, 1, quote(now, age=timedelta(seconds=20))), now=now)
    reader = LocalDisplayReader(LocalDisplayStore(tmp_path), code_sha="a" * 40, config_hash="b" * 64)
    detail = reader.read_instrument_detail("510300.SH")
    _, quotes, _ = read_model.local_bundle_pricing(settings_for(tmp_path))
    assert quotes["510300.SH"]["status"] == "observed"
    assert detail["quote"]["status"] == "observed"
    assert detail["quote"]["is_realtime"] is True


def test_expired_bundle_marks_quote_stale_in_both_paths(tmp_path):
    now = datetime.now(timezone.utc)
    LocalDisplayStore(tmp_path).publish(bundle(now, 1, quote(now, age=timedelta(seconds=20))), now=now)
    reader = LocalDisplayReader(LocalDisplayStore(tmp_path), code_sha="a" * 40, config_hash="b" * 64)
    later = now + timedelta(hours=3)
    detail = reader.read_instrument_detail("510300.SH", now=later)
    _, quotes, _ = read_model.local_bundle_pricing(settings_for(tmp_path), now=later)
    assert detail["is_stale"] is True
    assert detail["quote"]["status"] == quotes["510300.SH"]["status"] == "stale"


def test_recent_quote_is_historical_when_holdings_use_a_previous_bundle(tmp_path):
    now = datetime.now(timezone.utc)
    store = LocalDisplayStore(tmp_path)
    store.publish(bundle(now, 1, quote(now, age=timedelta(seconds=20))), now=now)
    store.publish(bundle(now, 2, quote(now, age=timedelta(seconds=5))), now=now)
    store.latest_link.write_bytes(b"invalid latest pointer")

    settings = settings_for(tmp_path)
    _, quotes, generation = read_model.local_bundle_pricing(settings, now=now)
    detail = LocalDisplayReader(store).read_instrument_detail("510300.SH", now=now)
    assert detail["generation"] == generation == 1
    assert detail["quote"]["status"] == quotes["510300.SH"]["status"] == "stale"
    assert quotes["510300.SH"]["is_realtime"] is False
    assert quotes["510300.SH"]["actionable"] is False


class _ManifestWithoutExpiry:
    def load_bundle(self, generation=None):
        now = datetime.now(timezone.utc)
        return {"manifest": {"sequence": 7, "generated_at": now.isoformat()},
                "parts": {"details": {"510300.SH": {"quote": quote(now, age=timedelta(seconds=20))}}}}


def test_unusable_expiry_fails_closed_instead_of_raising():
    detail = LocalDisplayReader(_ManifestWithoutExpiry()).read_instrument_detail("510300.SH")
    assert detail["is_stale"] is True
    assert detail["quote"]["status"] == "stale"
    assert detail["quote"]["is_realtime"] is False


@pytest.mark.parametrize("price", [None, 0, -2, False, True, float("inf"), float("nan")])
def test_invalid_quote_cannot_lend_its_move_to_a_historical_close(price):
    now = datetime.now(timezone.utc)
    observation = SimpleNamespace(
        price=price, pct_change=2.5, source="test", quote_time=now,
        timestamp_verified=True, degraded_reason=None, fetched_at=now, is_realtime=True,
    )
    current = read_model.quote_view(observation, SimpleNamespace(market_provider="composite"), as_of=now)
    assert current["status"] == "invalid"
    assert current["price"] is None and current["change_ratio"] is None
    assert not current["is_realtime"] and not current["actionable"]


@pytest.mark.parametrize("price", [None, 0, -2, True, "5", float("inf"), float("nan"), 10**309])
def test_old_bundle_invalid_quote_cannot_price_a_position(price):
    now = datetime.now(timezone.utc)
    raw = dict(quote(now, age=timedelta(seconds=3)), price=price, change_ratio=-0.05)
    projected = quote_display_state(raw, now=now, expired=False)
    assert projected["price"] is None
    assert projected["change_ratio"] is None
    assert projected["status"] == "invalid"
    assert not projected["is_realtime"] and not projected["actionable"]
    assert raw["price"] is price and raw["change_ratio"] == -0.05


@pytest.mark.parametrize("expired", [False, True])
@pytest.mark.parametrize("status,basis", [
    ("historical_close", None), ("observed", "historical_close"), ("stale", "historical_close"),
])
def test_historical_close_keeps_price_never_an_unrelated_quote_move(status, basis, expired):
    now = datetime.now(timezone.utc)
    raw = dict(quote(now, age=timedelta(seconds=3)), status=status, price_basis=basis, change_ratio=0.02)
    projected = quote_display_state(raw, now=now, expired=expired)
    assert projected["price"] == raw["price"]
    assert projected["change_ratio"] is None and not projected["is_realtime"]
    assert not projected["actionable"] and raw["change_ratio"] == 0.02


@pytest.mark.parametrize("move", [0, -0.01, 0.02])
def test_valid_observation_keeps_its_signed_move_even_when_expired(move):
    now = datetime.now(timezone.utc)
    raw = dict(quote(now, age=timedelta(seconds=3)), change_ratio=move)
    for expired in (False, True):
        projected = quote_display_state(raw, now=now, expired=expired)
        assert projected["change_ratio"] == move
        assert projected["is_realtime"] is (not expired)
        assert projected["status"] == ("stale" if expired else "observed")
        assert not projected["actionable"]


def test_detail_and_local_pricing_strip_a_legacy_fallback_move_without_rewriting_the_bundle(tmp_path):
    now = datetime.now(timezone.utc)
    raw = dict(quote(now, age=timedelta(seconds=1)), price_basis="historical_close",
               status="historical_close", change_ratio=0.03, is_realtime=False)
    packet = bundle(now, 1, raw)
    store = LocalDisplayStore(tmp_path)
    store.publish(packet, now=now)
    reader = LocalDisplayReader(store, code_sha="a" * 40, config_hash="b" * 64)
    code = packet["manifest"]["universe"][0]
    detail = reader.read_instrument_detail(code)
    original, quotes, generation = read_model.local_bundle_pricing(settings_for(tmp_path))
    assert generation == 1
    for projected in (detail["quote"], quotes[code]):
        assert projected["price"] == raw["price"]
        assert projected["change_ratio"] is None and not projected["is_realtime"]
    assert original["parts"]["details"][code]["quote"]["change_ratio"] == 0.03
    assert compute_parts_hashes(original["parts"]) == packet["manifest"]["parts_hashes"]


def test_missing_and_expired_historical_quotes_preserve_their_origin():
    missing = quote_display_state({"status": "missing", "price": None}, expired=False)
    assert missing["status"] == "missing" and missing["price"] is None
    old = {"status": "historical_close", "price": 2, "change_ratio": -0.03}
    expired = quote_display_state(old, expired=True)
    assert expired["status"] == "stale" and expired["price_basis"] == "historical_close"
    assert expired["change_ratio"] is None


@pytest.mark.parametrize("value", [True, "1.25", 10**309, float("inf"), float("nan")])
def test_a_price_does_not_make_a_malformed_move_valid(value):
    now = datetime.now(timezone.utc)
    current = SimpleNamespace(
        price=3.5, pct_change=value, source="test", quote_time=now, timestamp_verified=True,
        degraded_reason=None, fetched_at=now, is_realtime=True,
    )
    raw = dict(quote(now, age=timedelta(seconds=3)), change_ratio=value)
    for result in (read_model.quote_view(current, SimpleNamespace(market_provider="composite"), as_of=now),
                   quote_display_state(raw, expired=False, now=now)):
        assert result["price"] == 3.5 and result["change_ratio"] is None


def test_explicitly_missing_price_cannot_revive_a_stale_value():
    raw = {"price": 2, "status": "missing", "change_ratio": 0.01}
    view = quote_display_state(raw, expired=False)
    assert view["status"] == "missing" and view["price"] is None and view["change_ratio"] is None


@pytest.mark.parametrize("expired", [False, True])
def test_legacy_price_alone_keeps_value_but_cannot_claim_quote_basis(expired):
    raw = {"price": 3.5, "is_realtime": True, "change_ratio": 0.04}
    projected = quote_display_state(raw, expired=expired)
    assert projected["price"] == 3.5 and projected["change_ratio"] is None
    assert projected["status"] == ("stale" if expired else "unverified")
    assert not projected["actionable"] and not projected["is_realtime"]
    assert "price_basis" not in projected and "status" not in raw
