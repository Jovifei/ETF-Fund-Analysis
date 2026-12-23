import { describe, expect, it } from 'vitest'
import { classifyBar, signalSeries, atrPercentileThreshold, tradeScore } from '../src/lib/tradeSignal'
import type { ChartBar, StructureV1 } from '../src/lib/types'

function bar(date: string, indicators: Record<string, number | null>): ChartBar {
  return { date, open: 1, high: 1, low: 1, close: 1, volume: null, amount: null, indicators }
}

function structure(over: Partial<StructureV1> = {}): StructureV1 {
  return { schema_version: 'structure-v1', ts_code: 'X', as_of: '2026-11-16', ...over }
}

describe('tradeSignal classifyBar', () => {
  it('超卖金叉：J<20 且 MACD 由负转正 → 买点', () => {
    const prev = bar('2026-11-13', { kdj_j: 15, macd_hist: -0.01, rsi14: 28, rsi6: 25, ma5: 1, ma10: 1, td_sell_setup: 0, atr_pct: 0.02 })
    const cur = bar('2026-11-16', { kdj_j: 12, macd_hist: 0.005, rsi14: 29, rsi6: 27, ma5: 1, ma10: 1, td_sell_setup: 0, atr_pct: 0.02 })
    const signals = classifyBar({ current: cur, previous: prev, atrWarning: false })
    expect(signals.some(s => s.kind === 'buy')).toBe(true)
  })

  it('超卖：J<20 且 RSI14<30 → 买点', () => {
    const cur = bar('2026-11-16', { kdj_j: 15, macd_hist: -0.01, rsi14: 25, rsi6: 30, ma5: 1, ma10: 1, td_sell_setup: 0, atr_pct: 0.02 })
    const signals = classifyBar({ current: cur, atrWarning: false })
    expect(signals.some(s => s.kind === 'buy')).toBe(true)
  })

  it('超买见顶：RSI14>70 且 J>80 → 卖点', () => {
    const cur = bar('2026-11-16', { kdj_j: 90, macd_hist: 0.01, rsi14: 78, rsi6: 80, ma5: 1, ma10: 1, td_sell_setup: 0, atr_pct: 0.02 })
    const signals = classifyBar({ current: cur, atrWarning: false })
    expect(signals.some(s => s.kind === 'sell')).toBe(true)
  })

  it('死叉：MACD 由正转负 → 卖点', () => {
    const prev = bar('2026-11-13', { kdj_j: 50, macd_hist: 0.01, rsi14: 50, rsi6: 50, ma5: 1, ma10: 1, td_sell_setup: 0, atr_pct: 0.02 })
    const cur = bar('2026-11-16', { kdj_j: 50, macd_hist: -0.004, rsi14: 50, rsi6: 50, ma5: 1, ma10: 1, td_sell_setup: 0, atr_pct: 0.02 })
    const signals = classifyBar({ current: cur, previous: prev, atrWarning: false })
    expect(signals.some(s => s.kind === 'sell')).toBe(true)
  })

  it('TD 卖出序列 ≥9 → 卖点', () => {
    const cur = bar('2026-11-16', { kdj_j: 60, macd_hist: 0.01, rsi14: 55, rsi6: 55, ma5: 1, ma10: 1, td_sell_setup: 9, atr_pct: 0.02 })
    const signals = classifyBar({ current: cur, atrWarning: false })
    expect(signals.some(s => s.kind === 'sell' && s.reason.includes('TD'))).toBe(true)
  })

  it('中性行情不产生买卖信号（无 atr_warning 时不标警示）', () => {
    const cur = bar('2026-11-16', { kdj_j: 50, macd_hist: 0.01, rsi14: 50, rsi6: 50, ma5: 1, ma10: 1, td_sell_setup: 3, atr_pct: 0.02 })
    const prev = bar('2026-11-13', { kdj_j: 50, macd_hist: 0.02, rsi14: 50, rsi6: 50, ma5: 1, ma10: 1, td_sell_setup: 3, atr_pct: 0.02 })
    const signals = classifyBar({ current: cur, previous: prev, atrWarning: false })
    expect(signals.some(s => s.kind === 'buy' || s.kind === 'sell')).toBe(false)
  })

  it('atrWarning=true 时标记 ATR 警示', () => {
    const cur = bar('2026-11-16', { kdj_j: 50, macd_hist: 0.01, rsi14: 50, rsi6: 50, ma5: 1, ma10: 1, td_sell_setup: 3, atr_pct: 0.05 })
    const signals = classifyBar({ current: cur, atrWarning: true })
    expect(signals.some(s => s.kind === 'atr_warning')).toBe(true)
  })

  it('同一根K线同时满足超买见顶与 TD9：合并为一条卖点，两个理由都保留', () => {
    const cur = bar('2026-11-16', { kdj_j: 90, macd_hist: 0.01, rsi14: 78, rsi6: 80, ma5: 1, ma10: 1, td_sell_setup: 9, atr_pct: 0.02 })
    const signals = classifyBar({ current: cur, atrWarning: false })
    const sells = signals.filter(s => s.kind === 'sell')
    expect(sells.length).toBe(1)
    expect(sells[0].reason).toContain('超买，尚未确认见顶')
    expect(sells[0].reason).toContain('TD')
  })
})

