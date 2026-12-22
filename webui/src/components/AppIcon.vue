<script setup>
import { computed, ref } from 'vue'
import { state, iconText } from '../store.js'

const props = defineProps({
  name: { type: String, default: '' },
  moduleKey: { type: String, required: true },
})
const failed = ref(false)
const src = computed(() =>
  `/api/modules/${encodeURIComponent(props.moduleKey)}/icon.svg?theme=${state.theme === 'dark' ? 'dark' : 'light'}`)
const fallback = computed(() => iconText(props.name, props.moduleKey))
</script>

<template>
  <img v-if="!failed" :src="src" :alt="name || moduleKey" class="module-icon"
       draggable="false" @error="failed = true" />
  <span v-else class="icon-fallback">{{ fallback }}</span>
</template>
