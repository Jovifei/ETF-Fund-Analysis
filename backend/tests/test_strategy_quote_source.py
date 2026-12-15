"""Per-symbol quote identity at the offline preparation boundary. No transport."""
import json
from datetime import timedelta

import pytest

from test_friday_g4_replay import SLOT, _friday_source
from test_prepare_strategy_email import _argv, _bind_source, _renderer_stub
from test_prepare_strategy_email import cli as cli, material as material


@pytest.mark.parametrize(
    "case",
    [
        "matching-per-code", "different-provider", "missing-overview", "missing-detail",
        "missing-both", "blank", "whitespace", "padded", "null", "boolean", "number",
        "bare-overview-time",
    ],
)
def test_quote_provider_binding_before_render(cli, material, tmp_path, case):
    _, man, args, _ = material
    _friday_source(man, args, expires=SLOT + timedelta(minutes=30))
    bundle = json.loads(args["bundle_path"].read_text(encoding="utf-8"))
    parts = bundle["parts"]
    row = parts["overview"]["rows"][16]  # Only one interior row of 34 is varied.
    summary = row["quote"]
    detail = parts["details"][row["ts_code"]]["quote"]
    assert summary["source_time"] == detail["source_time"]
    if case == "matching-per-code":
        # Different instruments may use different providers. The pair must agree.
        summary["source"] = detail["source"] = "second-synthetic-only"
    elif case == "different-provider":
        summary["source"] = "second-synthetic-only"
    elif case.startswith("missing-"):
        if case != "missing-detail":
            del summary["source"]
        if case != "missing-overview":
            del detail["source"]
    elif case == "bare-overview-time":
        summary["source_time"] = summary["source_time"].removesuffix("+08:00")
    else:
        summary["source"] = detail["source"] = {
            "blank": "", "whitespace": "  ", "padded": " test ", "null": None, "boolean": True, "number": 1,
        }[case]

    # Recompute hashes and receipt over the variant, without copying detail into overview.
    _bind_source(man, args, bundle, sync_quotes=False)
    now = SLOT + timedelta(minutes=4)
    assert cli.verify_bundle_integrity(bundle, now=now)
    inputs = (args["bundle_path"], args["receipt_path"])
    original = [path.read_bytes() for path in inputs]
    calls = []

    def render(*a, **kw):
        calls.append("renderer")
        return _renderer_stub(man)(*a, **kw)

    out = tmp_path / "runs"
    result = cli.main(_argv(args, out), now=now, runner=render)
    run, = out.iterdir()
    report = json.loads((run / "preflight.json").read_text(encoding="utf-8"))
    payload = json.loads((run / "gmail-args.json").read_text(encoding="utf-8"))
    raw = (run / "prepared.eml").read_bytes()
    assert [path.read_bytes() for path in inputs] == original
    if case == "matching-per-code":
        assert result == 0 and calls == ["renderer"] and report["ready"] is True and raw
    else:
        assert result == 1 and calls == []
        assert report["ready"] is False and payload["ready"] is False and raw == b""
        reason = "timestamp timezone required" if case == "bare-overview-time" else "quote source differs or missing"
        with pytest.raises(ValueError, match=reason):
            cli._accepted_input(*inputs, session=args["session"], slot=args["slot"],
                                bundle_id=args["bundle_id"], sequence=args["sequence"], now=now)
