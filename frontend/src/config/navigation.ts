/**
 * 产品信息架构（V6.0.1 最终导航）：八大一级中心 + 中心内二级页面。
 *
 * 这里是导航、顶部页签与路由 meta 的唯一事实来源：
 * - 左侧只渲染 CENTERS 的八个一级入口，点击进入该中心第一个正式页面；
 * - 顶栏下方的紧凑页签由当前路由所属中心推导，展示该中心全部二级页面；
 * - 高级诊断是数据中心的二级页面，保留直达路径，不再占用左侧独立分组；
 * - 新增页面只需在对应中心补一条链接，并在 router 中登记同名路由。
 */

export type CenterKey = 'overview' | 'players' | 'squad' | 'scouting' | 'transfers' | 'ai' | 'data' | 'settings'

export type NavIcon =
  | 'overview'
  | 'players'
  | 'watchlist'
  | 'scouting'
  | 'squad'
  | 'development'
  | 'performance'
  | 'transfers'
  | 'agent'
  | 'data'
  | 'settings'
  | 'alert'
  | 'sparkle'
  | 'compare'

export interface NavLink {
  /** 路由名，同时作为页签的唯一键。 */
  key: string
  /** 面向用户的中文名称。 */
  label: string
  /** 目标路径。 */
  to: string
  /** 页面一句话职责，用于 hover 提示与无障碍描述。 */
  hint: string
  icon: NavIcon
}

export interface NavCenter {
  key: CenterKey
  /** 两位序号，用于一级入口的顺序标识。 */
  index: string
  label: string
  /** 中心的一句话定位。 */
  hint: string
  icon: NavIcon
  /** 中心内二级页面；第一项即该中心的默认落地页。 */
  links: NavLink[]
}

/** 高级诊断：面向排查与人工确认，作为数据中心的二级页面保留直达路径。 */
export const ADVANCED_LINKS: NavLink[] = [
  { key: 'identity', label: '身份复核', to: '/identity', hint: '球员身份冲突确认', icon: 'players' },
  { key: 'identity-center', label: '身份中心', to: '/identity-center', hint: '身份证据与闸门', icon: 'players' },
  { key: 'unresolved', label: '待确认球员', to: '/unresolved', hint: '需要人工确认的身份', icon: 'alert' },
  { key: 'governance', label: '数据治理', to: '/governance', hint: '冲突队列与审核记录', icon: 'data' },
]

export const CENTERS: NavCenter[] = [
  {
    key: 'overview',
    index: '01',
    label: '总览',
    hint: '球队现状、风险与下一步',
    icon: 'overview',
    links: [{ key: 'overview', label: '首页', to: '/', hint: '球队概况、AI 总监建议与近期动态', icon: 'overview' }],
  },
  {
    key: 'players',
    index: '02',
    label: '球员中心',
    hint: '搜索、档案、关注与对比',
    icon: 'players',
    links: [
      { key: 'players', label: '球员探索', to: '/players', hint: '搜索、筛选并查看球员档案', icon: 'players' },
      { key: 'watchlist', label: '关注名单', to: '/watchlist', hint: '跟踪目标与规则提醒', icon: 'watchlist' },
      { key: 'compare', label: '球员对比', to: '/compare', hint: '2–4 名球员横向比较', icon: 'compare' },
    ],
  },
  {
    key: 'squad',
    index: '03',
    label: '阵容与发展',
    hint: '阵容结构、成长与表现',
    icon: 'squad',
    links: [
      { key: 'squad', label: '阵容分析', to: '/squad', hint: '强项、短板与补强优先级', icon: 'squad' },
      { key: 'development', label: '球员发展', to: '/development', hint: '成长曲线与潜力区间', icon: 'development' },
      { key: 'performance', label: '表现分析', to: '/performance', hint: '分位置产出与效率', icon: 'performance' },
    ],
  },
  {
    key: 'scouting',
    index: '04',
    label: '球探与引援',
    hint: '机会、角色匹配与候选',
    icon: 'scouting',
    links: [
      { key: 'recruitment', label: '引援机会', to: '/recruitment', hint: '推荐目标、理由与优先级', icon: 'scouting' },
      { key: 'scouting', label: '角色球探', to: '/scouting', hint: '按战术角色筛选球员', icon: 'scouting' },
    ],
  },
  {
    key: 'transfers',
    index: '05',
    label: '转会情报',
    hint: '成交、条款与俱乐部画像',
    icon: 'transfers',
    links: [
      { key: 'transfers', label: '转会情报', to: '/transfers', hint: '成交样本、费用结构与俱乐部画像', icon: 'transfers' },
    ],
  },
  {
    key: 'ai',
    index: '06',
    label: 'AI 转会总监',
    hint: '买入、卖出与报价策略',
    icon: 'sparkle',
    links: [
      {
        key: 'transfer-director',
        label: 'AI 转会总监',
        to: '/transfer-director',
        hint: '合同、报价与谈判记录',
        icon: 'sparkle',
      },
      { key: 'director', label: 'AI 足球总监', to: '/director', hint: '阵容、引援与培养的一体化建议', icon: 'agent' },
      { key: 'agent', label: 'AI 球探助手', to: '/agent', hint: '自然语言提问与证据回答', icon: 'agent' },
    ],
  },
  {
    key: 'data',
    index: '07',
    label: '数据中心',
    hint: '连接、存档与数据质量',
    icon: 'data',
    links: [
      { key: 'data', label: '游戏数据', to: '/data', hint: '同步状态、覆盖范围与修复', icon: 'data' },
      { key: 'save-identity', label: '存档管理', to: '/save-identity', hint: '存档识别、切换与采集状态', icon: 'data' },
      ...ADVANCED_LINKS,
    ],
  },
  {
    key: 'settings',
    index: '08',
    label: '系统设置',
    hint: '货币、通知、界面与诊断',
    icon: 'settings',
    links: [{ key: 'settings', label: '系统设置', to: '/settings', hint: '货币显示、自动同步与界面偏好', icon: 'settings' }],
  },
]

/** 球员详情归入球员中心，避免详情页脱离上下文。 */
const ROUTE_CENTER_OVERRIDES: Record<string, CenterKey> = {
  'player-detail': 'players',
}

/** 路由名 → 所属中心。 */
export function centerOfRoute(routeName: string | undefined | null): NavCenter | null {
  if (!routeName) return null
  const overridden = ROUTE_CENTER_OVERRIDES[routeName]
  const direct = CENTERS.find((center) => center.links.some((link) => link.key === routeName))
  if (direct) return direct
  if (overridden) return CENTERS.find((center) => center.key === overridden) ?? null
  return null
}

/** 路由名 → 中心内的二级页签（详情页高亮其父级列表页）。 */
export function tabOfRoute(routeName: string | undefined | null): NavLink | null {
  if (!routeName) return null
  const center = centerOfRoute(routeName)
  if (!center) return null
  const direct = center.links.find((link) => link.key === routeName)
  if (direct) return direct
  const overridden = ROUTE_CENTER_OVERRIDES[routeName]
  return overridden ? center.links[0] ?? null : null
}

/** 单个可导航条目（侧栏链接 + 面包屑共用）。 */
export interface NavEntry {
  center: NavCenter
  link: NavLink
}

/** 路径 → 导航条目；找不到时返回 null。 */
export function entryOfRoute(routeName: string | undefined | null): NavEntry | null {
  const center = centerOfRoute(routeName)
  const link = tabOfRoute(routeName)
  return center && link ? { center, link } : null
}
