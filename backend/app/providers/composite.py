from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, time as day_time
from zoneinfo import ZoneInfo
from typing import Any, TypeVar

from app.market_context.contracts import ContextKind, MarketContextItem, MarketContextObservation
from app.providers.base import CapabilityUnavailable, MarketProvider, ProviderError, QuoteCapabilityContractError
from app.providers.sina import SinaProvider
from app.providers.types import BarRecord, InstrumentRecord, NewsRecord, QuoteRecord, SectorRecord
from app.utils.hashing import stable_hash

logger = logging.getLogger(__name__)
T = TypeVar("T")
QUOTE_ROUTE_VERSION = "quote-route-v4-scoped-intraday-timeout"
_SAFE_FAILURE_CLASSES = frozenset(
    {
        "CapabilityUnavailable",
        "ConnectionError",
        "KeyError",
        "ProviderError",
        "QuoteCapabilityContractError",
        "RuntimeError",
        "TimeoutError",
        "TypeError",
        "ValueError",
    }
)


def _safe_failure_label(error: BaseException) -> str:
    code = getattr(error, "safe_code", None)
    if code in ProviderError._SAFE_CODES:
        return code
    name = type(error).__name__
    return name if name in _SAFE_FAILURE_CLASSES else "ProviderError"


def _normalized_codes(codes: list[str]) -> list[str]:
    """Normalize requested symbols once while preserving caller order."""

    result: list[str] = []
    seen: set[str] = set()
    for raw in codes:
        code = str(raw or "").strip().upper()
        if not code or code in seen:
            continue
        seen.add(code)
        result.append(code)
    return result


@dataclass(slots=True)
class ProviderTrace:
    operation: str
    provider: str
    status: str
    latency_ms: float
    record_count: int
    reason: str | None = None
    quality_hash: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "operation": self.operation,
            "provider": self.provider,
            "status": self.status,
            "latency_ms": self.latency_ms,
            "record_count": self.record_count,
            "reason": self.reason,
            "quality_hash": self.quality_hash,
        }


