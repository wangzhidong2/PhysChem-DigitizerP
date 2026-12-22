/* ============================================================
   PhysChem 实验仪表盘 —— 数据与状态层（单窗口应用）
   与桌面版一致的「侧边导航 + 单页面」结构。
   ============================================================ */
import { reactive } from 'vue'

const TOKEN_KEY = 'pcd_token'
const FONT_CACHE_KEY = 'pcd_font'
const POLL_DETAIL_MS = 1000
const POLL_OVERVIEW_MS = 3000
const SERIES_LIMIT = 2000

export const APP_VERSION = '2.1.5'
const THEME_KEY = 'pcd_theme'

export const ACTION_LABEL = {
  start: '开始采集', stop: '停止采集', toggle: '开始/停止',
  clear: '清空数据', tare: '去皮', calibrate: '校准',
  zero_cal: '零点校准', cancel_zero_cal: '取消零点校准',
}

const MODULE_DESCS = {
  '超声波位移': '测量物体位移和运动轨迹',
  '超声波速度': '回声定位法测量物体速度',
  '力传感器': 'HX711 力/质量传感器测量',
  '温度传感器': 'DS18B20 温度采集与换算',
  '电压传感器': 'ADC 电压采集与分压换算',
  '电学综合': '电压/电流同步采集，计算电阻与电功率',
  'pH传感器': '测量溶液酸碱度',
  '电流传感器': 'ADC 原始数据采集',
}

export function moduleDesc(name) {
  return MODULE_DESCS[name] || '传感器数据采集'
}

const ICON_ALIAS = [
  [/ph/i, 'pH'], [/位移/, 'cm'], [/速度/, 'v'],
  [/电压/, 'V'], [/电流/, 'A'], [/力/, '力'], [/温度/, '℃'],
]

export function iconText(name, key) {
  const s = String(name || key || '?')
  for (const [re, txt] of ICON_ALIAS) {
    if (re.test(s)) return txt
  }
  const m = /^[A-Za-z0-9]{1,3}/.exec(s)
  if (m && /[A-Za-z]/.test(m[0])) return m[0]
  return s.slice(0, 1)
}

export function maskToken(t) {
  if (!t) return ''
  return t.length <= 4 ? '••••' : '••••' + t.slice(-4)
}

export function fmt(v) {
  v = Number(v)
  if (!isFinite(v)) return '—'
  const a = Math.abs(v)
  if (a >= 1000) return v.toFixed(0)
  if (a >= 1) return v.toFixed(2)
  return v.toPrecision(2)
}

function readToken() {
  try { return localStorage.getItem(TOKEN_KEY) || '' } catch (e) { return '' }
}

function writeToken(t) {
  try {
    if (t) localStorage.setItem(TOKEN_KEY, t)
    else localStorage.removeItem(TOKEN_KEY)
  } catch (e) { /* localStorage 不可用时仅本次会话有效 */ }
}

export const state = reactive({
  loginVisible: false,
  loginBusy: false,
  loginError: '',
  token: readToken(),
  tokenDraft: readToken(),
  authScope: 'auth',        // 'loopback' | 'off' | 'auth'
  authState: 'unknown',     // 'ok' | 'err' | 'unknown'
  tokenHint: { text: '', kind: '' },
  modules: [],
  page: 'home',             // 'home' | 'settings' | <module key>
  moduleStates: {},
  searchQuery: '',
  homeCategory: 'all',      // 'all' | 'physics' | 'chemistry'
  health: { status: 'unknown', text: '连接中…', info: '—' },
  web: {
    loaded: false, font: '', choices: [], font_embedded: false, font_name: '',
    lan_access: false, lan_available: true, lan_url: '', auth_enabled: false,
  },
  log: {
    loaded: false, enabled: false, level: 'info', max_entries: 5000,
    log_exists: false, log_size: 0,
  },
  lanBusy: false,
  logBusy: false,
  toast: { visible: false, message: '', id: 0 },
  confirm: null,
  theme: 'light',
  themeMode: 'system',      // 'system' | 'light' | 'dark'
  urlTokenApplied: false,
  pollingStarted: false,
})

