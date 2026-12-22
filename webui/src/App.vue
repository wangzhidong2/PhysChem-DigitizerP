<script setup>
import { computed, h, markRaw, onBeforeUnmount, onMounted, ref } from 'vue'
import {
  TitleBar, NavigationView, AutoSuggestBox, ImageIcon, TextBlock, ScrollViewer,
} from 'winuionweb'
import {
  state, startup, authStatus, openHome, openSettings, openModule,
} from './store.js'
import LoginView from './components/LoginView.vue'
import HomePage from './components/HomePage.vue'
import ModulePage from './components/ModulePage.vue'
import SettingsPage from './components/SettingsPage.vue'
import ConfirmDialog from './components/ConfirmDialog.vue'

// 桌面版风格：默认收起为窄图标栏，点击左上角汉堡按钮展开
const paneOpen = ref(false)
const now = ref(new Date())
let timer = null

const timeText = computed(() => {
  const p = (n) => String(n).padStart(2, '0')
  return p(now.value.getHours()) + ':' + p(now.value.getMinutes())
})
const dateText = computed(() => {
  const d = now.value
  return `${d.getMonth() + 1}月${d.getDate()}日 周${'日一二三四五六'[d.getDay()]}`
})
const auth = computed(() => authStatus())
const healthDot = computed(() => state.health.status === 'ok' ? 'ok' : state.health.status === 'err' ? 'err' : '')

const navItems = computed(() => {
  const iconTheme = state.theme === 'dark' ? 'dark' : 'light'
  return [
    { Tag: 'home', Icon: '\uE80F', Content: '主页' },
    { Type: 'NavigationViewItemHeader', Content: '实验模块', SelectsOnInvoked: false },
    ...state.modules.map((m) => ({
      Tag: m.key,
      Icon: markRaw(h(ImageIcon, {
        Source: `/api/modules/${encodeURIComponent(m.key)}/icon.svg?theme=${iconTheme}`,
        Width: 16,
        Height: 16,
      })),
      Content: m.name,
    })),
  ]
})

const SETTINGS_ITEM = { Tag: 'settings', Content: '设置', Icon: '\uE713' }

const selectedItem = computed(() => {
  if (state.page === 'settings') return SETTINGS_ITEM
  return navItems.value.find((item) => item.Tag === state.page) || navItems.value[0]
})

const pageTitle = computed(() => {
  if (state.page === 'home') return '主页'
  if (state.page === 'settings') return '设置'
  const m = state.modules.find((x) => x.key === state.page)
  return (m && m.name) || ''
})

function onNavItemInvoked(sender, args) {
  if (args?.IsSettingsInvoked) {
    openSettings()
    return
  }
  const tag = args?.InvokedItemContainer?.Tag
  if (!tag || tag === 'home') openHome()
  else openModule(tag)
}

function onSearchText(value) {
  state.searchQuery = value
  if (state.page !== 'home' && String(value || '').trim()) openHome()
}

function onKeydown(e) {
  if ((e.ctrlKey || e.metaKey) && String(e.key).toLowerCase() === 'k') {
    e.preventDefault()
    const input = document.querySelector('.titlebar-search input')
    if (input) { input.focus(); input.select() }
  }
}

onMounted(() => {
  startup()
  document.addEventListener('keydown', onKeydown)
  timer = setInterval(() => { now.value = new Date() }, 1000)
})
onBeforeUnmount(() => {
  clearInterval(timer)
  document.removeEventListener('keydown', onKeydown)
})
</script>

<template>
  <div class="app-shell">
    <LoginView v-if="state.loginVisible" />
    <div v-else class="app-frame">
      <TitleBar
        class="app-titlebar"
        Title="PhysChem-DigitizerP"
        :Subtitle="pageTitle"
        PreferredHeightOption="Tall"
        AutoRefreshDragRegions="True"
        :IsPaneToggleButtonVisible="true"
        :IsPaneOpen="paneOpen"
        :IsCaptionButtonsVisible="false"
        @PaneToggleRequested="paneOpen = !paneOpen">
        <TitleBar.Content>
          <AutoSuggestBox
            class="titlebar-search"
            :Text="state.searchQuery"
            PlaceholderText="搜索实验模块…"
            QueryIcon="Find"
            @update:Text="onSearchText" />
        </TitleBar.Content>
        <TitleBar.RightHeader>
          <div class="titlebar-status">
            <span class="tray-dot" :class="healthDot"></span>
            <TextBlock
              :Text="state.health.text"
              FontSize="12"
              Foreground="{ThemeResource TextFillColorSecondaryBrush}" />
            <span class="titlebar-sep" aria-hidden="true"></span>
            <span class="tray-dot" :class="auth.dot"></span>
            <TextBlock
              :Text="auth.text"
              FontSize="12"
              Foreground="{ThemeResource TextFillColorSecondaryBrush}" />
            <span class="titlebar-clock">
              <TextBlock :Text="timeText" FontSize="12" />
              <TextBlock
                :Text="dateText"
                FontSize="10"
                Foreground="{ThemeResource TextFillColorTertiaryBrush}" />
            </span>
          </div>
        </TitleBar.RightHeader>
      </TitleBar>

      <div class="app-content">
        <div class="app-nav-host">
          <NavigationView
            PaneDisplayMode="Auto"
            IsBackButtonVisible="Collapsed"
            :IsPaneToggleButtonVisible="false"
            :IsSettingsVisible="true"
            :IsTitleBarAutoPaddingEnabled="false"
            :OpenPaneLength="232"
            :SelectedItem="selectedItem"
            :MenuItemsSource="navItems"
            v-model:IsPaneOpen="paneOpen"
            @ItemInvoked="onNavItemInvoked">
            <ScrollViewer
              class="page-scroll"
              HorizontalScrollMode="Disabled"
              HorizontalScrollBarVisibility="Disabled"
              VerticalScrollMode="Auto"
              VerticalScrollBarVisibility="Auto">
              <div class="page-inner">
                <HomePage v-if="state.page === 'home'" />
                <SettingsPage v-else-if="state.page === 'settings'" />
                <ModulePage
                  v-else-if="state.moduleStates[state.page]"
                  :key="state.page"
                  :mod="state.moduleStates[state.page]" />
              </div>
            </ScrollViewer>
          </NavigationView>
        </div>
      </div>
    </div>

    <Transition name="toast">
      <div v-if="state.toast.visible" class="app-toast" role="status">
        <TextBlock :Text="state.toast.message" TextWrapping="Wrap" />
      </div>
    </Transition>
    <ConfirmDialog />
  </div>
</template>
