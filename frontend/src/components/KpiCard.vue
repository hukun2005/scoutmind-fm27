/** KPI 指标卡（V6）：图标 + 标签 + 数值 + 变化量 + 上下文说明。 */

<script setup lang="ts">
import AppIcon from './AppIcon.vue'
import type { NavIcon } from '../config/navigation'

withDefaults(
  defineProps<{
    /** 指标名称。 */
    label: string
    /** 预格式化后的数值；不可用时为 `—`。 */
    value: string
    /** 数值下方的补充说明。 */
    hint?: string
    /** 需要关注时的高亮色。 */
    tone?: 'default' | 'accent' | 'warn' | 'danger'
    /** 用骨架替代数值。 */
    loading?: boolean
    /** 可选路由：整张卡片可点击。 */
    to?: string
    /** 指标单位或前缀（例如 €、%）。 */
    unit?: string
    /** 左侧图标。 */
    icon?: NavIcon | ''
    /** 图标底色。 */
    iconTone?: 'blue' | 'green' | 'orange' | 'violet' | 'slate'
    /** 变化量文案，例如 `+6.2%`；没有真实对比数据时留空。 */
    delta?: string
    /** 变化量方向；默认按正负号推断。 */
    deltaTone?: 'up' | 'down' | 'flat'
  }>(),
  {
    hint: '',
    tone: 'default',
    loading: false,
    to: '',
    unit: '',
    icon: '',
    iconTone: 'blue',
    delta: '',
    deltaTone: undefined,
  },
)

/** 根据文案推断涨跌方向；无法判断时保持中性。 */
function resolvedDeltaTone(value: string, explicit?: 'up' | 'down' | 'flat'): 'up' | 'down' | 'flat' {
  if (explicit) return explicit
  if (value.trim().startsWith('-')) return 'down'
  if (value.trim().startsWith('+')) return 'up'
  return 'flat'
}
</script>

<template>
  <div class="kpi" :class="[`kpi--${tone}`, { 'kpi--link': Boolean(to) }]">
    <div class="kpi__body">
      <div class="kpi__head">
        <span v-if="icon" class="kpi__icon" :class="`kpi__icon--${iconTone}`" aria-hidden="true">
          <AppIcon :name="icon" :size="18" />
        </span>
        <span class="kpi__label">{{ label }}</span>
        <span
          v-if="delta"
          class="kpi__delta"
          :class="`kpi__delta--${resolvedDeltaTone(delta, deltaTone)}`"
        >
          {{ delta }}
        </span>
      </div>
      <el-skeleton v-if="loading" :rows="1" animated class="kpi__skeleton" />
      <div v-else class="kpi__value sm-num" :title="`${value}${unit}`">
        <span class="kpi__number">{{ value }}</span>
        <span v-if="unit" class="kpi__unit">{{ unit }}</span>
      </div>
      <div v-if="hint" class="kpi__hint">{{ hint }}</div>
      <slot />
    </div>
    <router-link v-if="to" class="kpi__stretch" :to="to" :aria-label="`${label}：${value}`" />
  </div>
</template>

<style scoped>
.kpi {
  position: relative;
  display: flex;
  flex-direction: column;
  min-width: 0;
  padding: 14px var(--sm-space-4) 13px;
  border: 1px solid var(--sm-border);
  border-radius: var(--sm-radius-lg);
  background: var(--sm-surface);
  color: inherit;
  box-shadow: var(--sm-shadow-1);
  transition:
    border-color var(--sm-dur-2) var(--sm-ease-out),
    box-shadow var(--sm-dur-2) var(--sm-ease-out),
    transform var(--sm-dur-2) var(--sm-ease-out);
}

.kpi--link:hover {
  border-color: var(--sm-border-glow);
  box-shadow: var(--sm-glow-blue);
  transform: translateY(-2px);
}

.kpi__stretch {
  position: absolute;
  inset: 0;
  z-index: 1;
  border-radius: var(--sm-radius-lg);
}

.kpi__stretch:focus-visible {
  outline: 2px solid var(--sm-accent-blue);
  outline-offset: 2px;
}

.kpi__body {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.kpi__head {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.kpi__icon {
  display: grid;
  place-items: center;
  flex: 0 0 auto;
  width: 32px;
  height: 32px;
  border-radius: var(--sm-radius-sm);
}

.kpi__icon--blue {
  background: rgba(52, 120, 246, 0.1);
  color: #3478f6;
}

.kpi__icon--green {
  background: rgba(22, 163, 106, 0.1);
  color: #16a36a;
}

.kpi__icon--orange {
  background: rgba(233, 162, 59, 0.13);
  color: #d98e22;
}

.kpi__icon--violet {
  background: rgba(122, 92, 220, 0.1);
  color: #7a5cdc;
}

.kpi__icon--slate {
  background: var(--sm-surface-3);
  color: var(--sm-text-secondary);
}

.kpi__label {
  flex: 1 1 auto;
  min-width: 0;
  overflow: hidden;
  color: var(--sm-text-secondary);
  font-size: var(--sm-fs-xs);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.kpi__delta {
  flex: 0 0 auto;
  padding: 1px 6px;
  border-radius: var(--sm-radius-pill);
  font-size: 10px;
  font-weight: var(--sm-fw-medium);
  font-variant-numeric: tabular-nums;
}

.kpi__delta--up {
  background: rgba(22, 163, 106, 0.12);
  color: #118455;
}

.kpi__delta--down {
  background: rgba(217, 75, 75, 0.1);
  color: #c23f3f;
}

.kpi__delta--flat {
  background: var(--sm-surface-3);
  color: var(--sm-text-secondary);
}

.kpi__value {
  display: flex;
  align-items: baseline;
  gap: 4px;
  min-width: 0;
  line-height: var(--sm-lh-tight);
}

.kpi__number {
  color: var(--sm-text-primary);
  font-size: 26px;
  font-weight: var(--sm-fw-semibold);
  letter-spacing: -0.02em;
  font-variant-numeric: tabular-nums;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.kpi--accent .kpi__number {
  color: var(--sm-accent-blue);
}

.kpi--warn .kpi__number {
  color: var(--sm-warn);
}

.kpi--danger .kpi__number {
  color: var(--sm-danger);
}

.kpi__unit {
  color: var(--sm-text-3);
  font-size: var(--sm-fs-xs);
}

.kpi__hint {
  min-height: 14px;
  color: var(--sm-text-3);
  font-size: var(--sm-fs-2xs);
  text-align: left;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.kpi__skeleton {
  padding: var(--sm-space-1) 0;
}

@media (prefers-reduced-motion: reduce) {
  .kpi--link:hover {
    transform: none;
  }
}
</style>
