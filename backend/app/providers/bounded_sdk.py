"""Hard, cross-platform deadlines for public provider calls.

Owned child processes, not unkillable timeout threads. Children return bounded
JSON records and sanitized failure codes, never raw responses or credentials.
No network request is made by constructing a client or opening a workspace GET.
"""
from __future__ import annotations

import importlib
import json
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


def _tencent_quote_http(symbols, *, client=None):
    import httpx
    if (not isinstance(symbols, list) or not 0 < len(symbols) <= 500
            or any(not isinstance(s, str) or not re.fullmatch(r'(?:sh|sz)[0-9]{6}', s) for s in symbols)):
        raise ProviderError('invalid_quote_scope')
    deadline = monotonic() + 6.0
    owned = client is None
    client = client or httpx.Client(timeout=1.0, follow_redirects=False)
    try:
        with client.stream('GET', 'https://qt.gtimg.cn/q=' + ','.join(symbols),
                           headers={'Referer': 'https://gu.qq.com/', 'User-Agent': 'ETF-Research/1.0'},
                           timeout=1.0, follow_redirects=False) as response:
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
    allowed=TUSHARE_APIS if module=='tushare' else AKSHARE_APIS if module=='akshare' else {'spot'} if module=='tencent_quote' else ()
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
    def __getattr__(self,name):
        allowed=TUSHARE_APIS if self.module=='tushare' else AKSHARE_APIS
        if name not in allowed: raise AttributeError(name)
        return partial(self._call,name)
    def _call(self,name,**kwargs):
        return bounded_call(self.module,name,kwargs,timeout=self.timeout,token=self._token)
