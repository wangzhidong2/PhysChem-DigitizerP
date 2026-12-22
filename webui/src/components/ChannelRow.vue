<script setup>
import { computed, ref, watch } from 'vue'
import {
  Border, StackPanel, TextBlock, TextBox, ComboBox, NumberBox, Button,
} from 'winuionweb'
import { toast, updateChannel, disconnectChannel, removeChannel } from '../store.js'

const props = defineProps({
  win: { type: Object, required: true },
  ch: { type: Object, required: true },
})

const conn = computed(() => props.win.snapshot?.connection || {})
const modes = computed(() => {
  const m = conn.value.modes
  if (Array.isArray(m) && m.length) return m
  return [{ text: '有线串口', enabled: true }, { text: '模拟器', enabled: true }]
})
const modeLabels = computed(() => modes.value.map((m) => m.text))
const modeLabel = computed(() => (props.ch.mode === 'simulator' ? '模拟器' : '有线串口'))
const modeIndex = computed(() => {
  const i = modeLabels.value.indexOf(modeLabel.value)
  return i < 0 ? 0 : i
})
const isSerial = computed(() => modeLabel.value.includes('串口'))
const channelColor = computed(() => props.ch.color || '#0078d4')

const ports = computed(() => {
  const list = Array.isArray(conn.value.ports) ? conn.value.ports.slice() : []
  const cur = props.ch.port
  if (cur && cur !== '无可用串口' && !list.includes(cur)) list.unshift(cur)
  return list
})
const portLabels = computed(() => ports.value.length ? ports.value : ['（无可用串口）'])
const portIndex = computed(() => {
  if (!ports.value.length) return 0
  const i = ports.value.indexOf(props.ch.port)
  return i < 0 ? 0 : i
})

const name = ref(props.ch.name || '')
const nameFocused = ref(false)
watch(() => props.ch.name, (v) => { if (!nameFocused.value) name.value = v || '' })

function commitName() {
  nameFocused.value = false
  const value = String(name.value || '').trim()
  if (!value || value === props.ch.name) { name.value = props.ch.name || ''; return }
  updateChannel(props.win, props.ch, { name: value })
}

function onColorChange(e) {
  const value = e && e.target ? e.target.value : ''
  if (!/^#[0-9a-fA-F]{6}$/.test(value) || value === props.ch.color) return
  updateChannel(props.win, props.ch, { color: value })
}

function onModeChanged(sender, args) {
  if (props.ch.id === undefined || props.ch.id === null) return
  const label = args && args.AddedItems ? args.AddedItems[0] : ''
  if (!label || label === modeLabel.value) return
  updateChannel(props.win, props.ch, { mode: label })
}

function onPortChanged(sender, args) {
  if (props.ch.id === undefined || props.ch.id === null) return
  const label = args && args.AddedItems ? args.AddedItems[0] : ''
  if (!label || label === '（无可用串口）' || label === props.ch.port) return
  updateChannel(props.win, props.ch, { port: label })
}

function onRateChanged(sender, args) {
  const n = Math.max(10, Math.round(Number(args && args.NewValue) || 10))
  if (n === Number(props.ch.sample_interval_ms)) return
  updateChannel(props.win, props.ch, { sample_interval_ms: n })
}

function onConnect() {
  if (props.ch.connected) {
    disconnectChannel(props.win, props.ch)
    return
  }
  const port = props.ch.port || (ports.value[0] || '')
  if (isSerial.value && (!port || port === '无可用串口')) {
    toast('请选择串口后再连接')
    return
  }
  updateChannel(props.win, props.ch, {
    mode: modeLabel.value,
    port: isSerial.value ? port : '',
    connect: true,
  })
}

function onRemove() {
  removeChannel(props.win, props.ch)
}
</script>

<template>
  <Border
    class="channel-row"
    :class="{ 'channel-connected': !!ch.connected }"
    Background="{ThemeResource CardBackgroundFillColorSecondaryBrush}"
    BorderBrush="{ThemeResource ControlStrokeColorDefaultBrush}"
    BorderThickness="1"
    CornerRadius="{StaticResource ControlCornerRadius}"
    Padding="10">
    <StackPanel Spacing="8">
      <div class="ch-line ch-top">
        <input
          type="color"
          class="ch-color-input"
          :value="channelColor"
          title="通道颜色"
          @change="onColorChange" />
        <TextBox
          class="ch-name"
          :Text="name"
          PlaceholderText="通道名称"
          title="通道名称"
          @update:Text="name = $event"
          @GotFocus="nameFocused = true"
          @LostFocus="commitName" />
        <Button
          class="ch-connect-btn"
          :Content="ch.connected ? '断开' : '连接'"
          :Style="ch.connected ? undefined : '{StaticResource AccentButtonStyle}'"
          @click="onConnect" />
        <Button class="ch-remove-btn" Content="删除" title="删除通道" @click="onRemove" />
      </div>
      <div class="ch-line ch-controls">
        <ComboBox
          :ItemsSource="modeLabels"
          :SelectedIndex="modeIndex"
          title="连接方式"
          Width="100"
          @SelectionChanged="onModeChanged" />
        <ComboBox
          v-show="isSerial"
          :ItemsSource="portLabels"
          :SelectedIndex="portIndex"
          title="串口设备"
          Width="108"
          @SelectionChanged="onPortChanged" />
        <div class="ch-interval">
          <NumberBox
            :Value="Number(ch.sample_interval_ms)"
            :Minimum="10"
            :SmallChange="10"
            title="采样间隔（ms）"
            Width="92"
            @ValueChanged="onRateChanged" />
          <TextBlock class="ch-unit" Text="ms" FontSize="12" />
        </div>
      </div>
    </StackPanel>
  </Border>
</template>
