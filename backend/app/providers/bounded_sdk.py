"""Hard, cross-platform deadlines for public provider calls.

Owned child processes, not unkillable timeout threads. Children return bounded
JSON records and sanitized failure codes, never raw responses or credentials.
No network request is made by constructing a client or opening a workspace GET.
"""
from __future__ import annotations

import importlib
import json
import math
import multiprocessing as mp
import os
import re
from datetime import date, datetime
from functools import partial
from time import monotonic
from types import FunctionType
from uuid import uuid4
from zoneinfo import ZoneInfo

from app.providers.base import CapabilityUnavailable, ProviderError

MAX_BYTES = 8_000_000
TUSHARE_ENDPOINT = 'https://api.tushare.pro'
TUSHARE_APIS = frozenset({'index_daily','etf_basic','fund_basic','fund_daily','rt_etf_k','etf_mins','trade_cal','news','major_news','cctv_news'})
AKSHARE_APIS = frozenset({
    'fund_etf_spot_em','fund_lof_spot_em','fund_etf_hist_em','fund_lof_hist_em','fund_etf_hist_sina',
    'fund_etf_scale_sse','fund_scale_daily_szse','fund_etf_scale_szse',
    # HS300 passive-holdings ratio research: official constituent list (list
    # date, not valuation date) and fund NAV with the date inside the column.
    'index_stock_cons_csindex','fund_etf_fund_daily_em',
    'fund_etf_hist_min_em','fund_lof_hist_min_em','fund_etf_category_sina','fund_etf_category_ths',
    'stock_board_industry_name_em','stock_board_industry_summary_ths','stock_board_concept_name_em',
    'stock_sector_spot','stock_board_concept_summary_ths','stock_zh_a_spot_em','stock_zh_a_spot','stock_info_a_code_name','stock_zh_index_daily',
    'stock_zh_index_daily_em','index_zh_a_hist','stock_zh_index_daily_tx','stock_zh_a_hist_tx','index_us_stock_sina','stock_news_em','stock_info_global_em','stock_info_global_sina',
    'stock_info_global_cls','stock_info_global_ths',
})

_TENCENT_HISTORY_URL = 'https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get'


def _tencent_close_refresh(params):
    from app.services.settlement import SETTLEMENT_CUTOFF
    try:
        target = date.fromisoformat(params.get('end_date', ''))
    except (TypeError, ValueError):
        return False
    local = datetime.now(ZoneInfo('Asia/Shanghai'))
    return target == local.date() and local.time().replace(tzinfo=None) >= SETTLEMENT_CUTOFF


class _BoundedTencentRequests:
    """Transport shim for the Tencent history call inside its owned child.

    AKShare's history function accepts no timeout argument and issues its
    request without one, so forward the child's call timeout to bound the
    transport itself, not only the owning process. After the settlement
    cutoff, also rotate the cache key: AKShare uses a fixed r even after
    today's close, so change only the cache key, never the date, adjustment
    or parser. Only the Tencent history URL is touched and the caller's
    params dict is never mutated.
    """

    def __init__(self, client, *, timeout, refresh):
        self._client = client
        self._timeout = timeout
        self._refresh = refresh

    def __getattr__(self, name):
        return getattr(self._client, name)

    def get(self, url, *args, **kwargs):
        if url == _TENCENT_HISTORY_URL:
            if self._refresh and isinstance(kwargs.get('params'), dict):
                kwargs = {**kwargs, 'params': {**kwargs['params'], 'r': uuid4().hex}}
            # akshare builds differ: some omit the timeout kwarg entirely,
            # current 1.18.x always passes timeout=None explicitly. Treat a
            # falsy caller timeout as absent so the child deadline reaches the
            # transport in both cases while a real caller timeout is preserved.
            if self._timeout is not None and not kwargs.get('timeout'):
                kwargs = {**kwargs, 'timeout': self._timeout}
        return self._client.get(url, *args, **kwargs)


def _bounded_tencent_history(function, *, timeout, refresh):
    """Confine the transport override to this SDK call in its owned child.

    Clone its namespace instead of patching requests or the imported module.
    Source availability and target-date coverage still belong to the caller.
    """
    if not isinstance(function, FunctionType):
        raise CapabilityUnavailable('endpoint_unavailable')
    namespace = dict(function.__globals__)
    found = False
    for name in ('http', 'requests'):
        client = namespace.get(name)
        if client is not None and callable(getattr(client, 'get', None)):
            namespace[name] = _BoundedTencentRequests(client, timeout=timeout, refresh=refresh)
            found = True
    if not found:
        raise CapabilityUnavailable('endpoint_unavailable')
    fresh = FunctionType(function.__code__, namespace, function.__name__,
                         function.__defaults__, function.__closure__)
    fresh.__kwdefaults__ = function.__kwdefaults__
    return fresh


class ProviderTimeout(ProviderError):
    pass


