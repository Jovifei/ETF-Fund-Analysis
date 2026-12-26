from __future__ import annotations

from uuid import uuid4
from datetime import date

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models import DailyBar, IndicatorSnapshot, Instrument
from app.services.event_service import emit_event
from app.services.strategy_engine import evaluate_strategy_families
from app.services.strategy_replay_contract import build_strategy_replay_contract
from app.utils.feature_store import FEATURE_SCHEMA_VERSION
from app.utils.hashing import stable_hash
from app.utils.reproducibility import reproducibility_payload
from app.utils.indicators_v05 import IndicatorResult, calculate_indicators
from app.utils.numbers import clamp


class IndicatorService:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.strategy = self.settings.load_strategy()

    @staticmethod
    def _trend_label(score: float) -> str:
        if score >= 72:
            return "强势"
        if score >= 58:
            return "偏强"
        if score >= 43:
            return "震荡"
        if score >= 30:
            return "偏弱"
        return "弱势"

    @staticmethod
    def _rps(results: dict[int, IndicatorResult], key: str) -> dict[int, float]:
        values = {
            instrument_id: result.values.get(key)
            for instrument_id, result in results.items()
            if result.values.get(key) is not None
        }
        if len(values) < 3:
            return {instrument_id: 50.0 for instrument_id in results}
        series = pd.Series(values, dtype=float)
        ranks = series.rank(method="average", pct=True) * 100
        return {instrument_id: round(float(ranks.get(instrument_id, 50.0)), 2) for instrument_id in results}

    def _settled_comparison(self, frame, code):
        """Use the normal indicator implementation on a prefix, before dropping the history."""
        from app.utils.indicator_history import COMPARISON_FIELDS, has_comparison, prior_session, same_comparison_basis

        if len(frame) < 31:
            return None
        day = frame["trade_date"].iloc[-1]
        prior = prior_session(day)
        if prior is None or frame["trade_date"].iloc[-2] != prior:
            return None
        # Never compare price-based indicators across different split vintages.
        if not same_comparison_basis(code, prior, day):
            return None
        if not (frame[["volume", "amount"]].iloc[-2:] > 0).all().all():
            return None
        previous = calculate_indicators(frame.iloc[:-1].copy(), self.strategy["indicator"]).values
        if not has_comparison(previous):
            return None
        return prior.isoformat(), {key: previous.get(key) for key in COMPARISON_FIELDS}

    def refresh_all(self, db: Session, run_id: str | None = None, *, codes: list[str] | None = None) -> dict:
        from app.services.research_write_guard import require_research_write
        require_research_write(self.settings, "IndicatorService.refresh_all")
        run_id = run_id or uuid4().hex
        instruments = db.scalars(select(Instrument).where(Instrument.enabled.is_(True))).all()
        from app.services.execution_scope import target_instruments, scope_metadata
        targets = target_instruments(instruments, codes)
        target_ids = {item.id for item in targets}
        # RPS/panel lineage still read the complete original research background.
        from app.providers.data_contract import history_issues, trailing_unverified_history
        from app.providers.corporate_action_contract import research_history_rows
        issues = history_issues(db, self.settings, [item.id for item in instruments])
        skipped = 0
        failures: list[dict] = []
        computed: dict[int, IndicatorResult] = {}
        comparisons = {}
        metadata: dict[int, tuple[Instrument, date, str]] = {}
        for instrument in instruments:
            raw_rows = db.scalars(
                select(DailyBar)
                .where(DailyBar.instrument_id == instrument.id)
                .order_by(DailyBar.trade_date)
            ).all()
            rows = (
                raw_rows
                if self.settings.market_provider == "mock"
                else research_history_rows(raw_rows, instrument.ts_code,
                                           effective_through=raw_rows[-1].trade_date if raw_rows else None)
            )
            stale_scope = trailing_unverified_history(rows) if instrument.id in issues else None
            if instrument.id in issues and stale_scope is None:
                if instrument.id in target_ids:
                    skipped += 1
                    failures.append({"ts_code": instrument.ts_code, "reason": issues[instrument.id]})
                continue
            if stale_scope:
                rows = [row for row in rows if row.trade_date <= stale_scope["qualified_through"]]
            if len(rows) < 30:
                if instrument.id in target_ids:
                    skipped += 1
                    failures.append({"ts_code": instrument.ts_code, "reason": "历史 K 线不足 30 根"})
                continue
            frame = pd.DataFrame(
                [
                    {
                        "trade_date": row.trade_date,
                        "open": row.open,
                        "high": row.high,
                        "low": row.low,
                        "close": row.close,
                        "volume": row.volume,
                        "amount": row.amount,
                    }
                    for row in rows
                ]
            )
            from app.utils.input_lineage import history_digest
            input_hash = history_digest(rows)
            try:
                result = calculate_indicators(frame, self.strategy["indicator"])
                if (instrument.id in target_ids and self.settings.market_provider != "mock"
                        and instrument.id not in issues):
                    comparisons[instrument.id] = self._settled_comparison(frame, instrument.ts_code)
            except Exception as exc:
                if instrument.id in target_ids:
                    failures.append({"ts_code": instrument.ts_code, "reason": type(exc).__name__})
                continue
            computed[instrument.id] = result
            metadata[instrument.id] = (instrument, rows[-1].trade_date, input_hash)
            # RPS and persistence consume scalar values only; retaining every
            # enriched history frame and ORM row list multiplies peak RSS.
            result.frame = pd.DataFrame()

        from app.utils.input_lineage import calculation_digest
        panel_hash = calculation_digest({ident: value[2] for ident, value in metadata.items()}, self.strategy, "indicator-panel-v2")
        rps20 = self._rps(computed, "return_20d")
        rps60 = self._rps(computed, "return_60d")
        rps120 = self._rps(computed, "return_120d")
        created = 0
        version = self.strategy["indicator_version"]
        feature_schema_version = self.strategy.get("feature_schema_version", FEATURE_SCHEMA_VERSION)
        strategy_cfg = self.strategy.get("strategy_engine", {})
        for instrument_id, result in computed.items():
            if instrument_id not in target_ids:
                continue
            instrument, as_of_date, local_hash = metadata[instrument_id]
            input_hash = stable_hash({"panel": panel_hash, "instrument_id": instrument_id, "local": local_hash})
            values = dict(result.values)
            values["rps20"] = rps20[instrument_id]
            values["rps60"] = rps60[instrument_id]
            values["rps120"] = rps120[instrument_id]
            evaluation = evaluate_strategy_families(values, strategy_cfg)
            base_score = float(result.technical_score)
            technical_score = round(clamp(base_score * 0.25 + evaluation.composite_score * 0.75, 0, 100), 2)
            adjusted_risk = round(clamp(result.risk_score + min(12, 4 * len(evaluation.risks)), 0, 100), 2)
            values["base_technical_score"] = round(base_score, 2)
            values["strategy_composite_score"] = evaluation.composite_score
            values["strategy_family_scores"] = evaluation.family_scores
            values["strategy_signals"] = evaluation.signals
            values["strategy_risks"] = evaluation.risks
            values["strategy_replay_contract"] = build_strategy_replay_contract(
                self.strategy,
                status="runtime_observation",
                source="IndicatorService",
                feature_basis="settled_daily_bars",
                as_of=as_of_date.isoformat(),
                family_scores=evaluation.family_scores,
                composite_score=evaluation.composite_score,
            )
            values["technical_reasons"] = list(
                dict.fromkeys(list(values.get("technical_reasons") or []) + evaluation.reasons)
            )[:16]
            values["indicator_version"] = version
            reproducibility = reproducibility_payload(
                strategy=self.strategy,
                feature_schema_version=feature_schema_version,
                features=values.keys(),
                code_component="IndicatorService.v0.7",
            )
            values["reproducibility"] = reproducibility

            snapshot = db.scalar(
                select(IndicatorSnapshot).where(
                    IndicatorSnapshot.instrument_id == instrument.id,
                    IndicatorSnapshot.as_of_date == as_of_date,
                    IndicatorSnapshot.version == version,
                )
            )
            if snapshot is None:
                snapshot = IndicatorSnapshot(
                    instrument_id=instrument.id,
                    as_of_date=as_of_date,
                    version=version,
                    values_json=values,
                    technical_score=technical_score,
                    risk_score=adjusted_risk,
                    trend_label=self._trend_label(technical_score),
                    data_quality=result.data_quality,
                    input_hash=input_hash,
                    feature_schema_version=feature_schema_version,
                    config_hash=reproducibility["config_hash"],
                    git_commit_sha=reproducibility["git_commit_sha"],
                    reproducibility_json=reproducibility,
                )
                db.add(snapshot)
                created += 1
            else:
                snapshot.values_json = values
                snapshot.technical_score = technical_score
                snapshot.risk_score = adjusted_risk
                snapshot.trend_label = self._trend_label(technical_score)
                snapshot.data_quality = result.data_quality
                snapshot.input_hash = input_hash
                snapshot.feature_schema_version = feature_schema_version
                snapshot.config_hash = reproducibility["config_hash"]
                snapshot.git_commit_sha = reproducibility["git_commit_sha"]
                snapshot.reproducibility_json = reproducibility
            if instrument_id in comparisons:
                from app.utils.indicator_history import bind_comparison
                bind_comparison(snapshot, comparisons[instrument_id])
        db.flush()
        emit_event(
            db,
            "indicators.updated",
            {
                "run_id": run_id,
                "created": created,
                "updated": max(0, len(target_ids & computed.keys()) - created),
                "skipped": skipped,
                "failures": failures,
                "indicator_version": version,
            },
        )
        from app.services.task_outcome import coverage_outcome
        from app.services.settlement import settled_session
        target = settled_session(self.settings)
        target_metadata = [value for ident, value in metadata.items() if ident in target_ids]
        completed = sum(as_of_date == target or self.settings.market_provider == "mock"
                        for _inst, as_of_date, _hash in target_metadata)
        stale_count = sum(as_of_date != target for _inst, as_of_date, _hash in target_metadata)
        return coverage_outcome(len(targets), completed, run_id=run_id,
            created=created, updated=max(0, len(target_ids & computed.keys())-created), skipped=skipped,
            failures=failures, indicator_version=version, target_trade_date=target.isoformat(),
            stale_count=stale_count, **scope_metadata(instruments, codes))