let toastTimer = null
let toastHideTimer = null

export function toast(msg, ms = 2600) {
  state.toast.message = msg
  state.toast.visible = true
  state.toast.id += 1
  clearTimeout(toastTimer)
  clearTimeout(toastHideTimer)
  toastTimer = setTimeout(() => {
    state.toast.visible = false
    toastHideTimer = setTimeout(() => { state.toast.message = '' }, 300)
  }, ms)
}

export function confirmDialog(title, message) {
  return new Promise((resolve) => {
    state.confirm = {
      title,
      message,
      resolve: (ok) => {
        state.confirm = null
        resolve(ok)
      },
    }
  })
}

/* ---------- 访问密钥 ---------- */
export function setTokenHint(text, kind) {
  state.tokenHint.text = text
  state.tokenHint.kind = kind || ''
}

function handleAuthError(first) {
  setTokenHint('密钥缺失或错误：请提交正确的访问密钥后再操作', 'err')
  if (first) state.page = 'settings'
}

export function authStatus() {
  if (state.authScope !== 'auth') {
    return {
      dot: 'ok',
      text: state.authScope === 'loopback' ? '本机访问免密钥' : '鉴权已关闭',
    }
  }
  return state.token
    ? { dot: 'ok', text: '密钥 ' + maskToken(state.token) }
    : { dot: 'warn', text: '密钥未设置' }
}

/* ---------- 数据源（唯一出口） ---------- */
async function api(path, opts) {
  const init = Object.assign({}, opts || {})
  init.headers = Object.assign({ 'X-Auth-Token': state.token }, (opts && opts.headers) || {})
  let resp
  try {
    resp = await fetch(path, init)
  } catch (e) {
    throw new Error('无法连接数据接口')
  }
  if (resp.status === 401) {
    const first = state.authState !== 'err'
    state.authState = 'err'
    handleAuthError(first)
    throw new Error('访问密钥缺失或错误（点右上角「密钥」设置）')
  }
  if (!resp.ok) {
    let msg = 'HTTP ' + resp.status
    try { msg = (await resp.json()).message || msg } catch (e) { /* 保留默认 */ }
    throw new Error(msg)
  }
  state.authState = 'ok'
  return resp.json()
}

