<script setup>
import { computed, ref, watch } from 'vue'
import {
  TextBlock, StackPanel, SettingsCard, PasswordBox, Button, ToggleSwitch,
  ComboBox, NumberBox, InfoBar,
} from 'winuionweb'
import {
  state, toast, submitToken, setLanAccess, lanHintText,
  setFontFamily, updateLogSettings, refreshLogSettings, downloadLogs, maskToken,
  setThemeMode,
} from '../store.js'

const tokenDraft = ref(state.token)
watch(() => state.token, (v) => { tokenDraft.value = v })

const THEMES = [
  { value: 'system', label: '跟随系统' },
  { value: 'light', label: '浅色' },
  { value: 'dark', label: '深色' },
]
const themeLabels = THEMES.map((t) => t.label)
const themeIndex = computed(() => {
  const i = THEMES.findIndex((t) => t.value === state.themeMode)
  return i < 0 ? 0 : i
})
const themeTouched = ref(false)
function onThemeChange(sender, args) {
  if (!themeTouched.value) return
  themeTouched.value = false
  const label = args && args.AddedItems ? args.AddedItems[0] : ''
  const item = THEMES.find((t) => t.label === label)
  if (!item || item.value === state.themeMode) return
  setThemeMode(item.value)
}

const LOG_LEVELS = [
  { value: 'warning', label: '简略（仅警告/错误）' },
  { value: 'info', label: '标准（应用事件）' },
  { value: 'debug', label: '详细（含串口数据）' },
]
const logLevelLabels = LOG_LEVELS.map((l) => l.label)
const logLevelIndex = computed(() => {
  const i = LOG_LEVELS.findIndex((l) => l.value === state.log.level)
  return i < 0 ? 1 : i
})

const fontLabels = computed(() => state.web.choices.map((c) => c.label))
const fontIndex = computed(() => {
  const i = state.web.choices.findIndex((c) => c.value === state.web.font)
  return i < 0 ? 0 : i
})

const tokenHint = computed(() => {
  if (state.tokenHint.text) return { text: state.tokenHint.text, kind: state.tokenHint.kind }
  if (state.authScope === 'loopback') return { text: '本机访问免密钥；从局域网打开才需要密钥', kind: '' }
  if (state.authScope === 'off') return { text: '局域网访问鉴权已关闭：读写操作均无需密钥', kind: '' }
  return { text: '本机访问免密钥；从局域网打开才需要密钥', kind: '' }
})

const logHint = computed(() => {
  const l = state.log
  if (l.log_exists) {
    const size = l.log_size ? `（${(l.log_size / 1024).toFixed(1)} KB）` : ''
    return `开关控制是否写入 logs.json${size}；控制台始终显示运行日志`
  }
  return '暂无 logs.json：开启日志并产生记录后即可下载'
})

const fontHint = computed(() => {
  const w = state.web
  if (!w.loaded) return '正在读取字体设置…'
  return w.font_embedded
    ? `内嵌字体 ${w.font_name} 由服务端提供，手机等未安装该字体的设备也能正常显示`
    : '内嵌字体文件缺失，已回退系统字体（检查 assets/fonts/ 是否随程序分发）'
})

const fontTouched = ref(false)
const logLevelTouched = ref(false)

function submit() {
  submitToken(tokenDraft.value)
}

function openRepo() {
  window.open('https://gitcode.com/PhysChem-Digitizer/PhysChem-DigitizerP-Core', '_blank', 'noopener')
}

function onLanToggle(args) {
  if (state.lanBusy) return
  setLanAccess(!!(args && args.IsOn))
}

function onFontChange(sender, args) {
  if (!fontTouched.value) return
  fontTouched.value = false
  const label = args && args.AddedItems ? args.AddedItems[0] : ''
  const choice = state.web.choices.find((c) => c.label === label)
  if (!choice || choice.value === state.web.font) return
  setFontFamily(choice.value)
}

