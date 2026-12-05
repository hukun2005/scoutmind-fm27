/**
 * UIUX 2.1 截图脚本（四档 Windows 窗口尺寸验收）。
 *
 * 说明：本机没有 FM27 游戏与真实存档，Playwright 会对 /api/v1 请求注入固定演示报文，
 * 只用于检查布局、层级、配色与响应式表现；截图中数字不代表真实业务数据。
 *
 * 用法：
 *   1. 终端 A：cd frontend && npm run dev -- --host 127.0.0.1 --port 5173
 *   2. 终端 B：node scripts/uiux-2.1-screenshots.mjs
 */

import { chromium } from '../frontend/node_modules/playwright-core/index.mjs'
import { mkdirSync } from 'node:fs'
import { resolve } from 'node:path'

const BASE = 'http://127.0.0.1:5173'
const OUT = resolve('docs/v6/screenshots')
mkdirSync(OUT, { recursive: true })

const save = {
  id: 1,
  name: '北桥联 · 2026/27',
  game_version: '27.1.0',
  game_build: '26620374',
  created_at: '2026-07-01T00:00:00Z',
  is_active: true,
  player_count: 2140,
  snapshot_count: 186,
  transfer_count: 428,
  last_import_at: '2026-12-04T01:20:00Z',
}

const meta = {
  product: 'ScoutMind',
  version: '5.0.0',
  demo_mode: false,
  auth_required: false,
  active_save_id: 1,
  saves: [save],
  data_sources: [{ source: 'fm27_live_reader', records: 2140 }],
  capabilities: {
    live_reader: true,
    save_parser: true,
    agent_llm: true,
    watchlist: true,
    transfer_intelligence: true,
  },
  warnings: [],
}

const overview = {
  save,
  players: 2140,
  snapshots: 186,
  transfers: 428,
  clubs: 164,
  completed_transfer_value: 812_000_000,
  watchlist: 18,
  alerts: 3,
  coverage: { ca: 0.98, pa: 0.96, market_value: 0.93, wage: 0.88, contract: 0.91 },
  last_import: { id: 41, source: 'fm27_live_reader', status: 'succeeded', received_at: '2026-12-04T01:18:00Z', finished_at: '2026-12-04T01:20:00Z', players: 2140, transfers: 428 },
  trend: [
    { date: '2026-08-01', ca_avg: 128.4, total_value: 512_000_000 },
    { date: '2026-09-01', ca_avg: 129.1, total_value: 548_000_000 },
    { date: '2026-10-01', ca_avg: 130.2, total_value: 596_000_000 },
    { date: '2026-11-01', ca_avg: 131.0, total_value: 638_000_000 },
    { date: '2026-12-01', ca_avg: 131.6, total_value: 671_000_000 },
  ],
}

const member = (id, name, position, age, extra = {}) => ({
  instance_id: id,
  name,
  name_zh: null,
  position,
  slot: position,
  position_group: 'MF',
  age,
  ca: 142,
  pa: 158,
  market_value: 28_000_000,
  wage: 62_000,
  contract_end: '2029-06-30',
  minutes_played: 1620,
  appearances: 21,
  fit_score: 74,
  fit_role: null,
  ...extra,
})

const slot = (code, name, count, required, status, suggestion, players) => ({
  slot: code,
  slot_name: name,
  count,
  required,
  importance: 3,
  coverage: Math.round((count / required) * 100),
  depth_quality: 68,
  status,
  suggestion,
  players,
})

