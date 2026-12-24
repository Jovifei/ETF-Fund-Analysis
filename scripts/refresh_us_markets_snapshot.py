#!/usr/bin/env python
"""Atomically refresh the US markets research snapshot the producer reads.

Research only (actionable=false, not_calibrated). The bundle producer loads
``US_MARKETS_RESEARCH_SNAPSHOT_PATH`` on every compute run, so a failed or
degraded refresh must never damage the previous good file:

1. build into a temporary directory on the same volume;
2. refuse to publish when the build reports problems, availability is
   ``unavailable``, or the output fails the real reader contract
   (``store.load_snapshot_file``);
3. ``os.replace`` the validated files into place (atomic per file);
4. record ``last_refresh.json`` next to the snapshot either way.

Examples:
  python scripts/refresh_us_markets_snapshot.py --snapshot-path F:/ETF_Data/ETF-Fund-Analysis/state/us-markets-snapshot/us_markets_research_snapshot.json
  python scripts/refresh_us_markets_snapshot.py --source csv --csv us_daily_ohlcv.csv --as-of 2026-12-15
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.us_markets_research import builder, store  # noqa: E402
from app.us_markets_research.providers import CsvProvider  # noqa: E402

PUBLISHABLE_AVAILABILITY = {"available", "partial"}
RECEIPT_NAME = "last_refresh.json"


class RefreshRefused(Exception):
    """The build ran but its output must not replace the live snapshot."""


class RefreshFailed(Exception):
    """The refresh pipeline itself failed before producing a candidate."""


def _default_provider():
    from app.us_markets_research.providers import YFinanceProvider

    return YFinanceProvider()


def publish(*, snapshot_path: Path | str, source: str = "yfinance", csv: str | None = None,
            as_of: date | None = None, provider=None) -> dict:
    """Refresh ``snapshot_path``; return a receipt dict. Never leaves a torn file."""
    target = Path(snapshot_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    work_dir = Path(tempfile.mkdtemp(prefix="us-refresh-", dir=target.parent))
    receipt: dict = {"snapshot_path": str(target), "work_dir": str(work_dir),
                     "source": source, "published": False, "reason": None}
    try:
        try:
            config = builder.load_config()
            if provider is None:
                provider = CsvProvider(csv) if source == "csv" else _default_provider()
            result = builder.build(config, provider, as_of=as_of)
        except Exception as exc:  # noqa: BLE001 - any upstream failure keeps the old file
            receipt["reason"] = f"build_failed: {exc!r}"
            raise RefreshFailed(receipt["reason"]) from exc

        availability = result.part.get("availability")
        receipt["availability"] = availability
        receipt["as_of"] = result.part.get("as_of")
        if result.problems:
            receipt["reason"] = f"build_problems: {result.problems}"
            raise RefreshRefused(receipt["reason"])
        if availability not in PUBLISHABLE_AVAILABILITY:
            receipt["reason"] = f"availability_not_publishable: {availability}"
            raise RefreshRefused(receipt["reason"])

        files = builder.write_outputs(result, work_dir)
        part, contract_reason = store.load_snapshot_file(files["snapshot"])
        if part is None:
            receipt["reason"] = f"reader_contract_rejected: {contract_reason}"
            raise RefreshRefused(receipt["reason"])

        final_files = {}
        for name, temp_path in files.items():
            final_path = target.parent / Path(temp_path).name
            _replace_file(Path(temp_path), final_path)
            final_files[name] = str(final_path)
        receipt["files"] = final_files
        receipt["published"] = True
        receipt["reason"] = None
        return receipt
    finally:
        _record_receipt(target.parent, receipt)
        shutil.rmtree(work_dir, ignore_errors=True)


def _replace_file(temp_path: Path, final_path: Path) -> None:
    """Atomic on POSIX and Windows when both paths are on the same volume."""
    import os

    os.replace(temp_path, final_path)


def _record_receipt(directory: Path, receipt: dict) -> None:
    try:
        (directory / RECEIPT_NAME).write_bytes(
            (json.dumps(receipt, ensure_ascii=False, indent=1, default=str) + "\n").encode("utf-8"))
    except (OSError, TypeError, ValueError):
        pass  # diagnostics only; never mask the primary outcome


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--snapshot-path", help="live snapshot file; defaults to US_MARKETS_RESEARCH_SNAPSHOT_PATH")
    parser.add_argument("--source", choices=["yfinance", "csv"], default="yfinance")
    parser.add_argument("--csv", help="tidy long CSV for --source csv")
    parser.add_argument("--as-of", help="truncate at this US session date (YYYY-MM-DD)")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")

    configured = args.snapshot_path or store.configured_path()
    if not configured:
        parser.error("no --snapshot-path and US_MARKETS_RESEARCH_SNAPSHOT_PATH is not set")
    try:
        receipt = publish(snapshot_path=configured, source=args.source, csv=args.csv,
                          as_of=date.fromisoformat(args.as_of) if args.as_of else None)
    except RefreshRefused as exc:
        print(json.dumps({"published": False, "refused": str(exc)}, ensure_ascii=False))
        return 1
    except RefreshFailed as exc:
        print(json.dumps({"published": False, "failed": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(receipt, ensure_ascii=False, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