describe('tradeSignal signalSeries + atrPercentileThreshold', () => {
  it('keeps every historical ATR decision when future values are appended', () => {
    const prefix = [bar('d1', { atr_pct: 0.1 }), bar('d2', { atr_pct: 0.9 }), bar('d3', { atr_pct: 0.5 })]
    const later = [...prefix, bar('d4', { atr_pct: 5 }), bar('d5', { atr_pct: 10 })]
    expect(signalSeries(later).filter(item => item.kind === 'atr_warning' && item.date !== 'd4' && item.date !== 'd5'))
      .toEqual(signalSeries(prefix).filter(item => item.kind === 'atr_warning'))
    const flags = atrPercentileThreshold(later, 0.9).byDate
    expect([flags.get('d1'), flags.get('d2'), flags.get('d3'), flags.get('d4')]).toEqual([true, true, false, true])
  })

  it('keeps per-bar decisions even when a later candle repeats the same date', () => {
    const first = bar('same', { atr_pct: 0.9 })
    expect(signalSeries([first, bar('same', { atr_pct: 0.1 })]).slice(0, 1)).toEqual(signalSeries([first]))
  })

  it('首根无 previous 不产生跨线信号，递增 ATR 在各自前缀均达到高分位', () => {
    const bars: ChartBar[] = []
    for (let i = 0; i < 10; i++) {
      bars.push(bar(`2026-11-${String(i + 1).padStart(2, '0')}`, { kdj_j: 50, macd_hist: i === 0 ? 0 : 0.01, rsi14: 50, rsi6: 50, ma5: 1, ma10: 1, td_sell_setup: 0, atr_pct: 0.01 + i * 0.001 }))
    }
    const signals = signalSeries(bars)
    const atrSignals = signals.filter(s => s.kind === 'atr_warning')
    expect(atrSignals).toHaveLength(10)
    expect(signals.filter(s => s.kind === 'buy' || s.kind === 'sell')).toEqual([])
  })

  it('atrPercentileThreshold 高分为时取到靠后值的日期', () => {
    const bars: ChartBar[] = [
      bar('d1', { atr_pct: 0.1, kdj_j: 50, macd_hist: 0, rsi14: 50, rsi6: 50, ma5: 1, ma10: 1, td_sell_setup: 0 }),
      bar('d2', { atr_pct: 0.9, kdj_j: 50, macd_hist: 0, rsi14: 50, rsi6: 50, ma5: 1, ma10: 1, td_sell_setup: 0 }),
      bar('d3', { atr_pct: 0.5, kdj_j: 50, macd_hist: 0, rsi14: 50, rsi6: 50, ma5: 1, ma10: 1, td_sell_setup: 0 }),
    ]
    const { threshold, byDate } = atrPercentileThreshold(bars, 0.9)
    expect(threshold).not.toBeNull()
    expect(byDate.get('d2')).toBe(true)
    expect(byDate.get('d1')).toBe(true)
    expect(byDate.get('d3')).toBe(false)
  })
})