function jsonPost(path, body, method = 'POST') {
  return api(path, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
}

async function fetchWithToken(path, opts) {
  const init = Object.assign({}, opts || {})
  init.headers = Object.assign({ 'X-Auth-Token': state.token }, (opts && opts.headers) || {})
  return fetch(path, init)
}

export async function probeAuth() {
  let resp
  try {
    resp = await fetch('/api/auth/check', { headers: { 'X-Auth-Token': state.token } })
  } catch (e) {
    throw new Error('无法连接数据接口')
  }
  if (resp.status === 401) return { ok: false, scope: 'auth', auth_required: true }
  if (!resp.ok) throw new Error('HTTP ' + resp.status)
  return resp.json()
}

/* ---------- 字体 ---------- */
function fontStack(family) {
  const fallbacks = ['Microsoft YaHei', 'Segoe UI', 'sans-serif']
  const parts = []
  if (family) parts.push(`"${family}"`)
  fallbacks.forEach((f) => {
    if (f !== family) parts.push(f.includes(' ') ? `"${f}"` : f)
  })
  return parts.join(', ')
}

export function applyFont(family) {
  document.documentElement.style.setProperty('--app-font', fontStack(family))
  try { localStorage.setItem(FONT_CACHE_KEY, family || '') } catch (e) { /* 忽略 */ }
}

export function initFontCache() {
  try { applyFont(localStorage.getItem(FONT_CACHE_KEY) || '') } catch (e) { /* 忽略 */ }
}

/* ---------- 主题（跟随系统 / 浅色 / 深色） ---------- */
function systemPrefersDark() {
  return typeof matchMedia !== 'undefined' && matchMedia('(prefers-color-scheme: dark)').matches
}

export function applyTheme(mode) {
  const m = ['light', 'dark', 'system'].includes(mode) ? mode : 'system'
  const dark = m === 'dark' || (m === 'system' && systemPrefersDark())
  state.themeMode = m
  state.theme = dark ? 'dark' : 'light'
  const root = document.documentElement
  root.classList.toggle('theme-dark', dark)
  root.classList.toggle('theme-light', !dark)
  try { localStorage.setItem(THEME_KEY, m) } catch (e) { /* 忽略 */ }
}

export function setThemeMode(mode) {
  applyTheme(mode)
  const label = { light: '浅色', dark: '深色', system: '跟随系统' }[state.themeMode]
  toast('主题已切换：' + label)
}

export function initTheme() {
  let saved = 'system'
  try { saved = localStorage.getItem(THEME_KEY) || 'system' } catch (e) { /* 忽略 */ }
  applyTheme(saved)
  if (typeof matchMedia !== 'undefined') {
    const mq = matchMedia('(prefers-color-scheme: dark)')
    const onChange = () => { if (state.themeMode === 'system') applyTheme('system') }
    if (mq.addEventListener) mq.addEventListener('change', onChange)
    else if (mq.addListener) mq.addListener(onChange)
  }
}

/* ---------- 网页设置（字体 / 局域网） ---------- */
function syncLanUI(d) {
  const w = state.web
  w.lan_access = !!d.lan_access
  w.lan_available = d.lan_available !== false
  w.lan_url = d.lan_url || ''
  w.auth_enabled = !!d.auth_enabled
}

export function lanHintText() {
  const w = state.web
  if (w.lan_available === false) return '未检测到局域网网卡，无法开启'
  if (w.lan_access && w.lan_url) {
    return '同一网络设备访问：' + w.lan_url + (w.auth_enabled ? '（需密钥）' : '（已免密钥）')
  }
  return '开启后同一网络内的设备可访问本仪表盘；本机访问始终免密钥'
}

export async function refreshWebSettings() {
  let d
  try {
    d = await api('/api/settings/web')
  } catch (e) {
    return
  }
  const w = state.web
  w.loaded = true
  w.choices = d.choices || []
  w.font = d.font || ''
  w.font_embedded = !!d.font_embedded
  w.font_name = d.font_name || ''
  applyFont(w.font)
  syncLanUI(d)
}

async function pollLanState() {
  if (state.lanBusy) return
  try {
    const d = await api('/api/health')
    const lanChanged = !!d.lan_access !== state.web.lan_access
    const authChanged = !!d.auth_enabled !== (state.authScope === 'auth')
    if (lanChanged || authChanged) {
      refreshWebSettings()
      if (authChanged && state.pollingStarted) startEventStream()
    }
  } catch (e) { /* 服务重启瞬间失败属正常，下次轮询再试 */ }
}

export async function setLanAccess(want) {
  if (state.lanBusy) return
  state.lanBusy = true
  try {
    const d = await jsonPost('/api/settings/web', { lan_access: want })
    toast(d.message || (want ? '局域网访问已开启' : '局域网访问已关闭'))
  } catch (e) {
    toast('切换局域网访问失败：' + e.message)
  } finally {
    state.lanBusy = false
    refreshWebSettings()
    if (state.pollingStarted) startEventStream()
  }
}

export async function setFontFamily(family) {
  applyFont(family)
  try {
    await jsonPost('/api/settings/web', { font: family })
    state.web.font = family
    toast('字体已切换：' + (family || '系统默认'))
  } catch (e) {
    toast('字体未能保存到服务端：' + e.message)
    refreshWebSettings()
  }
}

/* ---------- 运行日志设置 ---------- */
export async function refreshLogSettings() {
  let d
  try {
    d = await api('/api/settings/log')
  } catch (e) {
    return
  }
  const l = state.log
  l.loaded = true
  l.enabled = !!d.enabled
  l.level = d.level || 'info'
  l.max_entries = d.max_entries || 5000
  l.log_exists = !!d.log_exists
  l.log_size = d.log_size || 0
}

export async function updateLogSettings(patch) {
  if (state.logBusy) return
  state.logBusy = true
  try {
    const d = await jsonPost('/api/settings/log', patch)
    toast(d.message || '日志设置已保存')
    await refreshLogSettings()
  } catch (e) {
    toast('日志设置保存失败：' + e.message)
    refreshLogSettings()
  } finally {
    state.logBusy = false
  }
}

export async function downloadLogs() {
  try {
    const resp = await fetchWithToken('/api/logs/download')
    if (!resp.ok) throw new Error('HTTP ' + resp.status)
    const blob = await resp.blob()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = 'logs.json'
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
  } catch (e) {
    toast('下载日志失败：' + e.message)
  }
}

export async function exportCsv(mod) {
  if (!mod) return
  try {
    const resp = await fetchWithToken(`/api/modules/${encodeURIComponent(mod.key)}/export.csv`)
    if (!resp.ok) {
      let msg = 'HTTP ' + resp.status
      try { msg = (await resp.json()).message || msg } catch (e) { /* 保留默认 */ }
      throw new Error(msg)
    }
    const blob = await resp.blob()
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `${mod.key}.csv`
    document.body.appendChild(a)
    a.click()
    a.remove()
    URL.revokeObjectURL(url)
    toast('已导出实验数据 CSV')
  } catch (e) {
    toast('导出失败：' + e.message)
  }
}

/* ---------- 服务状态与模块列表 ---------- */
export function moduleOf(key) {
  return state.modules.find((m) => m.key === key) || { key, name: key }
}

export async function refreshHealth() {
  try {
    const d = await api('/api/health')
    state.health.status = 'ok'
    state.health.text = '服务正常'
    if (d.scope && d.scope !== state.authScope) state.authScope = d.scope
    const scopeText = d.scope === 'loopback' ? '本机免密钥'
      : d.scope === 'off' ? '局域网免密钥'
        : d.scope === 'auth' ? '局域网需密钥' : ''
    state.health.info =
      `运行 ${Math.round(d.uptime_s || 0)} 秒 · 模块 ${d.modules_n} 个 · `
      + `局域网访问${d.lan_access ? '开启' : '关闭'}`
      + (scopeText ? ` · ${scopeText}` : '')
  } catch (e) {
    state.health.status = 'err'
    state.health.text = '未连接'
    state.health.info = '无法连接数据接口：' + e.message
  }
}

export async function refreshModules() {
  try {
    const d = await api('/api/modules')
    state.modules = d.modules || []
    state.modules.forEach((m) => {
      const st = state.moduleStates[m.key]
      if (st && m.name) st.name = m.name
    })
  } catch (e) {
    toast('模块列表读取失败：' + e.message)
  }
}

export async function refreshOverview() {
  await Promise.allSettled([refreshHealth(), refreshModules()])
}

/* ---------- 单页面导航 ---------- */
export function moduleState(key) {
  let st = state.moduleStates[key]
  if (!st) {
    const m = moduleOf(key)
    st = reactive({
      key,
      name: m.name || key,
      snapshot: null,
      series: null,
      channels: [],
      error: '',
      busy: false,
      busyCmd: false,
      settings: null,
      settingsAt: 0,
      settingsBusy: false,
      paramBusy: false,
      currentCid: null,
    })
    state.moduleStates[key] = st
  }
  return state.moduleStates[key]
}

export function openHome() {
  state.page = 'home'
}

export function openSettings() {
  state.page = 'settings'
}

export function openModule(key) {
  const mod = moduleState(key)
  state.page = key
  refreshModule(mod)
  loadSettings(mod, mod.currentCid)
}

/* ---------- 模块数据刷新 ---------- */
export async function refreshModule(mod) {
  if (!mod || mod.busy) return
  mod.busy = true
  try {
    const key = encodeURIComponent(mod.key)
    const [snap, series, channels] = await Promise.all([
      api(`/api/modules/${key}`),
      api(`/api/modules/${key}/series?limit=${SERIES_LIMIT}`),
      api(`/api/modules/${key}/channels`),
    ])
    const m = state.modules.find((x) => x.key === mod.key)
    if (m) {
      m.connected = snap.connected
      m.collecting = snap.collecting
      m.total_points = snap.total_points
      m.name = snap.name || m.name
    }
    if (snap.name) mod.name = snap.name
    mod.snapshot = snap
    mod.series = series
    mod.channels = (channels && channels.channels) || []
    mod.error = ''
    maybeRefreshSettings(mod)
  } catch (e) {
    mod.error = '读取失败：' + e.message
  } finally {
    mod.busy = false
  }
}

export function refreshActiveModule() {
  const mod = state.moduleStates[state.page]
  if (mod) refreshModule(mod)
}

/* ---------- 参数设置（动态 schema） ---------- */
function paramsHasFocus() {
  const a = document.activeElement
  if (!a) return false
  const pane = document.querySelector('.win-params-body')
  if (!pane || !pane.contains(a)) return false
  return /^(INPUT|TEXTAREA|SELECT|BUTTON)$/.test(a.tagName)
}

export async function loadSettings(mod, cid) {
  if (!mod || mod.settingsBusy) return
  mod.settingsBusy = true
  try {
    let url = `/api/modules/${encodeURIComponent(mod.key)}/settings`
    if (cid !== undefined && cid !== null && cid !== '') {
      url += `?channel_id=${encodeURIComponent(cid)}`
    }
    const d = await api(url)
    mod.settings = d
    mod.settingsAt = Date.now()
    if (d.channel_id !== undefined && d.channel_id !== null) {
      mod.currentCid = d.channel_id
    } else {
      const first = (d.channels || [])[0]
      mod.currentCid = first ? first.id : null
    }
  } catch (e) {
    mod.settings = { schema: [], channels: [], values: {}, channel_values: {}, error: e.message }
  } finally {
    mod.settingsBusy = false
  }
}

function maybeRefreshSettings(mod) {
  if (!mod || mod.settingsBusy || mod.paramBusy) return
  if (paramsHasFocus()) return
  if (Date.now() - (mod.settingsAt || 0) < 2000) return
  loadSettings(mod, mod.currentCid)
}

export function selectSettingsChannel(mod, cid) {
  mod.currentCid = cid
  loadSettings(mod, cid)
}

export async function saveParam(mod, field, value) {
  if (!mod || mod.paramBusy) return
  mod.paramBusy = true
  const payload = { key: field.key, value }
  if (field.scope === 'channel' && mod.currentCid !== null && mod.currentCid !== undefined) {
    payload.channel_id = mod.currentCid
  }
  try {
    const d = await jsonPost(`/api/modules/${encodeURIComponent(mod.key)}/settings`, payload)
    if (d.schema) {
      mod.settings = Object.assign({}, mod.settings, d)
      mod.settingsAt = Date.now()
    } else {
      await loadSettings(mod, mod.currentCid)
    }
    toast(d.message || ((field.label || field.key) + ' 已保存'))
    scheduleOverview()
  } catch (e) {
    toast('参数保存失败：' + e.message)
    await loadSettings(mod, mod.currentCid)
  } finally {
    mod.paramBusy = false
  }
}

/* ---------- 控制动作 / 通道管理 ---------- */
export async function sendAction(mod, action) {
  if (!mod || mod.busyCmd) return
  mod.busyCmd = true
  const generic = ['start', 'stop', 'toggle'].includes(action)
  const url = generic
    ? `/api/modules/${encodeURIComponent(mod.key)}/collect`
    : `/api/modules/${encodeURIComponent(mod.key)}/command`
  try {
    const d = await jsonPost(url, { action })
    toast(d.message || '已执行：' + (ACTION_LABEL[action] || action))
    await refreshModule(mod)
  } catch (e) {
    toast('命令失败：' + e.message)
  } finally {
    mod.busyCmd = false
  }
}

export async function channelRequest(mod, path, method, body) {
  if (!mod || mod.busyCmd) return
  mod.busyCmd = true
  try {
    const d = await api(path, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: body === null || body === undefined ? undefined : JSON.stringify(body),
    })
    toast(d.message || '已更新')
    await refreshModule(mod)
  } catch (e) {
    toast('操作失败：' + e.message)
    await refreshModule(mod)
  } finally {
    mod.busyCmd = false
  }
}

