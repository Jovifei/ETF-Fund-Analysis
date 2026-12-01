import { describe, expect, it } from 'vitest'
import { router, etfPath } from '../src/router'
import { START_LOCATION } from 'vue-router'
describe('one ETF route and bookmark compatibility', () => {
  it('avoids a forced initial scroll while preserving history and anchor restoration', async () => {
    const scroll = router.options.scrollBehavior!
    const home = { ...router.resolve('/'), name: undefined }
    const anchor = { ...router.resolve('/#etf-decisions'), name: undefined }
    expect(await scroll(home, START_LOCATION, null)).toBe(false)
    const saved = { left: 0, top: 350 }
    expect(await scroll(home, START_LOCATION, saved)).toEqual(saved)
    expect(await scroll(anchor, START_LOCATION, null)).toEqual({ el: '#etf-decisions', top: 85 })
  })
  it('does not create a separate portfolio chart URL', () => { expect(etfPath('512480.SH')).toBe('/etf/512480.SH'); expect(router.resolve('/etf/512480.SH').matched[0].path).toBe('/etf/:code') })
  it('keeps old paths as redirects rather than duplicate pages', () => { for (const path of ['/legacy', '/workbench/1430', '/workbench/kline', '/system', '/research', '/matrix', '/classic/etf-board', '/boards', '/decision/1430']) expect(router.resolve(path).matched[0].redirect).toBeTruthy() })
  it('has an explicit not-found page', () => { expect(router.resolve('/not-a-page').meta.title).toBe('页面不存在') })
})
