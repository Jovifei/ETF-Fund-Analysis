from __future__ import annotations

import hashlib
import logging
import urllib.request
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.core.config import Settings, get_settings
from app.market_context.contracts import (
    ContextKind,
    FreshnessStatus,
    MarketContextItem,
    MarketContextObservation,
    VerificationStatus,
)
from app.providers.base import MarketProvider, ProviderError
from app.providers.bounded_sdk import BoundedSDK, first
from app.providers.types import BarRecord, InstrumentRecord, NewsRecord, QuoteRecord, SectorRecord
from app.utils.numbers import finite_or_none

SPOT_FLOW_CONTRACT = "etf-spot-flow-v1"

logger = logging.getLogger(__name__)

SINA_PRICE_ONLY_SOURCE = "akshare:sina:v101"
SINA_VOLUME_SOURCE = "akshare:sina:v102"
SINA_UNIT_TOLERANCE = 0.10


def _spot_flow(row: dict[str, Any]) -> dict[str, Any]:
    """Map Eastmoney ETF spot flow fields without recomputing missing ones.

    ``基金折价率`` is stored as published percent. Price and IOPV are not used
    to invent a premium, and the sign is not flipped.
    """

    fields = {
        "iopv": finite_or_none(first(row, "IOPV实时估值", "IOPV")),
        "latest_shares": finite_or_none(first(row, "最新份额")),
        "main_net_inflow": finite_or_none(first(row, "主力净流入-净额", "主力净流入")),
        "super_large_net_inflow": finite_or_none(first(row, "超大单净流入-净额", "超大单净流入")),
        "large_net_inflow": finite_or_none(first(row, "大单净流入-净额", "大单净流入")),
        "medium_net_inflow": finite_or_none(first(row, "中单净流入-净额", "中单净流入")),
        "small_net_inflow": finite_or_none(first(row, "小单净流入-净额", "小单净流入")),
        "premium_rate": finite_or_none(first(row, "基金折价率", "折溢价率", "折溢价", "溢价率")),
    }
    fields["flow_contract"] = SPOT_FLOW_CONTRACT if any(value is not None for value in fields.values()) else None
    return fields