const squad = {
  save_id: 1,
  club: { id: 3, name: '北桥联', league: '英超', nation: '英格兰' },
  squad_size: 26,
  score: 74.6,
  profile: { key: 'default', name: '均衡模板', weights: {} },
  components: [
    { key: 'coverage', label: '覆盖', value: 86, weight: 0.2, evidence: ['26 名'], missing: [], available: true },
    { key: 'depth', label: '深度', value: 71, weight: 0.2, evidence: [], missing: [], available: true },
    { key: 'age', label: '年龄', value: 78, weight: 0.2, evidence: [], missing: [], available: true },
    { key: 'fit', label: '契合', value: 73, weight: 0.2, evidence: [], missing: [], available: true },
    { key: 'wage', label: '工资', value: 66, weight: 0.1, evidence: [], missing: [], available: true },
    { key: 'potential', label: '潜力', value: 69, weight: 0.1, evidence: [], missing: [], available: true },
  ],
  depth: [
    slot('ST', '中锋', 1, 2, 'thin', '仅有 1 名可用中锋，建议补强。', [member(12, '马可·比安奇', 'ST', 24, { ca: 152, market_value: 46_000_000 })]),
    slot('CB', '中后卫', 5, 4, 'ok', '人数充足，注意主力年龄结构。', []),
    slot('CM', '中前卫', 4, 4, 'ok', '人数达标，缺少防守型替补。', []),
    slot('LB', '左后卫', 2, 2, 'ok', '人数达标。', []),
    slot('GK', '门将', 3, 2, 'ok', '人数达标。', []),
  ],
  age_structure: { average_age: 26.4, median_age: 25.8, buckets: [], missing: [] },
  wage_structure: { total: 41_200_000, median: 52_000, max: 210_000, top3_share: 0.22, earners: 26, top_earners: [], missing: [] },
  contracts: {
    today: '2026-12-04',
    buckets: {
      expired: [],
      '6m': [
        { instance_id: 31, name: '伊桑·科尔', name_zh: null, contract_end: '2027-04-30', age: 31, ca: 138, pa: 145, wage: 88_000, market_value: 14_000_000 },
        { instance_id: 32, name: '诺亚·格兰特', name_zh: null, contract_end: '2027-05-31', age: 27, ca: 141, pa: 150, wage: 62_000, market_value: 21_000_000 },
      ],
      '12m': [
        { instance_id: 33, name: '卢卡·费里', name_zh: null, contract_end: '2027-10-31', age: 23, ca: 136, pa: 162, wage: 42_000, market_value: 28_000_000 },
      ],
      '24m': [],
      later: [],
      unknown: [],
    },
    at_risk_count: 2,
    at_risk_names: ['伊桑·科尔', '诺亚·格兰特'],
    missing: [],
  },
  weakness: [
    {
      slot: 'ST',
      slot_name: '中锋',
      severity: 2.6,
      count: 1,
      required: 2,
      status: 'thin',
      suggestion: '仅有 1 名可用中锋，建议补强。',
      evidence: ['位置人数 1 < 要求 2', '主力中锋合同剩 14 个月'],
    },
  ],
  succession: [
    {
      player: member(31, '伊桑·科尔', 'CM', 31),
      internal_options: [],
      ready_now: [],
      external_profile: { slot: 'CM', slot_name: '中前卫', age_max: 26, ca_floor: 135, pa_floor: 155, key_attributes: [], note: '寻找同位置接班人' },
      verdict: '队内暂无即战力接班人，建议外部引援。',
    },
  ],
  composition: { available: false, source: null, buckets: {}, counts: {}, missing: [] },
  algorithm_version: 'squad-2',
  data_gaps: [],
}

const players = [
  member(12, '马可·比安奇', 'ST', 24, { ca: 152, pa: 168, market_value: 46_000_000, club: '北桥联', nationality: '意大利' }),
  member(13, '卢卡·费里', 'CM', 23, { ca: 141, pa: 170, market_value: 31_000_000, club: '北桥联', nationality: '意大利' }),
  member(14, '诺亚·格兰特', 'CM', 27, { ca: 148, pa: 152, market_value: 27_000_000, club: '北桥联', nationality: '英格兰' }),
  member(15, '拉斐尔·索萨', 'ST', 24, { ca: 138, pa: 163, market_value: 19_000_000, club: '海岸联', nationality: '巴西' }),
  member(16, '丹尼尔·科斯塔', 'CB', 29, { ca: 155, pa: 155, market_value: 22_000_000, club: '北桥联', nationality: '葡萄牙' }),
  member(17, '伊万·佩特罗维奇', 'GK', 26, { ca: 144, pa: 150, market_value: 17_000_000, club: '北桥联', nationality: '塞尔维亚' }),
  member(18, '托马斯·穆勒', 'AMC', 21, { ca: 132, pa: 172, market_value: 24_000_000, club: '北桥联', nationality: '德国' }),
  member(19, '塞缪尔·阿德巴约', 'LB', 25, { ca: 139, pa: 149, market_value: 15_000_000, club: '北桥联', nationality: '尼日利亚' }),
]

