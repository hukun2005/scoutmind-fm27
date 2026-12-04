/**
 * 路由表（UIUX 2.0）：每条路由归属八大中心之一，`meta.center` 与
 * `config/navigation.ts` 的 CenterKey 对应，驱动侧栏高亮与顶栏页签。
 *
 * 旧路径全部保留为正式入口；额外提供常用别名重定向，保证历史链接不失效。
 */

import { createRouter, createWebHistory } from 'vue-router'
import type { RouteRecordRaw } from 'vue-router'
import type { CenterKey } from '../config/navigation'

/** 页面元信息：标题用于 document.title，center 用于导航归属。 */
interface PageMeta {
  title: string
  center: CenterKey
}

const routes: RouteRecordRaw[] = [
  {
    path: '/',
    name: 'overview',
    component: () => import('../views/DashboardView.vue'),
    meta: { title: '首页', center: 'overview' } satisfies PageMeta,
  },
  {
    path: '/players',
    name: 'players',
    component: () => import('../views/PlayersView.vue'),
    meta: { title: '球员探索', center: 'players' } satisfies PageMeta,
  },
  {
    path: '/players/:id',
    name: 'player-detail',
    component: () => import('../views/PlayerDetailView.vue'),
    meta: { title: '球员详情', center: 'players' } satisfies PageMeta,
  },
  {
    path: '/compare',
    name: 'compare',
    component: () => import('../views/CompareView.vue'),
    meta: { title: '球员对比', center: 'players' } satisfies PageMeta,
  },
  {
    path: '/watchlist',
    name: 'watchlist',
    component: () => import('../views/WatchlistView.vue'),
    meta: { title: '关注名单', center: 'players' } satisfies PageMeta,
  },
  {
    path: '/squad',
    name: 'squad',
    component: () => import('../views/SquadView.vue'),
    meta: { title: '阵容分析', center: 'squad' } satisfies PageMeta,
  },
  {
    path: '/development',
    name: 'development',
    component: () => import('../views/DevelopmentView.vue'),
    meta: { title: '球员发展', center: 'squad' } satisfies PageMeta,
  },
  {
    path: '/performance',
    name: 'performance',
    component: () => import('../views/PerformanceView.vue'),
    meta: { title: '表现分析', center: 'squad' } satisfies PageMeta,
  },
  {
    path: '/recruitment',
    name: 'recruitment',
    component: () => import('../views/RecruitmentView.vue'),
    meta: { title: '引援机会', center: 'scouting' } satisfies PageMeta,
  },
  {
    path: '/scouting',
    name: 'scouting',
    component: () => import('../views/ScoutingView.vue'),
    meta: { title: '角色球探', center: 'scouting' } satisfies PageMeta,
  },
  {
    path: '/transfers',
    name: 'transfers',
    component: () => import('../views/TransfersView.vue'),
    meta: { title: '转会情报', center: 'transfers' } satisfies PageMeta,
  },
  {
    path: '/transfer-director',
    name: 'transfer-director',
    component: () => import('../views/TransferDirectorView.vue'),
    meta: { title: 'AI 转会总监', center: 'ai' } satisfies PageMeta,
  },
  {
    path: '/director',
    name: 'director',
    component: () => import('../views/DirectorView.vue'),
    meta: { title: 'AI 足球总监', center: 'ai' } satisfies PageMeta,
  },
  {
    path: '/agent',
    name: 'agent',
    component: () => import('../views/AgentView.vue'),
    meta: { title: 'AI 球探助手', center: 'ai' } satisfies PageMeta,
  },
  {
    path: '/data',
    name: 'data',
    component: () => import('../views/DataView.vue'),
    meta: { title: '游戏数据', center: 'data' } satisfies PageMeta,
  },
  {
    path: '/save-identity',
    name: 'save-identity',
    component: () => import('../views/SaveIdentityView.vue'),
    meta: { title: '存档管理', center: 'data' } satisfies PageMeta,
  },
  {
    path: '/identity',
    name: 'identity',
    component: () => import('../views/IdentityResolutionView.vue'),
    meta: { title: '身份复核', center: 'data' } satisfies PageMeta,
  },
  {
    path: '/identity-center',
    name: 'identity-center',
    component: () => import('../views/PlayerIdentityCenterView.vue'),
    meta: { title: '身份中心', center: 'data' } satisfies PageMeta,
  },
  {
    path: '/unresolved',
    name: 'unresolved',
    component: () => import('../views/UnresolvedPlayerView.vue'),
    meta: { title: '待确认球员', center: 'data' } satisfies PageMeta,
  },
  {
    path: '/governance',
    name: 'governance',
    component: () => import('../views/GovernanceView.vue'),
    meta: { title: '数据治理', center: 'data' } satisfies PageMeta,
  },
  {
    path: '/settings',
    name: 'settings',
    component: () => import('../views/SettingsView.vue'),
    meta: { title: '系统设置', center: 'settings' } satisfies PageMeta,
  },

  /* ---------- 历史链接兼容：旧入口名重定向到新中心 ---------- */
  { path: '/overview', redirect: '/' },
  { path: '/player-center', redirect: '/players' },
  { path: '/player', redirect: '/players' },
  { path: '/shortlist', redirect: '/watchlist' },
  { path: '/squad-analysis', redirect: '/squad' },
  { path: '/squad-development', redirect: '/squad' },
  { path: '/player-development', redirect: '/development' },
  { path: '/performance-analysis', redirect: '/performance' },
  { path: '/scout', redirect: '/recruitment' },
  { path: '/scout-role', redirect: '/scouting' },
  { path: '/transfer-intel', redirect: '/transfers' },
  { path: '/transfer-intelligence', redirect: '/transfers' },
  { path: '/ai-director', redirect: '/transfer-director' },
  { path: '/ai-scout', redirect: '/agent' },
  { path: '/data-center', redirect: '/data' },
  { path: '/saves', redirect: '/save-identity' },
  { path: '/system', redirect: '/settings' },

  { path: '/:pathMatch(.*)*', redirect: '/' },
]

/** Application router (HTML5 history; the dev server rewrites unknown paths). */
export const router = createRouter({
  history: createWebHistory(),
  routes,
  scrollBehavior: () => ({ top: 0 }),
})

router.afterEach((to) => {
  const title = typeof to.meta.title === 'string' ? to.meta.title : ''
  document.title = title ? `${title} · ScoutMind` : 'ScoutMind 工作台'
})
