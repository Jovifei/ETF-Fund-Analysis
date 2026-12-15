"""Offline Friday 14:30 replay. Only the observed quote range and approximate age
come from the incident. All intermediate times, IDs, bodies and data are fixtures.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path

import pytest

from test_prepare_strategy_email import _argv, _bind_source, _renderer_stub
from test_prepare_strategy_email import cli as cli, material as material
from test_local_notification_cli import cli as notification_cli


SLOT = datetime(2026, 12, 11, 14, 30, tzinfo=timezone(timedelta(hours=8)))
OLDEST = SLOT - timedelta(seconds=9)  # 14:29:51; newest 14:29:54


def _friday_source(man, args, *, expires, oldest=OLDEST):
    """34 synthetic rows; the oldest is deliberately last, not the first quote."""
    session = SLOT.date().isoformat()
    generated = (SLOT + timedelta(seconds=35)).isoformat()
    args["session"] = session
    man.update(date=session, oldest_quote_at=oldest.isoformat())
    bundle = json.loads(args["bundle_path"].read_text(encoding="utf-8"))
    codes = [f"9{i:05d}.SH" for i in range(34)]
    bundle["manifest"].update(generated_at=generated, expires_at=expires.isoformat(), universe=codes)
    parts = bundle["parts"]
    template = parts["details"].pop("510300.SH")
    parts["overview"].update(generated_at=generated, rows=[])
    for i, code in enumerate(codes):
        detail = deepcopy(template)
        detail["instrument"]["ts_code"] = code
        detail["daily_as_of"] = "2026-12-10"
        quote_at = oldest + timedelta(seconds=3 - i % 3 if i < 33 else 0)
        detail["quote"]["source_time"] = quote_at.isoformat()
        parts["details"][code] = detail
        parts["overview"]["rows"].append({"ts_code": code, "actionable": False})
    _bind_source(man, args, bundle)
    receipt = json.loads(args["receipt_path"].read_text(encoding="utf-8"))
    receipt["received_at"] = (SLOT + timedelta(seconds=45)).isoformat()
    args["receipt_path"].write_text(json.dumps(receipt), encoding="utf-8")

    image = man["attachments"][0]
    name = "etf_20261211_1430_synthetic.png"
    target = args["attachments_root"] / name
    target.write_bytes(Path(image["path"]).read_bytes())
    image.update(path=str(target), cid=name)
    man["planned_images"] = [name]
    html = Path(man["body_html"])
    html.write_text(f'<img src="cid:{name}">', encoding="utf-8")
    man["body_html_sha256"] = sha256(html.read_bytes()).hexdigest()


@pytest.mark.parametrize(
    "start,rendered,assembled,expiry,expected,oldest",
    [
        pytest.param(60, 75, 90, 1800, "ready", OLDEST, id="in-budget"),
        pytest.param(590, 591, 591, 1800, "ready", OLDEST, id="oldest-exactly-600s"),
        pytest.param(592, 592, 592, 1800, "before-render", OLDEST, id="oldest-601s-newest-598s"),
        pytest.param(627, 627, 627, 1800, "before-render", OLDEST, id="10.6min-at-intake"),
        pytest.param(589, 592, 592, 1800, "after-render", OLDEST, id="G4-crossed-in-render"),
        pytest.param(589, 627, 627, 1800, "after-render", OLDEST, id="10.6min-after-render"),
        pytest.param(589, 591, 592, 1800, "after-mime", OLDEST, id="G4-crossed-in-MIME"),
        pytest.param(589, 591, 591.001, 1800, "after-mime", OLDEST, id="G4-one-ms-over"),
        pytest.param(599, 599, 600, 1800, "after-mime", SLOT, id="slot-end-quote-still-fresh"),
        pytest.param(90, 80, 95, 1800, "after-render", OLDEST, id="clock-reversed-in-render"),
        pytest.param(60, 90, 85, 1800, "after-mime", OLDEST, id="clock-reversed-in-MIME"),
        pytest.param(589, 590, 627, 1800, "after-mime", OLDEST, id="10.6min-after-MIME"),
        pytest.param(60, 75, 90, 90, "after-mime", OLDEST, id="bundle-expires-in-MIME"),
    ],
)
def test_friday_g4_phase_replay(cli, material, tmp_path, monkeypatch,
                                start, rendered, assembled, expiry, expected, oldest):
    _, man, args, _ = material
    # Only the slot-cutoff control has a later quote: age exactly 600s at 14:40.
    _friday_source(man, args, expires=SLOT + timedelta(seconds=expiry), oldest=oldest)
    assert (SLOT + timedelta(seconds=627) - OLDEST).total_seconds() == 636
    phases = []
    offset = start

    class ReplayTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.fromtimestamp((SLOT + timedelta(seconds=offset)).timestamp(), tz=tz)

    render = _renderer_stub(man)
    make_mime = cli.mime_bytes

    def runner(*args, **kwargs):
        nonlocal offset
        result = render(*args, **kwargs)
        phases.append("render")
        offset = rendered
        return result

    def assemble(payload):
        nonlocal offset
        raw = make_mime(payload)
        phases.append("mime")
        offset = assembled
        return raw

    monkeypatch.setattr(cli, "datetime", ReplayTime)
    monkeypatch.setattr(cli, "mime_bytes", assemble)
    out = tmp_path / "runs"
    result = cli.main(_argv(args, out), runner=runner)
    run, = out.iterdir()
    report = json.loads((run / "preflight.json").read_text(encoding="utf-8"))
    payload = json.loads((run / "gmail-args.json").read_text(encoding="utf-8"))
    raw = (run / "prepared.eml").read_bytes()
    assert phases == {"before-render": [], "after-render": ["render"],
                      "after-mime": ["render", "mime"], "ready": ["render", "mime"]}[expected]
    if expected == "ready":
        assert result == 0 and report["ready"] is True and raw
        assert report["bundle_id"] == args["bundle_id"] and report["sequence"] == 42
        assert sha256(raw).hexdigest() == report["mime_sha256"]
    else:
        assert result == 1 and report["ready"] is False
        assert payload["ready"] is False and raw == b""


def test_friday_late_status_only_once_across_preview_reopen(notification_cli, tmp_path, monkeypatch):
    """Separate local queue, not a claim about Box/Gmail transport or delivery."""
    (tmp_path / ".local-live").touch()

    def forbidden(*args, **kwargs):
        pytest.fail("late preview must not read a delivery, configuration or transport")

    for i, seconds in enumerate((627, 628, 900)):
        entry = notification_cli()
        for name in ("read_delivery", "load_smtp_config", "SMTPTransport"):
            monkeypatch.setattr(entry, name, forbidden)
        result = entry.dispatch(tmp_path, now=SLOT + timedelta(seconds=seconds),
                                code_sha="a" * 40, config_hash="b" * 64, dry_run=True,
                                recipient_id="c" * 64, slots=("14:30",), calendar_verified=True)
        assert result["queued"] == (1 if i == 0 else 0)
        assert [m["kind"] for m in result["notices"]] == (["status"] if i == 0 else [])
        assert result["deliveries"] == [] and result["smtp_enabled"] is False
