"""Projection and cache safety must survive read-path performance changes."""
import copy
from datetime import date,timedelta
import math

import pandas as pd
import pytest

from app.core.config import get_settings
from app.utils.indicators import calculate_indicators
from app.workspace import chart


def rows():
    return [{'date':(date(2025,1,1)+timedelta(days=i)).isoformat(),
             'open':3+i/100,'close':3+i/100+(i%5)/1000,
             'high':3.1+i/100,'low':2.9+i/100,'volume':1000+i,
             'amount':3000+i,'metadata':{'tags':['fixture'],'missing':None}}
            for i in range(100)]


@pytest.mark.parametrize('reverse',[False,True])
def test_projection_matches_every_existing_canonical_value(reverse):
    source=rows()[::-1] if reverse else rows()
    cfg=get_settings().load_strategy()['indicator']
    actual=chart.build_indicator_series(source,cfg)
    canonical=calculate_indicators(pd.DataFrame(source).rename(columns={'date':'trade_date'}),cfg).frame
    assert [r['date'] for r in actual]==sorted(r['date'] for r in source)
    for index,row in enumerate(actual):
        assert set(row['indicators'])==set(chart.CORE_FIELDS)
        for field in chart.CORE_FIELDS:
            value=canonical.iloc[index].get(field)
            expected=float(value) if value is not None and math.isfinite(float(value)) else None
            assert row['indicators'][field]==expected,(index,field)


def test_cache_copies_nested_values_and_invalidates_revised_history_and_config():
    source=rows();cfg=get_settings().load_strategy()['indicator'];original=copy.deepcopy(source)
    chart._cached.cache_clear()
    first=chart.cached_indicator_series(source,cfg)
    expected=copy.deepcopy(first)
    first[0]['indicators']['ma5']=999
    first[0]['metadata']['tags'].append('changed')
    assert chart.cached_indicator_series(source,cfg)==expected
    assert source==original
    revised=copy.deepcopy(source);revised[-1]['close']+=.01
    assert chart.cached_indicator_series(revised,cfg)==chart.build_indicator_series(revised,cfg)
    assert chart.cached_indicator_series(revised,cfg)[-1]['indicators']['ma5']!=expected[-1]['indicators']['ma5']
    misses=chart._cached.cache_info().misses
    chart.cached_indicator_series(source,{**cfg,'projection_fixture_revision':'changed'})
    assert chart._cached.cache_info().misses==misses+1


def test_cache_rejects_nonfinite_input_instead_of_emitting_invalid_json():
    source=rows();source[-1]['close']=float('nan')
    with pytest.raises(ValueError):
        chart.cached_indicator_series(source,get_settings().load_strategy()['indicator'])


def test_studies_cache_is_pure_isolated_and_complete(monkeypatch):
    from app.workspace import candle_periods
    source=rows();cfg=get_settings().load_strategy()['indicator']
    expected=candle_periods.chart_studies(source,cfg,'1d')
    candle_periods._cached_studies.cache_clear()
    original=candle_periods.build_support_resistance
    calls=[]
    def observed(frame):
        calls.append(1)
        return original(frame)
    monkeypatch.setattr(candle_periods,'build_support_resistance',observed)
    first=candle_periods.chart_studies(source,cfg,'1d')
    assert first==expected
    first['readings'][0]['value']=999
    first['levels'].clear()
    assert candle_periods.chart_studies(source,cfg,'1d')==expected
    assert len(calls)==1
    revised=copy.deepcopy(source);revised[10]['close']+=.01
    candle_periods.chart_studies(revised,cfg,'1d')
    candle_periods.chart_studies(source,{**cfg,'fixture_revision':1},'1d')
    candle_periods.chart_studies(source,cfg,'1w')
    assert len(calls)==4