const hiddenValue = {
  items: [
    {
      rule: 'contract_year',
      rule_label: '合同年低估',
      signal: 0.74,
      player: { instance_id: 55, name: '拉斐尔·索萨', age: 24, position: 'ST', slot: 'ST', slot_name: '中锋', position_group: 'FW', ca: 138, pa: 163, market_value: 9_000_000, wage: null, contract_end: '2027-06-30', club: '海岸联' },
      evidence: ['合同剩余 7 个月', '身价低于同年龄同位置中位数'],
      cost_estimate: { market_value: 9_000_000, wage: null, contract_end: '2027-06-30', currency: 'EUR', basis: '身价字段' },
    },
    {
      rule: 'age_curve',
      rule_label: '年龄曲线红利',
      signal: 0.66,
      player: { instance_id: 56, name: '托马斯·穆勒', age: 21, position: 'AMC', slot: 'AMC', slot_name: '前腰', position_group: 'MF', ca: 132, pa: 172, market_value: 24_000_000, wage: 38_000, contract_end: '2029-06-30', club: '北桥联' },
      evidence: ['潜力比当前能力高 40 点', '同年龄段出场时间位列前 15%'],
      cost_estimate: { market_value: 24_000_000, wage: 38_000, contract_end: '2029-06-30', currency: 'EUR', basis: '身价字段' },
    },
  ],
  total: 2,
  rules: { evaluated: [{ key: 'contract_year', label: '合同年低估' }, { key: 'age_curve', label: '年龄曲线红利' }], unavailable: [] },
  method: '确定性规则扫描',
  algorithm_version: 'recruitment-2',
}

/** 引援搜索截图用的固定演示候选；仅用于布局验收，不代表真实业务数据。 */
const recruitmentCandidates = [
  {
    player: hiddenValue.items[0].player,
    score: 82.4,
    grade: 'A',
    grade_label: '优先关注',
    score_coverage: 0.86,
    dimensions: [
      { key: 'ability', label: '当前能力', value: 78, weight: 0.3, source: 'ca', evidence: 'CA 138', missing: [] },
      { key: 'potential', label: '潜力', value: 88, weight: 0.25, source: 'pa', evidence: 'PA 163', missing: [] },
      { key: 'fit', label: '战术适配', value: 80, weight: 0.2, source: 'position', evidence: '中锋模板匹配', missing: [] },
      { key: 'form', label: '状态', value: 76, weight: 0.1, source: 'minutes', evidence: '出场时间稳定', missing: [] },
      { key: 'value', label: '性价比', value: 90, weight: 0.1, source: 'market_value', evidence: '合同年低估', missing: [] },
      { key: 'room', label: '成长空间', value: 85, weight: 0.05, source: 'age', evidence: '24 岁', missing: [] },
    ],
    position_template: { position: 'ST', weights: {}, attribute_score: 78, coverage: 0.86 },
    strengths: ['合同剩余 7 个月', '身价低于同位置中位数'],
    risks: ['工资字段缺失'],
    cost_estimate: hiddenValue.items[0].cost_estimate,
    algorithm_version: 'recruitment-2',
    weights: {},
  },
  {
    player: hiddenValue.items[1].player,
    score: 74.8,
    grade: 'B',
    grade_label: '可关注',
    score_coverage: 0.72,
    dimensions: [
      { key: 'ability', label: '当前能力', value: 70, weight: 0.3, source: 'ca', evidence: 'CA 132', missing: [] },
      { key: 'potential', label: '潜力', value: 88, weight: 0.25, source: 'pa', evidence: 'PA 172', missing: [] },
      { key: 'fit', label: '战术适配', value: 72, weight: 0.2, source: 'position', evidence: '前腰模板匹配', missing: [] },
      { key: 'form', label: '状态', value: 68, weight: 0.1, source: 'minutes', evidence: '轮换出场', missing: [] },
      { key: 'value', label: '性价比', value: 66, weight: 0.1, source: 'market_value', evidence: '身价偏高', missing: [] },
      { key: 'room', label: '成长空间', value: 82, weight: 0.05, source: 'age', evidence: '21 岁', missing: [] },
    ],
    position_template: { position: 'AMC', weights: {}, attribute_score: 70, coverage: 0.72 },
    strengths: ['潜力比当前能力高 40 点', '同年龄段出场时间前 15%'],
    risks: ['身价高于同位置中位数'],
    cost_estimate: hiddenValue.items[1].cost_estimate,
    algorithm_version: 'recruitment-2',
    weights: {},
  },
]

