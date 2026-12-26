"""Confirmed prior-session inputs. Never substitute the last available older bar."""
from datetime import date
import math

from sqlalchemy import select

from app.models import IndicatorSnapshot
from app.utils.hashing import stable_hash

IDENTITY_FIELDS = ("version", "config_hash", "feature_schema_version")
COMPARISON_FIELDS = (
    "close", "return_1d", "volume_ratio", "ma20", "macd_dif", "macd_dea", "macd_hist",
    "kdj_k", "kdj_d", "kdj_j", "rsi14", "td_buy_setup", "td_sell_setup",
)
CROSS_FIELDS = ("macd_dif", "macd_dea", "macd_hist", "kdj_k", "kdj_d")


def prior_session(day):
    from app.services.trading_calendar_service import _xshg_calendar

    if type(day) is not date:
        return None
    try:
        calendar = _xshg_calendar()
        return calendar.previous_session(day.isoformat()).date()
    except (ImportError, ValueError, TypeError, IndexError):
        return None


def same_comparison_basis(code, prior, day):
    """The previous close must have the same effective corporate actions as the current close."""
    from app.providers.corporate_action_contract import official_corporate_actions

    return not any(prior < event.ex_date <= day for event in official_corporate_actions(code))


def has_comparison(values):
    if not isinstance(values, dict):
        return False
    try:
        return all(type(values.get(key)) in (float, int) and math.isfinite(values[key]) for key in CROSS_FIELDS)
    except OverflowError:
        return False


def _binding(snapshot, day, values):
    return stable_hash({
        "instrument_id": snapshot.instrument_id, "as_of_date": snapshot.as_of_date,
        "input_hash": snapshot.input_hash, **{k: getattr(snapshot, k) for k in IDENTITY_FIELDS},
        "prior_session": day, "values": values,
    })


def bind_comparison(snapshot, comparison):
    """Attach only the same-run prefix to the audit column, never publish it as a past run."""
    evidence = None
    if comparison is not None:
        day, values = comparison
        evidence = {"date": day, "values": values, "binding": _binding(snapshot, day, values)}
    snapshot.reproducibility_json = {**snapshot.reproducibility_json, "prior_session": evidence}


def previous_values(db, current):
    if not all(getattr(current, field, None) for field in IDENTITY_FIELDS):
        return None
    day = prior_session(current.as_of_date)
    if day is None:
        return None
    query = select(IndicatorSnapshot).where(
        IndicatorSnapshot.instrument_id == current.instrument_id,
        IndicatorSnapshot.as_of_date == day,
    )
    if getattr(current, "generated_at", None) is not None:
        query = query.where(IndicatorSnapshot.generated_at <= current.generated_at)
    row = db.scalar(query.order_by(IndicatorSnapshot.generated_at.desc(), IndicatorSnapshot.id.desc()).limit(1))
    compatible = row is not None and all(
        getattr(row, field) == getattr(current, field) for field in IDENTITY_FIELDS
    )
    audit = getattr(current, "reproducibility_json", None)
    if isinstance(audit, dict) and "prior_session" in audit:
        proof = audit["prior_session"]
        if not isinstance(proof, dict) or proof.get("date") != day.isoformat():
            return None
        values = proof.get("values")
        if (not has_comparison(values) or set(values) != set(COMPARISON_FIELDS)
                or proof.get("binding") != _binding(current, day.isoformat(), values)):
            return None
        if not compatible:
            return {**values, "_as_of_date": day.isoformat(), "_comparison_basis": "recomputed_previous_session"}
        if not isinstance(row.values_json, dict) or any(row.values_json.get(k) != v for k, v in values.items()):
            return None
    if not compatible or not isinstance(row.values_json, dict) or not row.values_json:
        return None
    return {**row.values_json, "_as_of_date": day.isoformat(),
            "_comparison_basis": "previous_same_formula_snapshot"}
