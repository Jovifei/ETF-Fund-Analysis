import { afterEach, expect, it, vi } from 'vitest'
import { waitForOverviewLayout } from '../src/lib/overviewLayout'

afterEach(() => { document.body.replaceChildren(); vi.useRealTimers() })
it('waits for actual DOM readiness and resolves a cancelled navigation', async () => {
  document.body.innerHTML = '<section data-overview-layout="pending"></section>'
  const abort = new AbortController()
  let completed = false
  const first = waitForOverviewLayout(abort.signal).then(() => { completed = true })
  await Promise.resolve(); expect(completed).toBe(false)
  document.querySelector('section')!.setAttribute('data-overview-layout', 'ready')
  await first; expect(completed).toBe(true)
  document.querySelector('section')!.setAttribute('data-overview-layout', 'pending')
  const second = waitForOverviewLayout(abort.signal)
  abort.abort(); await second
})

it('waits beyond the request timeout for layout and bounds a missing view', async () => {
  vi.useFakeTimers()
  document.body.innerHTML = '<section data-overview-layout="pending"></section>'
  let completed = false
  const waiting = waitForOverviewLayout(new AbortController().signal).then(() => { completed = true })
  await vi.advanceTimersByTimeAsync(40001)
  expect(completed).toBe(false)
  document.querySelector('section')!.setAttribute('data-overview-layout', 'ready')
  await waiting
  expect(completed).toBe(true)
  expect(vi.getTimerCount()).toBe(0)
  document.querySelector('section')!.setAttribute('data-overview-layout', 'pending')
  const bounded = waitForOverviewLayout(new AbortController().signal)
  await vi.advanceTimersByTimeAsync(45000)
  await bounded
  expect(vi.getTimerCount()).toBe(0)
})

it('cleans up the pending timer when navigation is cancelled after 20 seconds', async () => {
  vi.useFakeTimers()
  document.body.innerHTML = '<section data-overview-layout="pending"></section>'
  const abort = new AbortController()
  const waiting = waitForOverviewLayout(abort.signal)
  await vi.advanceTimersByTimeAsync(20001)
  expect(vi.getTimerCount()).toBe(1)
  abort.abort()
  await waiting
  expect(vi.getTimerCount()).toBe(0)
})
