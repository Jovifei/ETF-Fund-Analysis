#!/usr/bin/env python3
"""Prepare Gmail kwargs and an offline MIME specimen; never sends or schedules."""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import subprocess
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "research" / "etf_structure_features" / "email_render"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from gmail_payload import MAX_TOTAL_BYTES, mime_bytes, prepare_gmail_payload
from app.workspace.local_display_contract import verify_bundle_integrity
from app.workspace.shadow_bundle import digest
from app.workspace.shadow_client import _validate_receipt

CST = timezone(timedelta(hours=8))
SLOTS = ("11:40", "14:30", "14:45")


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON field")
        result[key] = value
    return result


def _read(path, root, limit):
    path, root = Path(path).absolute(), Path(root).absolute()
    if not path.is_relative_to(root):
        raise ValueError("file outside explicitly allowed directory")
    for item in (path, *path.parents):
        if item.is_symlink() or (hasattr(item, "is_junction") and item.is_junction()):
            raise ValueError("symlink or junction input is forbidden")
    if not path.is_file() or path.stat().st_size > limit:
        raise ValueError("missing or oversized preparation input")
    data = path.read_bytes()
    if len(data) > limit:
        raise ValueError("preparation input grew beyond limit")
    return data


def _moment(value):
    if not isinstance(value, str):
        raise ValueError("timestamp required")
    result = datetime.fromisoformat(value)
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError("timestamp timezone required")
    return result.astimezone(CST)


def _accepted_input(bundle_path, receipt_path, *, session, slot, bundle_id, sequence, now):
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("aware actual preparation time required")
    local = now.astimezone(CST)
    if slot not in SLOTS or local.date().isoformat() != session:
        raise ValueError("current same-slot source required before rendering")
    planned = datetime.fromisoformat(session + "T" + slot).replace(tzinfo=CST)
    if not planned <= local < planned + timedelta(minutes=10):
        raise ValueError("outside first-send slot window")
    bundle_path, receipt_path = Path(bundle_path).absolute(), Path(receipt_path).absolute()
    raw = _read(bundle_path, bundle_path.parent, 64 * 1024 * 1024)
    source = json.loads(raw, object_pairs_hook=_unique)
    receipt = json.loads(_read(receipt_path, receipt_path.parent, 4096), object_pairs_hook=_unique)
    if not verify_bundle_integrity(source, now=now):
        raise ValueError("original package content integrity failed")
    meta = source["manifest"]
    _validate_receipt(receipt, meta, "local-display-v2")
    if (digest(meta) != bundle_id or type(sequence) is not int or meta["sequence"] != sequence
            or not planned <= _moment(meta["generated_at"]) <= _moment(receipt["received_at"]) <= local
            or source["parts"]["overview"].get("contains_mock") is not False):
        raise ValueError("exact accepted current-slot original required")
    rows = source["parts"]["overview"].get("rows")
    if (not isinstance(rows, list) or not rows or any(not isinstance(row, dict) for row in rows)
            or len(rows) != len(meta["universe"]) or {row.get("ts_code") for row in rows} != set(meta["universe"])):
        raise ValueError("complete original quote scope required")
    times = []
    for row in rows:
        detail = source["parts"]["details"].get(row["ts_code"])
        detail_quote = detail.get("quote") if isinstance(detail, dict) else None
        rendered_quote = row.get("quote")
        if not isinstance(detail_quote, dict) or not isinstance(rendered_quote, dict):
            raise ValueError("every original row requires a quote")
        quote_source = rendered_quote.get("source")
        if (not isinstance(quote_source, str) or not quote_source or quote_source.strip() != quote_source
                or quote_source != detail_quote.get("source")):
            raise ValueError("per-code quote source differs or missing")
        timestamp = _moment(rendered_quote.get("source_time"))
        if (timestamp != _moment(detail_quote.get("source_time")) or timestamp > local
                or timestamp.date().isoformat() != session):
            raise ValueError("per-code rendered quote differs from original detail or is future")
        times.append(timestamp)
    oldest = min(times)
    _check_candidate_time(planned, local, oldest, meta)
    return raw, source, oldest


def _check_candidate_time(planned, local, oldest, meta):
    """Recheck the same immutable batch, never a newer quote or a freshened timestamp."""
    if not planned <= local < planned + timedelta(minutes=10):
        raise ValueError("outside first-send slot window")
    if not planned <= _moment(meta["generated_at"]) <= local < _moment(meta["expires_at"]):
        raise ValueError("old, future or expired source package")
    if oldest > local or oldest.date() != planned.date():
        raise ValueError("same-session non-future quote required")
    if planned.strftime("%H:%M") == "11:40":
        if oldest < planned.replace(hour=11, minute=29):
            raise ValueError("morning close quote required")
    elif local - oldest > timedelta(seconds=600):
        raise ValueError("afternoon oldest quote exceeds G4")


