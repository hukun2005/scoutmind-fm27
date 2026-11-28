<script setup lang="ts">
/** Trust badge: one of the seven global data-trust states, always with its Chinese label. */

import { computed } from 'vue'
import AppTag from './AppTag.vue'
import { trustMeta } from '../utils/trust'

const props = withDefaults(
  defineProps<{
    /** Raw state from the backend trust summary. */
    state: string
    /** Override text; defaults to the state label. */
    label?: string
    /** Show the explanation as a tooltip title. */
    explain?: boolean
  }>(),
  { label: undefined, explain: true },
)

const meta = computed(() => trustMeta(props.state))
</script>

<template>
  <AppTag
    :label="label ?? meta.label"
    :tone="meta.tone"
    :title="explain ? meta.description : undefined"
    :data-trust-state="state"
  />
</template>
