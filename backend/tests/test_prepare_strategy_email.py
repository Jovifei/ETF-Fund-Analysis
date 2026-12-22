"""Offline Gmail preparation, with synthetic bytes and an explicit batch identity."""
from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from email import policy
from email.parser import BytesParser
import hashlib
import importlib.util
from io import BytesIO
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image
from app.workspace.local_display_contract import compute_parts_hashes
from app.workspace.shadow_bundle import digest

AT = datetime(2026, 11, 30, 14, 32, tzinfo=timezone(timedelta(hours=8)))


def _bind_source(man, args, bundle, *, sync_quotes=True):
    source = args["bundle_path"]
    meta = bundle["manifest"]
    if sync_quotes:
        for row in bundle["parts"]["overview"]["rows"]:
            row["quote"] = deepcopy(bundle["parts"]["details"][row["ts_code"]]["quote"])
    meta["parts_hashes"] = compute_parts_hashes(bundle["parts"])
    source.write_text(json.dumps(bundle), encoding="utf-8")
    receipt = {"status": "accepted", "sequence": meta["sequence"], "bundle_id": digest(meta),
               "manifest_hash": digest(meta), "received_at": meta["generated_at"]}
    args["receipt_path"].write_text(json.dumps(receipt), encoding="utf-8")
    args["bundle_id"] = digest(meta)
    man.update(bundle_id=args["bundle_id"], generated_at=meta["generated_at"], expires_at=meta["expires_at"],
               input=str(source), input_sha256=hashlib.sha256(source.read_bytes()).hexdigest())


@pytest.fixture
def cli():
    path = Path(__file__).resolve().parents[2] / "scripts" / "prepare_strategy_email.py"
    assert path.is_file(), "offline preparation entry point missing"
    spec = importlib.util.spec_from_file_location("strategy_prepare_test", path)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def material(tmp_path):
    images = tmp_path / "images"; images.mkdir()
    stream = BytesIO(); Image.new("RGB", (2, 2)).save(stream, format="PNG")
    data = stream.getvalue(); name = "etf_20261130_1430_1_grade_dist.png"
    (images / name).write_bytes(data)
    (tmp_path / "body.txt").write_text("synthetic\nonly\n", encoding="utf-8")
    (tmp_path / "body.html").write_text(f'<html>\n<img src="cid:{name}">\n</html>', encoding="utf-8")
    man = {"variant": "strategy", "ready": True, "date": "2026-11-30", "slot": "14:30",
           "subject": "synthetic only", "bundle_id": "b" * 64, "sequence": 42,
           "generated_at": AT.replace(minute=31).isoformat(), "expires_at": AT.replace(hour=15).isoformat(),
           "oldest_quote_at": AT.replace(minute=29).isoformat(), "gates": {f"G{i}": {"pass": True} for i in range(1, 8)},
           "planned_images": [name], "attachments_total_bytes": len(data),
           "attachments": [{"path": str(images / name), "cid": name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}]}
    man["render_id"] = "a" * 32
    for key, filename in (("body_txt", "body.txt"), ("body_html", "body.html")):
        man[key] = str(tmp_path / filename)
        man[key + "_sha256"] = hashlib.sha256((tmp_path / filename).read_bytes()).hexdigest()
    path = tmp_path / "manifest.json"
    def save(): path.write_text(json.dumps(man), encoding="utf-8")
    args = dict(attachments_root=images, session="2026-11-30", slot="14:30", bundle_id="b" * 64,
                sequence=42, recipients=["owner@example.invalid"], now=AT, render_id="a" * 32,
                bundle_path=tmp_path / "accepted-bundle.json", receipt_path=tmp_path / "accepted-receipt.json")
    generated, quote = man["generated_at"], man["oldest_quote_at"]
    bundle = {"manifest": {"contract_version": "local-display-v2", "code_sha": "a" * 40, "config_hash": "b" * 64,
        "sequence": 42, "generated_at": generated, "expires_at": man["expires_at"], "actionable": False,
        "data_origin": "local_research", "universe": ["510300.SH"]},
        "parts": {"overview": {"rows": [{"ts_code": "510300.SH", "grade": "观望", "actionable": False}],
            "generated_at": generated, "contains_mock": False}, "charts": {}, "sectors": {"sectors": []},
            "details": {"510300.SH": {"instrument": {"ts_code": "510300.SH"}, "daily_as_of": "2026-11-27",
                "quote": {"price": 1, "source_time": quote, "source": "synthetic-test-only",
                          "is_realtime": False, "status": "unverified", "actionable": False}}}}}
    _bind_source(man, args, bundle); save()
    return path, man, args, save