def prepare_from_manifest(path, *, attachments_root, session, slot, bundle_id, sequence, recipients, now,
                          bundle_path, receipt_path, render_id):
    """Use explicitly selected accepted originals and this invocation's fresh ID.

    Receipt provenance remains the trusted caller's responsibility. The existing
    v2 content/receipt contracts are reused; no transport or config is loaded.
    """
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("aware actual preparation time required")
    local = now.astimezone(CST)
    if (date.fromisoformat(session).isoformat() != session or local.date().isoformat() != session
            or slot not in SLOTS or not re.fullmatch(r"[a-f0-9]{64}", bundle_id)
            or type(sequence) is not int or sequence < 1
            or not isinstance(render_id, str) or not re.fullmatch(r"[a-f0-9]{32}", render_id)):
        raise ValueError("same current session and exact accepted batch identity required")
    planned = datetime.fromisoformat(session + "T" + slot).replace(tzinfo=CST)
    if not planned <= local < planned + timedelta(minutes=10):
        raise ValueError("outside first-send slot window")
    path = Path(path).absolute()
    man = json.loads(_read(path, path.parent, 512 * 1024), object_pairs_hook=_unique)
    if (not isinstance(man, dict) or man.get("variant") != "strategy" or man.get("ready") is not True
            or man.get("date") != session or man.get("slot") != slot
            or man.get("bundle_id") != bundle_id or type(man.get("sequence")) is not int
            or man["sequence"] != sequence or man.get("render_id") != render_id):
        raise ValueError("manifest is not ready for this exact session/slot/batch")
    source_path, receipt_path = Path(bundle_path).absolute(), Path(receipt_path).absolute()
    source_bytes, source, oldest = _accepted_input(source_path, receipt_path, session=session, slot=slot,
        bundle_id=bundle_id, sequence=sequence, now=now)
    if (Path(man["input"]).absolute() != source_path
            or hashlib.sha256(source_bytes).hexdigest() != man.get("input_sha256")):
        raise ValueError("render input does not match the explicitly selected original package")
    meta = source["manifest"]
    if any(man.get(key) != meta.get(key) for key in ("generated_at", "expires_at")):
        raise ValueError("rendered batch differs from the exact accepted original")
    if oldest != _moment(man.get("oldest_quote_at")):
        raise ValueError("rendered quote metadata differs from original complete scope")
    gates = man.get("gates")
    if not isinstance(gates, dict) or any(
        not isinstance(gates.get(f"G{i}"), dict) or gates[f"G{i}"].get("pass") is not True for i in range(1, 8)
    ):
        raise ValueError("all typed G1-G7 passes required")
    texts = {}
    for key, filename in (("body_txt", "body.txt"), ("body_html", "body.html")):
        body_path = path.parent / filename
        if Path(man[key]).absolute() != body_path:
            raise ValueError("body must belong to this manifest directory")
        raw = _read(body_path, path.parent, 4_000_000)
        if hashlib.sha256(raw).hexdigest() != man.get(key + "_sha256"):
            raise ValueError("body hash mismatch")
        texts[key] = raw.decode("utf-8")
    parts, plan = man.get("attachments"), man.get("planned_images")
    if (not isinstance(parts, list) or not 1 <= len(parts) <= 100 or not isinstance(plan, list)
            or any(not isinstance(p, dict) for p in parts)
            or plan != [p.get("cid") for p in parts] or len(set(plan)) != len(plan)):
        raise ValueError("complete unique planned image list required")
    images, total = [], 0
    prefix = f"etf_{session.replace('-', '')}_{slot.replace(':', '')}_"
    root = Path(attachments_root).absolute()
    for part in parts:
        cid = part["cid"]
        if not isinstance(cid, str) or not re.fullmatch(re.escape(prefix) + r"[A-Za-z0-9_-]+\.png", cid):
            raise ValueError("image filename belongs to a different session or slot")
        image_path = root / cid
        if Path(part["path"]).absolute() != image_path:
            raise ValueError("image must be in explicitly allowed attachments directory")
        raw = _read(image_path, root, MAX_TOTAL_BYTES)
        if (type(part.get("bytes")) is not int or part["bytes"] != len(raw)
                or hashlib.sha256(raw).hexdigest() != part.get("sha256")):
            raise ValueError("image bytes or hash mismatch")
        total += len(raw)
        if total > MAX_TOTAL_BYTES:
            raise ValueError("total image bytes exceed limit")
        images.append({"filename": cid, "data": raw})
    if type(man.get("attachments_total_bytes")) is not int or total != man["attachments_total_bytes"]:
        raise ValueError("total attachment bytes mismatch")
    payload = prepare_gmail_payload(subject=man["subject"], body=texts["body_txt"], html=texts["body_html"],
                                    images=images, recipients=recipients)
    raw_mime = mime_bytes(payload)
    report = {"ready": True, "date": session, "slot": slot, "bundle_id": bundle_id, "sequence": sequence,
              "images": len(images), "mime_sha256": hashlib.sha256(raw_mime).hexdigest(),
              "evidence_kind": "offline_candidate_not_provider_original"}
    return payload, raw_mime, report