describe('tradeSignal tradeScore', () => {
  const neutral = structure({ wyckoff_score: 0, dow_score: 0 })
  it('uses chart ATR percentage points and compares MACD in price units', () => {
    const score = (price: number) => tradeScore({ ...bar('d', {
      kdj_j: 50, rsi14: 50, macd_hist: price * 0.005, atr_pct: 1, atr: price * 0.01,
    }), close: price }, neutral)
    expect(score(1)?.components).toMatchObject({ macd: 75, atr_inverse: 30 })
    expect(score(10)).toEqual(score(1))
  })

  it('preserves the sign of MACD and bounds the contribution of an extreme J', () => {
    const point = { kdj_j: 112, rsi14: 50, macd_hist: -0.005, atr_pct: 2 }
    expect(tradeScore(bar('d', point), neutral)?.components).toMatchObject({ macd: 37.5, atr_inverse: 10, kdj: 0 })
    expect(tradeScore(bar('d', { ...point, kdj_j: -15 }), neutral)?.components.kdj).toBe(100)
  })

  it('withholds a score for inconsistent volatility inputs or an invalid price', () => {
    const point = { kdj_j: 50, rsi14: 50, macd_hist: 0.01, atr_pct: 1 }
    for (const close of [0, -1, NaN, Infinity]) {
      expect(tradeScore({ ...bar('d', point), close }, neutral)).toBeNull()
    }
    expect(tradeScore(bar('d', { ...point, atr_pct: -1 }), neutral)).toBeNull()
    expect(tradeScore(bar('d', { ...point, atr: 1 }), neutral)).toBeNull()
    expect(tradeScore(bar('d', { ...point, atr: NaN }), neutral)).toBeNull()
  })

  it.each(['kdj_j', 'rsi14', 'macd_hist', 'atr_pct'])('rejects missing or invalid core input %s', field => {
    for (const value of [undefined, null, NaN, Infinity, -Infinity, '0']) {
      const indicators = { kdj_j: 20, rsi14: 65, macd_hist: 0.02, atr_pct: 0.01, [field]: value }
      expect(tradeScore(bar('2026-11-16', indicators as Record<string, number | null>),
        structure({ wyckoff_score: 4, dow_score: 3 }))).toBeNull()
    }
  })

  it.each(['wyckoff_score', 'dow_score'])('rejects missing or invalid structure input %s', field => {
    const current = bar('2026-11-16', { kdj_j: 20, rsi14: 65, macd_hist: 0.02, atr_pct: 0.01 })
    for (const value of [undefined, null, NaN, Infinity, -Infinity, '0']) {
      expect(tradeScore(current, structure({ wyckoff_score: 4, dow_score: 3, [field]: value } as Partial<StructureV1>))).toBeNull()
    }
    expect(tradeScore(current, null)).toBeNull()
  })

  it('preserves the complete formula and accepts known zeroes', () => {
    const result = tradeScore(bar('d1', { kdj_j: 0, rsi14: 0, macd_hist: 0, atr_pct: 0 }),
      structure({ wyckoff_score: 0, dow_score: 0 }))
    expect(result).toEqual({ score: 53, tier: '观望', components: {
      kdj: 100, rsi: 0, macd: 50, atr_inverse: 50, wyckoff: 50, dow: 50,
    }, label: 'trade_score 53 · 观望 · 研究参考' })
  })

  it('强势指标 + 强势结构 → 高 score（可加/可试）', () => {
    const cur = bar('2026-11-16', { kdj_j: 20, macd_hist: 0.02, rsi14: 65, atr_pct: 1, td_sell_setup: 0 })
    const ts = tradeScore(cur, structure({ wyckoff_score: 4, dow_score: 3, atr_risk_bucket: 'low' }))
    expect(ts).toEqual({ score: 78, tier: '可加', components: {
      kdj: 80, rsi: 65, macd: 100, atr_inverse: 30, wyckoff: 90, dow: 80,
    }, label: 'trade_score 78 · 可加 · 研究参考' })
  })

  it('弱势指标 + 弱势结构 → 低 score（观望/可减）', () => {
    const cur = bar('2026-11-16', { kdj_j: 90, macd_hist: -0.02, rsi14: 30, atr_pct: 2, td_sell_setup: 0 })
    const ts = tradeScore(cur, structure({ wyckoff_score: -4, dow_score: -3, atr_risk_bucket: 'extreme' }))
    expect(ts).not.toBeNull()
    expect(ts!.score).toBeLessThan(40)
    expect(['观望', '可减']).toContain(ts!.tier)
  })

  it('缺结构因子时不生成分数', () => {
    const cur = bar('2026-11-16', { kdj_j: 50, macd_hist: 0, rsi14: 50, atr_pct: 0.015 })
    const ts = tradeScore(cur, null)
    expect(ts).toBeNull()
  })
})