class CompositeProvider(MarketProvider):
    name = "composite"

    def __init__(self, providers: list[MarketProvider]) -> None:
        if not providers:
            raise ValueError("CompositeProvider 至少需要一个 provider")
        self.providers = providers
        self.retry_sina_timeout_once = False
        self.last_trace: list[ProviderTrace] = []
        self._closed = False

    def fetch_index_bars(self, symbol, start_date, end_date):
        return self._invoke("fetch_index_bars", lambda p: p.fetch_index_bars(symbol, start_date, end_date))

    @staticmethod
    def _daily_candidate(rows: list[BarRecord], end_date: date) -> tuple[int, bool, str | None]:
        """Rank one provider's complete daily batch without mixing sources.

        A non-empty Sina price-only response is useful for chart display, but it
        must not hide a later provider with documented units.  The ranking is
        deliberately conservative: source identity, quantity presence, OHLC
        continuity, and target-date coverage are all considered before a batch
        can be selected for shared calculations.
        """

        if not rows:
            return 0, False, "empty_result"
        from app.providers.data_contract import DOCUMENTED_UNIT_SOURCES, price_history_issue

        sources = {str(getattr(row, "source", "")) for row in rows}
        if len(sources) != 1:
            return 0, False, "mixed_source_batch"
        source = next(iter(sources))
        latest = max((row.trade_date for row in rows), default=None)
        covers_target = latest is not None and latest >= end_date
        if source in DOCUMENTED_UNIT_SOURCES:
            from app.providers.corporate_action_contract import research_history_rows
            issue = price_history_issue(research_history_rows(rows, rows[0].ts_code))
            if issue:
                return 0, covers_target, issue
            if any(getattr(row, "volume", None) is None or getattr(row, "amount", None) is None for row in rows):
                return 0, covers_target, "documented_source_missing_quantity"
            return 3, covers_target, None if covers_target else "target_date_missing"
        if source.startswith("akshare:sina:"):
            return 1, covers_target, "price_only_units_unverified"
        return 0, covers_target, "unknown_units_unverified"

    def _fetch_daily_bars_quality_aware(self, ts_code: str, start_date: date, end_date: date) -> list[BarRecord]:
        self.last_trace = []
        candidates: list[tuple[int, bool, int, int, list[BarRecord], ProviderTrace]] = []
        unsupported = 0
        errors: list[str] = []
        for index, provider in enumerate(self.providers):
            started = time.perf_counter()
            try:
                rows = list(provider.fetch_daily_bars(ts_code, start_date, end_date) or [])
                quality, covers_target, reason = self._daily_candidate(rows, end_date)
                trace = ProviderTrace(
                    operation="fetch_daily_bars",
                    provider=provider.name,
                    status="candidate",
                    latency_ms=(time.perf_counter() - started) * 1000,
                    record_count=len(rows),
                    reason=reason,
                    quality_hash=stable_hash(rows),
                )
                self.last_trace.append(trace)
                candidates.append((quality, covers_target, len(rows), -index, rows, trace))
                # A fully qualified batch through the requested date cannot be
                # improved by a lower-priority source.
                if quality == 3 and covers_target:
                    break
            except CapabilityUnavailable as exc:
                unsupported += 1
                label = _safe_failure_label(exc)
                self.last_trace.append(ProviderTrace(
                    operation="fetch_daily_bars", provider=provider.name, status="unsupported",
                    latency_ms=(time.perf_counter() - started) * 1000, record_count=0, reason=label,
                ))
            except Exception as exc:
                label = _safe_failure_label(exc)
                errors.append(f"{provider.name}={label}")
                self.last_trace.append(ProviderTrace(
                    operation="fetch_daily_bars", provider=provider.name, status="failed",
                    latency_ms=(time.perf_counter() - started) * 1000, record_count=0, reason=label,
                ))

        if candidates:
            selected = max(candidates, key=lambda item: item[:4])
            selected_trace = selected[-1]
            for quality, _covers_target, _count, _priority, _rows, trace in candidates:
                if trace is selected_trace:
                    if quality == 3 and _covers_target:
                        trace.status = "ok" if _priority == 0 else "fallback_used"
                        trace.reason = None
                    else:
                        trace.status = "partial" if _priority == 0 else "fallback_partial"
                elif quality < selected[0]:
                    trace.status = "quality_fallback"
                else:
                    trace.status = "superseded"
            return selected[4]
        if unsupported == len(self.providers):
            raise CapabilityUnavailable("all providers unsupported: fetch_daily_bars") from None
        raise ProviderError(f"所有数据源均失败：fetch_daily_bars; {'; '.join(errors)}") from None

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        failures: list[str] = []
        for provider in self.providers:
            close = getattr(provider, "close", None)
            if callable(close):
                try:
                    close()
                except (KeyboardInterrupt, SystemExit):
                    raise
                except Exception as exc:
                    failures.append(_safe_failure_label(exc))
        if failures:
            raise ProviderError("provider close failed: " + ",".join(failures)) from None

    def _invoke(self, operation: str, call: Callable[[MarketProvider], T], allow_empty: bool = False) -> T:
        self.last_trace = []
        errors: list[str] = []
        unsupported = 0
        for index, provider in enumerate(self.providers):
            started = time.perf_counter()
            try:
                result = call(provider)
                count = len(result) if hasattr(result, "__len__") else 1
                if count == 0 and not allow_empty:
                    raise ProviderError("empty result")
                trace = ProviderTrace(
                    operation=operation,
                    provider=provider.name,
                    status="ok" if index == 0 else "fallback_used",
                    latency_ms=(time.perf_counter() - started) * 1000,
                    record_count=count,
                    quality_hash=stable_hash(result),
                )
                self.last_trace.append(trace)
                return result
            except CapabilityUnavailable as exc:
                unsupported += 1
                label = _safe_failure_label(exc)
                self.last_trace.append(
                    ProviderTrace(
                        operation=operation,
                        provider=provider.name,
                        status="unsupported",
                        latency_ms=(time.perf_counter() - started) * 1000,
                        record_count=0,
                        reason=label,
                    )
                )
                logger.warning("Provider %s operation %s unsupported: %s", provider.name, operation, label)
                continue
            except Exception as exc:  # data-source fallback is intentional
                label = _safe_failure_label(exc)
                errors.append(f"{provider.name}={label}")
                self.last_trace.append(
                    ProviderTrace(
                        operation=operation,
                        provider=provider.name,
                        status="failed",
                        latency_ms=(time.perf_counter() - started) * 1000,
                        record_count=0,
                        reason=label,
                    )
                )
                logger.warning("Provider %s operation %s failed: %s", provider.name, operation, label)
        if unsupported == len(self.providers):
            raise CapabilityUnavailable(f"all providers unsupported: {operation}") from None
        raise ProviderError(f"所有数据源均失败：{operation}; {'; '.join(errors)}")

    def _invoke_by_requested_code(
        self,
        operation: str,
        codes: list[str],
        call: Callable[[MarketProvider, list[str]], list[T]],
        aliases: Callable[[T], set[str]],
        *,
        quote_retry_guard: Callable[[list[str]], bool] | None = None,
    ) -> list[T]:
        """Fill a requested code set provider-by-provider without overwriting priority.

        Generic `_invoke` is correct for capabilities where one provider owns the
        complete response. It is not correct for quote/instrument batches: a
        non-empty primary response can still omit individual ETFs. This method
        keeps the earliest provider's record for each requested code and asks
        later providers only for the codes that are still missing.
        """

        requested = _normalized_codes(codes)
        self.last_trace = []
        if not requested:
            return []

        selected: dict[str, T] = {}
        daily_fallbacks: dict[str, tuple[int, T]] = {}
        degraded_quotes: dict[str, tuple[int, T]] = {}
        errors: list[str] = []
        unsupported = 0
        successful_calls = 0
        order = list(enumerate(self.providers))
        deferred = {index for index, provider in order if operation == "fetch_spot_quotes"
                    and getattr(provider, "quote_selection_capability", "unknown") == "degraded_only"}
        order = [item for item in order if item[0] not in deferred] + [item for item in order if item[0] in deferred]
        called = set()
        can_retry = operation == "fetch_spot_quotes" and self.retry_sina_timeout_once is True
        for index, provider in order:
            missing = [code for code in requested if code not in selected]
            if not missing:
                break
            called.add(index)
            started = time.perf_counter()
            try:
                try:
                    response = call(provider, missing)
                except ProviderError as exc:
                    # A typed timeout before a usable response is the only retryable case.
                    # Never merge a failed response with its replacement.
                    if not (isinstance(provider, SinaProvider) and type(exc) is ProviderError
                            and exc.safe_code == "SINA_QUOTE_TIMEOUT"):
                        raise
                    latency_ms = (time.perf_counter() - started) * 1000
                    if quote_retry_guard is not None:
                        # Full runs may retry only the original batch on the first source.
                        can_retry = (len(called) == 1 and missing == requested
                                     and quote_retry_guard(requested) is True)
                    if not can_retry:
                        raise
                    can_retry = False
                    self.last_trace.append(ProviderTrace(
                        operation, provider.name, "failed", latency_ms,
                        0, "SINA_QUOTE_TIMEOUT",
                    ))
                    started = time.perf_counter()
                    response = call(provider, missing)
                rows = list(response or [])
                if index in deferred and any(self._quote_is_qualified(row)
                        and not str(getattr(row, "source", "")).startswith("tushare:fund_daily") for row in rows):
                    raise QuoteCapabilityContractError("quote capability contract violated")
                successful_calls += 1
                accepted = 0
                degraded_observed: set[str] = set()
                for row in rows:
                    row_aliases = {
                        str(value or "").strip().upper()
                        for value in aliases(row)
                        if str(value or "").strip()
                    }
                    key = next((code for code in missing if code in row_aliases), None)
                    if key is None or key in selected:
                        # Unexpected/extraneous provider rows never widen the
                        # caller's requested universe and never overwrite an
                        # earlier provider's record.
                        continue
                    session = getattr(self, "_settlement_quote_session", None)
                    if operation == "fetch_spot_quotes" and session is not None:
                        stamp = getattr(row, "quote_time", None)
                        reason = str(getattr(row, 'degraded_reason', '')).lower().replace('_', ' ')
                        if (stamp is None or getattr(stamp, "tzinfo", None) is None
                                or 'timestamp missing' in reason
                                or stamp.astimezone(ZoneInfo("Asia/Shanghai")).date() != session
                                or stamp.astimezone(ZoneInfo("Asia/Shanghai")).time() < day_time(15)):
                            continue
                    if operation == "fetch_spot_quotes" and str(getattr(row, "source", "")).startswith("tushare:fund_daily"):
                        if key not in daily_fallbacks or index < daily_fallbacks[key][0]:
                            daily_fallbacks[key] = (index, row)
                        continue
                    qualified = self._quote_is_qualified(row) if operation == "fetch_spot_quotes" else True
                    if qualified and session is not None and operation == "fetch_spot_quotes":
                        # Use the existing downstream qualification, so an old
                        # provider timestamp cannot masquerade as live here.
                        from app.services.market_service import MarketService
                        qualified = MarketService._qualify_quote_timestamp(row, self._settlement_quote_at)[0]
                    if operation == "fetch_spot_quotes" and not qualified:
                        # A public snapshot can be useful as a degraded display
                        # value, but it must not prevent a later provider from
                        # supplying a timestamped realtime quote.
                        existing = degraded_quotes.get(key)
                        prefer_settlement = (session is not None and provider.name == "tencent"
                            and getattr(row, "source", None) == "tencent:qt:v1" and existing is not None
                            and ("stale" in str(getattr(existing[1], "degraded_reason", "")).lower()
                                 or row.quote_time > existing[1].quote_time))
                        if existing is None or index < existing[0] or prefer_settlement:
                            degraded_quotes[key] = (index, row)
                        if key not in degraded_observed:
                            degraded_observed.add(key)
                            accepted += 1
                        continue
                    selected[key] = row
                    accepted += 1

                remaining = len(requested) - len(selected)
                if not rows:
                    status = "empty"
                    reason = f"missing={remaining}"
                elif remaining:
                    status = "partial" if index == 0 else "fallback_partial"
                    reason = f"{'qualified_missing' if degraded_observed else 'missing'}={remaining}"
                else:
                    status = "ok" if index == 0 else "fallback_used"
                    reason = None
                if index in deferred:
                    reason = "deferred_degraded_only" + (f" {reason}" if reason else "")
                self.last_trace.append(
                    ProviderTrace(
                        operation=operation,
                        provider=provider.name,
                        status=status,
                        latency_ms=(time.perf_counter() - started) * 1000,
                        record_count=accepted,
                        reason=reason,
                        quality_hash=stable_hash(rows),
                    )
                )
            except CapabilityUnavailable as exc:
                unsupported += 1
                label = _safe_failure_label(exc)
                if index in deferred:
                    label = f"deferred_degraded_only {label}"
                self.last_trace.append(
                    ProviderTrace(
                        operation=operation,
                        provider=provider.name,
                        status="unsupported",
                        latency_ms=(time.perf_counter() - started) * 1000,
                        record_count=0,
                        reason=label,
                    )
                )
                logger.warning("Provider %s operation %s unsupported: %s", provider.name, operation, label)
            except Exception as exc:
                label = _safe_failure_label(exc)
                if index in deferred:
                    label = f"deferred_degraded_only {label}"
                errors.append(f"{provider.name}={label}")
                self.last_trace.append(
                    ProviderTrace(
                        operation=operation,
                        provider=provider.name,
                        status="failed",
                        latency_ms=(time.perf_counter() - started) * 1000,
                        record_count=0,
                        reason=label,
                    )
                )
                logger.warning("Provider %s operation %s failed: %s", provider.name, operation, label)
                if isinstance(exc, QuoteCapabilityContractError):
                    raise

        for index, provider in enumerate(self.providers):
            if index in deferred and index not in called:
                self.last_trace.append(ProviderTrace(operation=operation, provider=provider.name,
                    status="skipped", latency_ms=0.0, record_count=0,
                    reason="qualified_scope_complete_degraded_adapter_deferred"))
        for code, (_index, row) in degraded_quotes.items():
            selected.setdefault(code, row)
        for code, (_index, row) in daily_fallbacks.items():
            selected.setdefault(code, row)
        if selected:
            return [selected[code] for code in requested if code in selected]
        if unsupported == len(self.providers):
            raise CapabilityUnavailable(f"all providers unsupported: {operation}") from None
        if not successful_calls and errors:
            raise ProviderError(f"所有数据源均失败：{operation}; {'; '.join(errors)}") from None
        raise ProviderError(f"所有数据源均未返回请求代码：{operation}") from None

    @staticmethod
    def _quote_is_qualified(row: T) -> bool:
        source = str(getattr(row, "source", ""))
        timestamp = getattr(row, "quote_time", None)
        return (
            bool(getattr(row, "is_realtime", False))
            and not getattr(row, "degraded_reason", None)
            and bool(source)
            and timestamp is not None
            and source not in {"akshare:em:v101", "tushare:fund_daily:v101"}
        )

    def list_instruments(self, codes: list[str] | None = None) -> list[InstrumentRecord]:
        if codes is None:
            return self._invoke("list_instruments", lambda provider: provider.list_instruments(codes))
        return self._invoke_by_requested_code(
            "list_instruments",
            codes,
            lambda provider, missing: provider.list_instruments(missing),
            lambda item: {item.ts_code, item.symbol},
        )

    def fetch_daily_bars(self, ts_code: str, start_date: date, end_date: date) -> list[BarRecord]:
        return self._fetch_daily_bars_quality_aware(ts_code, start_date, end_date)

    def fetch_minute_bars(self, ts_code: str, interval: str, start_date: date, end_date: date) -> list[BarRecord]:
        return self._invoke("fetch_minute_bars", lambda provider: provider.fetch_minute_bars(ts_code, interval, start_date, end_date))

    def fetch_spot_quotes(
        self, codes: list[str], *, quote_retry_guard: Callable[[list[str]], bool] | None = None,
    ) -> list[QuoteRecord]:
        return self._invoke_by_requested_code(
            "fetch_spot_quotes",
            codes,
            lambda provider, missing: getattr(provider, "fetch_current_quotes", provider.fetch_spot_quotes)(missing),
            lambda item: {item.ts_code},
            quote_retry_guard=quote_retry_guard,
        )

    def fetch_share_scales(self, codes: list[str], start_date: date, end_date: date):
        return self._invoke(
            "fetch_share_scales",
            lambda provider: provider.fetch_share_scales(codes, start_date, end_date),
        )

    def fetch_index_constituents(self, index_code: str):
        return self._invoke(
            "fetch_index_constituents",
            lambda provider: provider.fetch_index_constituents(index_code),
        )

    def fetch_stock_float_market_caps(self):
        return self._invoke(
            "fetch_stock_float_market_caps",
            lambda provider: provider.fetch_stock_float_market_caps(),
        )

    def fetch_etf_nav_snapshot(self):
        return self._invoke(
            "fetch_etf_nav_snapshot",
            lambda provider: provider.fetch_etf_nav_snapshot(),
        )

    def fetch_etf_catalog(self):
        return self._invoke(
            "fetch_etf_catalog",
            lambda provider: provider.fetch_etf_catalog(),
        )

    def fetch_sector_snapshots(self, trade_date: date | None = None) -> list[SectorRecord]:
        return self._invoke(
            "fetch_sector_snapshots", lambda provider: provider.fetch_sector_snapshots(trade_date)
        )

    def fetch_concept_snapshots(self, trade_date: date | None = None) -> list[SectorRecord]:
        return self._invoke(
            "fetch_concept_snapshots", lambda provider: provider.fetch_concept_snapshots(trade_date)
        )

    def fetch_market_breadth(self, trade_date: date | None = None) -> SectorRecord | None:
        # market breadth is a single record and may legitimately be None when the
        # provider cannot reach any breadth source; treat a missing row as empty.
        return self._invoke(
            "fetch_market_breadth",
            lambda provider: provider.fetch_market_breadth(trade_date),
            allow_empty=True,
        )

    def fetch_news(self, since_hours: int = 24) -> list[NewsRecord]:
        # News is additive rather than a strict primary/fallback capability. Pull
        # every configured source, retain per-provider audit traces, then dedupe.
        self.last_trace = []
        combined: list[NewsRecord] = []
        successful_calls = 0
        errors: list[str] = []
        for provider in self.providers:
            started = time.perf_counter()
            try:
                rows = provider.fetch_news(since_hours)
                successful_calls += 1
                combined.extend(rows)
                self.last_trace.append(
                    ProviderTrace(
                        operation="fetch_news",
                        provider=provider.name,
                        status="ok",
                        latency_ms=(time.perf_counter() - started) * 1000,
                        record_count=len(rows),
                        reason="empty result" if not rows else None,
                        quality_hash=stable_hash(rows),
                    )
                )
            except CapabilityUnavailable as exc:
                label = _safe_failure_label(exc)
                self.last_trace.append(
                    ProviderTrace(
                        operation="fetch_news",
                        provider=provider.name,
                        status="unsupported",
                        latency_ms=(time.perf_counter() - started) * 1000,
                        record_count=0,
                        reason=label,
                    )
                )
            except Exception as exc:
                label = _safe_failure_label(exc)
                errors.append(f"{provider.name}={label}")
                self.last_trace.append(
                    ProviderTrace(
                        operation="fetch_news",
                        provider=provider.name,
                        status="failed",
                        latency_ms=(time.perf_counter() - started) * 1000,
                        record_count=0,
                        reason=label,
                    )
                )
        if not successful_calls and errors:
            raise ProviderError("所有新闻数据源均失败；" + "; ".join(errors))
        unique: dict[tuple[str, str], NewsRecord] = {}
        for item in combined:
            unique[(item.source, item.source_id)] = item
        return sorted(unique.values(), key=lambda item: item.published_at, reverse=True)

    def fetch_market_context(self, requests: list[MarketContextItem]) -> list[MarketContextObservation]:
        proxies = [item for item in requests if item.context_kind is ContextKind.TRADABLE_PROXY]
        if not proxies:
            return self._invoke(
                "fetch_market_context", lambda p: p.fetch_market_context(requests), allow_empty=True,
            )
        self.last_trace = []
        if len({item.context_id for item in requests}) != len(requests):
            raise ProviderError("duplicate context id")
        regular = [item for item in requests if item.context_kind is not ContextKind.TRADABLE_PROXY]
        observations = []
        if regular:
            try:
                observations = self._invoke(
                    "fetch_market_context", lambda p: p.fetch_market_context(regular), allow_empty=True,
                )
            except ProviderError:
                # The original failures are in last_trace. Try the independent proxy route.
                pass
            allowed = {item.context_id for item in regular}
            if any(row.context_id not in allowed for row in observations):
                raise ProviderError("unexpected context route")
        sina = next((p for p in self.providers if isinstance(p, SinaProvider)), None)
        if sina is None:
            self.last_trace.append(ProviderTrace(
                "fetch_market_context", "sina", "unsupported", 0.0, 0, "no_timestamped_proxy_provider",
            ))
            return observations
        started = time.perf_counter()
        try:
            rows = sina.fetch_proxy_context(proxies)
        except Exception as exc:
            status = "unsupported" if isinstance(exc, CapabilityUnavailable) else "failed"
            rows, reason = [], _safe_failure_label(exc)
        else:
            status = "ok" if rows else "failed"
            reason = None if len(rows) == len(proxies) else "proxy_quote_incomplete_or_invalid"
        self.last_trace.append(ProviderTrace(
            "fetch_market_context", sina.name, status, (time.perf_counter() - started) * 1000,
            len(rows), reason, stable_hash(rows) if rows else None,
        ))
        return [*observations, *rows]

    def is_trade_day(self, day: date) -> bool:
        for provider in self.providers:
            try:
                return provider.is_trade_day(day)
            except Exception:
                continue
        return day.weekday() < 5
