"""Offline formal-content and MIME checks using an isolated database and a fake SMTP server."""
import re
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta
from io import BytesIO
from zoneinfo import ZoneInfo

import pytest
from app.workspace.local_digest import build_digest
from app.workspace.local_display_contract import compute_parts_hashes
from app.workspace.settlement_email import render_settlement_email
from app.workspace.shadow_bundle import digest

NOW = datetime(2026, 12, 1, 18, 1, tzinfo=ZoneInfo("Asia/Shanghai"))
SESSION = "2026-12-01"


def accepted(bundle):
    m = bundle["manifest"]
    m["parts_hashes"] = compute_parts_hashes(bundle["parts"])
    receipt = dict(status="accepted", sequence=m["sequence"], bundle_id=digest(m),
                   manifest_hash=digest(m), received_at=(NOW-timedelta(minutes=10)).isoformat())
    return build_digest(bundle=bundle, receipt=receipt, session=SESSION, slot="18:00", kind="eod",
                        recipient_id="c"*64, now=NOW, expected_code_sha="a"*40, expected_config_hash="b"*64)


@pytest.fixture
def packet():
    codes = [f"{510000+i}.SH" for i in range(34)]
    rows = [dict(ts_code=code, name=f"基金{i}", grade=["可加仓", "减仓", "可入场", "可试探", "观望"][min(i, 4)])
            for i, code in enumerate(codes)]
    rows[0]["name"] = '基金<重点>&"'
    rows[0]["grade_reason"] = "观察到结构变化"
    bars = [dict(date=day, open=5.0, high=5.3, low=4.7, close=5.0, volume=None, amount=None)
            for day in ("2026-11-27", "2026-11-30", SESSION)]
    panel = dict(nearest_support=dict(price=4.8, lower=4.75, upper=4.85, kind="support"),
                 nearest_resistance=dict(price=5.2, kind="resistance"), levels=[])
    rows[0]["support_resistance"] = dict(nearest_support=dict(price=4.8, zone_low=4.75, zone_high=4.85, kind="support"))
    parts = dict(overview=dict(rows=rows, contains_mock=False),
                 details={code: dict(instrument=dict(ts_code=code, name=rows[i]["name"]), daily_as_of=SESSION,
                     quote=dict(price=10.0, source="fixture:offline", source_time=NOW.replace(hour=15).isoformat(),
                                is_realtime=False, is_mock=False, status="historical_close", actionable=False))
                          for i, code in enumerate(codes)},
                 charts={code: dict(ts_code=code, interval="1d", available=True, bars=deepcopy(bars),
                     source_as_of=SESSION, sr_overlay_allowed=True, raw_overlay_allowed=True,
                     support_resistance=deepcopy(panel), qualification="UNKNOWN") for code in codes},
                 sectors=dict(sectors=[]))
    manifest = dict(contract_version="local-display-v2", code_sha="a"*40, config_hash="b"*64,
                    sequence=17, generated_at=(NOW-timedelta(minutes=16)).isoformat(),
                    expires_at=(NOW+timedelta(hours=1)).isoformat(), actionable=False,
                    data_origin="local_research", universe=codes,
                    input_observation=dict(contract_version="settled-daily-research-input-v1",
                        type="settled_daily_research", basis="settled_daily_bars", source_session=SESSION,
                        scope_hash=digest(sorted(codes)), is_realtime=False, source_qualification="UNKNOWN",
                        actionable=False, calibration_status="not_calibrated", daily_input_hash="d"*64,
                        quote_batch_hash="e"*64, quote_task_hash="f"*64))
    bundle = dict(manifest=manifest, parts=parts)
    return bundle, accepted(bundle)


def render(packet):
    bundle, current = packet
    return render_settlement_email(bundle=bundle, current_digest=current, now=NOW)


