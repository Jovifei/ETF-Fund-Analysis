"""Main-table levels/forecast surfacing for the strategy email renderer.

The per-row decision table (逐标的决策点) must show, for every row that has
the data: nearest support/resistance zones and the next-day forecast, so a
reader sees levels and expected move without jumping to the later sections.
Missing data must degrade to an empty/placeholder cell, never raise.
"""
import importlib.util
import json
import subprocess
import sys
import types
from pathlib import Path

import pytest

_RENDERER = (
    Path(__file__).resolve().parents[2]
    / "research" / "etf_structure_features" / "email_render" / "render_strategy_email.py"
)


@pytest.fixture(scope="module")
def mod():
    # market_summary is a workstation-only sibling module (the Bot host
    # provides it at send time); stub it so the renderer imports standalone.
    stub = types.ModuleType("market_summary")
    stub.format_market_summary_text = lambda ms: []
    stub.format_market_summary_html = lambda *a, **k: ""
    stub.build_market_summary = lambda *a, **k: None
    sys.modules.setdefault("market_summary", stub)
    spec = importlib.util.spec_from_file_location("render_strategy_email", _RENDERER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ROW = {
    "ts_code": "510300.SH", "name": "沪深300ETF", "grade": "观望",
    "grade_reason": "测试理由", "price": 3.95, "return_1d": 0.005, "return_5d": -0.01,
    "theme_l1": "宽基", "theme_l2": "沪深300",
    "nearest_support": {"zone_low": 3.80, "zone_high": 3.85, "distance_pct": -2.1,
                        "methods": ["fractal"]},
    "nearest_resistance": {"zone_low": 4.08, "zone_high": 4.12, "distance_pct": 3.8,
                           "methods": ["box"]},
    "fc": {"1": {"expected_return": 0.012, "p_up": 0.6, "as_of_date": "2026-11-06"}},
}


def _ctx(mod, rows):
    data = {"rows": rows, "manifest": {}, "overview": {}, "sector_timing": None}
    return mod.build_context(data, "14:45", "2026-11-07", None, "", None, "bundle", "1")


def test_levels_cell_parts_from_near_zones(mod):
    parts = mod.levels_cell_parts(ROW)
    assert [p[0] for p in parts] == ["支", "压"]
    assert "3.8" in parts[0][1] and "%" in (parts[0][2] or "")
    assert "4.1" in parts[1][1] and "%" in (parts[1][2] or "")


def test_levels_cell_parts_zone_dict_fallback(mod):
    row = {"support_zone": {"low": 3.70, "high": 3.75}}
    parts = mod.levels_cell_parts(row)
    assert len(parts) == 1 and parts[0][0] == "支" and "3.7" in parts[0][1]


def test_levels_cell_parts_empty(mod):
    assert mod.levels_cell_parts({}) == []
    assert mod.levels_cell_parts({"nearest_support": None, "support_zone": None}) == []


def test_next_day_forecast_fc_and_legacy(mod):
    assert mod.next_day_forecast(ROW)["expected_return"] == 0.012
    legacy = {"fc1": {"expected_return": -0.004, "p_up": 0.4}}
    assert mod.next_day_forecast(legacy)["expected_return"] == -0.004
    assert mod.next_day_forecast({}) is None


def test_render_html_main_table_surfaces_levels_and_forecast(mod):
    html = mod.render_html(_ctx(mod, [ROW]), [])
    assert "支撑/压力" in html
    assert "明日预期" in html
    assert 'colspan="9"' in html
    assert "3.8" in html and "4.1" in html


def test_render_html_missing_data_still_renders(mod):
    bare = {"ts_code": "159915.SZ", "name": "创业板ETF", "grade": "观望", "price": 2.1}
    html = mod.render_html(_ctx(mod, [bare]), [])
    assert "创业板ETF" in html


def test_render_text_row_surfaces_levels_and_forecast(mod):
    text = mod.render_text(_ctx(mod, [ROW]), {})
    assert "明日预期" in text
    assert "3.8" in text


@pytest.mark.parametrize("bad", [None, "false", 1, False])
@pytest.mark.parametrize("slot", ["11:40", "14:30", "14:45"])
def test_strategy_renderer_refuses_incomplete_or_untyped_gate(mod, monkeypatch, tmp_path, bad, slot):
    gates = {f"G{i}": {"pass": True} for i in range(1, 8)}
    if bad is None:
        del gates["G7"]
    else:
        gates["G7"]["pass"] = bad
    gate_path = tmp_path / "gates.json"
    gate_path.write_text(json.dumps(gates), encoding="utf-8")
    out = tmp_path / "out"
    monkeypatch.setattr(mod, "setup_matplotlib", lambda: pytest.fail("strategy must be rejected before rendering"))
    monkeypatch.setattr(sys, "argv", [
        "render_strategy_email.py", "--input", str(tmp_path / "unused.json"),
        "--date", "2026-11-26", "--slot", slot, "--gates", str(gate_path),
        "--out", str(out), "--attach-dir", str(tmp_path / "png"),
    ])

    mod.main()

    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["variant"] == "not_ready"
    assert manifest["attachments"] == []


@pytest.mark.parametrize("gate_text", [None, "{", "{}"])
def test_close_renderer_refuses_unreadable_or_empty_gate_report(mod, monkeypatch, tmp_path, gate_text):
    gate_path = tmp_path / "gates.json"
    if gate_text is not None:
        gate_path.write_text(gate_text, encoding="utf-8")
    out = tmp_path / "out"
    monkeypatch.setattr(sys, "argv", [
        "render_strategy_email.py", "--input", str(tmp_path / "unused.json"),
        "--date", "2026-11-26", "--slot", "收盘复核", "--gates", str(gate_path),
        "--out", str(out), "--attach-dir", str(tmp_path / "png"),
    ])

    mod.main()

    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["variant"] == "not_ready"
    assert manifest["attachments"] == []


def test_extract_cli_preserves_structure_into_rendered_rows(mod, tmp_path):
    matching_date = '2026-11-26'
    structure = {
        'schema_version': 'structure_v1',
        'as_of': matching_date,
        'wyckoff_phase': 'accumulation',
        'dow_phase': 'uptrend',
        'atr_risk_bucket': 'high',
        'atr14': 0.3,
    }
    codes = ('510300.SH', '512480.SH', '159915.SZ', '512000.SH', '510500.SH')
    rows = [
        {**ROW, 'ts_code': code, 'support_resistance': {
            'snapshot_as_of_date': matching_date, 'atr14': 0.2,
        }}
        for code in codes
    ]
    rows[0]['structure_v1'] = structure
    bundle = tmp_path / 'bundle.json'
    bundle.write_text(json.dumps({
        'manifest': {'sequence': 42},
        'parts': {
            'overview': {'rows': rows},
            'details': {
                codes[0]: {'structure_v1': {**structure, 'atr_risk_bucket': 'low'}},
                codes[1]: {'structure_v1': structure},
            },
        },
    }), encoding='utf-8')
    sidecar = tmp_path / 'sidecar.json'
    sidecar.write_text(json.dumps([
        {**structure, 'ts_code': codes[2], 'as_of': '2026-11-25'},
        {**structure, 'ts_code': codes[4], 'as_of': None},
        {**structure, 'ts_code': codes[3]},
    ]), encoding='utf-8')

    result = subprocess.run(
        [sys.executable, '-I', '-B', '-X', 'utf8', str(_RENDERER.with_name('extract_slim.py')),
         str(bundle), '--structure-sidecar', str(sidecar)],
        check=True, capture_output=True,
    )
    slim = json.loads(result.stdout)
    assert slim['manifest']['sequence'] == 42
    for i in (0, 1, 3):
        assert slim['rows'][i]['structure_v1']['atr_risk_bucket'] == 'high'
        assert slim['rows'][i]['structure_v1']['atr14'] == 0.3
        assert slim['rows'][i]['atr14'] == 0.2
    for i in (2, 4):
        assert 'structure_v1' not in slim['rows'][i]
    assert slim['rows'][0]['structure_v1']['research_only'] is True
    html = mod.render_html(_ctx(mod, slim['rows']), [])
    assert all(label in html for label in ('吸筹', '上升趋势', '高波'))


def _synthetic_render(mod, monkeypatch, tmp_path, *, fail=None, concepts=False):
    from PIL import Image

    source = tmp_path / "input.json"
    source.write_text(json.dumps({
        "slim_version": "fixture", "manifest": {"sequence": 42},
        "rows": [{"ts_code": "510300.SH", "name": "合成", "grade": "观望", "price": 1,
                  "quote_source_time": "2026-11-30T14:29:00+08:00"}],
        "market_summary": {"concepts": {"strongest": [{}]}} if concepts else {"indices_note": "fixture"},
    }), encoding="utf-8")
    gates = tmp_path / "gates.json"
    gates.write_text(json.dumps({f"G{i}": True for i in range(1, 8)}), encoding="utf-8")
    out, images = tmp_path / "out", tmp_path / "images"
    out.mkdir(); images.mkdir()
    (out / "manifest.json").write_text('{"variant":"strategy","ready":true}', encoding="utf-8")
    (out / "body.html").write_text("old strategy", encoding="utf-8")
    monkeypatch.setattr(mod, "setup_matplotlib", lambda: None)

    def draw(*args):
        path = args[-1]
        if fail == "raise":
            raise RuntimeError("synthetic render failure")
        if fail == "corrupt":
            path.write_bytes(b"not a PNG")
        else:
            Image.new("RGB", (2, 2)).save(path, format="PNG")

    for name in ("chart_grade_dist", "chart_grade_tiles", "chart_concept_board"):
        monkeypatch.setattr(mod, name, draw)
    monkeypatch.setattr(sys, "argv", [
        "render_strategy_email.py", "--input", str(source), "--date", "2026-11-30",
        "--slot", "14:30", "--gates", str(gates), "--bundle-id", "b" * 64,
        "--out", str(out), "--attach-dir", str(images),
    ])
    return out


@pytest.mark.parametrize("failure", ["raise", "corrupt"])
def test_failed_png_cannot_leave_previous_strategy_ready(mod, monkeypatch, tmp_path, failure):
    out = _synthetic_render(mod, monkeypatch, tmp_path, fail=failure)
    with pytest.raises((RuntimeError, ValueError)):
        mod.main()
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["variant"] == "not_ready" and manifest["ready"] is False
    assert manifest["attachments"] == []
    assert "old strategy" not in (out / "body.html").read_text(encoding="utf-8")


def test_render_manifest_binds_planned_images_and_body_bytes(mod, monkeypatch, tmp_path):
    import hashlib

    out = _synthetic_render(mod, monkeypatch, tmp_path, concepts=True)
    mod.main()
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["ready"] is True and manifest["variant"] == "strategy"
    assert manifest["bundle_id"] == "b" * 64 and manifest["sequence"] == 42
    assert manifest["planned_images"] == [p["cid"] for p in manifest["attachments"]]
    assert len(manifest["planned_images"]) == 3
    for part in manifest["attachments"]:
        data = Path(part["path"]).read_bytes()
        assert part["bytes"] == len(data) and part["sha256"] == hashlib.sha256(data).hexdigest()
    for key in ("body_txt", "body_html"):
        assert manifest[key + "_sha256"] == hashlib.sha256(Path(manifest[key]).read_bytes()).hexdigest()
    assert "htmlBody" in manifest["send_hint"] and "html_body" not in manifest["send_hint"]


def test_planned_concept_chart_failure_cannot_be_silently_omitted(mod, monkeypatch, tmp_path):
    out = _synthetic_render(mod, monkeypatch, tmp_path, concepts=True)
    def fail(*args):
        raise RuntimeError("synthetic concept chart failure")
    monkeypatch.setattr(mod, "chart_concept_board", fail)
    with pytest.raises(RuntimeError, match="concept chart failure"):
        mod.main()
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["ready"] is False and manifest["attachments"] == []
    assert len(manifest["planned_images"]) == 3


@pytest.mark.parametrize("bad", [None, "2026-11-30T14:29:00"])
def test_every_strategy_row_requires_aware_quote_time(mod, monkeypatch, tmp_path, bad):
    out = _synthetic_render(mod, monkeypatch, tmp_path)
    source = tmp_path / "input.json"
    data = json.loads(source.read_text(encoding="utf-8"))
    data["rows"].append({**data["rows"][0], "ts_code": "510500.SH", "quote_source_time": bad})
    source.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="quote"):
        mod.main()
    assert json.loads((out / "manifest.json").read_text(encoding="utf-8"))["ready"] is False


