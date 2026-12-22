<script setup>
import { nextTick, onMounted, ref, watch } from 'vue'
import { ContentDialog } from 'winuionweb'
import { state } from '../store.js'

const dialog = ref(null)
let showing = false

async function openDialog(c) {
  if (!c || showing || !dialog.value) return
  showing = true
  try {
    const result = await dialog.value.ShowAsync()
    c.resolve(result === 'Primary')
  } catch (e) {
    c.resolve(false)
  } finally {
    showing = false
  }
}

watch(() => state.confirm, (c) => {
  if (!c) return
  nextTick(() => openDialog(state.confirm))
})

onMounted(() => {
  if (state.confirm) nextTick(() => openDialog(state.confirm))
})
</script>

<template>
  <ContentDialog
    ref="dialog"
    :Title="state.confirm?.title || ''"
    :Content="state.confirm?.message || ''"
    PrimaryButtonText="确认"
    CloseButtonText="取消"
    DefaultButton="Primary" />
</template>