def _csi_all_closes(client, start, end):
    """Read only raw daily bars. The generic SDK can silently substitute adjusted bars."""
    if date.fromisoformat(start) >= date.fromisoformat(end):
        raise ProviderError('invalid_index_dates')
    params = {'param': f'sh000985,day,{start},{end},2,', 'r': uuid4().hex}
    with client.stream('GET', _TENCENT_HISTORY_URL, params=params, follow_redirects=False,
                       headers={'Accept-Encoding': 'identity'}) as response:
        if response.status_code != 200 or response.headers.get('content-encoding', 'identity').lower() != 'identity':
            raise ProviderError('upstream_http_rejected')
        payload = bytearray()
        for chunk in response.iter_bytes(chunk_size=8192):
            if len(payload) + len(chunk) > 65536:
                raise ProviderError('response_too_large')
            payload.extend(chunk)

    def unique_fields(pairs):
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError
        return fields

    try:
        result = json.loads(payload, object_pairs_hook=unique_fields)
        if type(result['code']) is not int or result['code'] != 0 or set(result['data']) != {'sh000985'}:
            raise ValueError
        series = result['data']['sh000985']
        rows = series['day']
        if 'qfqday' in series or 'hfqday' in series or not isinstance(rows, list) or len(rows) != 2:
            raise ValueError
        closes = []
        for day, row in zip((start, end), rows):
            if not isinstance(row, list) or len(row) < 5 or row[0] != day:
                raise ValueError
            if any(isinstance(value, bool) for value in row[1:5]):
                raise ValueError
            opening, close, high, low = map(float, row[1:5])
            if not (0 < low <= opening <= high and low <= close <= high and math.isfinite(high)):
                raise ValueError
            closes.append(close)
        return closes
    except (KeyError, TypeError, ValueError, OverflowError):
        raise ProviderError('invalid_response_schema') from None


def _tencent_quote_http(symbols, *, client=None):
    if (not isinstance(symbols, list) or not 0 < len(symbols) <= 500
            or any(not isinstance(s, str) or not re.fullmatch(r'(?:sh|sz)[0-9]{6}', s) for s in symbols)):
        raise ProviderError('invalid_quote_scope')
    return _tencent_snapshot_http(symbols, client=client, timeout=1.0)


def _tencent_breadth_http(symbols, *, client):
    # 股票宽度与基金结算的授权范围分开，对外不新增 SDK 操作。
    if (not isinstance(symbols, list) or not 0 < len(symbols) <= 200
            or any(not isinstance(s, str) or not re.fullmatch(
                r'(?:sh6[0-9]{5}|sz[03][0-9]{5}|bj(?:920[0-9]{3}|[48][0-9]{5}))', s
            ) for s in symbols)):
        raise ProviderError('invalid_breadth_scope')
    return _tencent_snapshot_http(symbols, client=client, timeout=3.0)


def _tencent_snapshot_http(symbols, *, client, timeout):
    import httpx
    deadline = monotonic() + 6.0
    owned = client is None
    client = client or httpx.Client(timeout=timeout, follow_redirects=False)
    try:
        with client.stream('GET', 'https://qt.gtimg.cn/q=' + ','.join(symbols),
                           headers={'Referer': 'https://gu.qq.com/', 'User-Agent': 'ETF-Research/1.0'},
                           timeout=timeout, follow_redirects=False) as response:
            if response.status_code == 429:
                raise ProviderError('rate_limited')
            if response.status_code != 200:
                raise ProviderError('upstream_http_rejected')
            data = bytearray()
            for chunk in response.iter_bytes(chunk_size=65536):
                if monotonic() >= deadline:
                    raise ProviderTimeout('provider_deadline_exceeded')
                data.extend(chunk)
                if len(data) > 1_000_000:
                    raise ProviderError('response_too_large')
            if monotonic() >= deadline:
                raise ProviderTimeout('provider_deadline_exceeded')
            try:
                return bytes(data).decode('gb18030', errors='strict')
            except UnicodeDecodeError:
                raise ProviderError('invalid_response_schema') from None
    except httpx.RequestError:
        raise ProviderError('provider_failed') from None
    finally:
        if owned:
            client.close()


def first(row, *keys):
    """None/empty are missing; zero is a real observation."""
    for key in keys:
        value = row.get(key)
        if value is not None and value != '':
            return value
    return None


def _https_query(name, params, token, timeout):
    import httpx
    if not token:
        raise CapabilityUnavailable('credentials_missing')
    fields = params.pop('fields','')
    body = {'api_name':name,'token':token,'params':params,'fields':fields}
    # Never send the token to an HTTP endpoint, redirect, query string or log.
    with httpx.Client(timeout=timeout, follow_redirects=False) as client:
        with client.stream('POST',TUSHARE_ENDPOINT,json=body) as response:
            if response.status_code != 200:
                raise ProviderError('upstream_http_rejected')
            data=bytearray()
            for chunk in response.iter_bytes():
                data.extend(chunk)
                if len(data)>MAX_BYTES: raise ProviderError('response_too_large')
    result=json.loads(data)
    if result.get('code') != 0:
        # Use the message only to classify; it may echo a submitted credential.
        text=str(result.get('msg','')).lower()
        if any(w in text for w in ('权限','积分','permission','token')):
            raise CapabilityUnavailable('permission_or_credentials_denied')
        if any(w in text for w in ('频次','频率','每分钟','每小时','rate')):
            raise ProviderError('rate_limited')
        raise ProviderError('upstream_rejected')
    table=result.get('data') or {}
    columns,items=table.get('fields',[]),table.get('items',[])
    if not isinstance(columns,list) or not all(isinstance(c,str) for c in columns) or len(set(columns)) != len(columns) or not isinstance(items,list) or len(items)>20000:
        raise ProviderError('invalid_response_schema')
    if any(not isinstance(row,list) or len(row)!=len(columns) for row in items):
        raise ProviderError('invalid_response_schema')
    return [dict(zip(columns,row)) for row in items]