def test_attachment_directory_failure_invalidates_old_output_first(mod, monkeypatch, tmp_path):
    out = _synthetic_render(mod, monkeypatch, tmp_path)
    images = tmp_path / "images"; images.rmdir(); images.write_bytes(b"obstructed directory")
    with pytest.raises(OSError):
        mod.main()
    assert json.loads((out / "manifest.json").read_text(encoding="utf-8"))["ready"] is False


def test_real_renderer_process_dependency_failure_cannot_reuse_old_manifest(mod, monkeypatch, tmp_path):
    out = _synthetic_render(mod, monkeypatch, tmp_path)
    # Deliberately fail a host-only dependency in the real process. No silent
    # formatter stub or simplified HTML may turn this into a successful send.
    program = """import runpy, sys
class RejectHostModule:
    def find_spec(self, fullname, path=None, target=None):
        if fullname == 'market_summary':
            raise ImportError('synthetic missing host dependency')
sys.meta_path.insert(0, RejectHostModule())
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name='__main__')
"""
    command = [sys.executable, "-I", "-B", "-c", program, str(_RENDERER), *sys.argv[1:]]
    result = subprocess.run(command, capture_output=True, timeout=30)
    assert result.returncode != 0
    assert b"synthetic missing host dependency" in result.stderr
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["ready"] is False and manifest["variant"] == "not_ready"
    assert "old strategy" not in (out / "body.html").read_text(encoding="utf-8")