def test_rich_summary_all_names_codes_bound_links_and_valid_pngs(packet):
    from PIL import Image
    original = deepcopy(packet[0])
    result = render(packet)
    assert packet[0] == original
    assert SESSION in result.subject and "可加仓 1" in result.subject and "减仓 1" in result.subject
    assert "可加仓 1" in result.plain and "减仓 1" in result.plain and "观望 30" in result.plain
    assert "基金&lt;重点&gt;&amp;&quot;" in result.html and "<重点>" not in result.html
    assert "非实时" in result.plain and "供研究参考" in result.html
    assert "观察到结构变化" in result.html
    assert "<th>支撑</th><th>压力</th>" in result.html
    assert "<td>4.800000</td><td>—</td>" in result.html
    for row in packet[0]["parts"]["overview"]["rows"]:
        assert row["ts_code"] in result.plain and row["name"] in result.plain
        assert f'https://etf.joviluma.com/etf/{row["ts_code"]}?generation=17' in result.html
    assert "最后观测价格 10.000000" in result.plain
    assert len(result.inline_images) == 2
    assert set(re.findall(r'cid:([^"\s]+)', result.html)) == {i.content_id for i in result.inline_images}
    assert len({i.content_id for i in result.inline_images}) == 2
    for image in result.inline_images:
        assert image.mime_type == "image/png" and image.data.startswith(b"\x89PNG\r\n\x1a\n")
        with Image.open(BytesIO(image.data)) as png:
            assert png.size == (960, 420)
            png.verify()


def test_adjusted_research_uses_same_basis_close_for_distances(packet):
    bundle, _ = packet
    chart = bundle["parts"]["charts"]["510000.SH"]
    chart.update(raw_overlay_allowed=False, sr_overlay_allowed=False, basis_transition=True,
                 research_sr_overlay_allowed=True, research_bars=deepcopy(chart["bars"]),
                 research_support_resistance=deepcopy(chart["support_resistance"]))
    chart["bars"] = [{**bar, **{k: bar[k]*2 for k in ("open", "high", "low", "close")}} for bar in chart["bars"]]
    result = render((bundle, accepted(bundle)))
    assert "拆分调整研究" in result.plain
    assert "研究收盘 5.000000" in result.plain and "支撑 4.800000" in result.plain
    assert "-4.00%" in result.plain and "+4.00%" in result.plain
    assert "-52.00%" not in result.plain


@pytest.mark.parametrize("field,value", [("bundle_id", "f"*64), ("generation", 18), ("kind", "normal"),
    ("slot", "17:40"), ("data_as_of", "2026-11-30"), ("session", "2026-11-30")])
def test_digest_binding_fail_closed(packet, field, value):
    bundle, current = packet
    with pytest.raises(ValueError):
        render((bundle, replace(current, binding={**current.binding, field: value})))


@pytest.mark.parametrize("case", ["missing_mock_flag", "duplicate", "missing_focus_chart", "bad_ohlc",
                                  "old_chart", "incompatible_basis", "no_nearest", "bad_code"])
def test_incomplete_or_incompatible_formal_content_is_refused(packet, case):
    bundle, current = packet
    parts = bundle["parts"]
    chart = parts["charts"]["510000.SH"]
    if case == "missing_mock_flag":
        parts["overview"].pop("contains_mock")
    if case == "duplicate":
        parts["overview"]["rows"][-1] = deepcopy(parts["overview"]["rows"][0])
    if case == "missing_focus_chart":
        parts["charts"].pop("510000.SH")
    if case == "bad_ohlc":
        chart["bars"][-1]["low"] = 6
    if case == "old_chart":
        chart["bars"].pop()
        chart["source_as_of"] = "2026-11-30"
    if case == "incompatible_basis":
        chart["raw_overlay_allowed"] = False
    if case == "no_nearest":
        chart["support_resistance"] = dict(levels=[])
    if case == "bad_code":
        parts["overview"]["rows"][0]["ts_code"] = '510000.SH" onclick="x'
    # Rebind hash to ensure the content guard, rather than just an old hash, rejects it.
    bundle["manifest"]["parts_hashes"] = compute_parts_hashes(parts)
    current = replace(current, binding={**current.binding, "bundle_id": digest(bundle["manifest"])})
    with pytest.raises(ValueError):
        render((bundle, current))


def test_tampered_bundle_or_expired_digest_is_refused(packet):
    bundle, current = packet
    bundle["parts"]["overview"]["rows"][0]["name"] = "changed"
    with pytest.raises(ValueError):
        render((bundle, current))
    with pytest.raises(ValueError):
        render_settlement_email(bundle=bundle, current_digest=current, now=NOW+timedelta(days=1))


def test_missing_optional_pillow_never_produces_placeholder_images(packet, monkeypatch):
    import builtins
    real_import = builtins.__import__
    def without_pillow(name, *args, **kwargs):
        if name == "PIL":
            raise ImportError("offline unavailable")
        return real_import(name, *args, **kwargs)
    monkeypatch.setattr(builtins, "__import__", without_pillow)
    with pytest.raises(ValueError, match="PNG renderer unavailable"):
        render(packet)


