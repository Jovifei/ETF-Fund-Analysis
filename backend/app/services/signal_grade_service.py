"""Read-only ETF signal grading view (signal-grade-v0.3.9-macd-warning-watch).

Derives colourful research labels from stored indicator/quote/forecast snapshots.
Does not mutate production signal thresholds, holdings, or orders.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import PROJECT_ROOT, Settings, get_settings
from app.services.settled_daily_input import SettledDailyInput, require_settled_daily_input
from app.models import EtfShareScale, ForecastSnapshot, IndicatorSnapshot, Instrument, QuoteSnapshot
from app.services.flow_share_research import (
    FLOW_CONTRACT,
    SHANGHAI,
    build_flow_share_view,
    latest_share_scales,
)
from app.services.kline_stabilization_service import KlineStabilizationService
from app.services.snapshot_contract import (
    SNAPSHOT_CONTRACT_VERSION,
    quote_issues,
    snapshot_issues,
)
from app.utils.indicator_state import (
    KDJ_CROSS_UNCONFIRMED_LABEL,
    classify_kdj,
    classify_ma,
    classify_macd,
    classify_rsi,
    classify_td,
    classify_volume,
)
from app.utils.numbers import finite_or_none

__all__ = [
    "GRADE_ORDER",
    "GRADE_REASONS",
    "SignalGradeService",
    "assign_grade",
    "classify_kdj",
    "classify_ma",
    "classify_macd",
    "classify_row",
    "classify_rsi",
    "classify_td",
    "classify_volume",
    "quote_percent_points_to_ratio",
]

GRADE_ORDER = ("可加仓", "可入场", "可试探", "观望", "减仓")
GRADE_REASONS = {
    "可加仓": "J < 90 · 上涨放量 · MA多头排列",
    "可入场": "J 低于分级上限 · 均线或 MACD 符合条件",
    "可试探": "J 低于分级上限 · 未满足加仓或入场条件",
    "观望": "触发观望条件",
    "减仓": "触发 KDJ 或 MACD 看空条件",
    "数据异常": "核心指标缺失，停止分级",
}


def _f(values: dict[str, Any], key: str) -> float | None:
    return finite_or_none(values.get(key))


def quote_percent_points_to_ratio(value: object) -> float | None:
    """Normalize QuoteSnapshot.pct_change percentage points to decimal ratio."""
    number = finite_or_none(value)
    return round(number / 100.0, 12) if number is not None else None


def _grade_and_reason(
    *,
    pct_change: float | None,
    volume: dict[str, Any],
    ma: dict[str, Any],
    macd: dict[str, Any],
    kdj: dict[str, Any],
    cfg: dict[str, Any],
) -> tuple[str, str]:
    j = kdj.get("j")
    if j is None or any(factor["kind"] == "unknown" for factor in (kdj, ma, macd, volume)):
        return "数据异常", GRADE_REASONS["数据异常"]
    rising_expand = pct_change is not None and pct_change > 0 and volume["kind"] == "expand"
    stall = volume["kind"] == "expand" and (pct_change is None or pct_change <= float(cfg["stall_return"]))
    warning = macd["kind"] == "approach_death"
    reduce = kdj.get("death") or macd["kind"] == "death"
    if reduce or warning:
        reasons = []
        if kdj.get("death"):
            reasons.append(kdj["note"] if kdj.get("label") == KDJ_CROSS_UNCONFIRMED_LABEL else "KDJ死叉")
        if macd["kind"] == "death":
            reasons.append("MACD死叉")
        if warning:
            reasons.append(f"MACD{macd.get('label') or '正柱预警'}，未确认死叉，仅提醒")
        return ("减仓" if reduce else "观望"), " · ".join(reasons)
    if kdj["kind"] in {"overbought", "high"} or stall:
        reasons = []
        if kdj["kind"] in {"overbought", "high"}:
            reasons.append("KDJ超买" if kdj["kind"] == "overbought" else "KDJ偏高")
        if stall:
            reasons.append("放量滞涨" if pct_change is not None else "放量，涨跌数据缺失")
        return "观望", " · ".join(reasons)
    j_cap = float(cfg["j_add_cap"])
    if j < j_cap and rising_expand and ma["kind"] == "bull":
        return "可加仓", f"J < {j_cap:g} · 上涨放量 · MA多头排列"
    structure_ok = ma["kind"] == "bull" or macd["kind"] in {"gold", "approach_gold", "bull_cont"}
    if j < j_cap and not kdj.get("death") and kdj["kind"] != "overbought" and structure_ok:
        structure_reason = "MA多头排列" if ma["kind"] == "bull" else "MACD " + str(macd.get("label") or "形态符合条件")
        return "可入场", f"J 低于分级上限 · {structure_reason}"
    if j < j_cap:
        return "可试探", GRADE_REASONS["可试探"]
    return "观望", f"J 达到分级上限 {j_cap:g}"


def assign_grade(
    *,
    pct_change: float | None,
    volume: dict[str, Any],
    ma: dict[str, Any],
    macd: dict[str, Any],
    kdj: dict[str, Any],
    cfg: dict[str, Any],
) -> str:
    grade, _ = _grade_and_reason(pct_change=pct_change, volume=volume, ma=ma, macd=macd, kdj=kdj, cfg=cfg)
    return grade


def classify_row(
    values: dict[str, Any],
    *,
    pct_change: float | None,
    previous: dict[str, Any] | None = None,
    cfg: dict[str, Any] | None = None,
    require_confirmed_prior: bool = False,
) -> dict[str, Any]:
    cfg = cfg or {}
    volume = classify_volume(_f(values, "volume_ratio"), float(cfg.get("volume_expand", 1.35)), float(cfg.get("volume_contract", 0.85)))
    ma = classify_ma(values, previous)
    macd = classify_macd(values, previous, float(cfg.get("macd_approach_hist", 0.0008)))
    kdj = classify_kdj(values, previous, {
        "j_overbought": cfg.get("j_overbought", 100),
        "j_high": cfg.get("j_high", 90),
        "j_low": cfg.get("j_low", 20),
    })
    rsi = classify_rsi(_f(values, "rsi14"), {
        "rsi_overbought": cfg.get("rsi_overbought", 70),
        "rsi_strong": cfg.get("rsi_strong", 50),
        "rsi_oversold": cfg.get("rsi_oversold", cfg.get("rsi_weak", 30)),
    })
    td = classify_td(values)
    vs_yesterday = None
    if pct_change is not None:
        prev_ret = _f(previous or {}, "return_1d")
        if prev_ret is None:
            vs_yesterday = "up" if pct_change > 0 else "down" if pct_change < 0 else "flat"
        else:
            vs_yesterday = "up" if pct_change > prev_ret else "down" if pct_change < prev_ret else "flat"
    grade, grade_reason = _grade_and_reason(pct_change=pct_change, volume=volume, ma=ma, macd=macd, kdj=kdj, cfg={
        "j_add_cap": cfg.get("j_add_cap", 90),
        "stall_return": cfg.get("stall_return", 0.002),
    })
    if require_confirmed_prior:
        from app.utils.indicator_history import has_comparison
        if not has_comparison(previous):
            grade = "数据异常"
            grade_reason = "前一交易日的同口径指标未确认，停止分级"
    return {
        "volume": volume,
        "ma": ma,
        "macd": macd,
        "kdj": kdj,
        "rsi": rsi,
        "td": td,
        "grade": grade,
        "grade_reason": grade_reason,
        "vs_yesterday": vs_yesterday,
        "return_5d": _f(values, "return_5d"),
        "return_1d": _f(values, "return_1d") if pct_change is None else pct_change,
    }


class SignalGradeService:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.strategy = self.settings.load_strategy()
        self.config = dict(self.strategy.get("signal_grade", {}))
        self.version = str(self.strategy.get("signal_grade_version", "signal-grade-v0.3.9-macd-warning-watch"))
        # 行业/概念/全市场板块口径与「K线企稳分析看板」共用同一份配置，
        # 保证两个只读研究视图的板块数据完全一致。
        self.workbench_config = self._load_workbench_config()

    # ---------- 板块配置与查询 ----------

    @staticmethod
    def _load_workbench_config() -> dict[str, Any]:
        """加载 config/etf_1430_workbench.json（与 K线企稳分析看板同一份）。

        文件缺失或非法时返回空字典，调用方按"无板块数据"处理，不抛异常。
        """
        import json

        path = PROJECT_ROOT / "config" / "etf_1430_workbench.json"
        if not path.is_file():
            return {}
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return raw if isinstance(raw, dict) else {}

    def _alias(self, key: str) -> dict[str, str]:
        """读取主题→板块名 的显式映射表（去掉下划线开头的注释键）。"""
        raw = self.workbench_config.get(key) or {}
        if not isinstance(raw, dict):
            return {}
        return {k: str(v) for k, v in raw.items() if not k.startswith("_") and isinstance(v, str)}

    def _broad_market_themes(self) -> set[str]:
        """需要展示全市场宽度的宽基/指数主题（同时匹配 theme_l1 与 theme_l2）。"""
        raw = self.workbench_config.get("broad_market_themes") or []
        if not isinstance(raw, list):
            return set()
        return {str(t) for t in raw if isinstance(t, str)}

    def _sector_for(self, db: Session, instrument: Instrument) -> dict[str, Any]:
        """按标的主题解析板块涨跌家数，口径与 K线企稳分析看板一致。

        优先级：
        1. 宽基/指数主题（config.broad_market_themes）→ 全市场涨跌家数（board_type='market'）；
        2. 行业板块（board_type='industry'，theme 经 sector_alias 映射后精确命中）；
        3. 概念板块（board_type='concept'，theme 经 concept_alias 映射后精确命中）；
        4. 都没有 → up/down 为 None，note 明确说明缺少哪类数据。

        匹配一律精确，不用无关板块兜底（避免误导判断）。
        """
        broad_themes = self._broad_market_themes()
        if instrument.theme_l1 in broad_themes or instrument.theme_l2 in broad_themes:
            breadth = KlineStabilizationService._market_breadth(db)
            if breadth is not None:
                return {
                    "label": f"全市场 {breadth['up']}涨 {breadth['down']}跌",
                    "up": breadth["up"],
                    "down": breadth["down"],
                    "note": f"全市场涨跌家数 · {breadth['trade_date']} · 源 {breadth.get('source')}",
                    "sector_name": breadth.get("sector_name"),
                    "board_type": "market",
                }
            return {
                "label": "未验证 / 不可用",
                "up": None,
                "down": None,
                "note": "无全市场涨跌家数",
                "sector_name": None,
                "board_type": "market",
            }

        industry = KlineStabilizationService._sector_state(
            db, instrument, self._alias("sector_alias"), board_type="industry"
        )
        if industry.get("up") is not None:
            return {
                "label": f"{industry['sector_name']} {industry['up']}涨 {industry['down']}跌",
                "up": industry["up"],
                "down": industry["down"],
                "note": f"行业板块 · {industry['trade_date']}",
                "sector_name": industry.get("sector_name"),
                "board_type": "industry",
            }

        concept = KlineStabilizationService._sector_state(
            db, instrument, self._alias("concept_alias"), board_type="concept"
        )
        if concept.get("up") is not None:
            return {
                "label": f"{concept['sector_name']} {concept['up']}涨 {concept['down']}跌",
                "up": concept["up"],
                "down": concept["down"],
                "note": f"概念板块 · {concept['trade_date']}",
                "sector_name": concept.get("sector_name"),
                "board_type": "concept",
            }

        return {
            "label": "未验证 / 不可用",
            "up": None,
            "down": None,
            "note": "无对应行业/概念板块数据",
            "sector_name": None,
            "board_type": None,
        }

    def build(self, db: Session, *, as_of: datetime | None = None,
              research_input: SettledDailyInput | None = None) -> dict[str, Any]:
        reference = as_of or datetime.now(self.settings.timezone)
        reference = reference.astimezone(SHANGHAI) if reference.tzinfo else reference.replace(tzinfo=SHANGHAI)
        if research_input is not None:
            require_settled_daily_input(db, self.settings, research_input, at=reference)
        instruments = db.scalars(
            select(Instrument).where(Instrument.enabled.is_(True)).order_by(Instrument.ts_code)
        ).all()
        latest_indicators = self._latest_indicators(db, as_of=reference)
        previous_indicators = self._previous_indicators(db, latest_indicators)
        from app.services.settlement import settled_session
        # An explicitly stale historical display is not a new settlement.
        current_day = settled_session(self.settings, reference) if self.settings.market_provider != "mock" else None
        latest_quotes = self._latest_quotes(db, as_of=reference)
        latest_scales = self._latest_share_scales(db, as_of=reference)
        latest_forecasts = self._latest_horizon_forecasts(db, 1, as_of=reference)

        classified: list[dict[str, Any]] = []
        for instrument in instruments:
            indicator = latest_indicators.get(instrument.id)
            values = dict(indicator.values_json) if indicator and indicator.values_json else {}
            quote = latest_quotes.get(instrument.id)
            flow_share = build_flow_share_view(quote if research_input is None else None,
                                              latest_scales.get(instrument.id), as_of=reference)
            pct = quote_percent_points_to_ratio(quote.pct_change) if quote else _f(values, "return_1d")
            if research_input is not None:
                from app.services.return_observation import observed_returns
                observation = observed_returns(db, self.settings, instrument.id, None, reference)
                pct = observation["value"] if observation["as_of_date"] == research_input.base["target_trade_date"] else None
            previous = previous_indicators.get(instrument.id)
            row = classify_row(
                values, pct_change=pct, previous=previous, cfg=self.config,
                require_confirmed_prior=(research_input is not None or
                                         (indicator is not None and indicator.as_of_date == current_day)),
            )
            forecast = latest_forecasts.get(instrument.id)
            classified.append({
                "ts_code": instrument.ts_code,
                "name": instrument.name,
                "theme_l1": instrument.theme_l1,
                "theme_l2": instrument.theme_l2,
                "pct_change": pct,
                **row,
                "forecast": {
                    "expected_return": forecast.expected_return if forecast else None,
                    "confidence": forecast.confidence if forecast else None,
                    "calibration_status": forecast.calibration_status if forecast else "not_calibrated",
                    "disclaimer": "FORECAST · 非实际结果",
                },
                "quote_is_mock": self.settings.market_provider == "mock",
                "research_only": True,
                "actionable": False,
                "flow_share": flow_share,
                # 板块涨跌家数：复用 K线企稳分析看板的真实板块口径
                # （全市场宽度 / 行业板块 / 概念板块）。
                # 旧实现是"池内同主题 ETF 互比"，因每主题仅 1 只 ETF 而恒为不可用。
                "sector": self._sector_for(db, instrument),
            })

        groups = {key: [row for row in classified if row["grade"] == key] for key in GRADE_ORDER}
        anomaly = [row for row in classified if row["grade"] == "数据异常"]
        counts = {key: len(items) for key, items in groups.items()}
        counts["数据异常"] = len(anomaly)
        up_count = sum(1 for row in classified if (row["pct_change"] or 0) > 0)
        down_count = sum(1 for row in classified if (row["pct_change"] or 0) < 0)
        narrative = (
            f"研究分级 {len(classified)} 只 · 涨 {up_count} / 跌 {down_count}。"
            f"可加仓 {counts['可加仓']} · 可入场 {counts['可入场']} · 可试探 {counts['可试探']} · "
            f"观望 {counts['观望']} · 减仓 {counts['减仓']} · 数据异常 {counts['数据异常']}。"
            "标签为研究提示，非操作指令，不构成下单。"
        )
        return {
            "version": self.version,
            "current_snapshot_contract": SNAPSHOT_CONTRACT_VERSION,
            "flow_share_contract": FLOW_CONTRACT,
            "flow_share_changes_grade": False,
            "disclaimer": self.config.get("disclaimer", "研究提示，非操作指令"),
            "research_only": True,
            "writes_holdings": False,
            "narrative": narrative,
            "counts": counts,
            "groups": groups,
            "anomaly": anomaly,
            "rows": classified,
        }

    def _latest_indicators(
        self, db: Session, *, as_of: datetime | None = None
    ) -> dict[int, IndicatorSnapshot]:
        rows = db.scalars(
            select(IndicatorSnapshot).order_by(
                IndicatorSnapshot.instrument_id,
                IndicatorSnapshot.as_of_date.desc(),
                IndicatorSnapshot.generated_at.desc(),
            )
        ).all()
        latest: dict[int, IndicatorSnapshot] = {}
        for row in rows:
            latest.setdefault(row.instrument_id, row)
        return {
            ident: row for ident, row in latest.items()
            if not snapshot_issues(
                row, self.settings, None, kind="indicator",
                at=as_of or datetime.now(self.settings.timezone)
            )
        }

    @staticmethod
    def _previous_indicators(db: Session, latest: dict) -> dict:
        from app.utils.indicator_history import previous_values
        return {ident: values for ident, current in latest.items()
                if (values := previous_values(db, current)) is not None}

    def _latest_quotes(
        self, db: Session, *, as_of: datetime
    ) -> dict[int, QuoteSnapshot]:
        rows = db.scalars(
            select(QuoteSnapshot).order_by(
                QuoteSnapshot.instrument_id,
                QuoteSnapshot.quote_time.desc(),
                QuoteSnapshot.id.desc(),
            )
        ).all()
        latest: dict[int, QuoteSnapshot] = {}
        for row in rows:
            latest.setdefault(row.instrument_id, row)
        return {
            ident: row for ident, row in latest.items()
            if not quote_issues(row, self.settings, at=as_of)
        }

    @staticmethod
    def _latest_share_scales(db: Session, *, as_of: datetime) -> dict[int, EtfShareScale]:
        return latest_share_scales(db, as_of=as_of)

    def _latest_horizon_forecasts(
        self, db: Session, horizon: int, *, as_of: datetime | None = None
    ) -> dict[int, ForecastSnapshot]:
        rows = db.scalars(
            select(ForecastSnapshot)
            .where(ForecastSnapshot.horizon == horizon)
            .order_by(
                ForecastSnapshot.instrument_id,
                ForecastSnapshot.as_of_date.desc(),
                ForecastSnapshot.generated_at.desc(),
            )
        ).all()
        latest: dict[int, ForecastSnapshot] = {}
        for row in rows:
            latest.setdefault(row.instrument_id, row)
        return {
            ident: row for ident, row in latest.items()
            if not snapshot_issues(
                row, self.settings, None, kind="forecast",
                at=as_of or datetime.now(self.settings.timezone)
            )
        }
