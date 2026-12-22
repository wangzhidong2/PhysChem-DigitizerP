<script setup>
import { computed } from 'vue'
import {
  TextBlock, StackPanel, Border, Button, InfoBar, ProgressRing, FontIcon,
} from 'winuionweb'
import {
  state, ACTION_LABEL, fmt, sendAction, addChannel, exportCsv,
} from '../store.js'
import AppIcon from './AppIcon.vue'
import ChannelList from './ChannelList.vue'
import ParamForm from './ParamForm.vue'
import ModuleChart from './ModuleChart.vue'

const props = defineProps({
  mod: { type: Object, required: true },
})

const snap = computed(() => props.mod.snapshot)
const actions = computed(() => (snap.value && snap.value.actions) || [])
const collecting = computed(() => !!(snap.value && snap.value.collecting))
const totalPoints = computed(() => (snap.value && snap.value.total_points) || 0)

const stateText = computed(() => {
  const s = snap.value
  if (!s) return '读取中…'
  return s.collecting ? '采集中' : (s.connected ? '已连接' : '未连接')
})

const latestText = computed(() => {
  const s = snap.value
  if (!s || !s.latest || s.latest.y === undefined) return '—'
  const yLabel = s.y_label || ''
  const m = /\(([^()]*)\)\s*$/.exec(yLabel)
  const unit = m ? ' ' + m[1] : ''
  return fmt(s.latest.y) + unit
})

const stateLine = computed(() => {
  const s = snap.value
  if (!s) return '—'
  return (s.collecting ? '采集中' : '已停止') + (s.connected ? '' : ' · 未连接')
})

const actionList = computed(() => {
  return actions.value.filter((a) => Object.prototype.hasOwnProperty.call(ACTION_LABEL, a))
})
const otherActions = computed(() => actionList.value.filter(
  (a) => !['start', 'stop', 'toggle', 'clear'].includes(a)))

const canStart = computed(() => actions.value.includes('start'))
const canStop = computed(() => actions.value.includes('stop'))
const canToggle = computed(() => actions.value.includes('toggle') && !canStart.value && !canStop.value)
const canClear = computed(() => actions.value.includes('clear'))

const chartTitle = computed(() => {
  const base = props.mod.name || ''
  return base.replace(/传感器$/, '') + '-时间曲线'
})

const axisHint = computed(() => {
  const s = snap.value
  if (!s) return ''
  return [s.x_label, s.y_label].filter(Boolean).join(' / ')
})

function dotClass() {
  const s = snap.value
  if (!s) return ''
  return s.collecting ? 'collecting' : (s.connected ? 'on' : '')
}
</script>