const transfers = [
  { id: 1, player_instance_id: 12, player_name: '马可·比安奇', from_club: '金斯波特城', to_club: '北桥联', transfer_type: 'permanent', status: 'completed', transfer_date: '2026-07-01', base_fee: 50_000_000, fee_paid: 50_000_000, addons_potential: 6_000_000, effective_fee: 50_000_000, currency: 'EUR', player_age_at_transfer: 24, player_ca_at_transfer: 148, player_pa_at_transfer: 168, contract_remaining_months: 24, season: '2026/27', source: 'save_parser', confidence: 0.92, fee_components: null },
  { id: 2, player_instance_id: 20, player_name: '奥利弗·贝克', from_club: '北桥联', to_club: '罗马', transfer_type: 'permanent', status: 'completed', transfer_date: '2026-08-14', base_fee: 38_000_000, fee_paid: 38_000_000, addons_potential: null, effective_fee: 38_000_000, currency: 'EUR', player_age_at_transfer: 27, player_ca_at_transfer: 150, player_pa_at_transfer: 152, contract_remaining_months: 12, season: '2026/27', source: 'save_parser', confidence: 0.9, fee_components: null },
  { id: 3, player_instance_id: 21, player_name: '卢卡斯·席尔瓦', from_club: '桑托斯', to_club: '北桥联', transfer_type: 'loan', status: 'completed', transfer_date: '2026-08-26', base_fee: 4_000_000, fee_paid: 4_000_000, addons_potential: null, effective_fee: 4_000_000, currency: 'EUR', player_age_at_transfer: 22, player_ca_at_transfer: 136, player_pa_at_transfer: 160, contract_remaining_months: 30, season: '2026/27', source: 'save_parser', confidence: 0.86, fee_components: null },
  { id: 4, player_instance_id: 22, player_name: '雨果·杜邦', from_club: '里昂', to_club: '北桥联', transfer_type: 'permanent', status: 'pending', transfer_date: '2027-01-02', base_fee: null, fee_paid: null, addons_potential: null, effective_fee: null, currency: 'EUR', player_age_at_transfer: 25, player_ca_at_transfer: 145, player_pa_at_transfer: 158, contract_remaining_months: 18, season: '2026/27', source: 'save_parser', confidence: 0.6, fee_components: null },
]

const transferStats = {
  sample_size: 3,
  currency: 'EUR',
  median: 38_000_000,
  p25: 4_000_000,
  p75: 50_000_000,
  mean: 30_666_667,
  min: 4_000_000,
  max: 50_000_000,
  distribution: [
    { label: '0–1 亿', count: 2 },
    { label: '1–3 亿', count: 1 },
  ],
  filters: {},
  coverage: { fee: 0.9 },
  algorithm_version: 'transfer-price-2',
  excluded: { incomplete: 1, non_completed: 1 },
  warnings: [],
}

const datahub = {
  game: { connected: true, running: true, detected: true, version: '27.1.0', build: '26620374', compatibility: 'supported', compatibility_message: null, label: 'FM27' },
  save: { id: 1, name: save.name, detected: true, recognized: true, can_sync: true, path: null, message: null },
  records: { players: 2140, snapshots: 186, transfers: 428, clubs: 164 },
  last_sync: { status: 'succeeded', source: 'fm27_live_reader', received_at: '2026-12-04T01:18:00Z', finished_at: '2026-12-04T01:20:00Z', players: 2140, transfers: 428 },
  health: { status: 'ok', issues: [] },
  needs_confirmation: { unresolved_players: 4, identity_conflicts: 1, quarantined_rows: 0, total: 5 },
  repairs: {},
}

