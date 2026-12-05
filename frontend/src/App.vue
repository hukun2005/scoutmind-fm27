/**
 * 应用外壳（UIUX 2.0）：深色主导航 + 白色顶栏 + 中心页签 + 内容区。
 *
 * 导航按八大中心组织（总览 / 球员中心 / 阵容与发展 / 球探与引援 / 转会情报 /
 * AI 转会总监 / 数据中心 / 设置）。身份、治理等技术页面收进默认折叠的「高级诊断」。
 * 窄屏折叠为图标轨，移动端变为抽屉；全部入口保留键盘可达性。
 */

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import AppIcon from './components/AppIcon.vue'
import AppLogo from './components/AppLogo.vue'
import IconButton from './components/IconButton.vue'
import DemoBanner from './components/DemoBanner.vue'
import GlobalSearch from './components/GlobalSearch.vue'
import OnboardingPanel from './components/OnboardingPanel.vue'
import { useOnboardingStore } from './stores/onboarding'
import { useSessionStore } from './stores/session'
import { formatInt } from './utils/format'
import {
  ADVANCED_LINKS,
  ADVANCED_ROUTE_KEYS,
  CENTERS,
  centerOfRoute,
  tabOfRoute,
  type CenterKey,
  type NavLink,
} from './config/navigation'
import {
  CURRENCY_CODES,
  CURRENCY_LABELS,
  CURRENCY_SYMBOLS,
  currencyRevision,
  getCurrencySettings,
  hydrateCurrencyFromBackend,
  setDisplayCurrency,
  type CurrencyCode,
} from './utils/currency'

const COLLAPSE_KEY = 'scoutmind.navCollapsed'

function readCollapsed(): boolean {
  try {
    return window.localStorage.getItem(COLLAPSE_KEY) === '1'
  } catch {
    return false
  }
}

const session = useSessionStore()
const onboarding = useOnboardingStore()
const route = useRoute()
const router = useRouter()

/** 全局显示币种：只需在顶栏设置一次，所有页面金额自动同步。 */
const displayCurrency = computed(() => {
  void currencyRevision.value
  return getCurrencySettings().code
})
const currencyOptions = CURRENCY_CODES.map((code) => ({
  code,
  label: `${code} ${CURRENCY_SYMBOLS[code]} — ${CURRENCY_LABELS[code]}`,
}))

function onCurrencyChange(code: CurrencyCode): void {
  if (setDisplayCurrency(code)) {
    ElMessage.success(`显示币种已切换为 ${code}；原始金额保持不变`)
  }
}

const navOpen = ref(false)
const collapsed = ref(readCollapsed())
const advancedOpen = ref(false)

/** 被手动收起的中心（默认全部展开，点击中心标题可收起）。 */
const collapsedCenters = ref<Set<CenterKey>>(new Set())

function isCenterOpen(key: CenterKey): boolean {
  return !collapsedCenters.value.has(key)
}

/** 切换某个中心的展开状态；集合整体替换以触发响应式更新。 */
function toggleCenter(key: CenterKey): void {
  const next = new Set(collapsedCenters.value)
  if (next.has(key)) next.delete(key)
  else next.add(key)
  collapsedCenters.value = next
}

/** 路由变化时确保当前中心处于展开状态，避免选中项被折叠隐藏。 */
function ensureCenterOpen(key: CenterKey | undefined): void {
  if (!key || !collapsedCenters.value.has(key)) return
  const next = new Set(collapsedCenters.value)
  next.delete(key)
  collapsedCenters.value = next
}

/** 当前路由名。 */
const routeName = computed(() => (typeof route.name === 'string' ? route.name : ''))

/** 当前路由所属中心与一级页签。 */
const activeCenter = computed(() => centerOfRoute(routeName.value))
const activeTab = computed(() => tabOfRoute(routeName.value))
const isAdvancedRoute = computed(() => ADVANCED_ROUTE_KEYS.has(routeName.value))

/** 当前中心名称：高级诊断页面统一显示为「高级诊断」。 */
const centerLabel = computed(() => (isAdvancedRoute.value ? '高级诊断' : activeCenter.value?.label ?? '工作台'))

/** 顶栏下方的页签：当前中心的全部一级页面。 */
const centerTabs = computed<NavLink[]>(() => activeCenter.value?.links ?? [])

