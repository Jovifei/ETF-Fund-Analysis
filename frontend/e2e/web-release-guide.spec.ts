import { test, expect } from '@playwright/test'

test('guide: an offline search reports failure and recovers without writes', async ({ page, context }) => {
  const errors: string[] = [], writes: string[] = []
  page.on('pageerror', error => errors.push(error.message))
  page.on('request', request => { if (!['GET', 'HEAD'].includes(request.method())) writes.push(new URL(request.url()).pathname) })
  await page.goto('/')
  const search = page.getByRole('combobox', { name: '搜索 ETF 或 LOF' })
  const results = page.getByRole('region', { name: '基金搜索结果' })
  await search.fill('512480')
  await expect(results.locator('.search-result').first()).toBeVisible()
  await context.setOffline(true)
  await search.fill('510300')
  await expect(results.getByRole('alert')).toBeVisible()
  await context.setOffline(false)
  await search.fill('512480')
  await expect(results.locator('.search-result').first()).toBeVisible()
  await expect(results.getByRole('alert')).toHaveCount(0)
  expect(errors).toEqual([])
  expect(writes).toEqual([])
})

test('guide: search treats script and SQL strings as data after a valid result', async ({ page }) => {
  const errors: string[] = [], dialogs: string[] = []
  page.on('pageerror', error => errors.push(error.message))
  page.on('dialog', async dialog => { dialogs.push(dialog.message()); await dialog.dismiss() })
  await page.goto('/')
  const search = page.getByRole('combobox', { name: '搜索 ETF 或 LOF' })
  const results = page.getByRole('region', { name: '基金搜索结果' })
  await search.fill('512480')
  await expect(results.locator('.search-result').first()).toBeVisible()
  for (const value of ["' OR '1'='1", '<img src=x onerror=window.__webQaXss=1>']) {
    const request = page.waitForResponse(response => new URL(response.url()).pathname.includes('search') && new URL(response.url()).searchParams.get('q') === value)
    await search.fill(value)
    const response = await request
    expect(response.status()).toBeLessThan(500)
    const body = await response.text()
    expect(body).not.toMatch(/Traceback|SQLAlchemyError|SELECT .+ FROM|[A-Z]:\\/)
    await expect(results.getByRole('status')).toHaveCount(0)
    await expect(results.locator('img')).toHaveCount(0)
    expect(await page.evaluate(() => (window as Window & { __webQaXss?: number }).__webQaXss)).toBeUndefined()
  }
  // The HTTP boundary above can legitimately return no matches. Independently
  // prove that untrusted result text reaches the real renderer without executing.
  const untrustedName = '<img src=x onerror=window.__webQaXss=1>'
  await page.route('**/api/search/instruments?*', async route => {
    if (new URL(route.request().url()).searchParams.get('q') !== 'qa-rendered') return route.continue()
    await route.fulfill({ json: { items: [{
      ts_code: '999021.SH', name: untrustedName, kind: 'ETF', watched: false,
      quote: { change_ratio: 0 },
    }] } })
  })
  await search.fill('qa-rendered')
  await expect(results.locator('.search-result-title strong')).toHaveText(untrustedName)
  await expect(results.locator('img, script')).toHaveCount(0)
  expect(await page.evaluate(() => (window as Window & { __webQaXss?: number }).__webQaXss)).toBeUndefined()
  expect(errors).toEqual([])
  expect(dialogs).toEqual([])
})
