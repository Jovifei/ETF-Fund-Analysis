import { afterEach, expect, it, vi } from 'vitest'

afterEach(() => { vi.restoreAllMocks(); vi.resetModules() })
it('preserves native Chinese number rendering, rounding, negative zero and missing semantics', async () => {
  const { num, pct } = await import('../src/lib/format')
  for (const digits of [0,1,2,3,4,8,12,2.5]) for (const value of [0,-0,.123456789,-.123456789,1234567.89123,1e-9]) {
    const native = value.toLocaleString('zh-CN', { maximumFractionDigits: digits, minimumFractionDigits: digits })
    expect(num(value,digits)).toBe(native)
    expect(pct(value,digits)).toBe(`${value>0?'+':''}${(value*100).toLocaleString('zh-CN',{maximumFractionDigits:digits,minimumFractionDigits:digits})}%`)
  }
  for (const value of [null,undefined,'123',NaN,Infinity,-Infinity]) expect(num(value)).toBe('—')
  expect(() => num(1,-1)).toThrow(RangeError)
})

it('reuses the two explicit Shanghai time formats without changing date or unknown handling', async () => {
  vi.resetModules()
  const original=Intl.DateTimeFormat
  const create=vi.spyOn(Intl,'DateTimeFormat').mockImplementation(function(locales,options){return new original(locales,options)})
  const { stamp }=await import('../src/lib/format')
  for(let repeat=0;repeat<10;repeat++) for(const withDate of [false,true]) for(const value of ['2026-11-29T04:05:06Z','2026-11-29T12:05:06+08:00']) {
    const expected=new original('zh-CN',{timeZone:'Asia/Shanghai',...(withDate?{month:'2-digit',day:'2-digit'} as const:{}),hour:'2-digit',minute:'2-digit',hour12:false}).format(new Date(value))
    expect(stamp(value,withDate)).toBe(expected)
  }
  expect(create).toHaveBeenCalledTimes(2)
  expect(stamp(null)).toBe('尚无记录')
  expect(stamp('not-a-date')).toBe('时间未知')
})