def _argv(args, out):
    gates = args["bundle_path"].parent / "gates.json"
    gates.write_text(json.dumps({f"G{i}": True for i in range(1, 8)}), encoding="utf-8")
    return ["--bundle", str(args["bundle_path"]), "--receipt", str(args["receipt_path"]),
            "--gates", str(gates), "--date", args["session"], "--slot", args["slot"],
            "--bundle-id", args["bundle_id"], "--sequence", "42", "--recipient", "owner@example.invalid", "--out", str(out)]


def _renderer_stub(man):
    """Synthetic producer stub: orchestration/MIME checks, not real charts."""
    def run(command, **kwargs):
        def arg(name): return command[command.index(name) + 1]
        out, images = Path(arg("--out")), Path(arg("--attach-dir"))
        out.mkdir(); images.mkdir()
        current = deepcopy(man); current["render_id"] = arg("--render-id")
        for key, name in (("body_txt", "body.txt"), ("body_html", "body.html")):
            (out / name).write_bytes(Path(man[key]).read_bytes()); current[key] = str(out / name)
        for part in current["attachments"]:
            target = images / part["cid"]; target.write_bytes(Path(part["path"]).read_bytes()); part["path"] = str(target)
        (out / "manifest.json").write_text(json.dumps(current), encoding="utf-8")
        return SimpleNamespace(returncode=0, stdout="synthetic renderer stub", stderr="")
    return run


def test_exact_batch_prepares_related_png_without_transport(cli, material):
    path, man, args, _ = material
    payload, raw, report = cli.prepare_from_manifest(path, **args)
    msg = BytesParser(policy=policy.default).parsebytes(raw)
    assert msg.get_content_type() == "multipart/related" and report["ready"] is True
    assert payload["htmlBody"].count("cid:") == report["images"] == 1
    assert report["bundle_id"] == args["bundle_id"] and report["sequence"] == 42
    assert len([p for p in msg.walk() if p.get_content_type() == "image/png"]) == 1


@pytest.mark.parametrize("mock_flag", [True, 1, 0, "false", None])
def test_mock_origin_requires_explicit_boolean_false(cli, material, mock_flag):
    path, man, args, save = material
    bundle = json.loads(args["bundle_path"].read_text(encoding="utf-8"))
    bundle["parts"]["overview"]["contains_mock"] = mock_flag
    _bind_source(man, args, bundle)
    save()
    with pytest.raises(ValueError, match="exact accepted current-slot original required"):
        cli.prepare_from_manifest(path, **args)


def test_missing_mock_origin_cannot_prepare(cli, material):
    path, man, args, save = material
    bundle = json.loads(args["bundle_path"].read_text(encoding="utf-8"))
    del bundle["parts"]["overview"]["contains_mock"]
    _bind_source(man, args, bundle)
    save()
    with pytest.raises(ValueError, match="exact accepted current-slot original required"):
        cli.prepare_from_manifest(path, **args)


@pytest.mark.parametrize("bad", ["date", "slot", "batch", "sequence", "gate-false", "gate-string", "no-gates",
    "missing", "empty", "image-hash", "body-hash", "plan", "total", "path", "not-ready", "late", "before-slot",
    "stale-quote", "future-quote", "old-generated", "expired", "naive", "input-hash", "source-content",
    "source-bytes", "receipt", "render-id"])
def test_invalid_or_stale_slot_cannot_prepare(cli, material, bad):
    path, man, args, save = material
    if bad == "date": man["date"] = "2026-11-27"
    elif bad == "slot": man["slot"] = "14:45"
    elif bad == "batch": man["bundle_id"] = "c" * 64
    elif bad == "sequence": man["sequence"] = True
    elif bad == "gate-false": man["gates"]["G7"]["pass"] = False
    elif bad == "gate-string": man["gates"]["G7"]["pass"] = "false"
    elif bad == "no-gates": man["gates"] = {}
    elif bad == "missing": Path(man["attachments"][0]["path"]).unlink()
    elif bad == "empty": Path(man["attachments"][0]["path"]).write_bytes(b"")
    elif bad == "image-hash": man["attachments"][0]["sha256"] = "0" * 64
    elif bad == "body-hash": Path(man["body_html"]).write_text("changed", encoding="utf-8")
    elif bad == "plan": man["planned_images"] = []
    elif bad == "total": man["attachments_total_bytes"] += 1
    elif bad == "path": man["attachments"][0]["path"] = str(path.parent / "outside.png")
    elif bad == "not-ready": man["ready"] = False
    elif bad == "late": args["now"] = AT.replace(minute=40)
    elif bad == "before-slot": args["now"] = AT.replace(minute=29)
    elif bad == "stale-quote": man["oldest_quote_at"] = AT.replace(minute=21, second=59).isoformat()
    elif bad == "future-quote": man["oldest_quote_at"] = (AT + timedelta(seconds=1)).isoformat()
    elif bad == "old-generated": man["generated_at"] = AT.replace(minute=29).isoformat()
    elif bad == "expired": man["expires_at"] = AT.isoformat()
    elif bad == "naive": args["now"] = AT.replace(tzinfo=None)
    elif bad == "input-hash": man["input_sha256"] = "0" * 64
    elif bad == "source-content":
        bundle = json.loads(args["bundle_path"].read_text(encoding="utf-8"))
        bundle["parts"]["details"]["510300.SH"]["quote"]["price"] = 9
        bundle["manifest"]["parts_hashes"] = compute_parts_hashes(bundle["parts"])
        args["bundle_path"].write_text(json.dumps(bundle), encoding="utf-8")
        man["input_sha256"] = hashlib.sha256(args["bundle_path"].read_bytes()).hexdigest()
    elif bad == "source-bytes":
        with args["bundle_path"].open("a", encoding="utf-8") as stream: stream.write("\n")
    elif bad == "receipt":
        receipt = json.loads(args["receipt_path"].read_text(encoding="utf-8")); receipt["status"] = "pending"
        args["receipt_path"].write_text(json.dumps(receipt), encoding="utf-8")
    elif bad == "render-id": man["render_id"] = "c" * 32
    save()
    with pytest.raises((ValueError, OSError)): cli.prepare_from_manifest(path, **args)


