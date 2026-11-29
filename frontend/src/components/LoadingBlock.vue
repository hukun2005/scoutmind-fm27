/** Loading skeleton with an accessible label and a slow-request hint. */

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'

const props = withDefaults(
  defineProps<{
    /** Skeleton rows. */
    rows?: number
    /** Accessible description read by assistive technology. */
    label?: string
    /** Hide the label line above the skeleton. */
    compact?: boolean
    /** After this many milliseconds, show a slow-request hint. `0` disables it. */
    slowAfterMs?: number
    /** Slow-request hint text. */
    slowHint?: string
  }>(),
  {
    rows: 5,
    label: '正在加载数据',
    compact: false,
    slowAfterMs: 12_000,
    slowHint: '查询耗时较长：可继续等待或稍后重试；已完成加载的区块不会被清空。',
  },
)

const slow = ref(false)
let timer: ReturnType<typeof setTimeout> | null = null

onMounted(() => {
  if (props.slowAfterMs <= 0) return
  timer = setTimeout(() => {
    slow.value = true
  }, props.slowAfterMs)
})

onBeforeUnmount(() => {
  if (timer !== null) clearTimeout(timer)
})
</script>

<template>
  <div class="loading-block" role="status" :aria-label="label">
    <span v-if="!compact" class="loading-block__label">{{ label }}</span>
    <el-skeleton :rows="rows" animated />
    <p v-if="slow" class="loading-block__slow">{{ slowHint }}</p>
  </div>
</template>

<style scoped>
.loading-block {
  display: flex;
  flex-direction: column;
  gap: var(--sm-space-2);
  padding: var(--sm-space-2) 0;
}

.loading-block__label {
  color: var(--sm-text-3);
  font-size: var(--sm-fs-xs);
}

.loading-block__slow {
  margin: 0;
  padding: var(--sm-space-2) var(--sm-space-3);
  border-left: 2px solid var(--sm-warn);
  border-radius: var(--sm-radius-sm);
  background: var(--sm-warn-weak);
  color: var(--sm-text-2);
  font-size: var(--sm-fs-xs);
  line-height: 1.6;
}
</style>
