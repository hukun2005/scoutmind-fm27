/**
 * 页面头部（V6 统一容器）：白色卡片内承载图标 / 徽标、标题、说明、页签与页面级操作。
 *
 * 所有业务页面共用同一层级：标题 22px、说明 13px、操作区右对齐；
 * 需要页签时通过 `tabs` 插槽传入链接，自动渲染为与参考图一致的蓝色下划线页签。
 */

<script setup lang="ts">
import { computed } from 'vue'
import AppIcon from './AppIcon.vue'
import type { NavIcon } from '../config/navigation'

const props = withDefaults(
  defineProps<{
    /** 页面标题（中文）。 */
    title: string
    /** 一句话说明该页面能做什么。 */
    description?: string
    /** 兼容旧调用：与 description 同义，description 优先。 */
    subtitle?: string
    /** 已废弃：不再渲染，避免英文装饰堆叠在标题上方。 */
    eyebrow?: string
    /** 返回目标路由，设置后渲染返回链接。 */
    backTo?: string
    /** 返回链接文案。 */
    backLabel?: string
    /** 标题左侧的图标（可选）。 */
    icon?: NavIcon | ''
    /** 是否渲染为白色卡片容器；关闭后仅保留标题排版（用于嵌入其它容器）。 */
    card?: boolean
  }>(),
  { description: '', subtitle: '', eyebrow: '', backTo: '', backLabel: '返回', icon: '', card: true },
)

/** 说明文案：新代码用 description，旧页面用 subtitle。 */
const descriptionText = computed(() => props.description || props.subtitle)
</script>

<template>
  <header class="page-header" :class="{ 'page-header--plain': !card }">
    <div class="page-header__row">
      <div class="page-header__left">
        <div v-if="$slots.leading" class="page-header__leading">
          <slot name="leading" />
        </div>
        <span v-else-if="icon" class="page-header__badge" aria-hidden="true">
          <AppIcon :name="icon" :size="20" />
        </span>
        <div class="page-header__titles">
          <router-link v-if="backTo" class="page-header__back" :to="backTo">
            <AppIcon name="back" :size="14" />
            {{ backLabel }}
          </router-link>
          <h1 class="page-header__title">{{ title }}</h1>
          <p v-if="descriptionText" class="page-header__description">{{ descriptionText }}</p>
          <div v-if="$slots.meta" class="page-header__meta">
            <slot name="meta" />
          </div>
        </div>
      </div>
      <div v-if="$slots.actions" class="page-header__actions">
        <slot name="actions" />
      </div>
    </div>
    <div v-if="$slots.tabs" class="page-header__tabs">
      <slot name="tabs" />
    </div>
  </header>
</template>

<style scoped>
.page-header {
  display: flex;
  flex-direction: column;
  gap: 0;
  padding: 16px 20px;
  border: 1px solid var(--sm-border);
  border-radius: var(--sm-radius-lg);
  background: var(--sm-surface);
  box-shadow: var(--sm-shadow-1);
}

.page-header--plain {
  padding: 0;
  border: 0;
  border-radius: 0;
  background: transparent;
  box-shadow: none;
}

.page-header__row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--sm-space-4);
  min-width: 0;
}

.page-header__left {
  display: flex;
  align-items: flex-start;
  gap: 14px;
  min-width: 0;
}

.page-header__leading {
  flex: 0 0 auto;
}

.page-header__badge {
  display: grid;
  place-items: center;
  flex: 0 0 auto;
  width: 40px;
  height: 40px;
  border-radius: var(--sm-radius-md);
  background: var(--sm-accent-weak);
  color: var(--sm-accent-blue);
}

.page-header__titles {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.page-header__back {
  display: inline-flex;
  align-items: center;
  gap: var(--sm-space-1);
  width: fit-content;
  color: var(--sm-text-2);
  font-size: var(--sm-fs-xs);
}

.page-header__back:hover {
  color: var(--sm-accent-blue);
  text-decoration: none;
}

.page-header__title {
  color: var(--sm-text-primary);
  font-size: 22px;
  font-weight: var(--sm-fw-semibold);
  letter-spacing: -0.015em;
  line-height: 1.28;
}

.page-header__description {
  max-width: 88ch;
  color: var(--sm-text-secondary);
  font-size: var(--sm-fs-sm);
  line-height: 1.6;
}

.page-header__meta {
  display: flex;
  align-items: center;
  gap: var(--sm-space-2);
  flex-wrap: wrap;
  margin-top: var(--sm-space-1);
}

.page-header__actions {
  display: flex;
  align-items: center;
  gap: var(--sm-space-2);
  flex-wrap: wrap;
  justify-content: flex-end;
  flex: 0 0 auto;
}

/* 页签：与参考图一致的蓝色下划线，紧贴卡片底部。 */
.page-header__tabs {
  display: flex;
  align-items: center;
  gap: var(--sm-space-5);
  margin: 14px -20px -16px;
  padding: 0 20px;
  border-top: 1px solid var(--sm-border);
  overflow-x: auto;
  scrollbar-width: none;
}

.page-header__tabs::-webkit-scrollbar {
  display: none;
}

.page-header__tabs :slotted(a),
.page-header__tabs :slotted(button) {
  display: inline-flex;
  align-items: center;
  height: 42px;
  padding: 0;
  border: 0;
  background: none;
  color: var(--sm-text-secondary);
  font: inherit;
  font-size: var(--sm-fs-sm);
  white-space: nowrap;
  text-decoration: none;
  cursor: pointer;
  transition: color var(--sm-dur-1) var(--sm-ease-out);
}

.page-header__tabs :slotted(a:hover),
.page-header__tabs :slotted(button:hover) {
  color: var(--sm-text-primary);
  text-decoration: none;
}

.page-header__tabs :slotted(.is-active) {
  color: var(--sm-accent-blue);
  font-weight: var(--sm-fw-semibold);
  box-shadow: inset 0 -2px 0 var(--sm-accent-blue);
}

@media (max-width: 720px) {
  .page-header {
    padding: 14px 16px;
  }

  .page-header__row {
    flex-direction: column;
    gap: var(--sm-space-3);
  }

  .page-header__title {
    font-size: var(--sm-fs-xl);
  }

  .page-header__actions {
    width: 100%;
    justify-content: flex-start;
  }

  .page-header__tabs {
    margin: 12px -16px -14px;
    padding: 0 16px;
    gap: var(--sm-space-4);
  }
}
</style>