export function updateChannel(mod, ch, fields) {
  if (ch.id === undefined || ch.id === null) return
  return channelRequest(mod,
    `/api/modules/${encodeURIComponent(mod.key)}/channels/${ch.id}`,
    'PATCH', fields)
}

export function addChannel(mod) {
  const n = ((mod.channels && mod.channels.length) || 0) + 1
  return channelRequest(mod, `/api/modules/${encodeURIComponent(mod.key)}/channels`,
    'POST', { name: '通道' + n, mode: '模拟器', connect: true })
}

export async function removeChannel(mod, ch) {
  const ok = await confirmDialog('删除通道', `确认删除「${ch.name}」？此操作不可撤销。`)
  if (!ok) return
  return channelRequest(mod,
    `/api/modules/${encodeURIComponent(mod.key)}/channels/${ch.id}`,
    'DELETE', null)
}

export function connectChannel(mod, ch) {
  return channelRequest(mod,
    `/api/modules/${encodeURIComponent(mod.key)}/channels/${ch.id}/connect`,
    'POST', null)
}

export function disconnectChannel(mod, ch) {
  return channelRequest(mod,
    `/api/modules/${encodeURIComponent(mod.key)}/channels/${ch.id}/disconnect`,
    'POST', null)
}

/* ---------- 实时事件（SSE）与轮询 ---------- */
let sse = null
let sseAlive = false
let lastKernelEventAt = 0
const dirtyKeys = new Set()
const eventTimers = new Map()
let overviewTimer = null
const timers = []

