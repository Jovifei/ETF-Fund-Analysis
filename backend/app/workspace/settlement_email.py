"""Render accepted 18:00 settlement content in memory; never send or fetch."""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from html import escape
from io import BytesIO
from math import isfinite

from app.workspace.local_digest import TZ, Digest
from app.workspace.local_display_contract import verify_bundle_integrity
from app.workspace.protocol import safe_text
from app.workspace.shadow_bundle import digest

GRADES = ("可加仓", "可入场", "可试探", "观望", "减仓")
FOCUS = {"可加仓", "减仓"}
CODE = re.compile(r"[0-9]{6}\.(?:SH|SZ|BJ)")
SITE = "https://etf.joviluma.com"


@dataclass(frozen=True)
class InlinePNG:
    content_id: str
    filename: str
    data: bytes = field(repr=False)
    mime_type: str = "image/png"


@dataclass(frozen=True)
class SettlementEmail:
    subject: str
    plain: str = field(repr=False)
    html: str = field(repr=False)
    inline_images: tuple[InlinePNG, ...] = field(repr=False)


def _positive(value):
    return type(value) in (int, float) and isfinite(value) and value > 0


def _text(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 160 or any(ord(c) < 32 for c in value):
        raise ValueError("bounded settlement text required")
    return safe_text(value)


def _level(value, kind):
    if value is None:
        return None
    if not isinstance(value, dict) or not _positive(value.get("price")):
        raise ValueError("eligible nearest price required")
    if value.get("kind", value.get("type", kind)) != kind:
        raise ValueError("nearest price direction mismatch")
    price = value["price"]
    low = value.get("zone_low", value.get("lower"))
    high = value.get("zone_high", value.get("upper"))
    if low is None and high is None:
        low = high = price
    if not _positive(low) or not _positive(high) or not low <= price <= high:
        raise ValueError("eligible nearest zone required")
    return price, low, high


def _chart(chart, code, session):
    if (not isinstance(chart, dict) or chart.get("ts_code", code) != code
            or chart.get("interval", "1d") != "1d" or chart.get("available") is not True
            or chart.get("source_as_of") != session):
        raise ValueError("current-session focus chart required")
    raw = (chart.get("sr_overlay_allowed") is True and chart.get("raw_overlay_allowed") is not False
           and (chart.get("basis_transition") is not True or chart.get("raw_overlay_allowed") is True))
    if raw:
        bars, panel, basis = chart.get("bars"), chart.get("support_resistance"), "原始行情"
    elif chart.get("basis_transition") is True and chart.get("research_sr_overlay_allowed") is True:
        bars, panel, basis = chart.get("research_bars"), chart.get("research_support_resistance"), "拆分调整研究"
    else:
        raise ValueError("compatible focus chart basis required")
    if not isinstance(bars, list) or not bars or not isinstance(panel, dict):
        raise ValueError("qualified focus chart and nearest prices required")
    previous = None
    for bar in bars:
        day = date.fromisoformat(bar["date"]).isoformat()
        if (day > session or previous is not None and day <= previous
                or any(not _positive(bar.get(k)) for k in ("open", "high", "low", "close"))
                or not bar["low"] <= min(bar["open"], bar["close"]) <= max(bar["open"], bar["close"]) <= bar["high"]):
            raise ValueError("settled OHLC focus candles required")
        previous = day
    if previous != session:
        raise ValueError("current-session final candle required")
    levels = (_level(panel.get("nearest_support"), "support"),
              _level(panel.get("nearest_resistance"), "resistance"))
    if not any(levels):
        raise ValueError("eligible nearest focus prices required")
    return bars[-60:], levels, basis


def _png(code, session, bars, levels, basis):
    try:
        from PIL import Image, ImageDraw
    except ImportError as exc:
        raise ValueError("PNG renderer unavailable") from exc
    image = Image.new("RGB", (960, 420), "#101827")
    draw = ImageDraw.Draw(image)
    left, top, right, bottom = 65, 55, 820, 350
    prices = [b[k] for b in bars for k in ("low", "high")]
    prices += [value for level in levels if level for value in level]
    low, high = min(prices), max(prices)
    padding = max((high-low)*0.08, high*0.005)
    low, high = low-padding, high+padding
    def y(price):
        return bottom-(price-low)/(high-low)*(bottom-top)
    draw.text((left, 15), f"{code}  {session}  {'Raw' if basis == '原始行情' else 'Adjusted research'}  1D", fill="white")
    for i in range(5):
        price = low+(high-low)*i/4
        line_y = y(price)
        draw.line((left, line_y, right, line_y), fill="#29354a")
        draw.text((5, line_y-5), f"{price:.4f}", fill="#b5c3db")
    for level, color, label in zip(levels, ("#41bc98", "#f37283"), ("S", "R"), strict=True):
        if level:
            price, zone_low, zone_high = level
            draw.rectangle((left, y(zone_high), right, y(zone_low)), fill="#203948" if label == "S" else "#492a38")
            draw.line((left, y(price), right, y(price)), fill=color, width=2)
            draw.text((right+8, y(price)-5), f"{label} {price:.6f}", fill=color)
    step = (right-left)/len(bars)
    width = min(10, max(2, step*0.6))
    for i, bar in enumerate(bars):
        x = left+(i+0.5)*step
        color = "#f37283" if bar["close"] >= bar["open"] else "#41bc98"
        draw.line((x, y(bar["high"]), x, y(bar["low"])), fill=color, width=1)
        a, b = sorted((y(bar["open"]), y(bar["close"])))
        draw.rectangle((x-width/2, a, x+width/2, max(a+1, b)), fill=color)
    draw.text((left, bottom+15), bars[0]["date"], fill="#b5c3db")
    draw.text((right-70, bottom+15), bars[-1]["date"], fill="#b5c3db")
    draw.text((left, bottom+40), f"Close {bars[-1]['close']:.6f} | Research only | Not realtime", fill="#b5c3db")
    output = BytesIO()
    image.save(output, format="PNG")
    data = output.getvalue()
    with Image.open(BytesIO(data)) as check:
        check.verify()
    return data


def render_settlement_email(*, bundle, current_digest: Digest, now: datetime) -> SettlementEmail:
    """Require a previously accepted Digest and recheck its exact immutable content."""
    if (not isinstance(current_digest, Digest) or not isinstance(now, datetime) or now.tzinfo is None
            or not verify_bundle_integrity(bundle, now=now)):
        raise ValueError("current validated immutable settlement bundle required")
    manifest, parts, binding = bundle["manifest"], bundle["parts"], current_digest.binding
    session = binding.get("session")
    if (session != now.astimezone(TZ).date().isoformat() or binding.get("kind") != "eod"
            or binding.get("slot") != "18:00" or binding.get("data_as_of") != session
            or binding.get("bundle_id") != digest(manifest)
            or type(binding.get("generation")) is not int or binding["generation"] != manifest["sequence"]
            or binding.get("expires_at") != manifest["expires_at"]):
        raise ValueError("accepted 18:00 settlement binding required")
    observation = manifest.get("input_observation") or {}
    if (observation.get("type") != "settled_daily_research" or observation.get("source_session") != session
            or observation.get("is_realtime") is not False or parts["overview"].get("contains_mock") is not False):
        raise ValueError("explicit nonmock settled-session input required")
    rows = parts["overview"].get("rows")
    if (not isinstance(rows, list) or len(rows) != 34 or any(not isinstance(r, dict) for r in rows)
            or any(not isinstance(r.get("ts_code"), str) or not CODE.fullmatch(r["ts_code"]) for r in rows)
            or len({r["ts_code"] for r in rows}) != 34
            or {r["ts_code"] for r in rows} != set(manifest["universe"])):
        raise ValueError("34 distinct settlement session rows required")
    generation = manifest["sequence"]
    counts = Counter(row.get("grade") for row in rows)
    distribution = " · ".join(f"{grade} {counts[grade]}" for grade in GRADES)
    subject = f"ETF 收盘｜{session}｜可加仓 {counts['可加仓']} · 减仓 {counts['减仓']}"
    notes = "收盘数据非实时，分级和价位供研究参考。"
    plain = [subject, distribution, notes]
    html = [f'<!doctype html><html lang="zh-CN"><meta charset="utf-8"><body><h1>{subject}</h1>',
            f"<p>{distribution}</p><p>{notes}</p><p>数据日期 {session} · 批次 {generation}</p>",
            "<h2>加仓与减仓重点</h2>"]
    images, table, plain_rows = [], [], []
    for row in rows:
        code = row["ts_code"]
        detail = parts["details"].get(code)
        if not isinstance(detail, dict) or detail.get("daily_as_of") != session:
            raise ValueError("34 current-session detail rows required")
        name = _text(row.get("name") or detail.get("instrument", {}).get("name"))
        grade = row.get("grade")
        if grade not in GRADES:
            raise ValueError("closed settlement research grade required")
        price = (detail.get("quote") or {}).get("price")
        if price is not None and not _positive(price):
            raise ValueError("finite settlement observed price required")
        price_text = "缺失" if price is None else f"{price:.6f}"
        panel = row.get("support_resistance") or {}
        if not isinstance(panel, dict):
            raise ValueError("published settlement levels object required")
        values = [_level(panel.get("nearest_" + kind), kind) for kind in ("support", "resistance")]
        support, resistance = ("—" if level is None else f"{level[0]:.6f}" for level in values)
        url = f"{SITE}/etf/{code}?generation={generation}"
        plain_rows.append(f"{name} {code} · {grade} · 最后观测价格 {price_text} · 支撑 {support} · 压力 {resistance} · {url}")
        table.append(f'<tr><td><a href="{url}">{escape(name)} {code}</a></td><td>{grade}</td>'
                     f'<td>{price_text}</td><td>{support}</td><td>{resistance}</td></tr>')
        if grade not in FOCUS:
            continue
        chart = parts["charts"].get(code)
        bars, levels, basis = _chart(chart, code, session)
        basis_id = panel.get("price_basis_id")
        if (basis == "拆分调整研究" and isinstance(basis_id, str) and basis_id
                and basis_id == chart.get("research_price_basis_id")
                and panel.get("source_as_of_date") == panel.get("snapshot_as_of_date") == session):
            levels = tuple(zone if line and zone and line[0] == zone[0] and line[1] == line[2] else line
                           for line, zone in zip(levels, values, strict=True))
        close = bars[-1]["close"]
        captions = [f"{basis} · {'研究收盘' if basis == '拆分调整研究' else '图表收盘'} {close:.6f}"]
        for level, label in zip(levels, ("支撑", "压力"), strict=True):
            if level is None:
                captions.append(f"{label}未提供")
            else:
                price, low, high = level
                zone = f"；区间 {low:.6f}–{high:.6f}" if low != high else ""
                captions.append(f"{label} {price:.6f}{zone}；较同口径收盘 {(price/close-1)*100:+.2f}%")
        caption = " · ".join(captions)
        cid = f"settlement-{generation}-{code.replace('.', '-')}-{binding['bundle_id'][:12]}@etf.local"
        images.append(InlinePNG(cid, f"{code}.png", _png(code, session, bars, levels, basis)))
        raw_reason = row.get("grade_reason")
        reason = _text(raw_reason) if raw_reason else ""
        plain.append(f"{name} {code} · {grade}")
        html.append(f"<h3>{escape(name)} {code} · {grade}</h3>")
        if reason:
            plain.append(reason)
            html.append(f"<p>{escape(reason)}</p>")
        plain.append(caption)
        html.extend([f"<p>{caption}</p>",
                     f'<a href="{url}"><img src="cid:{cid}" alt="{escape(name, quote=True)} 同批收盘日线与最近价位" width="960" style="max-width:100%;height:auto"></a>'])
    if not images:
        html.append("<p>本批次无可加仓或减仓重点；全部标的见下表。</p>")
        plain.append("本批次无可加仓或减仓重点。")
    plain.extend(["34 只标的汇总", *plain_rows])
    html.extend(["<h2>全部34只标的</h2><table><thead><tr><th>标的与同批详情</th><th>研究分级</th><th>最后观测价格</th><th>支撑</th><th>压力</th></tr></thead><tbody>",
                 *table, "</tbody></table></body></html>"])
    return SettlementEmail(subject, safe_text("\n".join(plain)), safe_text("\n".join(html)), tuple(images))