/** 侧栏是否处于折叠轨模式。 */
function toggleCollapsed(): void {
  collapsed.value = !collapsed.value
  try {
    window.localStorage.setItem(COLLAPSE_KEY, collapsed.value ? '1' : '0')
  } catch {
    // 持久化失败时仅影响下次打开。
  }
}

/** 存档选择器。 */
const saveModel = computed<number | null>({
  get: () => session.activeSaveId,
  set: (value) => {
    session.selectSave(value)
  },
})

/** 当前存档的规模摘要。 */
const totalRecords = computed(() => session.dataSources.reduce((sum, entry) => sum + entry.records, 0))

/** 数据来源状态：演示 / 真实扫描 / 未导入（侧栏与顶栏共用真实状态）。 */

/** 当前存档最近一次导入时间（本地时间，月-日 时:分）。 */
const lastSyncLabel = computed(() => {
  const latest = session.activeSave?.last_import_at
  if (!latest) return '无导入记录'
  const parsed = new Date(latest)
  if (Number.isNaN(parsed.getTime())) return '无导入记录'
  return parsed.toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
})

/**
 * 顶栏同步状态：只反映真实数据状态，不制造虚假的「已同步」。
 * 演示数据优先提示，其次是有真实扫描/导入记录，最后才是尚未同步。
 */
const syncState = computed<{ text: string; tone: 'ok' | 'warn' | 'idle' }>(() => {
  if (session.demoMode) return { text: '演示数据', tone: 'warn' }
  if (session.hasRealScanData) return { text: '数据已同步', tone: 'ok' }
  return { text: '尚未同步', tone: 'idle' }
})

/** 分析员入口的缩写（本地界面标识，不代表远端账号）。 */
const analystInitials = 'SD'

/** 刷新元信息并让所有视图重新拉取。 */
async function refreshSession(): Promise<void> {
  await session.load()
  if (session.error) {
    ElMessage.error(`元信息刷新失败：${session.error.message}`)
    return
  }
  ElMessage.success('元信息已刷新')
}

/** 移动端抽屉开关。 */
function toggleNav(): void {
  navOpen.value = !navOpen.value
}

/** 用户菜单里的设置入口。 */
function goSettings(): void {
  void router.push('/settings')
}

/** Escape 关闭抽屉（键盘用户不必依赖遮罩）。 */
function onKeydown(event: KeyboardEvent): void {
  if (event.key === 'Escape' && navOpen.value) navOpen.value = false
}

// 路由变化后关闭移动抽屉，避免遮挡新页面；进入高级诊断页面时自动展开分组。
watch(
  () => route.fullPath,
  () => {
    navOpen.value = false
    if (isAdvancedRoute.value) advancedOpen.value = true
    ensureCenterOpen(activeCenter.value?.key)
  },
)

onMounted(() => {
  void session.load()
  void onboarding.maybeOpen()
  void hydrateCurrencyFromBackend()
  if (isAdvancedRoute.value) advancedOpen.value = true
  ensureCenterOpen(activeCenter.value?.key)
  window.addEventListener('keydown', onKeydown)
})

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown)
})
</script>