export function startEventStream() {
  if (typeof EventSource === 'undefined') return
  if (sse) {
    try { sse.close() } catch (e) { /* 忽略 */ }
    sse = null
  }
  let url = '/api/events'
  const tok = state.token
  if (tok) url += '?token=' + encodeURIComponent(tok)
  try {
    sse = new EventSource(url)
  } catch (e) {
    sse = null
    return
  }
  sse.addEventListener('open', () => { sseAlive = true })
  sse.addEventListener('error', () => { sseAlive = false })
  sse.addEventListener('reset', () => {
    sseAlive = true
    refreshOverview()
    refreshActiveModule()
  })
  sse.addEventListener('kernel', (ev) => {
    sseAlive = true
    lastKernelEventAt = Date.now()
    let data
    try { data = JSON.parse(ev.data || '{}') } catch (e) { return }
    onKernelEvent(data)
  })
}

function onKernelEvent(ev) {
  const kind = ev.kind || ''
  if (kind === 'error') {
    const m = moduleOf(ev.key)
    toast(((m && m.name) || ev.key || '模块') + ' 设备错误：' +
      ((ev.data && ev.data.message) || '未知错误'))
  }
  if (kind === 'channels_changed' || kind === 'collection_changed' ||
      kind === 'channel_state' || kind === 'error') {
    scheduleOverview()
  }
  if (ev.key) scheduleModuleRefresh(ev.key)
}

