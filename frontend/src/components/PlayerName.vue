<script setup lang="ts">
/**
 * 统一球员姓名展示：主名称 + 可选辅助名称。
 *
 * 数据只有一种语言时只显示该名称，不编造翻译；表格等紧凑场景用 `density="inline"`。
 */
import { computed } from 'vue'
import { displayText } from '../utils/format'

const props = withDefaults(
  defineProps<{
    name: string | null | undefined
    /** 官方中文名；存在时主显示中文。英文原名默认不显示，仅在详情等明确需要核对时开启。 */
    nameZh?: string | null
    /** 姓名验证状态；用于明确“无官方中文名/姓名不可用”，不生成翻译。 */
    nameStatus?: string | null
    alt?: string | null
    /** 是否在名称旁显示英文原名（默认关闭，保持全站中文优先）。 */
    showOriginal?: boolean
    size?: 'sm' | 'md' | 'lg'
    density?: 'inline' | 'stacked'
    as?: 'span' | 'div'
  }>(),
  { nameZh: null, alt: null, nameStatus: null, showOriginal: false, size: 'md', density: 'stacked', as: 'span' },
)

const localized = computed(() => (props.nameZh ?? '').trim())

const primary = computed(() => {
  if (localized.value) return localized.value
  const original = displayText(props.name)
  if (original) return original
  return props.nameStatus === 'NAME_UNAVAILABLE' ? '姓名不可用' : original
})

const secondary = computed(() => {
  if (!props.showOriginal) return ''
  const value = (localized.value ? props.name ?? '' : props.alt ?? '').trim()
  return value && value !== primary.value ? value : ''
})

const title = computed(() => {
  const base = secondary.value ? `${primary.value} · ${secondary.value}` : primary.value
  if (localized.value) return `${base}（游戏内官方中文名）`
  if (props.nameStatus === 'NAME_UNAVAILABLE') return `${base}（游戏未提供姓名）`
  return `${base}（无官方中文名，显示游戏原名）`
})
</script>

<template>
  <component
    :is="as"
    class="player-name"
    :class="[`player-name--${size}`, `player-name--${density}`]"
    :title="title"
  >
    <span class="player-name__primary">{{ primary }}</span>
    <span v-if="secondary" class="player-name__secondary" lang="en">{{ secondary }}</span>
  </component>
</template>

<style scoped>
.player-name {
  display: inline-flex;
  min-width: 0;
  max-width: 100%;
}

.player-name--stacked {
  flex-direction: column;
  line-height: 1.25;
  vertical-align: middle;
}

.player-name--inline {
  flex-direction: row;
  align-items: baseline;
  gap: 0.35em;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.player-name__primary {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.player-name__secondary {
  color: var(--sm-text-faint);
  font-size: 0.85em;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.player-name--sm .player-name__primary {
  font-size: var(--sm-text-xs);
}

.player-name--md .player-name__primary {
  font-size: var(--sm-text-sm);
}

.player-name--lg .player-name__primary {
  font-size: var(--sm-text-xl);
  font-weight: 650;
}
</style>
