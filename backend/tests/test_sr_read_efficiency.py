"""Snapshot identity reads need the same price lineage, without indicator work."""
from datetime import date,datetime,timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pandas as pd

from app.core.config import get_settings
from app.services.support_resistance_service import SupportResistanceService,SHANGHAI


def _history_case():
    history=[SimpleNamespace(id=i+1,instrument_id=999032,
        trade_date=date(2025,1,1)+timedelta(days=i),open=3+i/100,
        close=3+i/100,high=3.1+i/100,low=2.9+i/100,volume=1000+i,
        amount=3000+i,source='mock',adjust='none',pre_close=None,
        pct_change=None,quality_hash=None) for i in range(100)]
    db=Mock();db.scalars.return_value.all.return_value=list(reversed(history))
    db.get.return_value=SimpleNamespace(id=999032,ts_code='999032.SH')
    service=SupportResistanceService(get_settings())
    now=datetime(2025,6,1,16,tzinfo=SHANGHAI)
    return service, db, now


def test_identity_frame_preserves_history_and_skips_indicator_calculation(monkeypatch):
    service, db, now = _history_case()
    enriched=service._sr_frame(db,999032,as_of=now)
    assert 'ma5' in enriched

    def forbidden(*args,**kwargs):
        raise AssertionError('snapshot identity read must not calculate indicators')
    monkeypatch.setattr('app.utils.indicators.calculate_indicators',forbidden)
    raw=service._sr_frame(db,999032,as_of=now,include_indicators=False)
    pd.testing.assert_frame_equal(raw,enriched[list(raw.columns)])
    assert raw.attrs==enriched.attrs
    assert 'ma5' not in raw


def test_latest_uses_identity_only_frame_and_still_rejects_changed_history(monkeypatch):
    service=SupportResistanceService(get_settings())
    day=date(2025,6,1)
    db=Mock();db.scalar.return_value=SimpleNamespace(as_of_date=day,payload_json={'input_hash':'old-history'})
    monkeypatch.setattr(service,'_snapshot_identity_matches',lambda snapshot:True)
    def identity_frame(_db,instrument_id,*,include_indicators=True):
        assert include_indicators is False
        frame=pd.DataFrame([{'trade_date':day}]);frame.attrs['input_hash']='revised-history'
        return frame
    monkeypatch.setattr(service,'_sr_frame',identity_frame)
    assert service.latest(db,999032) is None


def test_compute_passes_lineage_explicitly_without_copying_it_through_price_rows(monkeypatch):
    from app.utils import indicators, price_structure, support_resistance

    service, db, now = _history_case()
    expected = service._sr_frame(db, 999032, as_of=now, include_indicators=False)
    lineage = expected.attrs["prefix_input_hashes"]
    assert len(lineage) == len(expected) == 100
    observed = []
    orig_indicators = indicators.calculate_indicators
    orig_levels = support_resistance.build_support_resistance
    orig_structures = price_structure.build_price_structures

    def enrich(frame, *args, **kwargs):
        assert "prefix_input_hashes" not in frame.attrs
        observed.append("indicators")
        return orig_indicators(frame, *args, **kwargs)

    def levels(frame, *args, **kwargs):
        assert "prefix_input_hashes" not in frame.attrs
        observed.append("levels")
        return orig_levels(frame, *args, **kwargs)

    def structures(frame, *args, **kwargs):
        assert "prefix_input_hashes" not in frame.attrs
        assert kwargs["input_hashes_by_date"] == lineage
        assert kwargs["input_hash"] == expected.attrs["input_hash"]
        assert kwargs["price_basis_id"] == expected.attrs["price_basis_id"]
        observed.append("structures")
        return orig_structures(frame, *args, **kwargs)

    monkeypatch.setattr(indicators, "calculate_indicators", enrich)
    monkeypatch.setattr(support_resistance, "build_support_resistance", levels)
    monkeypatch.setattr(price_structure, "build_price_structures", structures)
    monkeypatch.setattr(service, "_upsert", Mock())
    result = service.compute(db, 999032, as_of=now)
    assert observed == ["indicators", "levels", "structures"]
    assert result["input_hash"] == expected.attrs["input_hash"]
    assert result["price_basis_id"] == expected.attrs["price_basis_id"]
    assert not result["actionable"]