<template>
  <div class="module-page">
    <!-- 页面标题 -->
    <div class="module-title-row">
      <div class="module-title-left">
        <Border
          class="module-head-icon"
          Background="{ThemeResource CardBackgroundFillColorDefaultBrush}"
          BorderBrush="{ThemeResource CardStrokeColorDefaultBrush}"
          BorderThickness="1"
          CornerRadius="{StaticResource OverlayCornerRadius}">
          <AppIcon :name="mod.name" :module-key="mod.key" />
        </Border>
        <StackPanel Spacing="2" VerticalAlignment="Center">
          <TextBlock class="module-page-title" :Text="mod.name" />
          <StackPanel Orientation="Horizontal" Spacing="6">
            <span class="status-dot" :class="dotClass()"></span>
            <TextBlock
              Style="{StaticResource BodyTextBlockStyle}"
              Foreground="{ThemeResource TextFillColorSecondaryBrush}"
              :Text="stateText" />
          </StackPanel>
        </StackPanel>
      </div>
    </div>

    <!-- 实时数据摘要 -->
    <div class="metric-grid">
      <Border
        class="metric-card"
        Background="{ThemeResource CardBackgroundFillColorDefaultBrush}"
        BorderBrush="{ThemeResource CardStrokeColorDefaultBrush}"
        BorderThickness="1"
        CornerRadius="{StaticResource OverlayCornerRadius}"
        Padding="14,10">
        <StackPanel Spacing="2">
          <TextBlock
            Style="{StaticResource CaptionTextBlockStyle}"
            Foreground="{ThemeResource TextFillColorSecondaryBrush}"
            Text="最新值" />
          <TextBlock class="metric-value" TextTrimming="CharacterEllipsis" :Text="latestText" />
        </StackPanel>
      </Border>
      <Border
        class="metric-card"
        Background="{ThemeResource CardBackgroundFillColorDefaultBrush}"
        BorderBrush="{ThemeResource CardStrokeColorDefaultBrush}"
        BorderThickness="1"
        CornerRadius="{StaticResource OverlayCornerRadius}"
        Padding="14,10">
        <StackPanel Spacing="2">
          <TextBlock
            Style="{StaticResource CaptionTextBlockStyle}"
            Foreground="{ThemeResource TextFillColorSecondaryBrush}"
            Text="状态" />
          <TextBlock class="metric-value" TextTrimming="CharacterEllipsis" :Text="stateLine" />
        </StackPanel>
      </Border>
      <Border
        class="metric-card"
        Background="{ThemeResource CardBackgroundFillColorDefaultBrush}"
        BorderBrush="{ThemeResource CardStrokeColorDefaultBrush}"
        BorderThickness="1"
        CornerRadius="{StaticResource OverlayCornerRadius}"
        Padding="14,10">
        <StackPanel Spacing="2">
          <TextBlock
            Style="{StaticResource CaptionTextBlockStyle}"
            Foreground="{ThemeResource TextFillColorSecondaryBrush}"
            Text="数据点" />
          <TextBlock class="metric-value" :Text="String(snap ? totalPoints : '—')" />
        </StackPanel>
      </Border>
      <Border
        class="metric-card"
        Background="{ThemeResource CardBackgroundFillColorDefaultBrush}"
        BorderBrush="{ThemeResource CardStrokeColorDefaultBrush}"
        BorderThickness="1"
        CornerRadius="{StaticResource OverlayCornerRadius}"
        Padding="14,10">
        <StackPanel Spacing="2">
          <TextBlock
            Style="{StaticResource CaptionTextBlockStyle}"
            Foreground="{ThemeResource TextFillColorSecondaryBrush}"
            Text="Y 轴" />
          <TextBlock class="metric-value" TextTrimming="CharacterEllipsis" :Text="(snap && snap.y_label) || '—'" />
        </StackPanel>
      </Border>
    </div>

    <InfoBar
      v-if="mod.error"
      :IsOpen="true"
      :IsClosable="false"
      Severity="Error"
      Title="读取失败"
      :Message="mod.error" />

    <!-- 双栏主体：左设置 / 右图表 -->
    <div class="module-columns">
      <div class="module-side">
        <div class="section-card">
          <div class="section-card-head">
            <div class="section-card-title">
              <FontIcon Glyph="&#xE71B;" FontSize="15" />
              <TextBlock Style="{StaticResource BodyStrongTextBlockStyle}" Text="连接控制" />
            </div>
            <Button
              Content="＋ 新建连接"
              title="新增一路模拟器通道并立即连接"
              @click="addChannel(mod)" />
          </div>
          <ChannelList :win="mod" />
        </div>

        <div class="section-card">
          <div class="section-card-head">
            <div class="section-card-title">
              <FontIcon Glyph="&#xE713;" FontSize="15" />
              <TextBlock Style="{StaticResource BodyStrongTextBlockStyle}" Text="参数设置" />
            </div>
          </div>
          <ParamForm :win="mod" />
        </div>

        <div v-if="otherActions.length" class="section-card">
          <div class="section-card-head">
            <div class="section-card-title">
              <FontIcon Glyph="&#xE90F;" FontSize="15" />
              <TextBlock Style="{StaticResource BodyStrongTextBlockStyle}" Text="模块操作" />
            </div>
          </div>
          <div class="op-actions">
            <Button
              v-for="a in otherActions"
              :key="a"
              :Content="ACTION_LABEL[a]"
              :IsEnabled="!mod.busyCmd"
              @click="sendAction(mod, a)" />
          </div>
        </div>
      </div>

      <Border
        class="chart-card"
        Background="{ThemeResource CardBackgroundFillColorDefaultBrush}"
        BorderBrush="{ThemeResource CardStrokeColorDefaultBrush}"
        BorderThickness="1"
        CornerRadius="{StaticResource OverlayCornerRadius}">
        <div class="chart-card-inner">
          <div class="chart-card-head">
            <div class="chart-head-left">
              <TextBlock class="chart-title" :Text="chartTitle" />
              <TextBlock
                class="chart-subtitle"
                Foreground="{ThemeResource TextFillColorSecondaryBrush}"
                :Text="axisHint" />
            </div>
            <div class="chart-actions">
              <Button
                v-if="canStart"
                Style="{StaticResource AccentButtonStyle}"
                :IsEnabled="!mod.busyCmd && !collecting"
                @click="sendAction(mod, 'start')">
                <StackPanel Orientation="Horizontal" Spacing="6">
                  <FontIcon Glyph="&#xE768;" FontSize="13" />
                  <TextBlock Text="开始采集" />
                </StackPanel>
              </Button>
              <Button
                v-if="canStop"
                :IsEnabled="!mod.busyCmd && collecting"
                @click="sendAction(mod, 'stop')">
                <StackPanel Orientation="Horizontal" Spacing="6">
                  <FontIcon Glyph="&#xE71A;" FontSize="13" />
                  <TextBlock Text="停止采集" />
                </StackPanel>
              </Button>
              <Button
                v-if="canToggle"
                :IsEnabled="!mod.busyCmd"
                @click="sendAction(mod, 'toggle')">
                {{ ACTION_LABEL.toggle }}
              </Button>
              <Button
                :IsEnabled="totalPoints > 0"
                title="导出 CSV 实验数据"
                @click="exportCsv(mod)">
                <StackPanel Orientation="Horizontal" Spacing="6">
                  <FontIcon Glyph="&#xE74E;" FontSize="13" />
                  <TextBlock Text="保存数据" />
                </StackPanel>
              </Button>
              <Button
                v-if="canClear"
                :IsEnabled="!mod.busyCmd && totalPoints > 0"
                @click="sendAction(mod, 'clear')">
                <StackPanel Orientation="Horizontal" Spacing="6">
                  <FontIcon Glyph="&#xE74D;" FontSize="13" />
                  <TextBlock Text="清除数据" />
                </StackPanel>
              </Button>
            </div>
          </div>
          <div class="chart-wrap">
            <ModuleChart :series="mod.series" :snapshot="mod.snapshot" :dark="state.theme === 'dark'" />
            <div v-if="!mod.snapshot && !mod.error" class="chart-loading">
              <ProgressRing :IsActive="true" Width="32" Height="32" />
              <TextBlock
                Style="{StaticResource CaptionTextBlockStyle}"
                Foreground="{ThemeResource TextFillColorSecondaryBrush}"
                Text="正在读取模块数据…" />
            </div>
          </div>
        </div>
      </Border>
    </div>
  </div>
</template>