<template>
  <div class="shell" :class="{ 'shell--rail': collapsed }">
    <a class="skip-link" href="#main-content">跳到主内容</a>

    <div v-if="navOpen" class="scrim" aria-hidden="true" @click="navOpen = false" />

    <aside class="sidebar" :class="{ 'sidebar--open': navOpen }" aria-label="主导航栏">
      <div class="brand">
        <span class="brand__mark" aria-hidden="true">
          <AppLogo variant="app" :size="30" decorative />
        </span>
        <span class="brand__text">
          <span class="brand__name">SCOUTMIND</span>
          <span class="brand__sub">FM27 足球情报</span>
        </span>
      </div>

      <nav class="nav" aria-label="主导航">
        <div v-for="center in CENTERS" :key="center.key" class="nav-center">
          <button
            type="button"
            class="nav-center__label"
            :aria-expanded="isCenterOpen(center.key)"
            :aria-controls="`nav-center-items-${center.key}`"
            :title="`${center.hint}（点击${isCenterOpen(center.key) ? '收起' : '展开'}）`"
            @click="toggleCenter(center.key)"
          >
            <span class="nav-center__index">{{ center.index }}</span>
            <span class="nav-center__name">{{ center.label }}</span>
            <AppIcon
              class="nav-center__chevron"
              :class="{ 'nav-center__chevron--closed': !isCenterOpen(center.key) }"
              name="chevron-down"
              :size="11"
            />
          </button>
          <div
            :id="`nav-center-items-${center.key}`"
            v-show="isCenterOpen(center.key)"
            class="nav-center__items"
          >
          <router-link
              v-for="link in center.links"
              :key="link.key"
              :to="link.to"
              class="nav__item"
              :class="{ 'nav__item--active': activeTab?.key === link.key }"
              :aria-current="activeTab?.key === link.key ? 'page' : undefined"
              :title="link.hint"
            >
              <span class="nav__icon"><AppIcon :name="link.icon" :size="16" /></span>
              <span class="nav__label">{{ link.label }}</span>
            </router-link>

            <!-- 高级诊断挂在数据中心之下，默认折叠。 -->
            <div v-if="center.key === 'data'" class="nav-advanced">
              <button
                type="button"
                class="nav-advanced__toggle"
                :class="{ 'nav-advanced__toggle--active': isAdvancedRoute }"
                :aria-expanded="advancedOpen"
                @click="advancedOpen = !advancedOpen"
              >
                <span class="nav__icon"><AppIcon name="alert" :size="16" /></span>
                <span class="nav__label">高级诊断</span>
                <AppIcon
                  class="nav-advanced__chevron"
                  name="chevron-down"
                  :size="13"
                  :class="{ 'nav-advanced__chevron--open': advancedOpen }"
                />
              </button>
              <template v-if="advancedOpen">
                <router-link
                  v-for="link in ADVANCED_LINKS"
                  :key="link.key"
                  :to="link.to"
                  class="nav__item nav__item--sub"
                  :class="{ 'nav__item--active': routeName === link.key }"
                  :aria-current="routeName === link.key ? 'page' : undefined"
                  :title="link.hint"
                >
                  <span class="nav__icon"><AppIcon :name="link.icon" :size="15" /></span>
                  <span class="nav__label">{{ link.label }}</span>
                </router-link>
              </template>
            </div>
          </div>
        </div>
      </nav>

      <div class="sidebar__foot">
        <div class="sidebar__status">
          <span
            class="sidebar__dot"
            :class="{ 'sidebar__dot--demo': session.demoMode, 'sidebar__dot--idle': !session.demoMode && !session.hasRealScanData }"
            aria-hidden="true"
          />
          <span class="sidebar__status-text">{{ syncState.text }}</span>
        </div>
        <div class="sidebar__meta">最近同步 · {{ lastSyncLabel }}</div>
      </div>

      <div class="sidebar__save">
        <span class="sidebar__save-label">当前存档</span>
        <span class="sidebar__save-name">{{ session.activeSave?.name ?? '无存档' }}</span>
        <span class="sidebar__meta">记录 {{ formatInt(totalRecords) }} · v{{ session.version }} · AI {{ session.agentLlm ? '已连接' : '本地规则' }}</span>
      </div>

      <div class="sidebar__actions">
        <button
          type="button"
          class="rail-btn"
          :aria-label="collapsed ? '展开侧栏' : '收起侧栏'"
          :title="collapsed ? '展开侧栏' : '收起侧栏'"
          @click="toggleCollapsed"
        >
          <AppIcon :name="collapsed ? 'chevron-right' : 'chevron-left'" :size="15" />
          <span v-if="!collapsed" class="rail-btn__text">收起侧栏</span>
        </button>
      </div>
    </aside>

    <div class="main">
      <header class="topbar">
        <div class="topbar__left">
          <IconButton
            class="icon-btn topbar__menu"
            :label="navOpen ? '关闭导航' : '打开导航'"
            :aria-expanded="navOpen"
            aria-controls="primary-sidebar"
            @click="toggleNav"
          >
            <AppIcon :name="navOpen ? 'close' : 'menu'" :size="16" />
          </IconButton>
          <GlobalSearch />
        </div>

        <div class="topbar__right">
          <span class="sync-chip" :class="`sync-chip--${syncState.tone}`" :title="`最近导入：${lastSyncLabel}`">
            <AppIcon :name="syncState.tone === 'ok' ? 'check' : 'alert'" :size="15" class="sync-chip__icon" />
            <span class="sync-chip__body">
              <span class="sync-chip__state">{{ syncState.text }}</span>
              <span class="sync-chip__time">{{ lastSyncLabel }}</span>
            </span>
          </span>

          <el-select
            :model-value="displayCurrency"
            class="topbar__currency"
            size="small"
            aria-label="全局显示币种"
            data-testid="global-currency-select"
            @update:model-value="onCurrencyChange"
          >
            <el-option
              v-for="option in currencyOptions"
              :key="option.code"
              :label="option.label"
              :value="option.code"
            />
          </el-select>

          <el-select
            v-model="saveModel"
            class="topbar__save"
            size="small"
            placeholder="无存档"
            :disabled="session.saves.length === 0"
            aria-label="选择存档"
          >
            <el-option v-for="save in session.saves" :key="save.id" :label="save.name" :value="save.id" />
          </el-select>

          <IconButton class="icon-btn" to="/watchlist" label="通知与关注">
            <AppIcon name="bell" :size="16" />
          </IconButton>

          <el-dropdown trigger="click" placement="bottom-end">
            <button type="button" class="avatar" aria-label="用户菜单" title="用户菜单">
              {{ analystInitials }}
            </button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item @click="refreshSession">刷新元信息</el-dropdown-item>
                <el-dropdown-item @click="goSettings">系统设置</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </header>

      <!-- 中心页签：同一中心内的一级页面；AI 转会总监自带工作区页签，避免双行页签。 -->
      <div
        v-if="centerTabs.length > 1 && routeName !== 'transfer-director'"
        class="center-tabs"
        role="tablist"
        :aria-label="`${centerLabel}页签`"
      >
        <router-link
          v-for="tab in centerTabs"
          :key="tab.key"
          :to="tab.to"
          role="tab"
          class="center-tab"
          :class="{ 'center-tab--active': activeTab?.key === tab.key }"
          :aria-selected="activeTab?.key === tab.key"
        >
          {{ tab.label }}
        </router-link>
      </div>

      <main id="main-content" class="content">
        <div class="content__inner">
          <el-alert
            v-if="session.authRequired"
            class="shell__alert"
            type="error"
            show-icon
            :closable="false"
            title="后端要求 API 令牌"
          >
            <p class="shell__alert-text">请求返回 401。请在「系统设置 → 开发者选项」中填入访问令牌后重试。</p>
          </el-alert>

          <el-alert
            v-if="session.error && !session.meta"
            class="shell__alert"
            type="error"
            show-icon
            :closable="false"
            :title="session.error.isNetworkError ? '无法连接后端' : '元信息加载失败'"
          >
            <p class="shell__alert-text">{{ session.error.message }}</p>
            <el-button size="small" @click="refreshSession">重试</el-button>
          </el-alert>

          <DemoBanner />

          <router-view v-slot="{ Component }">
            <transition name="page" mode="out-in">
              <component :is="Component" />
            </transition>
          </router-view>
        </div>
      </main>
    </div>

    <OnboardingPanel />
  </div>