def main(argv=None, *, now=None, runner=None):
    """Own the render invocation, nonce, exclusive directory and exit gate."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True, help="original full local-display-v2 package used by renderer")
    parser.add_argument("--receipt", required=True, help="exact trusted accepted receipt, never latest")
    parser.add_argument("--gates", required=True, help="this slot's G1-G7 report")
    parser.add_argument("--market-summary", help="optional host-produced summary; no network collection")
    parser.add_argument("--date", required=True)
    parser.add_argument("--slot", choices=SLOTS, required=True)
    parser.add_argument("--bundle-id", required=True, help="identity from the exact accepted receipt")
    parser.add_argument("--sequence", required=True, type=int)
    parser.add_argument("--recipient", action="append", required=True)
    parser.add_argument("--out", required=True, help="parent of exclusive per-invocation directories; no latest reuse")
    args = parser.parse_args(argv)
    out = Path(args.out).absolute()
    out.mkdir(parents=True, exist_ok=True)
    for item in (out, *out.parents):
        if item.is_symlink() or (hasattr(item, "is_junction") and item.is_junction()):
            parser.error("owned regular output directory required")
    render_id = uuid4().hex
    out = out / render_id
    out.mkdir(mode=0o700, exist_ok=False)
    render_out, images = out / "render", out / "images"
    blocked = json.dumps({"ready": False, "reason": "preflight_incomplete"})
    (out / "preflight.json").write_text(blocked, encoding="utf-8")
    (out / "gmail-args.json").write_text(blocked, encoding="utf-8")
    (out / "prepared.eml").write_bytes(b"")
    try:
        started = now or datetime.now(timezone.utc)
        original, source, oldest = _accepted_input(
            args.bundle, args.receipt, session=args.date, slot=args.slot, bundle_id=args.bundle_id,
            sequence=args.sequence, now=started)
        meta = source["manifest"]
        del original, source  # Retain only the validated timing inputs across rendering.
        command = [sys.executable, "-B", str(Path(__file__).resolve().parents[1] / "research" /
            "etf_structure_features" / "email_render" / "render_strategy_email.py"),
            "--input", str(Path(args.bundle).absolute()), "--gates", str(Path(args.gates).absolute()),
            "--date", args.date, "--slot", args.slot, "--bundle-id", args.bundle_id,
            "--render-id", render_id, "--out", str(render_out), "--attach-dir", str(images)]
        if args.market_summary:
            command.extend(["--market-summary", str(Path(args.market_summary).absolute())])
        env = os.environ.copy()
        for key, name in (("TEMP", "temp"), ("TMP", "temp"), ("MPLCONFIGDIR", "matplotlib"), ("XDG_CACHE_HOME", "cache")):
            folder = out / name; folder.mkdir(exist_ok=True); env[key] = str(folder)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        result = (runner or subprocess.run)(command, capture_output=True, text=True, encoding="utf-8",
                                           env=env, timeout=120)
        (out / "renderer.stdout.txt").write_text(result.stdout, encoding="utf-8")
        (out / "renderer.stderr.txt").write_text(result.stderr, encoding="utf-8")
        if result.returncode != 0:
            raise ValueError("current renderer process did not succeed")
        render_done = now or datetime.now(timezone.utc)
        if render_done < started:
            raise ValueError("renderer clock moved backwards")
        payload, raw, report = prepare_from_manifest(render_out / "manifest.json", attachments_root=images,
            session=args.date, slot=args.slot, bundle_id=args.bundle_id, sequence=args.sequence,
            recipients=args.recipient, now=render_done,
            bundle_path=args.bundle, receipt_path=args.receipt, render_id=render_id)
        report.update(render_id=render_id, run_directory=str(out), renderer_exit_code=result.returncode)
        encoded = json.dumps(payload, ensure_ascii=False)
        # Image verification, MIME generation and serialization can exhaust the
        # last seconds of G4 even when the renderer finished inside the window.
        prepared = (now or datetime.now(timezone.utc)).astimezone(CST)
        if prepared < render_done:
            raise ValueError("preparation clock moved backwards")
        planned = datetime.fromisoformat(args.date + "T" + args.slot).replace(tzinfo=CST)
        _check_candidate_time(planned, prepared, oldest, meta)
        (out / "gmail-args.json").write_text(encoded, encoding="utf-8")
        (out / "prepared.eml").write_bytes(raw)
        (out / "preflight.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False))
        return 0
    except (ValueError, TypeError, KeyError, OSError, subprocess.TimeoutExpired):
        print(json.dumps({"ready": False, "reason": "preflight_failed", "run_directory": str(out)}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