const playerDetail = (id) => {
  const summary = players.find((p) => p.instance_id === id) ?? players[0]
  return {
    summary: { ...summary, height_cm: 183, foot: 'right', observed_at: '2026-12-01T10:00:00Z', data_completeness: 0.92, is_watched: true },
    attributes: [
      { key: 'finishing', name: '射门', category: 'technical', value: 16 },
      { key: 'passing', name: '传球', category: 'technical', value: 13 },
      { key: 'dribbling', name: '盘带', category: 'technical', value: 14 },
      { key: 'composure', name: '镇定', category: 'mental', value: 15 },
      { key: 'determination', name: '意志力', category: 'mental', value: 17 },
      { key: 'pace', name: '速度', category: 'physical', value: 16 },
      { key: 'strength', name: '强壮', category: 'physical', value: 14 },
    ],
    snapshot_count: 6,
    first_seen: '2026-08-01',
    last_seen: '2026-12-01',
    latest_snapshot_id: 101,
    valuation: null,
    tags: ['focus', 'core'],
    notes: null,
  }
}

const jsonRoute = async (route, body) => route.fulfill({ json: body })

async function mock(page) {
  await page.route('**/api/v1/**', async (route) => {
    const url = new URL(route.request().url())
    const path = url.pathname
    const method = route.request().method()

    if (path.endsWith('/meta/bootstrap')) return jsonRoute(route, meta)
    if (path.endsWith('/meta/saves')) return jsonRoute(route, { items: [save] })
    if (path.endsWith('/analytics/overview')) return jsonRoute(route, overview)
    if (path.endsWith('/squad/overview')) return jsonRoute(route, squad)
    if (path.endsWith('/data-hub/status')) return jsonRoute(route, datahub)
    if (path.endsWith('/system/data-health')) return jsonRoute(route, { save: { id: 1, name: save.name }, players: { count: 2140, linked: 2136 }, clubs: { count: 164 } })
    if (path.endsWith('/system/onboarding')) return jsonRoute(route, { status: 'ready', data: { has_players: true }, summary: {}, actions: [] })
    if (path.endsWith('/imports')) return jsonRoute(route, { items: [{ id: 41, source: 'fm27_live_reader', status: 'succeeded', received_at: '2026-12-04T01:18:00Z', finished_at: '2026-12-04T01:20:00Z', player_count: 2140, transfer_count: 428 }], total: 1, limit: 5, offset: 0 })
    if (path.endsWith('/compatibility')) return jsonRoute(route, { items: [], reader_versions: [] })
    if (path.endsWith('/clubs/search')) return jsonRoute(route, { items: [], total: 0 })
    if (path.endsWith('/clubs')) return jsonRoute(route, { items: [], total: 0 })
    if (/\/clubs\/\d+\/transfer-profile$/.test(path)) return jsonRoute(route, { club_id: 3, name: '北桥联', league: '英超', nation: '英格兰', bought: 3, sold: 2, total: 5 })
    if (path.endsWith('/recruitment/model')) return jsonRoute(route, { position_templates: {}, dimension_weights: {}, note: '' })
    if (path.endsWith('/recruitment/hidden-value')) return jsonRoute(route, hiddenValue)
    if (path.endsWith('/recruitment/shortlists')) return jsonRoute(route, { items: [], total: 0 })
    if (path.endsWith('/recruitment/search')) return jsonRoute(route, { items: recruitmentCandidates, total: recruitmentCandidates.length, data_gaps: [], grade_rules: 'S≥85 / A≥75 / B≥65 / C≥55 / D<55。', criteria: {}, algorithm_version: 'recruitment-2' })
    if (path.endsWith('/transfers/stats')) return jsonRoute(route, transferStats)
    if (path.endsWith('/transfers/categories')) return jsonRoute(route, { categories: [], total: 0, currency: 'EUR', algorithm_version: 'x' })
    if (path.endsWith('/transfers/review')) return jsonRoute(route, { summary: null, items: [], note: null })
    if (path.endsWith('/transfers/similar')) return jsonRoute(route, { items: [], total: 0, weights: {}, effective_weights: {}, message: null })
    if (path.endsWith('/transfers/valuation')) return jsonRoute(route, { low: null, mid: null, high: null, sample_size: 0, method: null, algorithm_version: null, confidence: null, insufficient_sample: true, coverage: null })
    if (path.endsWith('/transfers')) return jsonRoute(route, { items: transfers, total: transfers.length, coverage: { fee: 0.9 } })
    if (path.endsWith('/visualizations/transfer-flow')) {
      return jsonRoute(route, {
        club: { id: 3, name: '北桥联' },
        currencies: [
          {
            currency: 'EUR',
            buy_total: 186_000_000,
            sell_total: 94_000_000,
            loan_in_fee: 4_000_000,
            loan_out_fee: 2_000_000,
            net: 94_000_000,
            counts: { permanent_buy: 6, permanent_sell: 4, loan_in: 2, loan_out: 1, free: 1 },
            unknown_fee: 2,
          },
        ],
        excluded: { pending: 2 },
        note: '只统计 completed；租借费用单列；附加条款不计入已支付；不同币种不合并',
      })
    }

    if (/^\/api\/v1\/players\/\d+\/history$/.test(path)) return jsonRoute(route, { points: [], coverage: { points: null, attributes: null } })
    if (/^\/api\/v1\/players\/\d+\/development$/.test(path)) return jsonRoute(route, { summary: { snapshots: 6, ca_delta: 4, market_value_delta: 6_000_000, minutes_delta: 360, window_start: '2026-08-01', window_end: '2026-12-01' }, records: [], attributions: [], data_gaps: [] })
    if (/^\/api\/v1\/players\/\d+\/status$/.test(path)) return jsonRoute(route, { current: null, history: [], missing: [] })
    if (/^\/api\/v1\/players\/\d+$/.test(path)) return jsonRoute(route, playerDetail(Number.parseInt(path.split('/').pop() ?? '12', 10)))
    if (path.endsWith('/players') && url.searchParams.get('watchlist_only') === 'true') return jsonRoute(route, { items: [], total: 18, coverage: {} })
    if (path.endsWith('/players')) return jsonRoute(route, { items: players, total: 2140, coverage: { ca: 0.98, pa: 0.96, market_value: 0.93 } })
    if (path.endsWith('/players/facets')) return jsonRoute(route, { positions: [], nationalities: [], clubs: [], leagues: [] })
    if (path.endsWith('/watchlist/lists')) return jsonRoute(route, { items: [{ id: 1, name: '默认关注', count: 18, is_default: true }], total: 1 })
    if (path.endsWith('/watchlist')) return jsonRoute(route, { items: [], total: 0, lists: [] })
    if (path.endsWith('/scouting/roles')) return jsonRoute(route, { items: [] })
    if (path.endsWith('/transfer-director/overview')) {
      return jsonRoute(route, {
        save_id: 1,
        user_club_id: 3,
        player_count: 2140,
        players_with_wage: 1980,
        players_with_contract: 2100,
        unknown_contract_fields: 40,
        transfer_count: 428,
        recent_transfers_30d: 22,
        loan_count: 36,
        clause_count: 58,
        identity_conflicts: 1,
        last_sync_at: '2026-12-04T01:20:00Z',
        offers: 3,
        negotiations: {},
        negotiations_total: 0,
        capabilities: {
          auto_transfer_history: true,
          auto_contract: true,
          auto_loan_terms: true,
          auto_budget: true,
        },
        message: '',
      })
    }
    if (path.endsWith('/transfer-director/opportunities/summary')) {
      return jsonRoute(route, {
        save_id: 1,
        scan_version: 'opportunity-2',
        last_scan_at: '2026-12-04T01:20:00Z',
        counts: { listed: 2, loan_listed: 1, release_listed: 0, contract_expiring: 1, ai_inferred: 0, new_24h: 3 },
        groups: {},
        group_labels: {},
        top_recommendations: [],
        total: 4,
        generated_at: '2026-12-04T01:20:00Z',
      })
    }
    if (path.includes('/transfer-director/opportunities') && path !== '/api/v1/transfer-director/opportunities/summary') {
      return jsonRoute(route, {
        items: [
          {
            opportunity_id: 1,
            instance_id: 55,
            player_name: '拉斐尔·索萨',
            club_id: 9,
            club_name: '海岸联',
            position: 'ST',
            age: 24,
            market_value: 9_000_000,
            wage: null,
            contract_end: '2027-06-30',
            contract_remaining_months: 7,
            contract_bucket: '6m',
            listed: false,
            loan_listed: false,
            set_for_release: false,
            opportunity_type: 'contract_expiring',
            verified_status: 'inferred',
            confidence: 0.6,
            source: 'rule_scan',
            is_primary: true,
            scores: { ability: 70, squad_fit: 82, opportunity: 76, financial: null, overall: 77, confidence: 0.6 },
            recommendation_group: 'attack',
            detail: {},
            types: ['contract_expiring'],
            first_seen_at: '2026-12-03T00:00:00Z',
            last_seen_at: '2026-12-04T00:00:00Z',
          },
        ],
        total: 1,
      })
    }
    if (path.endsWith('/transfer-director/learning-status')) {
      return jsonRoute(route, {
        save_id: 1,
        available: true,
        data_version: 'learning-1',
        totals: { cases: 58, completed_transfers: 42, negotiation_cases: 16, demo_cases: 0 },
        by_type: { permanent: 30, loan: 12 },
        confidence: 'medium',
        patterns: [],
        message: null,
      })
    }
    if (path.endsWith('/transfer-learning/status')) {
      return jsonRoute(route, {
        save_id: 1,
        status: 'active',
        status_label: '运行中',
        enabled: true,
        paused: false,
        save_name: '北桥联 · 2026/27',
        last_monitor_at: '2026-12-04T01:20:00Z',
        last_event_at: '2026-12-04T01:10:00Z',
        last_learning_at: '2026-12-04T01:15:00Z',
        counts: { events_observed: 120, events_confirmed: 86, confirmed_transfers: 42, global_clubs: 18, focus_clubs: 6 },
        latest_error: null,
        coverage: { transfer_history_available: true, native_reader_transfers: false, offers_available: true, note: '需手动导入' },
        engine_version: 'online-1',
      })
    }
    if (path.endsWith('/transfer-learning/focus-clubs')) return jsonRoute(route, { items: [], total: 0 })
    if (path.endsWith('/transfer-learning/activity')) return jsonRoute(route, { items: [], total: 0 })
    if (path.endsWith('/transfer-director/alerts')) return jsonRoute(route, { items: [], total: 0 })
    if (path.endsWith('/transfer-director/scans')) return jsonRoute(route, { items: [], total: 0 })
    if (path.endsWith('/transfer-director/club-links/health')) return jsonRoute(route, { status: 'ok', issues: [], checked_at: null })
    if (path.endsWith('/agent/director/brief')) return jsonRoute(route, { sections: [], generated_at: null, message: '' })

    if (path.endsWith('/agent/director/context')) return jsonRoute(route, { save: { id: 1, name: save.name }, club: squad.club, data_updated_at: '2026-12-04T01:20:00Z', data_completeness: 0.9, coverage: {}, counts: { players: 2140, snapshots: 186, transfers: 428, statistics: 0, watchlist: 18 }, data_gaps: [], generated_at: '2026-12-04T01:20:00Z' })
    if (path.endsWith('/agent/tasks') && method === 'GET') return jsonRoute(route, { items: [], total: 0 })
    if (path.endsWith('/currency/config')) return jsonRoute(route, {})
    return jsonRoute(route, {})
  })
}