export function scheduleOverview() {
  if (overviewTimer) return
  overviewTimer = setTimeout(() => {
    overviewTimer = null
    refreshOverview()
  }, 500)
}

function scheduleModuleRefresh(key, delay) {
  if (state.page !== key) return
  const mod = state.moduleStates[key]
  if (!mod) return
  if (document.hidden) {
    dirtyKeys.add(key)
    return
  }
  if (eventTimers.has(key)) return
  eventTimers.set(key, setTimeout(() => {
    eventTimers.delete(key)
    if (state.page !== key) return
    if (mod.busy) { scheduleModuleRefresh(key, 150); return }
    refreshModule(mod)
  }, delay === undefined ? 120 : delay))
}

function onVisibility() {
  if (document.hidden) return
  if (dirtyKeys.size) {
    const keys = [...dirtyKeys]
    dirtyKeys.clear()
    keys.forEach((k) => scheduleModuleRefresh(k))
  }
  if (sse && sse.readyState === 2) startEventStream()
}

export function startPolling() {
  if (state.pollingStarted) return
  state.pollingStarted = true
  refreshOverview()
  refreshWebSettings()
  refreshLogSettings()
  startEventStream()
  document.addEventListener('visibilitychange', onVisibility)
  timers.push(setInterval(refreshOverview, POLL_OVERVIEW_MS))
  timers.push(setInterval(pollLanState, POLL_OVERVIEW_MS))
  timers.push(setInterval(() => {
    if (document.hidden) return
    if (sseAlive && Date.now() - lastKernelEventAt < 5000) return
    refreshActiveModule()
  }, POLL_DETAIL_MS))
}

