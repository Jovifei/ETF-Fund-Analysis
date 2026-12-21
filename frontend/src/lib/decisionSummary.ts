import { grades, numeric, record } from './format'

export const publishedResultGrades = [...grades, '数据异常']

export function resultGrade(row: Record<string, unknown>): string {
  const grade = row.grade
  return typeof grade === 'string' && (publishedResultGrades.includes(grade) || grade === '中性观察')
    ? grade
    : '未知分级'
}

// Read-only projection of the SAME board as the original table. No scoring,
// interpolation, alternate grades, data fetches or qualification decisions.
export function decisionRows(board: unknown, filter: string): Record<string, unknown>[] {
  const items=record(board).rows, query=filter.trim().toLocaleLowerCase()
  if (!Array.isArray(items)) return []
  return items.map(record).filter(row => typeof row.ts_code==='string' && /^\d{6}\.(SH|SZ|BJ)$/.test(row.ts_code)
    && (!query || [row.ts_code,row.name,row.theme_l1,row.theme_l2,row.grade,record(row.sector).label]
      .filter(value=>typeof value==='string').join(' ').toLocaleLowerCase().includes(query)))
}
export function historicalClose(row: Record<string, unknown>): {price: number|null; date: string|null} {
  const bars=Array.isArray(row.history)?row.history.map(record):[]
  const bar=bars.filter(value=>value.is_forecast!==true && value.not_actual!==true && value.is_provisional!==true).at(-1)
  return {price:numeric(bar?.close), date:typeof bar?.date==='string'?bar.date:null}
}
const names: Record<string,string>={
  historical_price_only:'仅历史价格；完整量价资格不足',
  historical_price_only_stale:'仅历史价格；尾部未认证，展示已过期',
  quote_stale_at_snapshot_generation:'报价在生成快照时已过期',
  quote_unverified_or_degraded:'报价源时间未核验或来源降级',
  quote_missing_using_confirmed_history:'无报价，使用已确认历史',
  quote_source_time_missing:'报价源时间缺失',
  quote_future_at_snapshot_generation:'报价时间晚于快照生成（数据异常）',
  indicator_missing:'指标尚未形成',
  legacy_snapshot_requires_rebuild:'旧快照需要任务重算',
  provisional_unverified_research_only:'临时盘中观察，源时间未核验',
  provisional_research_only:'临时盘中观察，不是已结算预测',
  mock:'演示数据，不可操作',
  confirmed_indicator_with_verified_quote:'已核验：完整报价 + 指标（数据新鲜）',
  selected_horizon_grade_not_published:'所选期限的分级未发布（本批次分级为实际采集档位）',
}
export function explainStatus(row: Record<string, unknown>): string {
  const quote=record(row.quote)
  const key=typeof row.data_status==='string'?row.data_status:'unknown'
  const reason=typeof row.grade_reason==='string'?row.grade_reason:'缺少解释，请在数据健康页核对'
  const mock=quote.is_mock===true || key==='mock' ? '演示数据，不可操作 · ' : ''
  const horizonNote=reason==='selected_horizon_grade_not_published'
    ? ` · ${names['selected_horizon_grade_not_published']}` : ''
  return `${mock}${names[key]??'数据状态待核验'}${horizonNote} · ${key} — ${reason}`
}
const shortNames: Record<string,string>={
  historical_price_only:'仅历史价格',
  historical_price_only_stale:'历史价格已过期',
  quote_stale_at_snapshot_generation:'报价已过期',
  quote_unverified_or_degraded:'报价未核验',
  quote_missing_using_confirmed_history:'无报价·用历史',
  quote_source_time_missing:'源时间缺失',
  quote_future_at_snapshot_generation:'报价时间异常',
  indicator_missing:'指标未形成',
  legacy_snapshot_requires_rebuild:'旧快照待重算',
  provisional_unverified_research_only:'临时观察未核验',
  provisional_research_only:'临时观察',
  confirmed_indicator_with_verified_quote:'已核验',
  mock:'演示数据',
}
/** Short machine-state label for inline display: readable without hover,
 *  full explanation stays in explainStatus(row). */
export function shortStatus(row: Record<string, unknown>): string {
  const quote=record(row.quote)
  const key=typeof row.data_status==='string'?row.data_status:'unknown'
  if (quote.is_mock===true || key==='mock') return '演示数据'
  return shortNames[key]??'状态待核验'
}

/** Research-only sector timing strip projection (same snapshot; no new grades). */
export function sectorTimingDigest(board: unknown): {
  headline: string
  addThemes: string[]
  reduceThemes: string[]
  available: boolean
  actionable: false
  calibrationStatus: string
} {
  const root = record(board)
  const timing = record(root.sector_timing)
  if ((typeof root.read_contract === 'string' && root.read_contract !== 'version_matched') ||
      timing.version !== 'sector-timing-observation-v2' ||
      timing.evidence_contract !== 'sector-evidence-v2-source-percent-cutoff' || timing.reason_code) {
    return { headline: '', addThemes: [], reduceThemes: [], available: false, actionable: false, calibrationStatus: 'not_calibrated' }
  }
  const digest = record(timing.digest)
  const summary = record(timing.summary)
  const add = Array.isArray(digest.add_themes)
    ? digest.add_themes.map(String)
    : Array.isArray(summary.add_observation_themes)
      ? summary.add_observation_themes.map(String)
      : []
  const reduce = Array.isArray(digest.reduce_themes)
    ? digest.reduce_themes.map(String)
    : Array.isArray(summary.reduce_observation_themes)
      ? summary.reduce_observation_themes.map(String)
      : []
  let headline = ''
  if (typeof digest.headline === 'string' && digest.headline.trim()) {
    headline = digest.headline
  } else if (add.length || reduce.length) {
    const addPart = add.join('、') || '无'
    const reducePart = reduce.join('、') || '无'
    headline = '偏强观察: ' + addPart + ' | 偏弱观察: ' + reducePart + ' | 研究向不可操作'
  }
  return {
    headline,
    addThemes: add,
    reduceThemes: reduce,
    available: Boolean(headline),
    actionable: false,
    calibrationStatus:
      typeof timing.calibration_status === 'string'
        ? timing.calibration_status
        : 'not_calibrated',
  }
}