</template>

<style scoped>
.shell {
  display: grid;
  grid-template-columns: var(--sm-sidebar-width) minmax(0, 1fr);
  height: 100vh;
  overflow: hidden;
}

.skip-link {
  position: absolute;
  top: -48px;
  left: var(--sm-space-4);
  z-index: 100;
  padding: var(--sm-space-2) var(--sm-space-3);
  border-radius: var(--sm-radius-sm);
  background: var(--sm-accent-blue);
  color: #ffffff;
  font-size: var(--sm-fs-xs);
  font-weight: var(--sm-fw-semibold);
  transition: top var(--sm-dur-1) var(--sm-ease-out);
}

.skip-link:focus {
  top: var(--sm-space-3);
  text-decoration: none;
}

/* ---------- 深色侧栏 ---------- */

.sidebar {
  position: relative;
  display: flex;
  flex-direction: column;
  min-height: 0;
  padding: var(--sm-space-4) 10px var(--sm-space-3);
  background: var(--sm-nav-bg);
  border-right: 1px solid var(--sm-nav-border);
  color: var(--sm-nav-text);
}

.brand {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: var(--sm-space-1) var(--sm-space-2) var(--sm-space-3);
}

.brand__mark {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  flex: 0 0 auto;
}

.brand__text {
  display: flex;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
}