def test_cli_failure_never_reads_previous_output(cli, material, tmp_path, capsys):
    path, man, args, save = material
    out = tmp_path / "prepared"; out.mkdir()
    (out / "gmail-args.json").write_text('{"old":"args"}', encoding="utf-8")
    (out / "prepared.eml").write_bytes(b"old strategy")
    man["ready"] = False; save()
    assert cli.main(_argv(args, out), now=AT, runner=_renderer_stub(man)) == 1
    run = next(p for p in out.iterdir() if p.is_dir())
    assert json.loads((run / "preflight.json").read_text(encoding="utf-8"))["ready"] is False
    assert (run / "prepared.eml").read_bytes() == b""
    assert (out / "prepared.eml").read_bytes() == b"old strategy"


@pytest.mark.parametrize("slot,count", [("11:40", 5), ("14:30", 6), ("14:45", 7)])
def test_three_slots_through_preparation_cli(cli, material, tmp_path, capsys, slot, count):
    path, man, args, save = material
    hour, minute = map(int, slot.split(":"))
    now = AT.replace(hour=hour, minute=minute + 2)
    man.update(slot=slot, generated_at=(now - timedelta(minutes=1)).isoformat(),
               expires_at=(now + timedelta(minutes=20)).isoformat(),
               oldest_quote_at=(now.replace(hour=11, minute=29) if slot == "11:40" else now - timedelta(minutes=3)).isoformat())
    bundle = json.loads(args["bundle_path"].read_text(encoding="utf-8"))
    bundle["manifest"].update(generated_at=man["generated_at"], expires_at=man["expires_at"])
    bundle["parts"]["overview"]["generated_at"] = man["generated_at"]
    bundle["parts"]["details"]["510300.SH"]["quote"]["source_time"] = man["oldest_quote_at"]
    _bind_source(man, args, bundle)
    original = man["attachments"][0]; data = Path(original["path"]).read_bytes()
    names = [f"etf_20261130_{slot.replace(':','')}_{i}_synthetic.png" for i in range(1, count + 1)]
    man["attachments"] = []
    for name in names:
        target = args["attachments_root"] / name; target.write_bytes(data)
        man["attachments"].append({**original, "path": str(target), "cid": name})
    man["planned_images"] = names; man["attachments_total_bytes"] = count * len(data)
    Path(man["body_html"]).write_text("\n".join(f'<img src="cid:{name}">' for name in names), encoding="utf-8")
    man["body_html_sha256"] = hashlib.sha256(Path(man["body_html"]).read_bytes()).hexdigest(); save()
    out = tmp_path / "prepared"
    args["slot"] = slot
    assert cli.main(_argv(args, out), now=now, runner=_renderer_stub(man)) == 0
    run = next(out.iterdir())
    report = json.loads((run / "preflight.json").read_text(encoding="utf-8"))
    raw = (run / "prepared.eml").read_bytes(); message = BytesParser(policy=policy.default).parsebytes(raw)
    payload = json.loads((run / "gmail-args.json").read_text(encoding="utf-8"))
    assert report["mime_sha256"] == hashlib.sha256(raw).hexdigest()
    assert message.get_content_type() == "multipart/related" and report["images"] == count
    parts = [part for part in message.walk() if part.get_content_type() == "image/png"]
    assert {p["Content-ID"] for p in parts} == {f"<{name}>" for name in names}
    assert len(parts) == len(payload["attachments"]) == count
    assert all(p.get_payload(decode=True) == data for p in parts)


