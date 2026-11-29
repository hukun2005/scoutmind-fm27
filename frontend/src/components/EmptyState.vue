/**
 * 统一空状态：区分「无数据 / 数据不足 / 筛选无结果 / 错误」四种语义。
 *
 * 组件只负责基础视觉与交互结构；具体的业务说明、数据事实与下一步操作由页面通过
 * `description`、`facts`、`nextStep` 与默认插槽提供，避免所有页面变成同一套模板。
 */

<script setup lang="ts">
import { computed } from 'vue'

/** 一条可核查的数据事实，例如「成长样本 0 名球员」。 */
export interface EmptyFact {
  label: string
  value: string
}

const props = withDefaults(
  defineProps<{
    /** 主信息，例如「没有符合筛选条件的球员」。 */
    title: string
    /** 为什么为空、当前能做什么。 */
    description?: string
    /** 兼容旧调用：与 description 同义，description 优先。 */
    hint?: string
    /**
     * 语义语气：
     * - `empty`：当前存档确实没有数据；
     * - `insufficient`：有数据但样本/字段不足以分析；
     * - `filtered`：有真实数据，但当前筛选没有匹配结果；
     * - `error`：请求失败（通常由 ErrorState 包装）。
     */
    variant?: 'empty' | 'insufficient' | 'filtered' | 'error'
    /** 表格内使用的紧凑形态。 */
    compact?: boolean
    /** 页面可以执行的下一步（纯文案，操作按钮放默认插槽）。 */
    nextStep?: string
    /** 当前状态的可核查事实，缺失值由页面显式传入「—」。 */
    facts?: EmptyFact[]
  }>(),
  {
    description: '',
    hint: '',
    variant: 'empty',
    compact: false,
    nextStep: '',
    facts: () => [],
  },
)

/** 说明文案：新代码用 description，旧页面用 hint。 */
const descriptionText = computed(() => props.description || props.hint)
</script>

<template>
  <div
    class="empty-state"
    :class="[`empty-state--${variant}`, { 'empty-state--compact': compact }]"
    :data-variant="variant"
  >
    <div class="empty-state__body">
      <div class="empty-state__heading">
        <span class="empty-state__marker" aria-hidden="true" />
        <p class="empty-state__title">{{ title }}</p>
      </div>
      <p v-if="descriptionText" class="empty-state__description">{{ descriptionText }}</p>
      <dl v-if="facts.length > 0" class="empty-state__facts">
        <div v-for="fact in facts" :key="fact.label" class="empty-state__fact">
          <dt>{{ fact.label }}</dt>
          <dd>{{ fact.value }}</dd>
        </div>
      </dl>
      <p v-if="nextStep" class="empty-state__next">
        <span class="empty-state__next-label">下一步</span>{{ nextStep }}
      </p>
      <div v-if="$slots.default" class="empty-state__actions">
        <slot />
      </div>
    </div>
  </div>
</template>

<style scoped>
.empty-state {
  display: flex;
  align-items: flex-start;
  gap: var(--sm-space-3);
  padding: var(--sm-space-5) var(--sm-space-4);
  border: 1px solid var(--sm-border);
  border-left: 3px solid var(--sm-border-strong);
  border-radius: var(--sm-radius-md);
  background: var(--sm-surface-2);
}

.empty-state--compact {
  padding: var(--sm-space-3) var(--sm-space-3);
}

/* 有真实数据但筛选无结果：用品牌色提示「可调整条件」，而不是报错或缺失。 */
.empty-state--filtered {
  border-left-color: var(--sm-accent);
  background: var(--sm-surface);
}

/* 数据不足：需要明确标注「不能下结论」，使用警告色但不制造错误感。 */
.empty-state--insufficient {
  border-left-color: var(--sm-warn);
  background: var(--sm-warn-weak);
}

.empty-state--error {
  border-left-color: var(--sm-danger);
  background: var(--sm-danger-weak);
}

.empty-state__body {
  display: flex;
  flex-direction: column;
  gap: var(--sm-space-2);
  min-width: 0;
  flex: 1;
}

.empty-state__heading {
  display: flex;
  align-items: center;
  gap: var(--sm-space-2);
  min-width: 0;
}

/* 竖向短条作为语义标记：不占空间、不画无意义的圆形装饰。 */
.empty-state__marker {
  width: 2px;
  height: 14px;
  flex: 0 0 auto;
  border-radius: 1px;
  background: var(--sm-border-strong);
}

.empty-state--filtered .empty-state__marker {
  background: var(--sm-accent);
}

.empty-state--insufficient .empty-state__marker {
  background: var(--sm-warn);
}

.empty-state--error .empty-state__marker {
  background: var(--sm-danger);
}

.empty-state__title {
  color: var(--sm-text);
  font-size: var(--sm-fs-sm);
  font-weight: var(--sm-fw-semibold);
}

.empty-state__description {
  color: var(--sm-text-2);
  font-size: var(--sm-fs-xs);
  line-height: 1.65;
  max-width: 72ch;
}

.empty-state__facts {
  display: flex;
  flex-wrap: wrap;
  gap: var(--sm-space-2) var(--sm-space-5);
  margin: 0;
  padding: var(--sm-space-2) 0 0;
}

.empty-state__fact {
  display: flex;
  align-items: baseline;
  gap: var(--sm-space-2);
  min-width: 0;
}

.empty-state__fact dt {
  color: var(--sm-text-3);
  font-size: var(--sm-fs-2xs);
  white-space: nowrap;
}

.empty-state__fact dd {
  margin: 0;
  color: var(--sm-text);
  font-size: var(--sm-fs-xs);
  font-variant-numeric: tabular-nums;
}

.empty-state__next {
  display: flex;
  align-items: baseline;
  gap: var(--sm-space-2);
  color: var(--sm-text-2);
  font-size: var(--sm-fs-xs);
  line-height: 1.6;
}

.empty-state__next-label {
  flex: 0 0 auto;
  padding: 0 6px;
  border-radius: var(--sm-radius-sm);
  background: var(--sm-accent-weak);
  color: var(--sm-accent);
  font-size: var(--sm-fs-2xs);
  font-weight: var(--sm-fw-medium);
}

.empty-state__actions {
  display: flex;
  gap: var(--sm-space-2);
  margin-top: var(--sm-space-1);
  flex-wrap: wrap;
  align-items: center;
}
</style>
