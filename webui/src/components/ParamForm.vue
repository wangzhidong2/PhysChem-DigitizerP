<script setup>
import { computed } from 'vue'
import {
  TextBlock, ComboBox, ToggleSwitch, NumberBox,
} from 'winuionweb'
import { saveParam, selectSettingsChannel } from '../store.js'
import PointsEditor from './PointsEditor.vue'

const props = defineProps({
  win: { type: Object, required: true },
})

const settings = computed(() => props.win.settings)
const schema = computed(() => {
  const s = settings.value
  return s && Array.isArray(s.schema) ? s.schema : []
})
const channels = computed(() => (settings.value && settings.value.channels) || [])
const values = computed(() => (settings.value && settings.value.values) || {})
const channelValues = computed(() => (settings.value && settings.value.channel_values) || {})
const hasChannelScope = computed(() => schema.value.some((s) => s.scope === 'channel'))
const channelNames = computed(() => channels.value.map((c) => c.name))
const channelIndex = computed(() => {
  const cid = settings.value ? settings.value.channel_id : null
  const target = cid !== undefined && cid !== null ? cid : props.win.currentCid
  const i = channels.value.findIndex((c) => c.id === target)
  return i < 0 ? 0 : i
})
const moduleFields = computed(() => schema.value.filter((f) => f.scope === 'module'))
const channelFields = computed(() => schema.value.filter((f) => f.scope === 'channel'))

function optValue(o) {
  return (o && typeof o === 'object' && Object.prototype.hasOwnProperty.call(o, 'value')) ? o.value : o
}
function optLabel(o) {
  return (o && typeof o === 'object' && o.label !== undefined) ? String(o.label) : String(o)
}
function selectLabels(field) {
  return (field.options || []).map(optLabel)
}
function selectIndex(field, vals) {
  const cur = vals[field.key]
  const opts = field.options || []
  const i = opts.findIndex((o) => String(optValue(o)) === String(cur))
  return i < 0 ? 0 : i
}
function onSelect(field, vals, sender, args) {
  const label = args && args.AddedItems ? args.AddedItems[0] : ''
  const opt = (field.options || []).find((o) => optLabel(o) === label)
  if (!opt) return
  const value = optValue(opt)
  if (String(value) === String(vals[field.key])) return
  saveParam(props.win, field, value)
}
function onToggle(field, vals, e) {
  const value = !!(e && e.IsOn)
  if (!!vals[field.key] === value) return
  saveParam(props.win, field, value)
}
function onNumber(field, vals, args) {
  if (!args) return
  const value = Number(args.NewValue)
  if (!isFinite(value)) return
  if (Number(vals[field.key]) === value) return
  saveParam(props.win, field, value)
}
function onChannelChange(sender, args) {
  const label = args && args.AddedItems ? args.AddedItems[0] : ''
  const ch = channels.value.find((c) => c.name === label)
  if (!ch) return
  const cur = channels.value[channelIndex.value]
  if (cur && cur.id === ch.id) return
  selectSettingsChannel(props.win, ch.id)
}
</script>

<template>
  <div class="param-body win-params-body" :class="{ saving: win.paramBusy }">
    <template v-if="!settings">
      <TextBlock Style="{StaticResource CaptionTextBlockStyle}"
                 Foreground="{ThemeResource TextFillColorSecondaryBrush}" Text="读取中…" />
    </template>
    <template v-else-if="settings.error">
      <TextBlock class="param-hint err" :Text="'参数读取失败：' + settings.error" TextWrapping="Wrap" />
    </template>
    <template v-else-if="!schema.length">
      <TextBlock Style="{StaticResource CaptionTextBlockStyle}"
                 Foreground="{ThemeResource TextFillColorSecondaryBrush}"
                 TextWrapping="Wrap" Text="该模块无专属参数；采样间隔请在通道管理中调整。" />
    </template>
    <template v-else>
      <div v-if="hasChannelScope" class="param-row">
        <TextBlock class="param-label" Text="当前通道" />
        <ComboBox :ItemsSource="channelNames" :SelectedIndex="channelIndex"
                  MinWidth="150" @SelectionChanged="onChannelChange" />
      </div>

      <template v-if="moduleFields.length">
        <TextBlock class="param-group-title" Text="模块参数" />
        <div v-for="f in moduleFields" :key="f.key" class="param-field">
          <PointsEditor v-if="f.type === 'points'" :win="win" :field="f"
                        :points="values[f.key] || []" />
          <template v-else>
            <div class="param-row">
              <TextBlock class="param-label" :Text="f.label || f.key" />
              <template v-if="f.type === 'select'">
                <ComboBox :ItemsSource="selectLabels(f)" :SelectedIndex="selectIndex(f, values)"
                          MinWidth="150" @SelectionChanged="(s, a) => onSelect(f, values, s, a)" />
              </template>
              <template v-else-if="f.type === 'boolean'">
                <ToggleSwitch :IsOn="!!values[f.key]"
                              @Toggled="(e) => onToggle(f, values, e)" />
              </template>
              <template v-else>
                <NumberBox :Value="Number(values[f.key])"
                           :Minimum="f.min !== undefined ? Number(f.min) : -Infinity"
                           :Maximum="f.max !== undefined ? Number(f.max) : Infinity"
                           :SmallChange="f.step !== undefined ? Number(f.step) : 1"
                           Width="140" @ValueChanged="(s, a) => onNumber(f, values, a)" />
              </template>
              <TextBlock v-if="f.unit" class="param-unit" :Text="f.unit" />
            </div>
            <TextBlock v-if="f.hint" class="param-hint" TextWrapping="Wrap" :Text="f.hint" />
          </template>
        </div>
      </template>

      <template v-if="channelFields.length">
        <TextBlock class="param-group-title" Text="当前通道参数" />
        <div v-for="f in channelFields" :key="f.key" class="param-field">
          <PointsEditor v-if="f.type === 'points'" :win="win" :field="f"
                        :points="channelValues[f.key] || []" />
          <template v-else>
            <div class="param-row">
              <TextBlock class="param-label" :Text="f.label || f.key" />
              <template v-if="f.type === 'select'">
                <ComboBox :ItemsSource="selectLabels(f)" :SelectedIndex="selectIndex(f, channelValues)"
                          MinWidth="150" @SelectionChanged="(s, a) => onSelect(f, channelValues, s, a)" />
              </template>
              <template v-else-if="f.type === 'boolean'">
                <ToggleSwitch :IsOn="!!channelValues[f.key]"
                              @Toggled="(e) => onToggle(f, channelValues, e)" />
              </template>
              <template v-else>
                <NumberBox :Value="Number(channelValues[f.key])"
                           :Minimum="f.min !== undefined ? Number(f.min) : -Infinity"
                           :Maximum="f.max !== undefined ? Number(f.max) : Infinity"
                           :SmallChange="f.step !== undefined ? Number(f.step) : 1"
                           Width="140" @ValueChanged="(s, a) => onNumber(f, channelValues, a)" />
              </template>
              <TextBlock v-if="f.unit" class="param-unit" :Text="f.unit" />
            </div>
            <TextBlock v-if="f.hint" class="param-hint" TextWrapping="Wrap" :Text="f.hint" />
          </template>
        </div>
      </template>

      <div class="param-status" :class="win.paramBusy ? '' : 'ok'">
        {{ win.paramBusy ? '保存中…' : '设置会自动保存并立即生效' }}
      </div>
    </template>
  </div>
</template>