class AKShareProvider(MarketProvider):
    name = "akshare"
    quote_selection_capability = "degraded_only"

    def __init__(self, settings: Settings | None = None, *, ak_client: Any | None = None) -> None:
        self.settings = settings or get_settings()
        # Explicit client injection keeps adapter unit tests independent of the
        # optional live-data package. Production still imports the real client
        # and fails closed when it is missing; there is no mock fallback.
        if ak_client is None:
            from importlib.util import find_spec
            if find_spec("akshare") is None:
                raise ProviderError("未安装 akshare；请安装 market 可选依赖")
            ak_client = BoundedSDK("akshare", self.settings.akshare_timeout_seconds)
        self.ak = ak_client
        self.tz = ZoneInfo(self.settings.timezone_name)
        self._watchlist = self.settings.load_watchlist()["instruments"]

    @staticmethod
    def _records(frame: Any) -> list[dict[str, Any]]:
        if frame is None:
            return []
        return frame.to_dict(orient="records") if hasattr(frame, "to_dict") else list(frame)

    def fetch_index_bars(self, symbol, start_date, end_date):
        from app.providers.index_history import akshare_index
        return akshare_index(self, symbol, start_date, end_date)

    def list_instruments(self, codes: list[str] | None = None) -> list[InstrumentRecord]:
        selected = {c.upper() for c in codes} if codes else None
        result: list[InstrumentRecord] = []
        for item in self._watchlist:
            if selected and item["ts_code"].upper() not in selected and item["symbol"] not in selected:
                continue
            result.append(
                InstrumentRecord(
                    ts_code=item["ts_code"].upper(),
                    symbol=item["symbol"],
                    name=item["name"],
                    kind=item.get("kind", "ETF"),
                    exchange=item["ts_code"].split(".")[-1],
                    theme_l1=item.get("theme_l1"),
                    theme_l2=item.get("theme_l2"),
                    benchmark=item.get("benchmark"),
                    enabled=bool(item.get("enabled", True)),
                    metadata={"provider": self.name},
                )
            )
        return result

    def fetch_daily_bars(self, ts_code: str, start_date: date, end_date: date) -> list[BarRecord]:
        symbol = ts_code.split(".")[0]
        kind = next((item.get("kind", "ETF") for item in self._watchlist if item["symbol"] == symbol), "LOF" if symbol.startswith(("16", "50")) else "ETF")
        try:
            result = self._fetch_daily_bars_em(symbol, kind, start_date, end_date, ts_code)
            if not result:
                raise ProviderError("empty_history")
            return result
        except Exception as exc:
            logger.warning("AKShare EM history failed for %s, falling back to sina: %s", ts_code, type(exc).__name__)
            return self._fetch_daily_bars_sina(ts_code, symbol, start_date, end_date)

    def _fetch_daily_bars_em(
        self, symbol: str, kind: str, start_date: date, end_date: date, ts_code: str
    ) -> list[BarRecord]:
        function = self.ak.fund_etf_hist_em if kind.upper() == "ETF" else self.ak.fund_lof_hist_em
        try:
            frame = function(
                symbol=symbol,
                period="daily",
                start_date=start_date.strftime("%Y%m%d"),
                end_date=end_date.strftime("%Y%m%d"),
                adjust="",
            )
        except TypeError:
            frame = function(symbol=symbol, period="daily", start_date=start_date.strftime("%Y%m%d"), end_date=end_date.strftime("%Y%m%d"))
        except Exception as exc:
            raise ProviderError(f"AKShare history failed for {ts_code}: {type(exc).__name__}") from exc
        return self._parse_bars_frame(frame, ts_code)

    def _fetch_daily_bars_sina(
        self, ts_code: str, symbol: str, start_date: date, end_date: date
    ) -> list[BarRecord]:
        """新浪 ETF/LOF 历史行情降级源（fund_etf_hist_sina）。

        东财 fund_etf_hist_em 在部分网络环境下被反爬断连，新浪接口通常可用。
        新浪 symbol 需带交易所前缀（sh/sz），且不区分 ETF/LOF（fund_etf_hist_sina
        同时覆盖二者）。返回列：date/open/high/low/close/volume/amount。

        新浪成交量只有在 ``amount / volume`` 与收盘价相符时才通过
        单位校验（成交量按份额、成交额按元）；否则保留价格-only
        回退，避免把未知单位写入共享量价指标。
        """
        prefix = "sh" if ts_code.upper().endswith(".SH") else "sz"
        function = getattr(self.ak, "fund_etf_hist_sina", None)
        if function is None:
            raise ProviderError(f"AKShare sina history unavailable for {ts_code}")
        try:
            frame = function(symbol=f"{prefix}{symbol}")
        except Exception as exc:
            raise ProviderError(f"AKShare sina history failed for {ts_code}: {type(exc).__name__}") from exc
        result: list[BarRecord] = []
        for row in self._records(frame):
            raw_date = row.get("date")
            try:
                trade_date = raw_date.date() if hasattr(raw_date, "date") else datetime.strptime(str(raw_date)[:10], "%Y-%m-%d").date()
            except Exception:
                continue
            if trade_date < start_date or trade_date > end_date:
                continue
            close = finite_or_none(row.get("close"))
            open_price = finite_or_none(row.get("open"))
            high = finite_or_none(row.get("high"))
            low = finite_or_none(row.get("low"))
            if None in (close, open_price, high, low):
                continue
            volume, amount, source = self._sina_volume_fields(
                close,
                row.get("volume"),
                row.get("amount"),
            )
            raw_volume = finite_or_none(row.get("volume"))
            raw_amount = finite_or_none(row.get("amount"))
            result.append(
                BarRecord(
                    ts_code=ts_code,
                    trade_date=trade_date,
                    open=open_price or 0,
                    high=high or 0,
                    low=low or 0,
                    close=close or 0,
                    pre_close=None,
                    volume=volume,
                    amount=amount,
                    pct_change=None,
                    adjust="none",
                    source=source,
                    raw_volume=raw_volume,
                    raw_amount=raw_amount,
                    source_upstream="sina",
                    endpoint_version="fund_etf_hist_sina:v101",
                )
            )
        result.sort(key=lambda item: item.trade_date)
        for idx, item in enumerate(result):
            if idx > 0 and item.pre_close is None:
                item.pre_close = result[idx - 1].close
        return result

    @staticmethod
    def _sina_volume_fields(
        close: float,
        raw_volume: Any,
        raw_amount: Any,
    ) -> tuple[float | None, float | None, str]:
        """No independent absolute-unit evidence yet: preserve prices only.

        Scaling both fields by 100 leaves amount/volume unchanged. This ratio
        cannot confer a unit contract; existing v102 rows are also quarantined.
        A later approval must bind endpoint/SDK, independent observations and
        date/basis scope. Never mutate old rows by a guessed factor.
        """
        return None, None, SINA_PRICE_ONLY_SOURCE

    def _parse_bars_frame(self, frame: Any, ts_code: str) -> list[BarRecord]:
        result: list[BarRecord] = []
        for row in self._records(frame):
            raw_date = row.get("日期") or row.get("date")
            try:
                trade_date = raw_date.date() if hasattr(raw_date, "date") else datetime.strptime(str(raw_date)[:10], "%Y-%m-%d").date()
            except Exception:
                continue
            close = finite_or_none(row.get("收盘") or row.get("close"))
            open_price = finite_or_none(row.get("开盘") or row.get("open"))
            high = finite_or_none(row.get("最高") or row.get("high"))
            low = finite_or_none(row.get("最低") or row.get("low"))
            if None in (close, open_price, high, low):
                continue
            result.append(
                BarRecord(
                    ts_code=ts_code,
                    trade_date=trade_date,
                    open=open_price or 0,
                    high=high or 0,
                    low=low or 0,
                    close=close or 0,
                    pre_close=None,
                    volume=(finite_or_none(first(row, "成交量", "volume")) * 100 if finite_or_none(first(row, "成交量", "volume")) is not None else None),
                    amount=finite_or_none(row.get("成交额") or row.get("amount")),
                    pct_change=finite_or_none(first(row, "涨跌幅", "pct_change")),
                    adjust="none",
                    source="akshare:em:v101",
                    raw_volume=finite_or_none(first(row, "成交量", "volume")),
                    raw_amount=finite_or_none(row.get("成交额") or row.get("amount")),
                    volume_raw_unit="hand_100_shares", amount_raw_unit="cny",
                    source_upstream="eastmoney", endpoint_version="fund_hist_em:v101",
                )
            )
        result.sort(key=lambda item: item.trade_date)
        for idx, item in enumerate(result):
            if idx > 0 and item.pre_close is None:
                item.pre_close = result[idx - 1].close
        return result

    def fetch_spot_quotes(self, codes: list[str]) -> list[QuoteRecord]:
        wanted = {code.split(".")[0]: code for code in codes}
        rows: list[dict[str, Any]] = []
        errors: list[str] = []
        if not codes:
            return []
        known = {item["symbol"]: item.get("kind", "ETF") for item in getattr(self, "_watchlist", ())}
        kinds = {known.get(code[:6], "LOF" if code.startswith(("16", "50")) else "ETF") for code in codes}
        for kind, function_name in (("ETF", "fund_etf_spot_em"), ("LOF", "fund_lof_spot_em")):
            if kind not in kinds:
                continue
            function = getattr(self.ak, function_name, None)
            if function is None:
                continue
            try:
                rows.extend(self._records(function()))
            except Exception as exc:
                errors.append(f"{function_name}: {type(exc).__name__}")
        now = datetime.now(self.tz)
        result: list[QuoteRecord] = []
        for row in rows:
            symbol = str(row.get("代码") or row.get("symbol") or row.get("基金代码") or "")
            ts_code = wanted.get(symbol)
            if not ts_code:
                continue
            price = finite_or_none(row.get("最新价") or row.get("price") or row.get("当前价"))
            if price is None:
                continue
            pre_close = finite_or_none(row.get("昨收") or row.get("pre_close"))
            pct = finite_or_none(first(row, "涨跌幅", "pct_change"))
            if pct is None and pre_close:
                pct = (price / pre_close - 1) * 100
            source_time = None
            raw_time = first(row, "更新时间", "datetime")
            if raw_time and len(str(raw_time)) > 10:
                try:
                    source_time = datetime.fromisoformat(str(raw_time))
                    if source_time.tzinfo is None:
                        source_time = source_time.replace(tzinfo=self.tz)
                except ValueError:
                    pass
            result.append(
                QuoteRecord(
                    ts_code=ts_code,
                    quote_time=source_time or now,
                    price=price,
                    open=finite_or_none(first(row, "开盘价", "今开", "开盘")),
                    high=finite_or_none(first(row, "最高价", "最高")),
                    low=finite_or_none(first(row, "最低价", "最低")),
                    pre_close=pre_close,
                    pct_change=pct,
                    volume=(finite_or_none(row.get("成交量")) * 100 if finite_or_none(row.get("成交量")) is not None else None),
                    amount=finite_or_none(row.get("成交额")),
                    source="akshare:em:v101",
                    **_spot_flow(row),
                    is_realtime=False,
                    degraded_reason="public_quote_not_qualified" if source_time else "source_timestamp_missing_observed_at_fetch",
                )
            )
        if not result:
            raise ProviderError("AKShare spot returned no matching rows; " + "; ".join(errors))
        return result

    def fetch_share_scales(self, codes: list[str], start_date: date, end_date: date):
        from app.providers.share_scale import fetch_share_scales

        return fetch_share_scales(self.ak, codes, start_date, end_date)

    def fetch_index_constituents(self, index_code: str):
        from app.providers.hs300_snapshot import fetch_index_constituents

        return fetch_index_constituents(self.ak, index_code)

    def fetch_stock_float_market_caps(self):
        from app.providers.hs300_snapshot import fetch_stock_float_market_caps

        return fetch_stock_float_market_caps(self.ak, self.tz)

    def fetch_etf_nav_snapshot(self):
        from app.providers.hs300_snapshot import fetch_etf_nav_snapshot

        return fetch_etf_nav_snapshot(self.ak)

    def fetch_etf_catalog(self):
        from app.providers.hs300_snapshot import fetch_etf_catalog

        return fetch_etf_catalog(self.ak)

    # 板块数据源优先级：东财（含平盘家数）→ 同花顺（无平盘家数，total 按 up+down 计）。
    # 两者都走 AKShare 公开函数，不在业务层硬编码网页接口。
    _SECTOR_SOURCES = (
        ("em", "stock_board_industry_name_em", "板块名称"),
        ("ths", "stock_board_industry_summary_ths", "板块"),
    )

    def fetch_sector_snapshots(self, trade_date: date | None = None) -> list[SectorRecord]:
        """获取行业板块涨跌家数快照（K线企稳看板用）。

        主源为 AKShare 东财行业板块实时行情（stock_board_industry_name_em）；
        东财不可达或返回空时自动降级到同花顺行业汇总（stock_board_industry_summary_ths）。
        两个源都失败才抛 ProviderError，由调用方决定降级（板块列显示 "—"）。

        Args:
            trade_date: 目标交易日，缺省为本地时区今天。

        Returns:
            SectorRecord 列表（每板块一条）。
        """
        target = trade_date or date.today()
        errors: list[str] = []
        for source_key, func_name, name_field in self._SECTOR_SOURCES:
            function = getattr(self.ak, func_name, None)
            if function is None:
                errors.append(f"{source_key}: 接口不可用（akshare 版本过旧）")
                continue
            try:
                frame = function()
            except Exception as exc:
                errors.append(f"{source_key}: {type(exc).__name__}")
                logger.warning("sector source %s failed: %s", source_key, type(exc).__name__)
                continue
            result = self._parse_sector_frame(frame, target, name_field)
            if not result:
                errors.append(f"{source_key}: 返回空数据")
                logger.warning("sector source %s returned no rows", source_key)
                continue
            logger.info("sector snapshots from %s: %d rows", source_key, len(result))
            return result
        raise ProviderError("AKShare sector fetch failed: " + "; ".join(errors))

    def _parse_sector_frame(
        self,
        frame: Any,
        target: date,
        name_field: str,
        board_type: str = "industry",
    ) -> list[SectorRecord]:
        """把板块 DataFrame 归一化为 SectorRecord 列表。

        Args:
            frame: AKShare 返回的板块 DataFrame。
            target: 目标交易日。
            name_field: 板块名称列名（东财 "板块名称" / 同花顺 "板块"）。
            board_type: 板块类别，industry/concept/market。

        Returns:
            SectorRecord 列表；无有效行时返回空列表。
        """
        result: list[SectorRecord] = []
        for row in self._records(frame):
            name = str(row.get(name_field) or row.get("板块名称") or row.get("name") or "").strip()
            if not name:
                continue
            up_count = finite_or_none(row.get("上涨家数") or row.get("up_count")) or 0
            down_count = finite_or_none(row.get("下跌家数") or row.get("down_count")) or 0
            flat_count = finite_or_none(row.get("平盘家数") or row.get("flat_count")) or 0
            total = int(up_count + down_count + flat_count)
            result.append(
                SectorRecord(
                    sector_name=name,
                    trade_date=target,
                    up_count=int(up_count),
                    down_count=int(down_count),
                    flat_count=int(flat_count),
                    total_count=total,
                    pct_change=finite_or_none(first(row, "涨跌幅", "pct_change")),
                    source=self.name,
                    board_type=board_type,
                )
            )
        return result

    def fetch_concept_snapshots(self, trade_date: date | None = None) -> list[SectorRecord]:
        """获取概念板块快照（K线企稳看板用）。

        降级链：东财概念（stock_board_concept_name_em，含涨跌家数）→
        新浪概念（stock_sector_spot(indicator='概念')，含板块涨跌幅 + 成分股数量，
        无涨跌家数）→ 同花顺概念汇总（stock_board_concept_summary_ths，仅名称/驱动/
        龙头/成分股数量）。三者都失败返回空列表（优雅降级，不抛异常）。

        新浪/同花顺源均无涨跌家数，故 up/down 置空（消费侧显示 "—"），
        total_count 用成分股数量（公司家数）填充，pct_change 用板块涨跌幅（新浪源有）。

        Returns:
            SectorRecord 列表，board_type="concept"；无数据返回 []。
        """
        target = trade_date or date.today()
        function = getattr(self.ak, "stock_board_concept_name_em", None)
        if function is not None:
            try:
                frame = function()
                result = self._parse_sector_frame(frame, target, "板块名称", board_type="concept")
                if result:
                    logger.info("concept snapshots: %d rows (em)", len(result))
                    return result
            except Exception as exc:
                logger.warning("concept snapshots em failed, falling back: %s", type(exc).__name__)
        # 新浪概念降级（含板块涨跌幅 + 公司家数，无涨跌家数）
        sina = getattr(self.ak, "stock_sector_spot", None)
        if sina is not None:
            try:
                frame = sina(indicator="概念")
                parsed = self._parse_sina_concept_frame(frame, target)
                if parsed:
                    logger.info("concept snapshots: %d rows (sina)", len(parsed))
                    return parsed
            except Exception as exc:
                logger.warning("concept snapshots sina failed, falling back to ths: %s", type(exc).__name__)
        # 同花顺概念汇总降级（无涨跌家数、无涨跌幅）
        ths = getattr(self.ak, "stock_board_concept_summary_ths", None)
        if ths is None:
            logger.info("concept source unavailable (akshare version too old)")
            return []
        try:
            frame = ths()
        except Exception as exc:
            logger.warning("concept snapshots ths failed: %s", type(exc).__name__)
            return []
        result: list[SectorRecord] = []
        for row in self._records(frame):
            name = str(row.get("概念名称") or row.get("概念") or "").strip()
            if not name:
                continue
            total = finite_or_none(row.get("成分股数量")) or 0
            result.append(
                SectorRecord(
                    sector_name=name,
                    trade_date=target,
                    up_count=0,
                    down_count=0,
                    flat_count=0,
                    total_count=int(total),
                    pct_change=None,
                    source=self.name,
                    board_type="concept",
                )
            )
        logger.info("concept snapshots: %d rows (ths)", len(result))
        return result

    def _parse_sina_concept_frame(self, frame: Any, target: date) -> list[SectorRecord]:
        """解析新浪概念板块 frame（stock_sector_spot indicator='概念'）。

        列：板块/公司家数/涨跌幅/...（板块涨跌幅为百分比数值，非涨跌家数）。
        """
        result: list[SectorRecord] = []
        for row in self._records(frame):
            name = str(row.get("板块") or row.get("概念名称") or "").strip()
            if not name:
                continue
            total = finite_or_none(row.get("公司家数") or row.get("成分股数量")) or 0
            result.append(
                SectorRecord(
                    sector_name=name,
                    trade_date=target,
                    up_count=0,
                    down_count=0,
                    flat_count=0,
                    total_count=int(total),
                    pct_change=finite_or_none(row.get("涨跌幅")),
                    source=self.name,
                    board_type="concept",
                )
            )
        return result

    def fetch_market_context(
        self, requests: list[MarketContextItem]
    ) -> list[MarketContextObservation]:
        """为 enabled 的大盘指数 / 可交易代理 context 卡片拉取真实行情（免费源）。

        source_symbol 约定：
          - A股指数（context_kind=index）：新浪代码，如 "sh000001"(上证)、"sh000300"(沪深300)、
            "sh000985"(中证全指) 使用腾讯相邻两个已结算交易日的原始点位，其他走 stock_zh_index_daily；
          - 美股指数（context_kind=index）：新浪代码，如 ".INX"(标普500)、".IXIC"(纳指综合)、
            ".NDX"(纳指100)，走 index_us_stock_sina；
          - 可交易代理（context_kind=tradable_proxy）：ETF 代码，如 "512480"(半导体ETF)，
            走 fund_etf_spot_em 实时行情。

        仅处理 index 与 tradable_proxy；sector_breadth 暂不支持，返回时跳过（调用方按缺失处理）。
        """
        fetched_at = datetime.now(self.tz)
        observations: list[MarketContextObservation] = []
        for request in requests:
            if request.context_kind is ContextKind.INDEX:
                symbol = (request.source_symbol or "").strip()
                if not symbol:
                    continue
                try:
                    obs = self._fetch_index_observation(request, symbol, fetched_at)
                except Exception as exc:
                    logger.warning("market context index %s (%s) failed: %s", request.context_id, symbol, type(exc).__name__)
                    continue
                if obs is not None:
                    observations.append(obs)
            elif request.context_kind is ContextKind.TRADABLE_PROXY:
                symbol = (request.source_symbol or "").strip()
                if not symbol:
                    continue
                try:
                    obs = self._fetch_proxy_observation(request, symbol, fetched_at)
                except Exception as exc:
                    logger.warning("market context proxy %s (%s) failed: %s", request.context_id, symbol, type(exc).__name__)
                    continue
                if obs is not None:
                    observations.append(obs)
        return observations

    def _fetch_proxy_observation(
        self, request: MarketContextItem, symbol: str, fetched_at: datetime
    ) -> MarketContextObservation | None:
        """为可交易代理卡片拉取 ETF 实时行情并构造 observation。

        source_symbol 为 6 位 ETF 代码（如 "512480"）；无 .SH/.SZ 后缀时按沪市补全
        以复用 fetch_spot_quotes 的匹配逻辑。
        """
        ts_code = symbol if "." in symbol else (symbol + (".SH" if symbol.startswith(("5", "6")) else ".SZ"))
        try:
            quotes = self.fetch_spot_quotes([ts_code])
        except Exception:
            return None
        if not quotes:
            return None
        q = quotes[0]
        if q.price is None or not q.is_realtime or q.degraded_reason or q.pct_change is None:
            return None
        source_ts = q.quote_time if q.quote_time is not None else fetched_at.replace(second=0, microsecond=0)
        # fetched_at 必须不早于 source_timestamp（契约校验）；ETF 行情 quote_time
        # 由 fetch_spot_quotes 内部取 now，可能晚于传入的 fetched_at，故以两者较晚者为准。
        effective_fetched = fetched_at if fetched_at >= source_ts else source_ts
        return MarketContextObservation(
            context_id=request.context_id,
            source_symbol=symbol,
            observed_value=q.price,
            today_pct_change=q.pct_change if q.pct_change is not None else 0.0,
            price=q.price,
            source=self.name,
            source_timestamp=source_ts,
            fetched_at=effective_fetched,
            freshness=FreshnessStatus.FRESH,
            verification_status=VerificationStatus.VERIFIED,
            is_mock=False,
        )

    def _fetch_index_observation(
        self, request: MarketContextItem, symbol: str, fetched_at: datetime
    ) -> MarketContextObservation | None:
        """拉取单个指数最新收盘并构造 observation。"""
        if symbol == "sh000985":
            # Sina's series ends in 2016. An incomplete pair must stay missing.
            from app.services.settlement import settled_session
            from app.services.trading_calendar_service import TradingCalendarService
            from app.utils.indicator_history import prior_session

            end = settled_session(self.settings, fetched_at)
            decision = TradingCalendarService(self.settings).decision(end)
            if not decision.verified or not decision.is_trade_day:
                return None
            start = prior_session(end)
            if start is None:
                return None
            previous_close, close = self.ak.csi_all_closes(start, end)
            return MarketContextObservation(
                context_id=request.context_id,
                source_symbol=symbol,
                observed_value=close,
                today_pct_change=round((close - previous_close) / previous_close * 100, 4),
                price=close,
                source="tencent:csi-all:day-v1",
                source_timestamp=datetime.combine(end, datetime.min.time(), tzinfo=self.tz),
                fetched_at=fetched_at,
                freshness=FreshnessStatus.STALE,
                verification_status=VerificationStatus.VERIFIED,
                is_mock=False,
            )
        if symbol.startswith("."):
            function = getattr(self.ak, "index_us_stock_sina", None)
            frame = function(symbol=symbol) if function is not None else None
        else:
            function = getattr(self.ak, "stock_zh_index_daily", None)
            frame = function(symbol=symbol) if function is not None else None
        if frame is None or len(frame) == 0:
            return None
        dated_records = []
        for row in self._records(frame):
            raw_date = row.get("date") or row.get("日期")
            if hasattr(raw_date, "date") and not isinstance(raw_date, str):
                raw_date = raw_date.date()
            try:
                day = datetime.strptime(str(raw_date)[:10], "%Y-%m-%d").date()
            except (TypeError, ValueError):
                continue
            dated_records.append((day, row))
        if not dated_records:
            return None
        source_day, last = max(dated_records, key=lambda item: item[0])
        close = finite_or_none(last.get("close") or last.get("收盘"))
        if close is None:
            return None
        pct = finite_or_none(last.get("pct_change") or last.get("涨跌幅"))
        previous = sorted(dated_records, key=lambda item: item[0])
        if pct is None and len(previous) >= 2:
            prev_close = finite_or_none(previous[-2][1].get("close") or previous[-2][1].get("收盘"))
            if prev_close:
                pct = round((close - prev_close) / prev_close * 100, 4)
        source_ts = datetime.combine(source_day, datetime.min.time(), tzinfo=self.tz)
        # 指数最新收盘即为观察值（点位），today_pct_change 缺省为 None 时用 0 占位
        # （新浪指数日线接口通常不含当日涨跌幅，消费侧 level 用 observed_value）。
        return MarketContextObservation(
            context_id=request.context_id,
            source_symbol=symbol,
            observed_value=close,
            today_pct_change=pct if pct is not None else 0.0,
            price=close,
            source=self.name,
            source_timestamp=source_ts,
            fetched_at=fetched_at,
            freshness=FreshnessStatus.STALE,
            verification_status=VerificationStatus.VERIFIED,
            is_mock=False,
        )

    def fetch_market_breadth(self, trade_date: date | None = None) -> SectorRecord | None:
        """获取全市场涨跌家数（宽度），作为指数 ETF 的广度参考。

        主源：AKShare 新浪全A行情（stock_zh_a_spot），按涨跌幅符号统计 涨/跌/平 家数。
        新浪分页拉取在受限网络下偶发中断，故失败时回退到腾讯 qt.gtimg.cn 批量行情
        （全A代码表 + 批量报价，逐只解析涨跌幅字段）。两者都不可达时返回 None（优雅降级）。

        Returns:
            单条 board_type="market" 的 SectorRecord；无数据返回 None。
        """
        rec = self._fetch_market_breadth_sina(trade_date)
        if rec is not None:
            return rec
        logger.warning("market breadth: sina source failed, falling back to tencent")
        return self._fetch_market_breadth_tencent(trade_date)

    def _fetch_market_breadth_sina(self, trade_date: date | None) -> SectorRecord | None:
        function = getattr(self.ak, "stock_zh_a_spot", None)
        if function is None:
            logger.info("market breadth source (stock_zh_a_spot) unavailable")
            return None
        try:
            frame = function()
        except Exception as exc:
            logger.warning("market breadth (sina) fetch failed: %s", type(exc).__name__)
            return None
        if frame is None or len(frame) == 0:
            logger.warning("market breadth (sina) returned empty")
            return None
        up = int((frame["涨跌幅"] > 0).sum())
        down = int((frame["涨跌幅"] < 0).sum())
        flat = int((frame["涨跌幅"] == 0).sum())
        total = up + down + flat
        avg_pct = float(frame["涨跌幅"].mean()) if total else None
        target = trade_date or date.today()
        logger.info("market breadth (sina): 涨%d 跌%d 平%d", up, down, flat)
        return SectorRecord(
            sector_name="全市场",
            trade_date=target,
            up_count=up,
            down_count=down,
            flat_count=flat,
            total_count=total,
            pct_change=round(avg_pct, 2) if avg_pct is not None else None,
            source=self.name,
            board_type="market",
        )

    @staticmethod
    def _tencent_symbol(code: str) -> str:
        """把 A 股代码规范成腾讯行情符号（sh/sz/bj 前缀）。"""
        code = code.strip()
        if code.startswith(("sh", "sz", "bj")):
            return code
        if code.startswith(("6", "9")):
            return "sh" + code
        if code.startswith(("0", "3", "2")):
            return "sz" + code
        if code.startswith(("8", "4")):
            return "bj" + code
        return code

    def _fetch_market_breadth_tencent(self, trade_date: date | None) -> SectorRecord | None:
        """回退源：腾讯 qt.gtimg.cn 批量行情。

        先取全A代码表（stock_info_a_code_name），再分块批量拉取实时报价，逐只解析
        涨跌幅字段（腾讯格式第 33 个 ~ 分隔字段，索引 32）统计 涨/跌/平 家数。
        """
        try:
            df = self.ak.stock_info_a_code_name()
        except Exception as exc:
            logger.warning("market breadth (tencent) code list failed: %s", type(exc).__name__)
            return None
        if df is None or len(df) == 0:
            logger.warning("market breadth (tencent) code list empty")
            return None
        codes = [str(c) for c in df["code"].tolist()]
        up = down = flat = 0
        sum_pct = 0.0
        chunk = 200
        for i in range(0, len(codes), chunk):
            syms = [self._tencent_symbol(c) for c in codes[i : i + chunk]]
            url = "https://qt.gtimg.cn/q=" + ",".join(syms)
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"},
            )
            try:
                raw = urllib.request.urlopen(req, timeout=15).read().decode("gbk", "ignore")
            except Exception as exc:
                logger.warning("market breadth (tencent) batch failed: %s", type(exc).__name__)
                continue
            for line in raw.split(";"):
                line = line.strip()
                if not line.startswith("v_"):
                    continue
                payload = line.split("=", 1)[1].strip().strip('"')
                if not payload:
                    continue
                parts = payload.split("~")
                if len(parts) <= 32:
                    continue
                try:
                    pct = float(parts[32])
                except ValueError:
                    continue
                if pct > 0:
                    up += 1
                elif pct < 0:
                    down += 1
                else:
                    flat += 1
                sum_pct += pct
        if up + down + flat == 0:
            logger.warning("market breadth (tencent) yielded no quotes")
            return None
        total = up + down + flat
        target = trade_date or date.today()
        logger.info("market breadth (tencent): 涨%d 跌%d 平%d", up, down, flat)
        return SectorRecord(
            sector_name="全市场",
            trade_date=target,
            up_count=up,
            down_count=down,
            flat_count=flat,
            total_count=total,
            pct_change=round(sum_pct / total, 2),
            source=self.name,
            board_type="market",
        )

    def fetch_news(self, since_hours: int = 24) -> list[NewsRecord]:
        now = datetime.now(self.tz)
        cutoff = now - timedelta(hours=since_hours)
        records: list[NewsRecord] = []

        # 1. 优先尝试东方财富 7x24 全球财经快讯 (stock_info_global_em)
        try:
            df = self.ak.stock_info_global_em()
            for row in self._records(df):
                title = str(row.get("标题") or "").strip()
                if not title:
                    continue
                summary = str(row.get("摘要") or "").strip() or None
                raw_time = row.get("发布时间")
                published: datetime | None = None
                if raw_time:
                    try:
                        published = datetime.strptime(str(raw_time).strip(), "%Y-%m-%d %H:%M:%S").replace(tzinfo=self.tz)
                    except Exception:
                        pass
                if published is None:
                    continue
                if published < cutoff:
                    continue
                source_id = hashlib.sha256(f"em:{title}:{published.isoformat()}".encode()).hexdigest()[:32]
                records.append(
                    NewsRecord(
                        source="akshare:eastmoney",
                        source_id=source_id,
                        title=title[:500],
                        published_at=published,
                        summary=summary[:4000] if summary else None,
                        url=str(row.get("链接") or "") or None,
                    )
                )
            if records:
                logger.info("AKShare news (eastmoney) returned %d items", len(records))
                return records
        except Exception as exc:
            logger.warning("AKShare news (eastmoney) failed: %s", type(exc).__name__)

        # 2. 备选财联社 7x24 全球财经快讯 (stock_info_global_cls)
        try:
            df = self.ak.stock_info_global_cls()
            for row in self._records(df):
                title = str(row.get("标题") or "").strip()
                content = str(row.get("内容") or "").strip()
                if not title and not content:
                    continue
                display_title = title or content[:80]
                pub_date = row.get("发布日期")
                pub_time = row.get("发布时间")
                published: datetime | None = None
                if pub_date and pub_time:
                    try:
                        published = datetime.fromisoformat(f"{str(pub_date)[:10]} {str(pub_time)}").replace(tzinfo=self.tz)
                    except Exception:
                        pass
                if published is None:
                    continue
                if published < cutoff:
                    continue
                source_id = hashlib.sha256(f"cls:{display_title}:{published.isoformat()}".encode()).hexdigest()[:32]
                records.append(
                    NewsRecord(
                        source="akshare:cls",
                        source_id=source_id,
                        title=display_title[:500],
                        published_at=published,
                        summary=content[:4000] if content else None,
                        url=None,
                    )
                )
            if records:
                logger.info("AKShare news (cls) returned %d items", len(records))
                return records
        except Exception as exc:
            logger.warning("AKShare news (cls) failed: %s", type(exc).__name__)

        return records