const pages = [
  ['overview', '/'],
  ['players', '/players'],
  ['player-detail', '/players/12'],
  ['compare', '/compare'],
  ['watchlist', '/watchlist'],
  ['squad', '/squad'],
  ['development', '/development'],
  ['performance', '/performance'],
  ['recruitment', '/recruitment'],
  ['scouting', '/scouting'],
  ['transfers', '/transfers'],
  ['transfer-director', '/transfer-director'],
  ['director', '/director'],
  ['agent', '/agent'],
  ['data', '/data'],
  ['save-identity', '/save-identity'],
  ['identity', '/identity'],
  ['identity-center', '/identity-center'],
  ['unresolved', '/unresolved'],
  ['governance', '/governance'],
  ['settings', '/settings'],
]

const viewports = [
  ['1280x800', 1280, 800],
  ['1366x768', 1366, 768],
  ['1440x900', 1440, 900],
  ['1920x1080', 1920, 1080],
]

const browser = await chromium.launch()

for (const [sizeLabel, width, height] of viewports) {
  const context = await browser.newContext({ viewport: { width, height }, locale: 'zh-CN', deviceScaleFactor: 1 })
  const page = await context.newPage()
  await mock(page)

  for (const [name, path] of pages) {
    await page.goto(`${BASE}${path}`, { waitUntil: 'domcontentloaded' })
    await page.waitForTimeout(name === 'transfer-director' ? 5200 : 2200)
    await page.screenshot({ path: `${OUT}/${name}-${sizeLabel}.png`, fullPage: false })
    console.log(`captured ${name} @ ${sizeLabel} ← ${path}`)
  }

  await context.close()
}

