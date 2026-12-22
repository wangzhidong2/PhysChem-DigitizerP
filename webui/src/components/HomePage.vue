<script setup>
import { computed, ref } from 'vue'
import {
  TextBlock, StackPanel, Border, Button, ToggleSwitch,
  FontIcon, InfoBar,
} from 'winuionweb'
import {
  state, openModule, openSettings, setLanAccess, lanHintText, authStatus,
  moduleDesc, refreshOverview, APP_VERSION, toast,
} from '../store.js'
import AppIcon from './AppIcon.vue'

const CHEMISTRY = new Set(['ph_sensor'])
const copiedKey = ref('')

const query = computed(() => String(state.searchQuery || '').trim().toLowerCase())

const filtered = computed(() => {
  return state.modules.filter((m) => {
    if (!query.value) return true
    const hay = (m.name + ' ' + m.key + ' ' + moduleDesc(m.name)).toLowerCase()
    return hay.includes(query.value)
  })
})
const physics = computed(() => filtered.value.filter((m) => !CHEMISTRY.has(m.key)))
const chemistry = computed(() => filtered.value.filter((m) => CHEMISTRY.has(m.key)))
const totalShown = computed(() => physics.value.length + chemistry.value.length)

const stats = computed(() => {
  const mods = state.modules || []
  return {
    modules: mods.length,
    connected: mods.filter((m) => m.connected).length,
    collecting: mods.filter((m) => m.collecting).length,
    points: mods.reduce((sum, m) => sum + (m.total_points || 0), 0),
  }
})

const localUrl = computed(() => {
  try { return window.location.origin } catch (e) { return 'http://127.0.0.1:8765' }
})
const lanUrl = computed(() => state.web.lan_url || '')
const auth = computed(() => authStatus())
const serviceOk = computed(() => state.health.status === 'ok')
const serviceText = computed(() => {
  if (state.health.status === 'ok') return '运行中'
  if (state.health.status === 'err') return '未连接'
  return '连接中'
})

function dotClass(m) {
  return m.collecting ? 'collecting' : (m.connected ? 'on' : '')
}
function statusText(m) {
  return (m.collecting ? '采集中' : (m.connected ? '已连接' : '未连接')) + ' · ' + (m.total_points || 0) + ' 点'
}

function clearSearch() {
  state.searchQuery = ''
}

function onLanToggle(args) {
  if (state.lanBusy) return
  setLanAccess(!!(args && args.IsOn))
}

async function copyText(text, key) {
  if (!text) return
  let ok = false
  try {
    await navigator.clipboard.writeText(text)
    ok = true
  } catch (e) { /* 回退到 execCommand */ }
  if (!ok) {
    try {
      const ta = document.createElement('textarea')
      ta.value = text
      ta.style.position = 'fixed'
      ta.style.opacity = '0'
      document.body.appendChild(ta)
      ta.select()
      ok = document.execCommand('copy')
      ta.remove()
    } catch (e) { ok = false }
  }
  if (ok) {
    copiedKey.value = key
    setTimeout(() => { if (copiedKey.value === key) copiedKey.value = '' }, 1600)
  } else {
    toast('复制失败，请手动选择地址')
  }
}

function openDashboard() {
  window.open(localUrl.value, '_blank', 'noopener')
}

function openLink(url) {
  window.open(url, '_blank', 'noopener')
}
</script>

