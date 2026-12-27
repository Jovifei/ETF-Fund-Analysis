import { describe, expect, it } from 'vitest'
import { direction, num, pct, frequency, forecastLabel, forecastEvidence, forecastUsable, relativeAge, stamp } from '../src/lib/format'
describe('display contracts', () => {
  it('does not coerce unknown values into fake zeroes', () => { expect(num(null)).toBe('—'); expect(num('12')).toBe('—'); expect(num(NaN)).toBe('—'); expect(pct(undefined)).toBe('—'); expect(num(0)).toBe('0.00') })
  it('uses explicit ratio units and Chinese market directions', () => { expect(pct(.025)).toBe('+2.50%'); expect(direction(.02)).toBe('bull'); expect(direction(-.02)).toBe('bear'); expect(direction(null)).toBe('neutral') })
  it('does not call a status string calibration proof', () => { expect(forecastLabel({ calibration_status: 'calibrated' })).toContain('历史'); expect(frequency({ p_up: .62 })).toBe('62%'); expect(frequency(undefined)).toBe('—') })
  it('renders source dates in Shanghai rather than browser zone', () => { expect(stamp('2026-09-01T06:30:00Z')).toContain('14:30'); expect(stamp(null)).toBe('尚无记录') })
  it('shares timestamp parsing with news age filters and fails closed for future or missing times', () => {
    const now = Date.parse('2026-09-10T00:00:00Z')
    expect(relativeAge('2026-09-10 07:00:00', now)).toEqual({ valid: true, future: false, hours: 1 })
    expect(relativeAge('2026-09-10T01:00:00Z', now)).toEqual({ valid: true, future: true, hours: null })
    expect(relativeAge(undefined, now)).toEqual({ valid: false, future: false, hours: null })
  })
})


it('distinguishes blocked frequencies, valid zeros and inconsistent counts', () => {
  const gap = { unavailable_reason: 'insufficient_independent_windows', sample_count: 80,
    minimum_effective_windows: 10, effective_non_overlapping_neighbor_count: 7 }
  expect(forecastEvidence(gap)).toContain('独立区间 7 个')
  expect(forecastEvidence({ ...gap, minimum_effective_windows: 6 })).toContain('独立区间不足')
  expect(forecastEvidence({ ...gap, effective_non_overlapping_neighbor_count: -1 })).not.toContain('-1')
  expect(forecastEvidence({ ...gap, minimum_effective_windows: 1000 })).not.toContain('1000')
  expect(forecastUsable({ p_up: 0, expected_return: 0 })).toBe(true)
  expect(forecastUsable({ ...gap, p_up: 0, expected_return: 0 })).toBe(false)
  expect(frequency({ ...gap, p_up: 0 })).toBe('—')
  expect(frequency({ p_up: NaN })).toBe('—')
  expect(frequency({ p_up: 4 })).toBe('—')
  expect(frequency({ p_up: 0 })).toBe('0%')
})
