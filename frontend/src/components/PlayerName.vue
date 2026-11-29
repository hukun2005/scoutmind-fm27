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
    alt?: string | null
    size?: 'sm' | 'md' | 'lg'
    density?: 'inline' | 'stacked'
    as?: 'span' | 'div'
  }>(),
  { alt: null, size: 'md', density: 'stacked', as: 'span' },
)

const primary = computed(() => displayText(props.name))

const secondary = computed(() => {
  const value = (props.alt ?? '').trim()
  return value && value !== primary.value ? value : ''
})

const title = computed(() => (secondary.value ? `${primary.value} · ${secondary.value}` : primary.value))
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
