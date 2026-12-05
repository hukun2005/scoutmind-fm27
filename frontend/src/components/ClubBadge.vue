/**
 * 俱乐部徽标占位：没有真实徽标图片时，用名称首字 + 确定性底色表示。
 * 不伪造官方队徽；接入真实徽标后可替换为图片。
 */

<script setup lang="ts">
import { computed } from 'vue'

const props = withDefaults(
  defineProps<{
    /** 俱乐部名称；为空时显示 `?`。 */
    name?: string | null
    /** 像素尺寸。 */
    size?: number
    /** 是否使用深色导航底（用于深色背景）。 */
    inverse?: boolean
  }>(),
  { name: '', size: 32, inverse: false },
)

const label = computed(() => {
  const text = (props.name ?? '').trim()
  if (!text) return '?'
  // 中文取首字；英文取前两个单词首字母。
  if (/[\u4e00-\u9fa5]/.test(text)) return text.slice(0, 1)
  const words = text.split(/\s+/).filter(Boolean)
  return words.slice(0, 2).map((word) => word[0]?.toUpperCase() ?? '').join('') || text.slice(0, 2).toUpperCase()
})

/** 由名称哈希出稳定的色相，同一俱乐部始终同色。 */
const palette = computed(() => {
  const text = props.name ?? ''
  let hash = 0
  for (let index = 0; index < text.length; index += 1) {
    hash = (hash * 31 + text.charCodeAt(index)) % 360
  }
  return {
    background: `hsl(${hash} 52% 94%)`,
    color: `hsl(${hash} 46% 34%)`,
  }
})
</script>

<template>
  <span
    class="club-badge"
    :class="{ 'club-badge--inverse': inverse }"
    :style="{
      width: `${size}px`,
      height: `${size}px`,
      fontSize: `${Math.max(11, Math.round(size * 0.38))}px`,
      background: inverse ? undefined : palette.background,
      color: inverse ? undefined : palette.color,
    }"
    :title="name || '俱乐部未知'"
    role="img"
    :aria-label="name ? `${name} 徽标` : '俱乐部未知'"
  >
    {{ label }}
  </span>
</template>

<style scoped>
.club-badge {
  display: inline-grid;
  place-items: center;
  flex: 0 0 auto;
  border: 1px solid rgba(23, 43, 77, 0.08);
  border-radius: 50%;
  font-weight: 700;
  letter-spacing: 0.02em;
  line-height: 1;
  user-select: none;
}

.club-badge--inverse {
  border-color: rgba(255, 255, 255, 0.24);
  background: rgba(255, 255, 255, 0.14);
  color: #ffffff;
}
</style>