function onLogToggle(args) {
  if (state.logBusy) return
  updateLogSettings({ enabled: !!(args && args.IsOn) })
}

function onLogLevelChange(sender, args) {
  if (!logLevelTouched.value) return
  logLevelTouched.value = false
  const label = args && args.AddedItems ? args.AddedItems[0] : ''
  const item = LOG_LEVELS.find((l) => l.label === label)
  if (!item || item.value === state.log.level) return
  updateLogSettings({ level: item.value })
}

function onLogMaxChange(sender, args) {
  if (state.logBusy) return
  const n = Math.round(Number(args && args.NewValue))
  if (!isFinite(n) || n < 100 || n > 200000) {
    toast('最大条数须为 100~200000 的整数')
    refreshLogSettings()
    return
  }
  if (n === state.log.max_entries) return
  updateLogSettings({ max_entries: n })
}
</script>

<template>
  <StackPanel class="page-stack" Spacing="20">
    <StackPanel Spacing="4">
      <TextBlock Style="{StaticResource TitleTextBlockStyle}" Text="设置" />
      <TextBlock
        Style="{StaticResource BodyTextBlockStyle}"
        Foreground="{ThemeResource TextFillColorSecondaryBrush}"
        TextWrapping="Wrap"
        Text="管理访问密钥、局域网访问、仪表盘外观与运行日志。" />
    </StackPanel>

    <InfoBar
      v-if="tokenHint.kind === 'err'"
      :IsOpen="true"
      :IsClosable="false"
      Severity="Error"
      Title="访问密钥"
      :Message="tokenHint.text" />

    <StackPanel class="settings-section" Spacing="4" @keydown.enter="submit">
      <TextBlock
        class="settings-section-title"
        Style="{StaticResource SubtitleTextBlockStyle}"
        Text="访问" />
      <SettingsCard
        Header="访问密钥"
        Description="本机回环访问免密钥；来自局域网的访问需要密钥。提交后立即保存并重新校验。"
        :IsActionIconVisible="false">
        <StackPanel Orientation="Horizontal" Spacing="8" VerticalAlignment="Center">
          <PasswordBox
            :Password="tokenDraft"
            PlaceholderText="输入局域网访问密钥"
            Width="240"
            @update:Password="tokenDraft = $event" />
          <Button Content="提交" Style="{StaticResource AccentButtonStyle}" @click="submit" />
        </StackPanel>
      </SettingsCard>
      <TextBlock
        class="settings-hint"
        :class="tokenHint.kind"
        Style="{StaticResource CaptionTextBlockStyle}"
        TextWrapping="Wrap"
        :Text="tokenHint.text" />
      <TextBlock
        v-if="state.authScope === 'auth'"
        class="settings-hint"
        Style="{StaticResource CaptionTextBlockStyle}"
        Foreground="{ThemeResource TextFillColorSecondaryBrush}"
        :Text="'当前密钥：' + (state.token ? maskToken(state.token) : '未设置')" />

      <SettingsCard
        Header="局域网访问"
        :Description="lanHintText()"
        :IsActionIconVisible="false">
        <ToggleSwitch
          :IsOn="state.web.lan_access"
          :IsEnabled="!state.lanBusy && state.web.lan_available"
          OnContent="开启"
          OffContent="关闭"
          VerticalAlignment="Center"
          @Toggled="onLanToggle" />
      </SettingsCard>
    </StackPanel>

    <StackPanel class="settings-section" Spacing="4">
      <TextBlock
        class="settings-section-title"
        Style="{StaticResource SubtitleTextBlockStyle}"
        Text="外观" />
      <SettingsCard
        Header="主题"
        Description="选择浅色、深色，或跟随操作系统外观自动切换。"
        :IsActionIconVisible="false">
        <div
          @pointerdown.capture="themeTouched = true"
          @keydown.capture="themeTouched = true">
          <ComboBox
            :ItemsSource="themeLabels"
            :SelectedIndex="themeIndex"
            MinWidth="220"
            @SelectionChanged="onThemeChange" />
        </div>
      </SettingsCard>
      <SettingsCard
        Header="仪表盘字体"
        :Description="fontHint"
        :IsActionIconVisible="false">
        <div
          @pointerdown.capture="fontTouched = true"
          @keydown.capture="fontTouched = true">
          <ComboBox
            :ItemsSource="fontLabels"
            :SelectedIndex="fontIndex"
            :IsEnabled="state.web.loaded"
            PlaceholderText="仪表盘字体"
            MinWidth="220"
            @SelectionChanged="onFontChange" />
        </div>
      </SettingsCard>
    </StackPanel>

    <StackPanel class="settings-section" Spacing="4">
      <TextBlock
        class="settings-section-title"
        Style="{StaticResource SubtitleTextBlockStyle}"
        Text="运行日志" />
      <SettingsCard
        Header="写入 logs.json"
        Description="开关控制是否把运行日志写入 logs.json；控制台始终显示运行日志。"
        :IsActionIconVisible="false">
        <ToggleSwitch
          :IsOn="state.log.enabled"
          :IsEnabled="state.log.loaded && !state.logBusy"
          OnContent="开启"
          OffContent="关闭"
          VerticalAlignment="Center"
          @Toggled="onLogToggle" />
      </SettingsCard>
      <SettingsCard
        Header="日志详细度"
        Description="标准模式记录应用事件；详细模式包含串口数据。"
        :IsActionIconVisible="false">
        <div
          @pointerdown.capture="logLevelTouched = true"
          @keydown.capture="logLevelTouched = true">
          <ComboBox
            :ItemsSource="logLevelLabels"
            :SelectedIndex="logLevelIndex"
            :IsEnabled="state.log.enabled"
            MinWidth="220"
            @SelectionChanged="onLogLevelChange" />
        </div>
      </SettingsCard>
      <SettingsCard
        Header="最大保留条数"
        Description="logs.json 最多保留的记录条数（100~200000）。"
        :IsActionIconVisible="false">
        <NumberBox
          :Value="state.log.max_entries"
          :Minimum="100"
          :Maximum="200000"
          :SmallChange="100"
          :IsEnabled="state.log.enabled"
          Width="160"
          VerticalAlignment="Center"
          @ValueChanged="onLogMaxChange" />
      </SettingsCard>
      <SettingsCard
        Header="下载日志"
        :Description="logHint"
        :IsActionIconVisible="false">
        <Button
          Content="下载 logs.json"
          Style="{StaticResource AccentButtonStyle}"
          :IsEnabled="state.log.log_exists"
          VerticalAlignment="Center"
          @click="downloadLogs" />
      </SettingsCard>
    </StackPanel>

    <StackPanel class="settings-section" Spacing="4">
      <TextBlock
        class="settings-section-title"
        Style="{StaticResource SubtitleTextBlockStyle}"
        Text="关于" />
      <SettingsCard
        Header="服务信息"
        :Description="state.health.info"
        :IsActionIconVisible="false">
        <TextBlock
          Style="{StaticResource CaptionTextBlockStyle}"
          Foreground="{ThemeResource TextFillColorSecondaryBrush}"
          TextAlignment="Right"
          Text="内核：PhysChem-DigitizerP-Core" />
      </SettingsCard>
      <SettingsCard
        Header="项目主页"
        Description="PhysChem-DigitizerP-Core：仅保留实验内核与无头接口的开源仓库。"
        :IsActionIconVisible="false">
        <Button
          Content="打开 GitCode 仓库"
          VerticalAlignment="Center"
          @click="openRepo" />
      </SettingsCard>
      <SettingsCard
        Header="界面组件"
        Description="浏览器仪表盘使用 Vue 3 与 WinUI on Web 组件库构建，图表使用 Apache ECharts。"
        :IsActionIconVisible="false" />
    </StackPanel>
  </StackPanel>
</template>