def test_png_contains_the_bound_candles_and_nearest_price_zones(packet):
    bundle, _ = packet
    first = render(packet)
    chart = bundle["parts"]["charts"]["510000.SH"]
    chart["bars"][1]["open"] = 4.8
    candles_changed = render((bundle, accepted(bundle)))
    assert first.inline_images[0].data != candles_changed.inline_images[0].data
    chart["support_resistance"]["nearest_support"]["lower"] = 4.7
    zones_changed = render((bundle, accepted(bundle)))
    assert candles_changed.inline_images[0].data != zones_changed.inline_images[0].data


def test_missing_observed_price_and_one_missing_level_stay_unknown(packet):
    bundle, _ = packet
    bundle["parts"]["details"]["510000.SH"]["quote"]["price"] = None
    bundle["parts"]["charts"]["510000.SH"]["support_resistance"]["nearest_support"] = None
    result = render((bundle, accepted(bundle)))
    assert "最后观测价格 缺失" in result.plain and "支撑未提供" in result.plain
    assert "支撑 0.000000" not in result.plain


def test_no_focus_produces_summary_without_placeholder_chart(packet):
    bundle, _ = packet
    for row in bundle["parts"]["overview"]["rows"]:
        row["grade"] = "观望"
    bundle["parts"]["charts"] = {}
    result = render((bundle, accepted(bundle)))
    assert not result.inline_images and "cid:" not in result.html
    assert "观望 34" in result.plain and "无可加仓或减仓重点" in result.plain


@pytest.mark.parametrize("same_basis", [True, False])
def test_published_decision_band_can_fill_a_point_only_chart_in_same_basis(packet, same_basis):
    bundle, _ = packet
    row = bundle["parts"]["overview"]["rows"][0]
    row["support_resistance"].update(price_basis_id="basis-a", source_as_of_date=SESSION, snapshot_as_of_date=SESSION)
    chart = bundle["parts"]["charts"][row["ts_code"]]
    chart.update(basis_transition=True, raw_overlay_allowed=False, research_sr_overlay_allowed=True,
                 research_price_basis_id="basis-a" if same_basis else "basis-b",
                 research_bars=deepcopy(chart["bars"]), research_support_resistance={
                     "nearest_support": {"price": 4.8, "kind": "support"},
                 })
    result = render((bundle, accepted(bundle)))
    assert ("4.750000–4.850000" in result.html.split("基金1 510001.SH")[0]) is same_basis


def test_ledger_bound_settlement_reaches_fake_smtp_as_rich_mime(packet, tmp_path, monkeypatch):
    from app.workspace import local_notifications as notifications
    from scripts.run_local_notifications import prepare_settlement
    from test_local_notification_cli import seed

    bundle, current = packet
    manifest = bundle["manifest"]
    receipt = dict(status="accepted", sequence=manifest["sequence"], bundle_id=digest(manifest),
                   manifest_hash=digest(manifest), received_at=(NOW-timedelta(minutes=10)).isoformat())
    seed(tmp_path, bundle, receipt, slot_id=f"{SESSION} 17:40", sequence=manifest["sequence"])
    config = notifications.SMTPConfig("smtp.example.invalid", 465, "sender@example.invalid",
        "synthetic-test-only", "sender@example.invalid", "receiver@example.invalid")
    binding = {**current.binding, "recipient_id": config.recipient_id}
    event = notifications.Notification("a" * 64, current.subject, current.body, binding, NOW)
    sent = []

    class FakeSMTP:
        def __init__(self, *_args, **_kwargs):
            pass

        def login(self, *_args):
            pass

        def send_message(self, mail, *, from_addr, to_addrs):
            assert (from_addr, to_addrs) == (config.sender, [config.recipient])
            sent.append(mail)
            return {}

        def close(self):
            pass

    monkeypatch.setattr(notifications.smtplib, "SMTP_SSL", FakeSMTP)

    def prepare(message):
        return prepare_settlement(tmp_path, message, now=NOW, code_sha="a"*40, config_hash="b"*64)

    transport = notifications.SMTPTransport(config, settlement=prepare, clock=lambda: NOW)
    transport(event)
    mail, = sent
    html = mail.get_body(("html",)).get_content()
    cids = {part["Content-ID"].strip("<>") for part in mail.walk() if part.get_content_type() == "image/png"}
    assert len(cids) == 2 and cids == set(re.findall(r'cid:([^"\s]+)', html))
    assert html.count("<tr>") == 35

    wrong = replace(event, binding={**binding, "generation": 18})
    with pytest.raises(notifications.DeliveryRejected, match="settlement_render_unavailable"):
        transport(wrong)
    assert len(sent) == 1