def _child(conn, module, name, params, token, timeout):
    try:
        # Library prints can expose returned data. Only bounded structured
        # output through the private pipe is used; stderr is not a log channel.
        import contextlib
        with open(os.devnull,'w') as quiet, contextlib.redirect_stdout(quiet), contextlib.redirect_stderr(quiet):
            if module=='tencent_quote':
                result=_tencent_quote_http(params.get('symbols'))
            elif module == 'tencent_index':
                import httpx
                with httpx.Client(timeout=timeout) as client:
                    result = _csi_all_closes(client, params['start'], params['end'])
            elif module=='tushare':
                result=_https_query(name,dict(params),token,timeout)
            else:
                function=getattr(importlib.import_module('akshare'),name,None)
                if not callable(function): raise CapabilityUnavailable('endpoint_unavailable')
                # The call timeout is this child's deadline, never an SDK
                # keyword: current AKShare functions reject it outright.
                params=dict(params)
                call_timeout=params.pop('timeout',timeout)
                if name == 'stock_zh_a_hist_tx':
                    function = _bounded_tencent_history(function, timeout=call_timeout,
                                                        refresh=_tencent_close_refresh(params))
                result=function(**params)
            frame = hasattr(result,'to_json')
            if frame:
                result=json.loads(result.to_json(orient='records',date_format='iso',force_ascii=False))
            payload=json.dumps({'ok':True,'records':result,'frame':frame},ensure_ascii=False,allow_nan=False,default=str).encode()
            if len(payload)>MAX_BYTES: raise ProviderError('response_too_large')
    except BaseException as exc:
        allowed={'credentials_missing','permission_or_credentials_denied','rate_limited','upstream_rejected','response_too_large','invalid_response_schema','endpoint_unavailable','upstream_http_rejected','provider_deadline_exceeded','invalid_quote_scope'}
        code=str(exc) if str(exc) in allowed else 'provider_failed'
        payload=json.dumps({'ok':False,'code':code,'unsupported':isinstance(exc,CapabilityUnavailable)}).encode()
    try:
        conn.send_bytes(payload)
    finally:
        conn.close()


def bounded_call(module, name, params, *, timeout=20.0, token=None):
    allowed = {'tushare': TUSHARE_APIS, 'akshare': AKSHARE_APIS,
               'tencent_quote': {'spot'}, 'tencent_index': {'csi_all'}}.get(module, ())
    if name not in allowed: raise CapabilityUnavailable('endpoint_not_allowlisted')
    deadline = monotonic() + timeout
    ctx=mp.get_context('spawn')
    receiver,sender=ctx.Pipe(duplex=False)
    process=ctx.Process(target=_child,args=(sender,module,name,params,token,timeout),daemon=True)
    timed_out = False
    try:
        process.start();sender.close()
        remaining = deadline - monotonic()
        timed_out = remaining <= 0 or not receiver.poll(remaining)
        if timed_out:
            raise ProviderTimeout('provider_deadline_exceeded')
        try:
            payload=json.loads(receiver.recv_bytes(MAX_BYTES))
        except (EOFError,OSError,ValueError):
            raise ProviderError('invalid_worker_response') from None
        if not payload['ok']:
            error=CapabilityUnavailable if payload.get('unsupported') else ProviderError
            raise error(payload['code'])
        if payload.get('frame'):
            import pandas as pd
            return pd.DataFrame(payload['records'])
        return payload['records']
    finally:
        sender.close();receiver.close()
        if process.pid is not None:
            if not timed_out:
                process.join(timeout=0.05)
            if process.is_alive(): process.terminate();process.join(timeout=1)
            if process.is_alive(): process.kill();process.join(timeout=1)
            process.close()


class BoundedSDK:
    def __init__(self,module,timeout,token=None):
        self.module,self.timeout,self._token=module,timeout,token

    def csi_all_closes(self, start: date, end: date):
        params = {'start': start.isoformat(), 'end': end.isoformat()}
        return bounded_call('tencent_index', 'csi_all', params, timeout=min(6.0, self.timeout))

    def __getattr__(self,name):
        allowed=TUSHARE_APIS if self.module=='tushare' else AKSHARE_APIS
        if name not in allowed: raise AttributeError(name)
        return partial(self._call,name)
    def _call(self,name,**kwargs):
        return bounded_call(self.module,name,kwargs,timeout=self.timeout,token=self._token)
