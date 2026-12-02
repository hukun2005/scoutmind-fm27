<script setup lang="ts">
/**
 * V4.5.3 后台同步状态面板（只读 + 启停）。
 *
 * 普通用户只需要看到：游戏是否连接、当前存档身份是否确认、最近同步时间、
 * 已发现俱乐部/真实交易/已验证交易/已学习交易数量，以及数据源异常提示。
 * 这里不展示内存地址、扫描偏移量等技术参数。
 */

import { computed, onMounted, onUnmounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  getBackgroundSyncStatus,
  pauseBackgroundSync,
  startBackgroundSync,
} from '../api/backgroundSync'
import { asApiError, type ApiError } from '../api/client'
import ErrorState from '../components/ErrorState.vue'
import SectionCard from '../components/SectionCard.vue'
import type { BackgroundSyncStatus } from '../types/backgroundSync'
import { displayText, formatDateTime, formatInt } from '../utils/format'

const PHASE_LABELS: Record<string, string> = {
  WAITING_FOR_GAME: '等待 FM27 启动',
  IDENTITY_AMBIGUOUS: '存档身份待确认',
  MONITORING: '正在监控（存档未变化）',
  SYNCING: '正在同步新数据',
  THROTTLED: '游戏负载较高，已自动降频',
  PAUSED: '已暂停',
  ERROR: '同步异常',
  STOPPED: '未启动',
}

const IDENTITY_LABELS: Record<string, string> = {
  VERIFIED: '已确认',
  AMBIGUOUS: '待确认（不写入）',
  UNAVAILABLE: '不可用',
  UNKNOWN: '未知',
  STALE: '已过期',
  MISMATCHED: '不匹配',
}

const status = ref<BackgroundSyncStatus | null>(null)
const loading = ref(false)
const busy = ref(false)
const error = ref<ApiError | null>(null)
let timer: number | undefined

function apply(payload: BackgroundSyncStatus) {
  status.value = payload
}

async function load() {
  loading.value = true
  error.value = null
  try {
    apply(await getBackgroundSyncStatus())
  } catch (err) {
    error.value = asApiError(err)
  } finally {
    loading.value = false
  }
}

async function start() {
  busy.value = true
  try {
    apply(await startBackgroundSync())
    ElMessage.success('后台同步已启动')
  } catch (err) {
    ElMessage.error(asApiError(err).message)
  } finally {
    busy.value = false
  }
}

async function pause() {
  busy.value = true
  try {
    apply(await pauseBackgroundSync())
    ElMessage.info('后台同步已暂停，检查点已保留')
  } catch (err) {
    ElMessage.error(asApiError(err).message)
  } finally {
    busy.value = false
  }
}

const phaseLabel = computed(() => PHASE_LABELS[status.value?.phase ?? ''] ?? displayText(status.value?.phase))
const identityLabel = computed(
  () => IDENTITY_LABELS[status.value?.identity_status ?? ''] ?? displayText(status.value?.identity_status),
)
const counts = computed(() => status.value?.counts)

const rows = computed(() => [
  { label: 'FM27 连接', value: status.value?.running ? '后台同步运行中' : '后台同步未运行' },
  { label: '当前存档身份', value: identityLabel.value },
  { label: '最近同步时间', value: formatDateTime(status.value?.last_success_at ?? null) },
  { label: '游戏内日期', value: displayText(status.value?.game_date) },
  {
    label: '已发现俱乐部',
    value: formatInt(counts.value?.clubs_in_database ?? 0),
  },
  {
    label: '候选交易事件',
    value: formatInt(counts.value?.events_total ?? 0),
  },
  {
    label: '已验证交易',
    value: formatInt(counts.value?.events_verified ?? 0),
  },
  {
    label: '待验证交易',
    value: formatInt(counts.value?.events_pending ?? 0),
  },
  {
    label: 'AI 已学习交易',
    value: formatInt(counts.value?.learned_transfers ?? 0),
  },
])

onMounted(() => {
  void load()
  timer = window.setInterval(load, 15000)
})

onUnmounted(() => {
  if (timer) window.clearInterval(timer)
})
</script>

<template>
  <SectionCard title="后台同步状态" subtitle="V4.5.3 · 被动只读，不操作游戏">
    <div class="bg-sync__toolbar">
      <span class="bg-sync__phase">阶段：{{ phaseLabel }}</span>
      <span class="bg-sync__hint">用户正常游戏即可；ScoutMind 不会切换页面或点击游戏菜单。</span>
      <el-button size="small" :loading="busy" @click="start">开启后台同步</el-button>
      <el-button size="small" :loading="busy" @click="pause">暂停</el-button>
    </div>

    <ErrorState v-if="error" :error="error" @retry="load" />
    <div v-else-if="loading && !status" class="sm-text-sm sm-text-faint">正在读取后台同步状态…</div>
    <dl v-else class="bg-sync__grid">
      <div v-for="row in rows" :key="row.label">
        <dt>{{ row.label }}</dt>
        <dd>{{ row.value }}</dd>
      </div>
    </dl>

    <p v-if="status?.last_error" class="bg-sync__error">最近异常：{{ status.last_error }}</p>
    <p class="bg-sync__note">
      候选交易不等于已完成转会，已验证交易不等于 AI 已学习交易；数量全部来自数据库真实统计。
    </p>
  </SectionCard>
</template>

<style scoped>
.bg-sync__toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
  margin-bottom: 12px;
}

.bg-sync__phase {
  font-weight: 600;
}

.bg-sync__hint {
  flex: 1;
  min-width: 220px;
  font-size: 12px;
  color: var(--sm-text-faint, #8a8f98);
}

.bg-sync__grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 12px;
  margin: 0;
}

.bg-sync__grid dt {
  font-size: 12px;
  color: var(--sm-text-faint, #8a8f98);
}

.bg-sync__grid dd {
  margin: 2px 0 0;
  font-weight: 600;
}

.bg-sync__error {
  margin-top: 12px;
  color: #d9534f;
}

.bg-sync__note {
  margin-top: 12px;
  font-size: 12px;
  color: var(--sm-text-faint, #8a8f98);
}
</style>