def test_morning_cannot_prepare_pre_close_quote(cli, material):
    path, man, args, save = material
    args.update(slot="11:40", now=AT.replace(hour=11, minute=42))
    man.update(slot="11:40", generated_at=args["now"].replace(minute=41).isoformat(),
               oldest_quote_at=args["now"].replace(minute=28, second=59).isoformat())
    bundle = json.loads(args["bundle_path"].read_text(encoding="utf-8"))
    bundle["manifest"]["generated_at"] = man["generated_at"]
    bundle["parts"]["overview"]["generated_at"] = man["generated_at"]
    bundle["parts"]["details"]["510300.SH"]["quote"]["source_time"] = man["oldest_quote_at"]
    _bind_source(man, args, bundle)
    save()
    with pytest.raises(ValueError, match="morning close quote"):
        cli.prepare_from_manifest(path, **args)


def test_per_code_rendered_quote_cannot_disagree_while_minimum_matches(cli, material):
    path, man, args, save = material
    bundle = json.loads(args["bundle_path"].read_text(encoding="utf-8"))
    parts = bundle["parts"]; second = deepcopy(parts["overview"]["rows"][0])
    second["ts_code"] = "510500.SH"; second["quote"]["source_time"] = AT.replace(minute=50).isoformat()
    parts["overview"]["rows"].append(second)
    detail = deepcopy(parts["details"]["510300.SH"])
    detail["instrument"]["ts_code"] = "510500.SH"; detail["quote"]["source_time"] = AT.replace(minute=30).isoformat()
    parts["details"]["510500.SH"] = detail; bundle["manifest"]["universe"].append("510500.SH")
    _bind_source(man, args, bundle, sync_quotes=False); save()
    with pytest.raises(ValueError, match="quote"):
        cli.prepare_from_manifest(path, **args)


@pytest.mark.parametrize("failure", ["launch", "nonzero", "old-id"])
def test_launch_failure_nonzero_and_old_id_never_prepare(cli, material, tmp_path, failure):
    _, man, args, _ = material
    original = _renderer_stub(man)
    def run(command, **kwargs):
        if failure == "launch": raise OSError("synthetic process launch failure")
        result = original(command, **kwargs)
        if failure == "nonzero": result.returncode = 9
        else:
            out = Path(command[command.index("--out") + 1]) / "manifest.json"
            current = json.loads(out.read_text(encoding="utf-8")); current["render_id"] = man["render_id"]
            out.write_text(json.dumps(current), encoding="utf-8")
        return result
    out = tmp_path / "runs"
    assert cli.main(_argv(args, out), now=AT, runner=run) == 1
    current = next(out.iterdir())
    assert not json.loads((current / "preflight.json").read_text(encoding="utf-8"))["ready"]
    assert (current / "prepared.eml").read_bytes() == b""


def test_public_entry_rejects_reusing_external_manifest_and_nonce(cli, material, tmp_path):
    path, _, args, _ = material
    with pytest.raises(SystemExit) as error:
        cli.main(_argv(args, tmp_path / "runs") + ["--manifest", str(path), "--render-id", args["render_id"]], now=AT)
    assert error.value.code == 2


def test_concurrent_preparations_use_exclusive_distinct_run_directories(cli, material, tmp_path):
    _, man, args, _ = material; out = tmp_path / "runs"; argv = _argv(args, out)
    def execute(_): return cli.main(argv, now=AT, runner=_renderer_stub(man))
    with ThreadPoolExecutor(max_workers=2) as workers:
        assert list(workers.map(execute, range(2))) == [0, 0]
    runs = list(out.iterdir()); assert len(runs) == 2 and runs[0].name != runs[1].name
    assert all(json.loads((run / "preflight.json").read_text(encoding="utf-8"))["ready"] for run in runs)


def test_expired_window_is_rejected_before_renderer_launch(cli, material, tmp_path):
    _, _, args, _ = material
    def forbidden(*a, **k): pytest.fail("expired source must not start renderer")
    assert cli.main(_argv(args, tmp_path / "runs"), now=AT.replace(minute=40), runner=forbidden) == 1


def test_default_real_renderer_blocked_gates_does_not_emit_mime(cli, material, tmp_path):
    _, _, args, _ = material
    out = tmp_path / "runs"; argv = _argv(args, out)
    gates = Path(argv[argv.index("--gates") + 1]); gates.write_text("{}", encoding="utf-8")
    assert cli.main(argv, now=AT) == 1
    run = next(out.iterdir())
    assert (run / "prepared.eml").read_bytes() == b""
    assert json.loads((run / "render" / "manifest.json").read_text(encoding="utf-8"))["ready"] is False