// ---------- 状态截图（空 / 加载 / 错误），使用 1440×900 ----------
const stateContext = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'zh-CN' })
const statePage = await stateContext.newPage()
await mock(statePage)

// 空状态：当前存档没有任何球员与交易。
await statePage.route('**/api/v1/**', async (route) => {
  const path = new URL(route.request().url()).pathname
  if (path.endsWith('/analytics/overview')) {
    return route.fulfill({
      json: { ...overview, players: 0, snapshots: 0, transfers: 0, clubs: 0, trend: [], coverage: {}, last_import: null, alerts: 0, watchlist: 0 },
    })
  }
  if (path.endsWith('/squad/overview')) {
    return route.fulfill({
      json: {
        ...squad,
        club: null,
        squad_size: 0,
        score: null,
        components: [],
        depth: [],
        weakness: [],
        succession: [],
        contracts: { buckets: {}, at_risk_count: 0, at_risk_names: [], missing: [] },
      },
    })
  }
  if (path.endsWith('/players')) return route.fulfill({ json: { items: [], total: 0, coverage: {} } })
  if (path.endsWith('/imports')) return route.fulfill({ json: { items: [], total: 0, limit: 5, offset: 0 } })
  if (path.endsWith('/transfers')) return route.fulfill({ json: { items: [], total: 0, coverage: {} } })
  return route.fallback()
})
await statePage.goto(`${BASE}/`, { waitUntil: 'domcontentloaded' })
await statePage.waitForTimeout(2400)
await statePage.screenshot({ path: `${OUT}/state-overview-empty-1440x900.png`, fullPage: false })
console.log('captured state-overview-empty')

await statePage.unrouteAll()

// 加载状态：延迟接口响应，保留骨架屏。
await statePage.route('**/api/v1/**', async (route) => {
  await new Promise((resolveDelay) => setTimeout(resolveDelay, 3500))
  return route.fallback()
})
await statePage.goto(`${BASE}/transfers`, { waitUntil: 'domcontentloaded' })
await statePage.waitForTimeout(600)
await statePage.screenshot({ path: `${OUT}/state-transfers-loading-1440x900.png`, fullPage: false })
console.log('captured state-transfers-loading')

await statePage.unrouteAll()

// 错误状态：接口不可用。
await statePage.route('**/api/v1/**', (route) => route.abort())
await statePage.goto(`${BASE}/`, { waitUntil: 'domcontentloaded' })
await statePage.waitForTimeout(1800)
await statePage.screenshot({ path: `${OUT}/state-overview-error-1440x900.png`, fullPage: false })
console.log('captured state-overview-error')

await stateContext.close()
await browser.close()
console.log(`done → ${OUT}`)