.brand__name {
  color: #ffffff;
  font-size: var(--sm-fs-sm);
  font-weight: 700;
  letter-spacing: 0.16em;
}

.brand__sub {
  color: var(--sm-nav-muted);
  font-size: 10px;
  letter-spacing: 0.06em;
}

.nav {
  display: flex;
  flex-direction: column;
  gap: 4px;
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  padding-right: 2px;
  scrollbar-color: rgba(255, 255, 255, 0.16) transparent;
}

.nav::-webkit-scrollbar-thumb {
  background: rgba(255, 255, 255, 0.16);
  border: 3px solid transparent;
  background-clip: content-box;
  border-radius: 8px;
}

.nav-center {
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.nav-center__label {
  display: flex;
  align-items: baseline;
  gap: 6px;
  width: 100%;
  padding: 5px var(--sm-space-2) 2px;
  border: 0;
  border-radius: var(--sm-radius-xs);
  background: none;
  color: var(--sm-nav-muted);
  font: inherit;
  text-align: left;
  cursor: pointer;
  transition:
    color var(--sm-dur-1) var(--sm-ease-out),
    background-color var(--sm-dur-1) var(--sm-ease-out);
}

.nav-center__label:hover {
  background: var(--sm-nav-hover);
  color: var(--sm-nav-text-strong);
}

.nav-center__label:focus-visible {
  outline: 2px solid rgba(143, 180, 255, 0.9);
  outline-offset: 1px;
}

.nav-center__chevron {
  margin-left: auto;
  color: currentColor;
  opacity: 0.6;
  transition:
    transform var(--sm-dur-2) var(--sm-ease-out),
    opacity var(--sm-dur-1) var(--sm-ease-out);
}

.nav-center__label:hover .nav-center__chevron {
  opacity: 1;
}

.nav-center__chevron--closed {
  transform: rotate(-90deg);
}

.nav-center__items {
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.nav-center__index {
  font-family: var(--sm-font-mono);
  font-size: 9px;
  letter-spacing: 0.06em;
  opacity: 0.75;
}

.nav-center__name {
  font-size: 10px;
  font-weight: var(--sm-fw-semibold);
  letter-spacing: var(--sm-tracking-wide);
}

.nav__item {
  position: relative;
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 32px;
  padding: 6px var(--sm-space-2);
  border-radius: var(--sm-radius-sm);
  color: var(--sm-nav-text);
  font-size: var(--sm-fs-sm);
  line-height: 1.45;
  text-decoration: none;
  transition:
    color var(--sm-dur-1) var(--sm-ease-out),
    background-color var(--sm-dur-1) var(--sm-ease-out);
}

.nav__item:hover {
  background: var(--sm-nav-hover);
  color: var(--sm-nav-text-strong);
  text-decoration: none;
}

.nav__item--active {
  background: var(--sm-nav-active);
  color: var(--sm-nav-text-strong);
  font-weight: var(--sm-fw-medium);
  box-shadow: 0 6px 14px -10px rgba(0, 0, 0, 0.5);
}

.nav__icon {
  display: grid;
  place-items: center;
  width: 18px;
  color: inherit;
  opacity: 0.86;
}

.nav__item--active .nav__icon {
  color: #ffffff;
  opacity: 1;
}

.nav__label {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.nav__item--sub {
  padding-left: 30px;
  font-size: var(--sm-fs-xs);
}

/* 高级诊断折叠区 */
.nav-advanced {
  display: flex;
  flex-direction: column;
  gap: 1px;
  margin-top: 2px;
}

.nav-advanced__toggle {
  display: flex;
  align-items: center;
  gap: 9px;
  width: 100%;
  padding: 4px var(--sm-space-2);
  border: 0;
  border-radius: var(--sm-radius-sm);
  background: none;
  color: var(--sm-nav-muted);
  font: inherit;
  font-size: var(--sm-fs-xs);
  text-align: left;
  cursor: pointer;
  transition:
    color var(--sm-dur-1) var(--sm-ease-out),
    background-color var(--sm-dur-1) var(--sm-ease-out);
}

.nav-advanced__toggle:hover,
.nav-advanced__toggle--active {
  background: var(--sm-nav-hover);
  color: var(--sm-nav-text-strong);
}

.nav-advanced__chevron {
  margin-left: auto;
  color: currentColor;
  opacity: 0.8;
  transition: transform var(--sm-dur-2) var(--sm-ease-out);
}

.nav-advanced__chevron--open {
  transform: rotate(180deg);
}

.sidebar__foot {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin-top: var(--sm-space-3);
  padding: 9px 10px;
  border: 1px solid var(--sm-nav-border);
  border-radius: var(--sm-radius-md);
  background: var(--sm-nav-bg-2);
  font-size: var(--sm-fs-2xs);
  color: var(--sm-nav-muted);
}

.sidebar__status {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 2px;
  color: #d7e3f2;
  font-size: var(--sm-fs-xs);
}

.sidebar__dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--sm-success);
  animation: sm-pulse-dot 2.4s var(--sm-ease-in-out) infinite;
}

.sidebar__dot--demo {
  background: var(--sm-warn);
}

.sidebar__dot--idle {
  background: var(--sm-nav-muted);
  animation: none;
}

.sidebar__meta {
  line-height: 1.7;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* 当前存档卡片：与上方同步状态分开，避免信息挤在一起。 */
.sidebar__save {
  display: flex;
  flex-direction: column;
  gap: 1px;
  margin-top: var(--sm-space-2);
  padding: 9px 10px;
  border: 1px solid var(--sm-nav-border);
  border-radius: var(--sm-radius-md);
  background: rgba(255, 255, 255, 0.04);
}

.sidebar__save-label {
  color: var(--sm-nav-muted);
  font-size: 10px;
  letter-spacing: 0.08em;
}

.sidebar__save-name {
  overflow: hidden;
  color: #ffffff;
  font-size: var(--sm-fs-sm);
  font-weight: var(--sm-fw-semibold);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.sidebar__actions {
  margin-top: var(--sm-space-2);
}

.rail-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  width: 100%;
  height: 30px;
  padding: 0;
  border: 1px solid var(--sm-nav-border);
  border-radius: var(--sm-radius-sm);
  background: transparent;
  color: var(--sm-nav-muted);
  font: inherit;
  font-size: var(--sm-fs-xs);
  cursor: pointer;
  transition:
    color var(--sm-dur-1) var(--sm-ease-out),
    background-color var(--sm-dur-1) var(--sm-ease-out);
}

.rail-btn:hover {
  background: var(--sm-nav-hover);
  color: #ffffff;
}

/* ---------- 图标轨 ---------- */

.shell--rail {
  grid-template-columns: var(--sm-sidebar-width-rail) minmax(0, 1fr);
}

.shell--rail .sidebar {
  padding: var(--sm-space-4) 8px var(--sm-space-3);
}

.shell--rail .brand {
  justify-content: center;
  padding: 0 0 var(--sm-space-4);
}

.shell--rail .brand__text,
.shell--rail .nav-center__name,
.shell--rail .nav__label,
.shell--rail .nav-advanced__chevron,
.shell--rail .nav__item--sub,
.shell--rail .sidebar__foot,
.shell--rail .rail-btn__text {
  display: none;
}

.shell--rail .nav-center__label {
  justify-content: center;
  padding: 6px 0 3px;
}

/* 图标轨下只显示序号，折叠箭头无意义。 */
.shell--rail .nav-center__chevron {
  display: none;
}

.shell--rail .nav-center__index {
  font-size: 9px;
  opacity: 1;
}

.shell--rail .nav__item,
.shell--rail .nav-advanced__toggle {
  justify-content: center;
  padding: 8px;
}

.shell--rail .nav__item--active::before {
  left: -8px;
}

.shell--rail .nav {
  gap: var(--sm-space-2);
}

/* ---------- 主列 ---------- */

.main {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  background-color: transparent;
}

.topbar {
  position: relative;
  z-index: 20;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sm-space-4);
  flex: 0 0 var(--sm-topbar-height);
  height: var(--sm-topbar-height);
  padding: 0 var(--sm-space-5);
  border-bottom: 1px solid var(--sm-border);
  background: var(--sm-surface);
}

.topbar__left {
  display: flex;
  align-items: center;
  gap: var(--sm-space-3);
  flex: 1 1 auto;
  min-width: 0;
}

.topbar__menu {
  display: none;
}

.topbar__right {
  display: flex;
  align-items: center;
  gap: var(--sm-space-2);
  flex: 0 0 auto;
  min-width: 0;
}

.topbar__currency {
  width: 116px;
}

.topbar__save {
  width: 168px;
}

.sync-chip {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  max-width: 190px;
  padding: 3px 9px;
  border: 1px solid transparent;
  border-radius: var(--sm-radius-sm);
  color: var(--sm-text-2);
  font-size: var(--sm-fs-2xs);
  white-space: nowrap;
  transition: background-color var(--sm-dur-1) var(--sm-ease-out);
}

.sync-chip:hover {
  background: var(--sm-surface-2);
}

.sync-chip--ok .sync-chip__icon {
  color: var(--sm-success);
}

.sync-chip--warn .sync-chip__icon {
  color: var(--sm-warn);
}

.sync-chip--idle .sync-chip__icon {
  color: var(--sm-text-3);
}

.sync-chip__body {
  display: flex;
  flex-direction: column;
  gap: 0;
  min-width: 0;
  line-height: 1.3;
}

.sync-chip__state {
  color: var(--sm-text-primary);
  font-size: var(--sm-fs-xs);
  font-weight: var(--sm-fw-medium);
}

.sync-chip__time {
  overflow: hidden;
  color: var(--sm-text-3);
  font-size: 10px;
  text-overflow: ellipsis;
}

/* 图标按钮：顶栏与抽屉共用。 */
.icon-btn {
  display: inline-grid;
  place-items: center;
  width: 30px;
  height: 30px;
  padding: 0;
  border: 1px solid var(--sm-border);
  border-radius: var(--sm-radius-sm);
  background: var(--sm-surface);
  color: var(--sm-text-2);
  cursor: pointer;
  transition:
    color var(--sm-dur-1) var(--sm-ease-out),
    border-color var(--sm-dur-1) var(--sm-ease-out),
    background-color var(--sm-dur-1) var(--sm-ease-out);
}

.icon-btn:hover {
  border-color: var(--sm-border-glow);
  background: var(--sm-accent-weak);
  color: var(--sm-accent-blue);
  text-decoration: none;
}

.avatar {
  display: inline-grid;
  place-items: center;
  width: 30px;
  height: 30px;
  padding: 0;
  border: 1px solid rgba(52, 120, 246, 0.26);
  border-radius: 50%;
  background: var(--sm-accent-weak);
  color: var(--sm-accent-blue);
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.04em;
  cursor: pointer;
}

/* ---------- 中心页签 ---------- */

.center-tabs {
  display: flex;
  align-items: stretch;
  gap: var(--sm-space-4);
  flex: 0 0 auto;
  height: 40px;
  padding: 0 var(--sm-space-5);
  border-bottom: 1px solid var(--sm-border);
  background: var(--sm-surface);
  overflow-x: auto;
  scrollbar-width: none;
}

.center-tabs::-webkit-scrollbar {
  display: none;
}

.center-tab {
  position: relative;
  display: inline-flex;
  align-items: center;
  padding: 0 2px;
  color: var(--sm-text-2);
  font-size: var(--sm-fs-sm);
  white-space: nowrap;
  text-decoration: none;
  transition: color var(--sm-dur-1) var(--sm-ease-out);
}

.center-tab:hover {
  color: var(--sm-text-primary);
  text-decoration: none;
}

.center-tab--active {
  color: var(--sm-accent-blue);
  font-weight: var(--sm-fw-semibold);
}

.center-tab--active::after {
  content: '';
  position: absolute;
  left: 0;
  right: 0;
  bottom: -1px;
  height: 2px;
  border-radius: 2px 2px 0 0;
  background: var(--sm-accent-blue);
}

/* ---------- 内容区 ---------- */

.content {
  flex: 1 1 auto;
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
}

.content__inner {
  max-width: var(--sm-page-max);
  margin: 0 auto;
  padding: 20px 24px 32px;
}

.shell__alert {
  margin-bottom: var(--sm-space-3);
}

.shell__alert-text {
  font-size: var(--sm-fs-xs);
  line-height: 1.6;
}

/* 路由切换：淡入上移，out-in 防止两页同时占位。 */
.page-enter-active,
.page-leave-active {
  transition:
    opacity var(--sm-dur-2) var(--sm-ease-out),
    transform var(--sm-dur-2) var(--sm-ease-out);
}

.page-enter-from {
  opacity: 0;
  transform: translateY(6px);
}

.page-leave-to {
  opacity: 0;
}

.scrim {
  display: none;
}

/* ---------- 窄屏（桌面小窗）：图标轨 ---------- */

@media (max-width: 1199px) {
  .shell {
    grid-template-columns: var(--sm-sidebar-width-rail) minmax(0, 1fr);
  }

  .sidebar {
    padding: var(--sm-space-4) 8px var(--sm-space-3);
  }

  .brand {
    justify-content: center;
    padding: 0 0 var(--sm-space-4);
  }

  .brand__text,
  .nav-center__name,
  .nav__label,
  .nav-advanced__chevron,
  .nav__item--sub,
  .sidebar__foot,
  .rail-btn__text {
    display: none;
  }

  .nav-center__label {
    justify-content: center;
    padding: 6px 0 3px;
  }

  .nav-center__chevron {
    display: none;
  }

  .nav__item,
  .nav-advanced__toggle {
    justify-content: center;
    padding: 8px;
  }

  .nav__item--active::before {
    left: -8px;
  }
}

/* ---------- 移动端：抽屉 ---------- */

@media (max-width: 900px) {
  .shell {
    grid-template-columns: minmax(0, 1fr);
  }

  .sidebar {
    position: fixed;
    top: 0;
    bottom: 0;
    left: 0;
    z-index: 60;
    width: 264px;
    padding: var(--sm-space-4) 10px;
    transform: translateX(-100%);
    transition: transform var(--sm-dur-3) var(--sm-ease-out);
    box-shadow: var(--sm-shadow-float);
    visibility: hidden;
  }

  .sidebar--open {
    transform: none;
    visibility: visible;
  }

  .brand {
    justify-content: flex-start;
    padding: var(--sm-space-1) var(--sm-space-2) var(--sm-space-4);
  }

  .brand__text,
  .nav-center__name,
  .nav__label,
  .nav__item--sub,
  .sidebar__foot,
  .rail-btn__text {
    display: flex;
  }

  .sidebar__foot {
    display: flex;
  }

  .nav__item,
  .nav-advanced__toggle {
    justify-content: flex-start;
    padding: 7px var(--sm-space-2);
  }

  .nav__item--active::before {
    left: -10px;
  }

  .scrim {
    display: block;
    position: fixed;
    inset: 0;
    z-index: 55;
    background: rgba(20, 36, 58, 0.4);
    backdrop-filter: blur(2px);
  }

  .topbar__menu {
    display: inline-grid;
  }

  .sync-chip {
    display: none;
  }
}

@media (max-width: 640px) {
  .topbar {
    padding: 0 var(--sm-space-3);
    gap: var(--sm-space-2);
  }

  .content__inner {
    padding: var(--sm-space-4) var(--sm-space-3) calc(var(--sm-space-5) + var(--sm-safe-bottom));
  }

  .center-tabs {
    padding: 0 var(--sm-space-3);
    gap: var(--sm-space-3);
  }

  .topbar__save {
    width: 128px;
  }

  .topbar__currency {
    display: none;
  }

  .crumbs {
    display: none;
  }

  .topbar__right {
    gap: 6px;
  }

  .icon-btn,
  .avatar {
    width: 28px;
    height: 28px;
  }
}

@media (max-width: 430px) {
  .topbar__save {
    width: 112px;
  }

  .topbar__right .icon-btn[title='通知与关注'] {
    display: none;
  }
}

@media (prefers-reduced-motion: reduce) {
  .sidebar {
    transition: none;
  }

  .page-enter-active,
  .page-leave-active {
    transition: none;
  }

  .sidebar__dot,
  .sync-chip__dot {
    animation: none;
  }
}
</style>