/* ---------- 登录与启动 ---------- */
export function showLogin(errText) {
  state.loginVisible = true
  state.loginBusy = false
  state.loginError = errText || ''
}

export function putTokenInUrl(t) {
  try {
    const p = new URLSearchParams(location.search)
    p.set('token', t)
    history.replaceState(null, '', location.pathname + '?' + p.toString() + location.hash)
  } catch (e) { /* 忽略 */ }
}

export function enterDashboard() {
  state.authScope = 'auth'
  state.tokenDraft = state.token
  updateAuthHint()
  startPolling()
  refreshOverview()
}

export function enterDashboardNoAuth(scope) {
  state.authScope = scope || 'loopback'
  state.loginVisible = false
  state.tokenDraft = state.token
  updateAuthHint()
  startPolling()
}

function updateAuthHint() {
  if (state.authScope === 'loopback') {
    setTokenHint('本机访问免密钥：读写均可直接操作（局域网设备才需要密钥）')
  } else if (state.authScope === 'off') {
    setTokenHint('局域网访问鉴权已关闭：读写操作均无需密钥')
  } else if (state.token) {
    setTokenHint('已保存密钥 ' + maskToken(state.token) + '，局域网访问已通过校验', 'ok')
  }
}

export async function submitToken(v) {
  const t = String(v || '').trim()
  state.token = t
  state.tokenDraft = t
  writeToken(t)
  state.authState = 'unknown'
  if (t) {
    toast('密钥已保存，正在重新校验…')
    setTokenHint('已提交密钥 ' + maskToken(t) + '，正在校验…')
  } else {
    toast('已清除保存的密钥')
    setTokenHint('已清除密钥：从局域网访问将无法通过校验（本机访问不受影响）')
  }
  if (state.pollingStarted) startEventStream()
  await refreshOverview()
  refreshActiveModule()
  if (!t) return
  if (state.authState === 'err') return
  setTokenHint('已保存密钥 ' + maskToken(t) + '，局域网访问已通过校验', 'ok')
}

export async function doLogin(v) {
  const value = String(v || '').trim()
  state.loginError = ''
  if (!value) {
    state.loginError = '请输入访问密钥'
    return
  }
  state.loginBusy = true
  try {
    const resp = await fetch('/api/auth/check', { headers: { 'X-Auth-Token': value } })
    if (resp.status === 401) throw new Error('密钥不正确，请重新输入')
    if (!resp.ok) throw new Error('服务异常（HTTP ' + resp.status + '）')
    state.token = value
    writeToken(value)
    state.tokenDraft = value
    putTokenInUrl(value)
    state.authState = 'ok'
    state.loginVisible = false
    enterDashboard()
    toast('登录成功：地址已带上密钥，刷新或分享链接可直接进入')
  } catch (e) {
    state.loginError = e.message
  } finally {
    state.loginBusy = false
  }
}

export async function startup() {
  try {
    const t = new URLSearchParams(location.search).get('token')
    if (t) {
      state.token = t
      state.tokenDraft = t
      writeToken(t)
      state.urlTokenApplied = true
    }
  } catch (e) { /* 忽略 */ }
  let auth
  try {
    auth = await probeAuth()
  } catch (e) {
    showLogin('无法连接数据接口：' + e.message)
    return
  }
  const scope = auth.scope || (auth.auth_enabled ? 'auth' : 'off')
  if (scope !== 'auth') {
    enterDashboardNoAuth(scope)
    return
  }
  state.authScope = 'auth'
  if (auth.ok) {
    state.loginVisible = false
    enterDashboard()
    if (state.urlTokenApplied) {
      setTimeout(() => toast('已通过链接自动登录，可直接控制实验'), 400)
    }
    return
  }
  showLogin()
}