<template>
  <div class="home-layout">
    <div class="home-main">
      <!-- 应用信息头部 -->
      <div class="home-hero">
        <div class="hero-logo">
          <img src="/icon.svg" alt="PhysChem-DigitizerP" draggable="false" />
        </div>
        <div class="hero-info">
          <div class="hero-title-row">
            <TextBlock class="hero-title" Text="PhysChem-DigitizerP" />
            <span class="hero-pill">v{{ APP_VERSION }}</span>
          </div>
          <TextBlock
            class="hero-subtitle"
            Foreground="{ThemeResource TextFillColorSecondaryBrush}"
            Text="低成本 · 高精度 物理化学实验数据采集系统" />
        </div>
        <div class="hero-actions">
          <Button
            Style="{StaticResource SubtleButtonStyle}"
            title="查看项目主页与仓库地址"
            @click="openLink('https://gitcode.com/PhysChem-Digitizer/PhysChem-DigitizerP-Core')">
            <StackPanel Orientation="Horizontal" Spacing="6">
              <FontIcon Glyph="&#xE946;" FontSize="14" />
              <TextBlock Text="项目信息" />
            </StackPanel>
          </Button>
          <Button
            Style="{StaticResource SubtleButtonStyle}"
            title="打开使用说明（README）"
            @click="openLink('https://gitcode.com/PhysChem-Digitizer/PhysChem-DigitizerP-Core/blob/main/README.md')">
            <StackPanel Orientation="Horizontal" Spacing="6">
              <FontIcon Glyph="&#xE736;" FontSize="14" />
              <TextBlock Text="使用说明" />
            </StackPanel>
          </Button>
        </div>
      </div>

      <!-- 物理实验模块 -->
      <template v-if="physics.length">
        <div class="section-head">
          <TextBlock class="section-title" Text="物理实验模块" />
          <span class="count-pill">{{ physics.length }} 个</span>
        </div>
        <div class="module-grid">
          <div
            v-for="m in physics"
            :key="m.key"
            class="module-tile"
            role="button"
            tabindex="0"
            :aria-label="m.name"
            :title="'打开 ' + m.name"
            @click="openModule(m.key)"
            @keydown.enter.prevent="openModule(m.key)"
            @keydown.space.prevent="openModule(m.key)">
            <span class="tile-state-dot" :class="dotClass(m)" :title="statusText(m)"></span>
            <Border
              class="tile-icon"
              Background="{ThemeResource CardBackgroundFillColorSecondaryBrush}"
              BorderBrush="{ThemeResource CardStrokeColorDefaultBrush}"
              BorderThickness="1"
              CornerRadius="{StaticResource ControlCornerRadius}">
              <AppIcon :name="m.name" :module-key="m.key" />
            </Border>
            <div class="tile-name">{{ m.name }}</div>
            <div class="tile-desc">{{ moduleDesc(m.name) }}</div>
            <div class="tile-status" :class="{ active: m.collecting }">{{ statusText(m) }}</div>
          </div>
        </div>
      </template>

      <!-- 化学实验模块 -->
      <template v-if="chemistry.length">
        <div class="section-head">
          <TextBlock class="section-title" Text="化学实验模块" />
          <span class="count-pill">{{ chemistry.length }} 个</span>
        </div>
        <div class="module-grid">
          <div
            v-for="m in chemistry"
            :key="m.key"
            class="module-tile"
            role="button"
            tabindex="0"
            :aria-label="m.name"
            :title="'打开 ' + m.name"
            @click="openModule(m.key)"
            @keydown.enter.prevent="openModule(m.key)"
            @keydown.space.prevent="openModule(m.key)">
            <span class="tile-state-dot" :class="dotClass(m)" :title="statusText(m)"></span>
            <Border
              class="tile-icon"
              Background="{ThemeResource CardBackgroundFillColorSecondaryBrush}"
              BorderBrush="{ThemeResource CardStrokeColorDefaultBrush}"
              BorderThickness="1"
              CornerRadius="{StaticResource ControlCornerRadius}">
              <AppIcon :name="m.name" :module-key="m.key" />
            </Border>
            <div class="tile-name">{{ m.name }}</div>
            <div class="tile-desc">{{ moduleDesc(m.name) }}</div>
            <div class="tile-status" :class="{ active: m.collecting }">{{ statusText(m) }}</div>
          </div>
        </div>
      </template>

      <Border
        v-if="!totalShown"
        class="empty-card"
        Background="{ThemeResource CardBackgroundFillColorDefaultBrush}"
        BorderBrush="{ThemeResource CardStrokeColorDefaultBrush}"
        BorderThickness="1"
        CornerRadius="{StaticResource OverlayCornerRadius}"
        Padding="24">
        <StackPanel Spacing="10" HorizontalAlignment="Center">
          <TextBlock
            Style="{StaticResource BodyStrongTextBlockStyle}"
            TextAlignment="Center"
            Text="没有找到匹配的模块" />
          <TextBlock
            Style="{StaticResource CaptionTextBlockStyle}"
            Foreground="{ThemeResource TextFillColorSecondaryBrush}"
            TextAlignment="Center"
            Text="请更换搜索关键词后重试。" />
          <Button Content="清除搜索" HorizontalAlignment="Center" @click="clearSearch" />
        </StackPanel>
      </Border>
    </div>

    <!-- 右侧数据接口栏（桌面版布局） -->
    <aside class="home-rail">
      <div class="rail-card">
        <div class="rail-card-head">
          <div class="rail-head-title">
            <FontIcon Glyph="&#xE774;" FontSize="15" />
            <TextBlock Style="{StaticResource BodyStrongTextBlockStyle}" Text="数据接口" />
          </div>
          <div class="rail-head-status">
            <span class="status-dot" :class="serviceOk ? 'on' : 'err'"></span>
            <span class="rail-status-text">{{ serviceText }}</span>
            <ToggleSwitch
              :IsOn="state.web.lan_access"
              :IsEnabled="!state.lanBusy && state.web.lan_available"
              OnContent=""
              OffContent=""
              :title="state.web.lan_access ? '关闭局域网访问' : '开启局域网访问'"
              VerticalAlignment="Center"
              @Toggled="onLanToggle" />
          </div>
        </div>
        <TextBlock
          class="rail-intro"
          Foreground="{ThemeResource TextFillColorSecondaryBrush}"
          TextWrapping="Wrap"
          Text="把实验数据开放给 AI Agent 与浏览器仪表盘" />

        <div class="rail-field">
          <div class="rail-field-label">
            <TextBlock Text="本机" FontSize="13" />
          </div>
          <div class="rail-addr-row">
            <div class="rail-addr" :title="localUrl">{{ localUrl }}</div>
            <Button
              :Content="copiedKey === 'local' ? '已复制' : '复制'"
              title="复制本机地址"
              @click="copyText(localUrl, 'local')" />
          </div>
        </div>

        <div class="rail-field">
          <div class="rail-switch-row">
            <TextBlock Text="局域网访问" FontSize="13" />
            <ToggleSwitch
              :IsOn="state.web.lan_access"
              :IsEnabled="!state.lanBusy && state.web.lan_available"
              OnContent="开启"
              OffContent="关闭"
              @Toggled="onLanToggle" />
          </div>
          <TextBlock
            class="rail-hint"
            Foreground="{ThemeResource TextFillColorSecondaryBrush}"
            TextWrapping="Wrap"
            :Text="lanHintText()" />
        </div>

        <div v-if="lanUrl && state.web.lan_access" class="rail-field">
          <div class="rail-field-label">
            <TextBlock Text="局域网" FontSize="13" />
          </div>
          <div class="rail-addr-row">
            <div class="rail-addr" :title="lanUrl">{{ lanUrl }}</div>
            <Button
              :Content="copiedKey === 'lan' ? '已复制' : '复制'"
              title="复制局域网地址"
              @click="copyText(lanUrl, 'lan')" />
          </div>
        </div>

        <div class="rail-field rail-auth-row">
          <span class="status-dot" :class="auth.dot"></span>
          <TextBlock
            class="rail-hint"
            Foreground="{ThemeResource TextFillColorSecondaryBrush}"
            TextWrapping="Wrap"
            :Text="auth.text" />
        </div>

        <div class="rail-actions">
          <Button @click="openDashboard">
            <StackPanel Orientation="Horizontal" Spacing="6">
              <FontIcon Glyph="&#xE774;" FontSize="14" />
              <TextBlock Text="在浏览器打开" />
            </StackPanel>
          </Button>
          <Button @click="refreshOverview">
            <StackPanel Orientation="Horizontal" Spacing="6">
              <FontIcon Glyph="&#xE72C;" FontSize="14" />
              <TextBlock Text="刷新状态" />
            </StackPanel>
          </Button>
        </div>
      </div>

      <div class="rail-card">
        <div class="rail-card-head">
          <div class="rail-head-title">
            <FontIcon Glyph="&#xE9D9;" FontSize="15" />
            <TextBlock Style="{StaticResource BodyStrongTextBlockStyle}" Text="运行状态" />
          </div>
          <span class="rail-status-text">{{ state.health.text }}</span>
        </div>
        <div class="rail-stat-list">
          <div class="rail-stat-row">
            <span>实验模块</span>
            <strong>{{ stats.modules }} 个</strong>
          </div>
          <div class="rail-stat-row">
            <span>已连接通道</span>
            <strong>{{ stats.connected }} 个</strong>
          </div>
          <div class="rail-stat-row">
            <span>正在采集</span>
            <strong>{{ stats.collecting }} 个</strong>
          </div>
          <div class="rail-stat-row">
            <span>累计数据点</span>
            <strong>{{ stats.points }}</strong>
          </div>
        </div>
        <div class="rail-actions">
          <Button @click="openSettings">
            <StackPanel Orientation="Horizontal" Spacing="6">
              <FontIcon Glyph="&#xE713;" FontSize="14" />
              <TextBlock Text="仪表盘设置" />
            </StackPanel>
          </Button>
        </div>
      </div>

      <InfoBar
        v-if="state.health.status === 'err'"
        :IsOpen="true"
        :IsClosable="false"
        Severity="Error"
        Title="服务未连接"
        :Message="state.health.info" />
    </aside>
  </div>
</template>
