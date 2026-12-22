<script setup>
import { computed, ref, watch } from 'vue'
import { TextBlock, NumberBox, Button } from 'winuionweb'
import { toast, saveParam } from '../store.js'

const props = defineProps({
  win: { type: Object, required: true },
  field: { type: Object, required: true },
  points: { type: Array, default: () => [] },
})

const maxPoints = computed(() => props.field.max_points || 3)
const rows = ref([])
let lastServerSig = null

function toRows(points) {
  return (Array.isArray(points) ? points : []).map((p) => ({
    ph: Number(p[0]), adc: Number(p[1]),
  }))
}

function syncFromServer(points) {
  const sig = JSON.stringify(points || [])
  if (sig === lastServerSig) return
  lastServerSig = sig
  rows.value = toRows(points)
}

watch(() => [props.field.key, props.points], () => {
  syncFromServer(props.points)
}, { immediate: true, deep: true })

function addRow(p) {
  if (rows.value.length >= maxPoints.value) {
    toast('最多 ' + maxPoints.value + ' 组校准点')
    return
  }
  rows.value.push(p ? { ph: Number(p[0]), adc: Number(p[1]) } : { ph: NaN, adc: NaN })
}

function removeRow(i) {
  rows.value.splice(i, 1)
}

function resetDefault() {
  rows.value = toRows(props.field.default_points || []).slice(0, maxPoints.value)
}

function apply() {
  const vals = []
  rows.value.forEach((r) => {
    const ph = Number(r.ph)
    const adc = Number(r.adc)
    if (isFinite(ph) && isFinite(adc)) vals.push([ph, adc])
  })
  if (!vals.length) {
    toast('请至少填写一组校准点')
    return
  }
  saveParam(props.win, props.field, vals)
}
</script>

<template>
  <div class="param-field">
    <div class="param-row">
      <TextBlock class="param-label" :Text="field.label || '校准点'" />
    </div>
    <div class="param-point-head">
      <TextBlock class="param-point-col" :Text="field.ph_label || 'pH 值'" />
      <TextBlock class="param-point-col" :Text="field.adc_label || 'ADC 原始值'" />
      <TextBlock class="param-point-col param-point-col-op" Text="操作" TextAlignment="Center" />
    </div>
    <div class="param-points">
      <div v-for="(row, i) in rows" :key="i" class="param-point-row">
        <NumberBox :Value="row.ph" :PlaceholderText="field.ph_label || 'pH 值'"
                   :SmallChange="0.01" @update:Value="row.ph = $event" />
        <NumberBox :Value="row.adc" :PlaceholderText="field.adc_label || 'ADC 值'"
                   :SmallChange="1" @update:Value="row.adc = $event" />
        <Button Content="删除" @click="removeRow(i)" />
      </div>
    </div>
    <div class="param-pts-actions">
      <Button Content="＋ 添加点" :IsEnabled="rows.length < maxPoints" @click="addRow(null)" />
      <Button v-if="Array.isArray(field.default_points) && field.default_points.length"
              Content="载入默认" @click="resetDefault" />
      <Button Content="应用校准" Style="{StaticResource AccentButtonStyle}" @click="apply" />
    </div>
    <TextBlock v-if="field.hint" class="param-hint" TextWrapping="Wrap" :Text="field.hint" />
  </div>
</template>
