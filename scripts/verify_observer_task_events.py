"""Correlate sanitized Task Scheduler events and one observation attempt offline.

This does not establish that the attempt originated in the scheduler process.
The caller must supply a complete sanitized event set for the observation window.
"""
from __future__ import annotations

import argparse
import json
from datetime import date, datetime, time
from pathlib import Path
from uuid import UUID
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("Asia/Shanghai")
TASKS = {"before": r"\ETF-Local-Cadence-Observe-Before-V2",
         "after": r"\ETF-Local-Cadence-Observe-After-V2"}


def _time(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("timezone_required")
    return parsed.astimezone(ZONE)


def verify(data):
    failure = {"state": "NOT_PROVEN", "reason": "incomplete_or_ambiguous_evidence"}
    try:
        if set(data) != {"log_enabled", "session", "mode", "events", "attempts"} or data["log_enabled"] is not True:
            return failure
        session = date.fromisoformat(data["session"])
        mode = data["mode"]
        if mode not in TASKS or not isinstance(data["events"], list) or not isinstance(data["attempts"], list):
            return failure
        events, attempts = data["events"], data["attempts"]
        if len(events) != 5 or len(attempts) != 1:
            return failure
        lower, upper = ((time(13, 50), time(13, 55)) if mode == "before" else (time(17, 51), time(18, 30)))
        start = datetime.combine(session, lower, ZONE)
        end = datetime.combine(session, upper, ZONE)
        rows = {}
        instances = set()
        for event in events:
            event_id = event.get("id")
            fields = {"id", "task", "instance", "at"} | ({"result_code"} if event_id == 201 else set())
            if set(event) != fields or type(event_id) is not int or event_id not in (107, 100, 200, 201, 102):
                return failure
            if event_id in rows or event["task"] != TASKS[mode]:
                return failure
            instances.add(UUID(event["instance"]))
            rows[event_id] = _time(event["at"])
            if event_id == 201 and (type(event["result_code"]) is not int or event["result_code"] != 0):
                return failure
        if len(instances) != 1 or set(rows) != {107, 100, 200, 201, 102}:
            return failure
        attempt = attempts[0]
        if set(attempt) != {"mode", "session", "state", "started_at", "finished_at"}:
            return failure
        if attempt["mode"] != mode or attempt["session"] != data["session"] or attempt["state"] != ("CAPTURED" if mode == "before" else "PASS"):
            return failure
        begin, finish = _time(attempt["started_at"]), _time(attempt["finished_at"])
        if not start <= rows[107] <= rows[100] <= rows[200] <= begin <= finish <= rows[201] <= rows[102] < end:
            return failure
        return {"state": "CORROBORATED", "reason": "time_correlation_only"}
    except (TypeError, ValueError, AttributeError, KeyError, OverflowError):
        return failure


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="bounded, sanitized JSON; no raw event payloads")
    args = parser.parse_args()
    try:
        if args.input.stat().st_size > 1024 * 1024:
            raise ValueError("input_too_large")
        def unique(pairs):
            output = {}
            for key, value in pairs:
                if key in output:
                    raise ValueError("duplicate_field")
                output[key] = value
            return output
        def nonfinite(_):
            raise ValueError("nonfinite_value")
        result = verify(json.loads(args.input.read_text(encoding="utf-8-sig"),
                                   object_pairs_hook=unique, parse_constant=nonfinite))
    except (OSError, ValueError, TypeError):
        result = {"state": "NOT_PROVEN", "reason": "invalid_input"}
    print(json.dumps(result))
    return 0 if result["state"] == "CORROBORATED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
