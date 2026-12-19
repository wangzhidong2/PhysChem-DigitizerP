/* ============================================================
   PhysChem 实验仪表盘 —— 桌面式前端
   零依赖（仅本地 echarts.min.js）：模块图标 / 窗口 / 任务栏 / 密钥提交
   数据源统一封装在 api() 一处，将来换 SSE 只改这里。
   ============================================================ */
'use strict';

const POLL_DETAIL_MS = 1000;   // 单窗口数据轮询间隔
const POLL_OVERVIEW_MS = 3000; // 服务状态 + 模块列表轮询间隔
const SERIES_LIMIT = 2000;     // 序列降采样点数
const TOKEN_KEY = 'pcd_token';
const THEME_CACHE_KEY = 'pcd_theme_mode';
const ACCENT_CACHE_KEY = 'pcd_accent_color';
const ACCENT_PRESETS_DEFAULT = ['#0078d4', '#009688', '#107c10', '#ff8c00',
  '#e81123', '#8764b8', '#607d8b'];

const $ = (id) => document.getElementById(id);
const desktopEl = $('desktop');
const iconsEl = $('desktop-icons');
const windowsEl = $('windows');
const taskbarAppsEl = $('taskbar-apps');
const panelEl = $('panel');
const panelModulesEl = $('panel-modules');
const startBtn = $('start-btn');
const authBtn = $('auth-btn');
const tokenInput = $('token');
const tokenSubmitBtn = $('token-submit');
const tokenHintEl = $('token-hint');
const healthDot = $('health-dot');
const healthText = $('health-text');
const authDot = $('auth-dot');
const authText = $('auth-text');
const serviceInfoEl = $('service-info');
const fontSelectEl = $('font-select');
const fontHintEl = $('font-hint');
const themeSegmentedEl = $('theme-segmented');
const accentSwatchesEl = $('accent-swatches');
const accentInputEl = $('accent-color');
const tokenRegenBtn = $('token-regen');
const tokenRegenHintEl = $('token-regen-hint');
const aboutVersionEl = $('about-version');
const logSwitchEl = $('log-switch');
const logStateEl = $('log-state');
const logLevelEl = $('log-level');
const logMaxEl = $('log-max');
const logDownloadEl = $('log-download');
const logHintEl = $('log-hint');
const logSizeHintEl = $('log-size-hint');
const lanSwitchEl = $('lan-switch');
const lanStateEl = $('lan-state');
const lanHintEl = $('lan-hint');
const toastEl = $('toast');

/* ---------- 状态 ---------- */
let modules = [];                 // /api/modules 的返回
const moduleMap = new Map();      // key -> 模块摘要
const windows = new Map();        // key -> 窗口对象
let zCounter = 10;
let urlTokenApplied = false;
let authState = 'unknown';       // 'ok' | 'err' | 'unknown'：最近一次请求的密钥校验结果
let authScope = 'auth';          // 'loopback' | 'off' | 'auth'：服务端判定的本请求鉴权档位
let lanBusy = false;             // 局域网切换进行中（服务要重启，期间禁止重复点）
let webThemeMode = 'system';     // 网页仪表盘主题模式：system | light | dark
let webAccentColor = '#0078d4';  // 网页仪表盘强调色
let accentPresets = ACCENT_PRESETS_DEFAULT.slice();

/* ---------- 通用工具 ---------- */
const ICON_ALIAS = [
  [/ph/i, 'pH'], [/位移/, 'cm'], [/速度/, 'v'],
  [/电压/, 'V'], [/电流/, 'A'], [/力/, '力'], [/温度/, '℃'],
];
function iconText(name, key) {
  const s = String(name || key || '?');
  for (const [re, txt] of ICON_ALIAS) {
    if (re.test(s)) return txt;
  }
  const m = /^[A-Za-z0-9]{1,3}/.exec(s);
  if (m && /[A-Za-z]/.test(m[0])) return m[0];
  return s.slice(0, 1);
}

/* 模块图标：优先加载模块目录 assets/ 下的 SVG（/api/modules/<key>/icon.svg），
   无 SVG（404）时回退为文字图标，行为与旧版一致。
   URL 带 ?theme=dark|light 选深/浅两套图标（白字/黑字），随系统主题切换。 */
function iconNode(name, key) {
  const img = document.createElement('img');
  img.className = 'icon-svg';
  img.alt = '';
  img.draggable = false;
  img.dataset.moduleKey = key;   // 系统主题切换时据此重设图标 URL
  img.src = `/api/modules/${encodeURIComponent(key)}/icon.svg?theme=${themeDark() ? 'dark' : 'light'}`;
  img.addEventListener('error', () => {
    const span = el('span', null, iconText(name, key));
    img.replaceWith(span);
  });
  return img;
}

function fmt(v) {
  v = Number(v);
  if (!isFinite(v)) return '—';
  const a = Math.abs(v);
  if (a >= 1000) return v.toFixed(0);
  if (a >= 1) return v.toFixed(2);
  return v.toPrecision(2);
}

function dotClass(m) {
  if (!m) return 'dot';
  if (m.collecting) return 'dot collecting';
  if (m.connected) return 'dot on';
  return 'dot';
}

function el(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined) n.textContent = text;
  return n;
}

let toastTimer = null;
let toastHideTimer = null;
function toast(msg, ms) {
  toastEl.textContent = msg;
  toastEl.classList.remove('hidden');
  // 强制重排，保证连续提示也能重放动画
  void toastEl.offsetWidth;
  toastEl.classList.add('show');
  clearTimeout(toastTimer);
  clearTimeout(toastHideTimer);   // 否则旧提示的延迟隐藏会把新提示一起藏掉
  toastTimer = setTimeout(() => {
    toastEl.classList.remove('show');
    toastHideTimer = setTimeout(() => toastEl.classList.add('hidden'), 300);
  }, ms || 2600);
}

/* ---------- 启动：?token=xxx 自动登录 ---------- */
// 应用内「打开仪表盘」会在链接上带 ?token=xxx：打开即存入 localStorage。
// 地址栏保留 token（用户要求：登录后地址带上密钥，刷新/分享链接可直接进入）。
(function () {
  try {
    const p = new URLSearchParams(location.search);
    const t = p.get('token');
    if (!t) return;
    localStorage.setItem(TOKEN_KEY, t);
    urlTokenApplied = true;
  } catch (e) { /* 忽略：不因 URL 解析失败影响使用 */ }
})();

/* ---------- 访问密钥 ---------- */
function getToken() {
  try { return localStorage.getItem(TOKEN_KEY) || ''; } catch (e) { return ''; }
}

function maskToken(t) {
  if (!t) return '';
  return t.length <= 4 ? '••••' : '••••' + t.slice(-4);
}

function setTokenHint(text, kind) {
  tokenHintEl.textContent = text;
  tokenHintEl.className = 'panel-hint' + (kind ? ' ' + kind : '');
}

function updateAuthUI() {
  const t = getToken();
  // 后埠：本机回环 / 鉴权关闭时，密钥根本不参与鉴权，不要显示成「密钥未设置」误导用户
  if (authScope !== 'auth') {
    authDot.className = 'dot ok';
    authText.textContent = authScope === 'loopback' ? '本机访问免密钥' : '鉴权已关闭';
    authBtn.title = authScope === 'loopback'
      ? '来自本机的回环访问无需密钥（局域网设备才需要）'
      : '服务未开启局域网访问鉴权，读写均无需密钥';
    return;
  }
  authDot.className = 'dot ' + (t ? 'ok' : 'warn');
  authText.textContent = t ? '密钥 ' + maskToken(t) : '密钥未设置';
  authBtn.title = t ? '已保存访问密钥 ' + maskToken(t) + '，点击修改' : '点击设置访问密钥';
}

function onAuthError(isFirst) {
  authBtn.classList.add('attention');
  setTimeout(() => authBtn.classList.remove('attention'), 3200);
  setTokenHint('密钥缺失或错误：请提交正确的访问密钥后再操作', 'err');
  // 只在首次失败时弹面板并聚焦，避免每轮轮询都抢走输入焦点
  if (!isFirst) return;
  openPanel();
  if (document.activeElement !== tokenInput) {
    tokenInput.focus();
    tokenInput.select();
  }
}

/** 提交密钥：立即保存并生效（重新拉取全部数据） */
async function submitToken() {
  const v = tokenInput.value.trim();
  setToken(v);
  authState = 'unknown';
  if (v) {
    toast('密钥已保存，正在重新校验…');
    setTokenHint('已提交密钥 ' + maskToken(v) + '，正在校验…');
  } else {
    toast('已清除保存的密钥');
    setTokenHint('已清除密钥：从局域网访问将无法通过校验（本机访问不受影响）');
  }
  await refreshOverview();
  refreshAllWindows();
  if (!v) return;                       // 清除密钥：保留上方提示
  if (authState === 'err') return;      // 校验失败：保留 onAuthError 写入的错误提示
  setTokenHint('已保存密钥 ' + maskToken(v) + '，局域网访问已通过校验', 'ok');
}

function setToken(t) {
  try {
    if (t) localStorage.setItem(TOKEN_KEY, t);
    else localStorage.removeItem(TOKEN_KEY);
  } catch (e) { /* localStorage 不可用时仅本次会话有效 */ }
  tokenInput.value = t || '';
  updateAuthUI();
  // 密钥变化后重建事件流（局域网来源的读请求也要带 token）
  if (pollingStarted) startEventStream();
}

/* ---------- 数据源（唯一出口） ---------- */
async function api(path, opts) {
  // 注意：必须与调用方传入的 headers 合并，不能整体覆盖，
  // 否则 POST 的 Content-Type 会把 X-Auth-Token 顶掉（写操作报 401）
  const init = Object.assign({}, opts || {});
  init.headers = Object.assign({ 'X-Auth-Token': getToken() }, (opts && opts.headers) || {});
  let resp;
  try {
    resp = await fetch(path, init);
  } catch (e) {
    throw new Error('无法连接数据接口');
  }
  if (resp.status === 401) {
    const first = authState !== 'err';
    authState = 'err';
    onAuthError(first);
    throw new Error('访问密钥缺失或错误（点任务栏「密钥」提交）');
  }
  if (!resp.ok) {
    let msg = 'HTTP ' + resp.status;
    try { msg = (await resp.json()).message || msg; } catch (e) { /* 保留默认 */ }
    throw new Error(msg);
  }
  authState = 'ok';
  return resp.json();
}

/** 带密钥的原始请求（用于下载文件：不解析 JSON，直接返回 Response） */
async function fetchWithToken(path, opts) {
  const init = Object.assign({}, opts || {});
  init.headers = Object.assign({ 'X-Auth-Token': getToken() },
                               (opts && opts.headers) || {});
  return fetch(path, init);
}

/* ---------- 仪表盘字体 ----------
   字体偏好存服务端（/api/settings/web），故局域网内手机/别的电脑
   打开即一致，换浏览器也一致；localStorage 只做「下次先按上次的渲染」
   的缓存，避免等接口返回时先用浏览器默认字体闪一下。
   内嵌 HarmonyOS Sans SC 由服务端 /font.css 提供 @font-face。 */
const FONT_CACHE_KEY = 'pcd_font';

/** 把字体族名拼成完整回退栈（缺字由后续字体补齐，避免出现方块字） */
function fontStack(family) {
  const fallbacks = ['Microsoft YaHei', 'Segoe UI', 'sans-serif'];
  const parts = [];
  if (family) parts.push(`"${family}"`);
  fallbacks.forEach((f) => {
    if (f !== family) parts.push(f.includes(' ') ? `"${f}"` : f);
  });
  return parts.join(', ');
}

/** 应用字体到页面：写 CSS 变量，body 及所有 font-family:inherit 的元素随即生效 */
function applyFont(family) {
  document.documentElement.style.setProperty('--app-font', fontStack(family));
  try { localStorage.setItem(FONT_CACHE_KEY, family || ''); } catch (e) { /* 忽略 */ }
}

/* ---------- 网页外观：主题模式 / 强调色（参考 WinUI 3） ---------- */
function normalizeThemeMode(v) {
  return (v === 'light' || v === 'dark' || v === 'system') ? v : 'system';
}

function prefersDark() {
  return !!(window.matchMedia &&
    window.matchMedia('(prefers-color-scheme: dark)').matches);
}

function resolveDarkMode() {
  return webThemeMode === 'dark' ||
    (webThemeMode === 'system' && prefersDark());
}

function shadeHex(color, factor) {
  const m = /^#([0-9a-f]{6})$/i.exec(String(color || ''));
  if (!m) return color;
  const n = parseInt(m[1], 16);
  const clamp = (x) => Math.max(0, Math.min(255, Math.round(x)));
  const r = clamp(((n >> 16) & 255) * factor);
  const g = clamp(((n >> 8) & 255) * factor);
  const b = clamp((n & 255) * factor);
  return '#' + [r, g, b].map((x) => x.toString(16).padStart(2, '0')).join('');
}

function applyAccentColor(color, cache = true) {
  let c = String(color || '').trim().toLowerCase();
  if (!/^#[0-9a-f]{6}$/.test(c)) c = '#0078d4';
  webAccentColor = c;
  document.documentElement.style.setProperty('--accent-color', c);
  document.documentElement.style.setProperty('--accent-hover', shadeHex(c, 0.82));
  if (cache) {
    try { localStorage.setItem(ACCENT_CACHE_KEY, c); } catch (e) { /* 忽略 */ }
  }
  renderAccentSwatches();
  if (accentInputEl && String(accentInputEl.value).toLowerCase() !== c) {
    accentInputEl.value = c;
  }
}

function renderAccentSwatches() {
  if (!accentSwatchesEl) return;
  const list = accentPresets.length ? accentPresets : ACCENT_PRESETS_DEFAULT;
  const sig = list.join(',') + '#' + webAccentColor;
  if (accentSwatchesEl.dataset.sig === sig) return;
  accentSwatchesEl.dataset.sig = sig;
  accentSwatchesEl.innerHTML = '';
  list.forEach((c) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'accent-swatch' +
      (String(c).toLowerCase() === webAccentColor ? ' active' : '');
    b.style.background = c;
    b.dataset.color = c;
    b.title = c;
    accentSwatchesEl.appendChild(b);
  });
}

function applyThemeMode(mode, cache = true) {
  webThemeMode = normalizeThemeMode(mode);
  const dark = resolveDarkMode();
  document.documentElement.dataset.theme = dark ? 'dark' : 'light';
  if (cache) {
    try { localStorage.setItem(THEME_CACHE_KEY, webThemeMode); } catch (e) { /* 忽略 */ }
  }
  if (themeSegmentedEl) {
    themeSegmentedEl.querySelectorAll('button[data-theme-mode]').forEach((b) => {
      b.classList.toggle('active', b.dataset.themeMode === webThemeMode);
    });
  }
  if (cache) refreshThemeArtifacts();
}

function refreshThemeArtifacts() {
  windows.forEach((w) => {
    if (w.chart && w._lastDraw) {
      drawChart(w, w._lastDraw.points, w._lastDraw.xLabel, w._lastDraw.yLabel,
        w._lastDraw.channels);
    }
  });
  const theme = resolveDarkMode() ? 'dark' : 'light';
  document.querySelectorAll('img.icon-svg[data-module-key]').forEach((img) => {
    img.src = `/api/modules/${encodeURIComponent(img.dataset.moduleKey)}/icon.svg?theme=${theme}`;
  });
}

/* 先用本地缓存的主题/强调色渲染，避免首屏闪烁（服务端值随后回填） */
try {
  applyThemeMode(localStorage.getItem(THEME_CACHE_KEY) || 'system', false);
  applyAccentColor(localStorage.getItem(ACCENT_CACHE_KEY) || '#0078d4', false);
} catch (e) { /* 忽略 */ }

/* 先用缓存字体渲染，避免字体闪变 */
try { applyFont(localStorage.getItem(FONT_CACHE_KEY) || ''); } catch (e) { /* 忽略 */ }

/** 拉取服务端字体设置并填充下拉框；失败时静默保留当前字体 */
async function refreshWebSettings() {
  let d;
  try {
    d = await api('/api/settings/web');
  } catch (e) {
    if (fontSelectEl) fontSelectEl.disabled = true;
    return;
  }
  const choices = d.choices || [];
  if (fontSelectEl) {
    fontSelectEl.innerHTML = '';
    choices.forEach((c) => {
      const opt = el('option', null, c.label);
      opt.value = c.value;
      fontSelectEl.appendChild(opt);
    });
    fontSelectEl.value = d.font || '';
    // 服务端有值但不在选项里（例如字体被卸载）：补一项，避免下拉显示错位
    if (fontSelectEl.value !== (d.font || '')) {
      const opt = el('option', null, (d.font || '') + '（不可用）');
      opt.value = d.font || '';
      fontSelectEl.appendChild(opt);
      fontSelectEl.value = d.font || '';
    }
    fontSelectEl.disabled = false;
  }
  applyFont(d.font || '');
  if (Array.isArray(d.accent_presets) && d.accent_presets.length) {
    accentPresets = d.accent_presets.slice();
  }
  if (d.theme_mode) applyThemeMode(d.theme_mode);
  if (d.accent_color) applyAccentColor(d.accent_color);
  if (fontHintEl) {
    fontHintEl.textContent = d.font_embedded
      ? `内嵌字体 ${d.font_name} 由服务端提供，手机等未安装该字体的设备也能正常显示`
      : '内嵌字体文件缺失，已回退系统字体（检查 assets/fonts/ 是否随程序分发）';
  }
  // 局域网访问：同步服务端真实状态（每次刷新都回读，桌面端改了也能跟上）
  syncLanUI(d);
}

/** 主题模式选择：立即生效并同步到服务端（实体卡片主题偏好） */
async function onThemeModePick(mode) {
  const next = normalizeThemeMode(mode);
  if (next === webThemeMode) return;
  applyThemeMode(next);
  try {
    await api('/api/settings/web', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ theme_mode: next }),
    });
    toast('应用主题已切换');
  } catch (e) {
    toast('主题保存失败：' + e.message);
  }
}

/** 强调色选择：立即生效并同步到服务端 */
async function onAccentPick(color) {
  const next = String(color || '').trim().toLowerCase();
  if (!/^#[0-9a-f]{6}$/.test(next)) return;
  applyAccentColor(next);
  try {
    const d = await api('/api/settings/web', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ accent_color: next }),
    });
    if (d.accent_color) applyAccentColor(d.accent_color);
    toast('主题色已更新');
  } catch (e) {
    toast('主题色保存失败：' + e.message);
  }
}

/** 重新生成局域网访问密钥（旧密钥立即失效；本机访问不受影响） */
async function onRegenerateToken() {
  if (!window.confirm('确认重新生成局域网访问密钥？\n旧密钥会立即失效，已连接的局域网设备需要输入新密钥（本机访问不受影响）。')) {
    return;
  }
  if (tokenRegenBtn) tokenRegenBtn.disabled = true;
  try {
    const d = await api('/api/token/regenerate', { method: 'POST' });
    if (d.token) {
      setToken(d.token);
      tokenInput.value = d.token;
      if (authScope === 'auth') putTokenInUrl(d.token);
      updateAuthUI();
      setTokenHint('已生成并保存新密钥 ' + maskToken(d.token) + '，旧密钥已失效', 'ok');
      if (tokenRegenHintEl) tokenRegenHintEl.textContent = '新密钥已填入上方输入框';
      toast('局域网访问密钥已重新生成');
    }
  } catch (e) {
    toast('重新生成密钥失败：' + e.message);
  } finally {
    if (tokenRegenBtn) tokenRegenBtn.disabled = false;
  }
}

/** 把服务端返回的局域网状态渲染到开关与提示 */
function syncLanUI(d) {
  if (!lanSwitchEl) return;
  const on = !!d.lan_access;
  lanSwitchEl.checked = on;
  if (lanStateEl) lanStateEl.textContent = on ? '开启' : '关闭';
  // 没检测到局域网网卡时禁用开关（开了也访问不到）
  lanSwitchEl.disabled = lanBusy || d.lan_available === false;
  if (lanHintEl) {
    if (d.lan_available === false) {
      lanHintEl.textContent = '未检测到局域网网卡，无法开启';
    } else if (on && d.lan_url) {
      lanHintEl.textContent = '同一网络设备访问：' + d.lan_url
        + (d.auth_enabled ? '（需密钥）' : '（已免密钥）');
    } else {
      lanHintEl.textContent = '开启后同一网络内的设备可访问本仪表盘；本机访问始终免密钥';
    }
  }
}

/** 轮询服务端局域网/鉴权状态：桌面端改了开关，网页这边也要跟着变。
 *  只在「本地值 ≠ 服务端值」时才重渲染，避免打断用户正在拨的开关
 *  （切换进行中 lanBusy 时直接跳过，别覆盖他的操作）。 */
async function pollLanState() {
  if (lanBusy || !lanSwitchEl) return;
  try {
    const d = await api('/api/health');
    const lanChanged = !!d.lan_access !== lanSwitchEl.checked;
    const authChanged = !!d.auth_enabled !== (authScope === 'auth');
    if (lanChanged || authChanged) {
      // 档位变了要整页刷新设置（局域网地址、是否需密钥都在里面）
      refreshWebSettings();
      // 鉴权档位切换会让 SSE 的 token 语义变化，重建事件流
      if (authChanged && pollingStarted) startEventStream();
    }
  } catch (e) { /* 服务重启瞬间失败属正常，下次轮询再试 */ }
}

/** 用户切换「局域网访问」：写服务端 → 服务重启 → 回读真实状态。
 *  期间禁用开关防连点；失败时回滚勾选并提示。 */
async function onLanChange() {
  if (!lanSwitchEl || lanBusy) return;
  const want = lanSwitchEl.checked;
  lanBusy = true;
  lanSwitchEl.disabled = true;
  if (lanStateEl) lanStateEl.textContent = '切换中…';
  try {
    const d = await api('/api/settings/web', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ lan_access: want }),
    });
    toast(d.message || (want ? '局域网访问已开启' : '局域网访问已关闭'));
  } catch (e) {
    // 失败：回滚勾选，等 refreshWebSettings 回读真实状态
    lanSwitchEl.checked = !want;
    toast('切换局域网访问失败：' + e.message);
  } finally {
    lanBusy = false;
    // 服务刚重启，回读一次拿到权威状态（含局域网地址、是否需密钥）
    refreshWebSettings();
    // 服务重启会掐断 SSE：立刻重建，别等 EventSource 3s 后自动重连
    if (pollingStarted) startEventStream();
  }
}

/** 用户切换字体：写服务端并即时应用（局域网来源需访问密钥） */
async function onFontChange() {
  if (!fontSelectEl) return;
  const family = fontSelectEl.value;
  applyFont(family);              // 先本地生效，界面立即响应
  try {
    await api('/api/settings/web', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ font: family }),
    });
    toast('字体已切换：' + (family || '系统默认'));
  } catch (e) {
    toast('字体未能保存到服务端：' + e.message);
    refreshWebSettings();         // 回读服务端真实值，避免下拉与实际不一致
  }
}

/* ---------- 运行日志设置 ---------- */

/** 拉取日志设置并渲染（与桌面端设置页共用 app_config.json） */
async function refreshLogSettings() {
  let d;
  try {
    d = await api('/api/settings/log');
  } catch (e) {
    if (logSwitchEl) logSwitchEl.disabled = true;
    return;
  }
  logSettingRemote = true;   // 标记下面程序化赋值不要触发 change 提交
  if (logSwitchEl) {
    logSwitchEl.checked = !!d.enabled;
    logSwitchEl.disabled = false;
  }
  if (logStateEl) logStateEl.textContent = d.enabled ? '开启' : '关闭';
  if (logLevelEl) logLevelEl.value = d.level || 'info';
  if (logMaxEl) logMaxEl.value = d.max_entries || 5000;
  logSettingRemote = false;
  const detailOn = !!d.enabled;
  if (logLevelEl) logLevelEl.disabled = !detailOn;
  if (logMaxEl) logMaxEl.disabled = !detailOn;
  if (logDownloadEl) logDownloadEl.disabled = !d.log_exists;
  if (logHintEl) {
    logHintEl.textContent = '控制台始终显示运行日志；开启后同时写入 logs.json';
  }
  if (logSizeHintEl) {
    logSizeHintEl.textContent = d.log_exists
      ? `当前文件 ${(d.log_size / 1024).toFixed(1)} KB`
      : '暂无 logs.json';
  }
}

let logSettingRemote = false;   // 程序化回填时抑制 change 提交

/** 提交日志设置：开关 / 详细度 / 最大条数立即生效并持久化 */
async function onLogChange(field) {
  if (logSettingRemote) return;
  const body = {};
  if (field === 'switch' && logSwitchEl) body.enabled = logSwitchEl.checked;
  if (field === 'level' && logLevelEl) body.level = logLevelEl.value;
  if (field === 'max' && logMaxEl) {
    const n = parseInt(logMaxEl.value, 10);
    if (!isFinite(n) || n < 100 || n > 200000) {
      toast('最大条数须为 100~200000 的整数');
      refreshLogSettings();
      return;
    }
    body.max_entries = n;
  }
  if (!Object.keys(body).length) return;
  // 开关变化时联动详细度控件可用状态
  if (field === 'switch' && logSwitchEl) {
    const on = logSwitchEl.checked;
    if (logLevelEl) logLevelEl.disabled = !on;
    if (logMaxEl) logMaxEl.disabled = !on;
    if (logStateEl) logStateEl.textContent = on ? '开启' : '关闭';
  }
  try {
    const d = await api('/api/settings/log', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    toast(d.message || '日志设置已保存');
    await refreshLogSettings();
  } catch (e) {
    toast('日志设置保存失败：' + e.message);
    refreshLogSettings();
  }
}

/** 下载 logs.json（带 token：局域网来源需鉴权） */
async function onLogDownload() {
  try {
    const resp = await fetchWithToken('/api/logs/download');
    if (!resp.ok) throw new Error('HTTP ' + resp.status);
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'logs.json';
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  } catch (e) {
    toast('下载日志失败：' + e.message);
  }
}

/* ---------- 服务状态与模块列表 ---------- */
async function refreshOverview() {
  await Promise.allSettled([refreshHealth(), refreshModules()]);
}

async function refreshHealth() {
  try {
    const d = await api('/api/health');
    healthDot.className = 'dot ok';
    healthText.textContent = '服务正常';
    // 从服务端回读鉴权档位：本机回环免密钥时不要把界面渲染成「未设置密钥」
    if (d.scope && d.scope !== authScope) {
      authScope = d.scope;
      updateAuthUI();
    }
    const scopeText = d.scope === 'loopback' ? '本机免密钥'
      : d.scope === 'off' ? '局域网免密钥'
      : d.scope === 'auth' ? '局域网需密钥' : '';
    serviceInfoEl.textContent =
      `运行 ${Math.round(d.uptime_s || 0)} 秒 · 模块 ${d.modules_n} 个 · `
      + `局域网访问${d.lan_access ? '开启' : '关闭'}`
      + (scopeText ? ` · ${scopeText}` : '');
    if (aboutVersionEl && d.app_version) aboutVersionEl.textContent = d.app_version;
  } catch (e) {
    healthDot.className = 'dot err';
    healthText.textContent = '未连接';
    serviceInfoEl.textContent = '无法连接数据接口：' + e.message;
  }
}

async function refreshModules() {
  try {
    const d = await api('/api/modules');
    modules = d.modules || [];
    moduleMap.clear();
    modules.forEach((m) => moduleMap.set(m.key, m));
    syncIcons();
    syncPanelList();
    syncWindowStates();
  } catch (e) {
    toast('模块列表读取失败：' + e.message);
    setPanelModulesHint('读取失败：' + e.message);
  }
}

/** 面板模块区显示一条提示（清掉已有的模块条目） */
function setPanelModulesHint(text) {
  panelModulesEl.querySelectorAll('.panel-module').forEach((n) => n.remove());
  let hint = panelModulesEl.querySelector('.panel-hint');
  if (!hint) {
    hint = el('div', 'panel-hint');
    panelModulesEl.appendChild(hint);
  }
  hint.textContent = text;
}

/* ---------- 桌面图标 ---------- */
function syncIcons() {
  const seen = new Set();
  modules.forEach((m) => {
    seen.add(m.key);
    let node = iconsEl.querySelector(`.desktop-icon[data-key="${cssEscape(m.key)}"]`);
    if (!node) {
      node = el('div', 'desktop-icon');
      node.dataset.key = m.key;
      const img = el('div', 'icon-img');
      img.appendChild(iconNode(m.name, m.key));
      img.appendChild(el('span', 'icon-dot'));
      node.appendChild(img);
      node.appendChild(el('div', 'icon-name', m.name));
      node.title = m.name + '（点击打开或聚焦窗口）';
      node.addEventListener('click', () => openModule(m.key));
      iconsEl.appendChild(node);
    }
    node.querySelector('.icon-name').textContent = m.name;
    node.querySelector('.icon-dot').className = 'icon-dot' + dotClass(m).replace('dot', '');
  });
  iconsEl.querySelectorAll('.desktop-icon').forEach((n) => {
    if (!seen.has(n.dataset.key)) n.remove();
  });
}

function cssEscape(s) {
  return String(s).replace(/["\\]/g, '\\$&');
}

/* ---------- 窗口 ---------- */
function defaultRect() {
  const b = desktopEl.getBoundingClientRect();
  const narrow = b.width < 760;
  const W = narrow ? Math.max(320, b.width - 16) : Math.min(640, b.width - 160);
  const H = narrow ? Math.max(240, b.height - 16) : Math.min(540, b.height - 80);
  const i = windows.size % 6;
  if (narrow) return { x: 8, y: 8, w: W, h: H };
  const x = Math.max(120, Math.min(160 + i * 28, b.width - W - 8));
  const y = Math.max(12, Math.min(24 + i * 28, b.height - H - 8));
  return { x, y, w: W, h: H };
}

/* 最大化 / 还原按钮图标（SVG 内嵌，避免系统字体缺「▢」等字形显示成方框） */
const MAX_ICON = ('<svg viewBox="0 0 11 11" fill="none" stroke="currentColor">'
  + '<rect x="0.5" y="0.5" width="10" height="10" stroke-width="1"/></svg>');
const RESTORE_ICON = ('<svg viewBox="0 0 11 11" fill="none" stroke="currentColor">'
  + '<rect x="0.5" y="2.5" width="8" height="8" stroke-width="1"/>'
  + '<path d="M2.5 2.5 V0.5 H10.5 V8.5 H8.5" stroke-width="1"/></svg>');

/* 窗口左侧活动栏图标（线框风，随当前文字色） */
const RAIL_ICONS = {
  ops: ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" '
    + 'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
    + '<circle cx="12" cy="12" r="9"/><path d="M10 8.5 L16 12 L10 15.5 Z"/></svg>'),
  channels: ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" '
    + 'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
    + '<path d="M4 7h10M4 12h16M4 17h7"/>'
    + '<circle cx="18" cy="7" r="2"/><circle cx="15" cy="17" r="2"/></svg>'),
  params: ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" '
    + 'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
    + '<circle cx="12" cy="12" r="3"/>'
    + '<path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83'
    + 'l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21'
    + 'a2 2 0 0 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33'
    + 'l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.6 15'
    + 'a1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9'
    + 'a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06'
    + 'A1.65 1.65 0 0 0 9 4.6a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09'
    + 'a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06'
    + 'a2 2 0 1 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9'
    + 'a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>'
    + '</svg>'),
};

/* 活动栏状态（展开与否 + 当前视图）按模块记忆，见 loadRailState/saveRailState */

/* ---------- 参数栏宽度：拖拽分隔线 ----------
   宽度按模块分别记在 localStorage（pcd.split.<key>），下次打开沿用。
   拖动时直接改 sidebar 的 flex-basis，图表由 flex:1 自动让出/收回空间；
   松手后调一次 chart.resize()，ECharts 需要显式重算画布尺寸。 */
const SPLIT_KEY_PREFIX = 'pcd.split.';
const SPLIT_MIN = 200;      // 参数栏最小宽度
const SPLIT_MAX = 720;      // 参数栏最大宽度
const SPLIT_DEFAULT = 300;

function loadSplitWidth(key) {
  try {
    const v = parseInt(localStorage.getItem(SPLIT_KEY_PREFIX + key) || '', 10);
    if (isFinite(v) && v >= SPLIT_MIN && v <= SPLIT_MAX) return v;
  } catch (e) { /* 忽略 */ }
  return SPLIT_DEFAULT;
}

function saveSplitWidth(key, width) {
  try {
    localStorage.setItem(SPLIT_KEY_PREFIX + key, String(Math.round(width)));
  } catch (e) { /* 忽略 */ }
}

/** 给窗口装上可拖拽的分隔线，并恢复上次宽度 */
function initSplitter(w) {
  const side = w.els && w.els.sidebar;
  const bar = w.els && w.els.splitter;
  if (!side || !bar) return;

  const applyWidth = (px) => {
    const max = Math.min(w.el.clientWidth * 0.6, SPLIT_MAX);
    const v = Math.max(SPLIT_MIN, Math.min(px, Math.max(SPLIT_MIN, max)));
    side.style.flexBasis = v + 'px';
    side.style.width = v + 'px';
    return v;
  };

  applyWidth(loadSplitWidth(w.key));

  let dragging = false;
  let startX = 0;
  let startW = 0;

  const onMove = (e) => {
    if (!dragging) return;
    e.preventDefault();
    const x = e.touches ? e.touches[0].clientX : e.clientX;
    applyWidth(startW + (x - startX));
  };

  const onUp = () => {
    if (!dragging) return;
    dragging = false;
    bar.classList.remove('dragging');
    document.removeEventListener('pointermove', onMove);
    document.removeEventListener('pointerup', onUp);
    document.removeEventListener('touchmove', onMove);
    document.removeEventListener('touchend', onUp);
    // 记住本次宽度
    saveSplitWidth(w.key, parseInt(side.style.flexBasis, 10) || SPLIT_DEFAULT);
    if (w.chart) setTimeout(() => { if (w.chart) w.chart.resize(); }, 40);
  };

  const onDown = (e) => {
    dragging = true;
    bar.classList.add('dragging');
    startX = e.touches ? e.touches[0].clientX : e.clientX;
    startW = side.getBoundingClientRect().width;
    document.addEventListener('pointermove', onMove, { passive: false });
    document.addEventListener('pointerup', onUp);
    document.addEventListener('touchmove', onMove, { passive: false });
    document.addEventListener('touchend', onUp);
    e.preventDefault();
  };

  bar.addEventListener('pointerdown', onDown);
  bar.addEventListener('touchstart', onDown, { passive: false });
  // 双击分隔线：恢复默认宽度
  bar.addEventListener('dblclick', () => {
    applyWidth(SPLIT_DEFAULT);
    saveSplitWidth(w.key, SPLIT_DEFAULT);
    if (w.chart) setTimeout(() => { if (w.chart) w.chart.resize(); }, 40);
  });
}

/* ---------- 活动栏 + 参数栏（VSCode 语义） ----------
   - 图标栏常驻，三个图标对应三张卡（操作 / 通道 / 参数）
   - 点某个图标：参数栏展开并只显示那张卡（切视图）
   - 再点当前图标：整个参数栏折叠，只剩图标栏（图表占满）
   - 参数栏折叠状态按模块记在 localStorage（pcd.rail.<key>）
   与旧行为的区别：以前三张卡可同时展开、各自折叠；现在同一时刻只显示一张，
   因为参数栏宽度有限（默认 300px），三张卡竖排会互相挤压。 */
const RAIL_KEY_PREFIX = 'pcd.rail.';

function loadRailState(key) {
  try {
    const raw = localStorage.getItem(RAIL_KEY_PREFIX + key);
    if (raw === null) return { open: true, view: 'ops' };   // 默认展开「操作」
    const d = JSON.parse(raw);
    const view = ['ops', 'params'].includes(d.view) ? d.view : 'ops';
    return { open: d.open !== false, view };
  } catch (e) {
    return { open: true, view: 'ops' };
  }
}

function saveRailState(w) {
  try {
    localStorage.setItem(RAIL_KEY_PREFIX + w.key,
      JSON.stringify({ open: w.rail.open, view: w.rail.view }));
  } catch (e) { /* 忽略 */ }
}

/** 应用「参数栏展开状态 + 当前视图」到 DOM */
function applyRailState(w) {
  const side = w.els.sidebar;
  const splitter = w.els.splitter;
  if (!side) return;
  side.classList.toggle('collapsed', !w.rail.open);
  if (splitter) splitter.classList.toggle('collapsed', !w.rail.open);
  // 只显示当前视图对应的卡
  ['ops', 'params'].forEach((name) => {
    const card = w.els.cards && w.els.cards[name];
    if (!card) return;
    const show = w.rail.open && w.rail.view === name;
    card.el.classList.toggle('collapsed', !show);
    const btn = w.els.rail && w.els.rail[name];
    if (btn) {
      btn.classList.toggle('active', w.rail.open && w.rail.view === name);
    }
  });
  if (w.chart) setTimeout(() => { if (w.chart) w.chart.resize(); }, 220);
}

/** 参数视图当前是否可见（参数栏展开 + 当前视图是「参数设置」） */
function isParamViewOpen(w) {
  return !!(w.rail && w.rail.open && w.rail.view === 'params');
}

/** 点图标：切到该视图；若已经是该视图且已展开，则折叠整栏（VSCode 行为） */
function toggleRail(w, name) {
  if (w.rail.open && w.rail.view === name) {
    w.rail.open = false;                 // 再点当前图标 → 折叠
  } else {
    w.rail.open = true;                  // 展开并切到该视图
    w.rail.view = name;
  }
  saveRailState(w);
  applyRailState(w);
  // 切到参数视图时按需拉取 schema
  if (w.rail.open && w.rail.view === 'params') loadSettings(w, w.currentCid);
}

function createWindow(key) {
  const m = moduleMap.get(key) || { key, name: key };
  const r = defaultRect();
  const node = el('div', 'window opening');
  node.dataset.key = key;
  node.style.left = r.x + 'px';
  node.style.top = r.y + 'px';
  node.style.width = r.w + 'px';
  node.style.height = r.h + 'px';
  setTimeout(() => node.classList.remove('opening'), 250);

  // 标题栏
  const bar = el('div', 'window-titlebar');
  const icon = el('div', 'window-icon');
  icon.appendChild(iconNode(m.name, key));
  bar.appendChild(icon);
  const title = el('div', 'window-title');
  title.appendChild(document.createTextNode(m.name + ' '));
  title.appendChild(el('span', 'win-state', '读取中…'));
  bar.appendChild(title);
  const controls = el('div', 'window-controls');
  const btnMin = el('button', 'window-control min', '─');
  const btnMax = el('button', 'window-control max');
  const btnClose = el('button', 'window-control close', '✕');
  btnMax.innerHTML = MAX_ICON;
  btnMin.title = '最小化';
  btnMax.title = '最大化 / 还原';
  btnClose.title = '关闭';
  [btnMin, btnMax, btnClose].forEach((b) => { b.type = 'button'; controls.appendChild(b); });
  bar.appendChild(controls);
  node.appendChild(bar);

  // 内容：左侧活动栏 + 右侧主区（操作/通道/参数可折叠卡片 + 图表）
  const body = el('div', 'window-body');
  const rail = el('div', 'window-rail');
  const railBtns = {};
  [['ops', '操作与状态', RAIL_ICONS.ops],
   ['params', '通道与参数', RAIL_ICONS.params]].forEach(([name, label, svg]) => {
    const btn = el('button', 'rail-btn');
    btn.type = 'button';
    btn.dataset.card = name;
    btn.title = label;
    btn.innerHTML = svg;
    btn.addEventListener('click', () => toggleRail(w, name));
    rail.appendChild(btn);
    railBtns[name] = btn;
  });
  body.appendChild(rail);

  const content = el('div', 'window-content window-main');
  const makeCard = (name, titleText) => {
    const card = el('section', 'win-card');
    card.dataset.card = name;
    const head = el('div', 'card-head');
    head.appendChild(el('span', 'card-title', titleText));
    const chev = el('button', 'card-collapse', '⌄');
    chev.type = 'button';
    chev.title = '收起（折叠整个参数栏）';
    head.appendChild(chev);
    // 点卡片标题 = 折叠整栏（与 VSCode 点侧栏标题的 ✕ 同理）
    head.addEventListener('click', () => {
      if (w.rail.open && w.rail.view === name) toggleRail(w, name);
    });
    card.appendChild(head);
    const cardBody = el('div', 'card-body');
    card.appendChild(cardBody);
    return { el: card, body: cardBody };
  };

  // 操作卡：统计 + 控制按钮
  const opsCard = makeCard('ops', '操作与状态');
  const stats = el('div', 'win-stats');
  const statsMap = {};
  [['latest', '最新值'], ['state', '状态'], ['points', '数据点'], ['ylabel', 'Y 轴']].forEach(([f, label]) => {
    const box = el('div', 'win-stat');
    box.appendChild(el('span', 'stat-label', label));
    const v = el('span', 'stat-value', '—');
    box.appendChild(v);
    statsMap[f] = v;
    stats.appendChild(box);
  });
  opsCard.body.appendChild(stats);
  const toolbar = el('div', 'win-toolbar');
  opsCard.body.appendChild(toolbar);

  // 通道区：每路独立的模式/端口/采样频率/连接/删除
  const channelsBox = el('div', 'win-conn win-channels');
  const channelList = el('div', 'channel-list');
  const addChannelBtn = el('button', 'conn-apply', '+ 新增通道');
  addChannelBtn.type = 'button';
  addChannelBtn.title = '新增一路模拟器通道并立即连接';
  channelsBox.appendChild(el('span', 'conn-label', '通道'));
  channelsBox.appendChild(addChannelBtn);
  channelsBox.appendChild(channelList);

  // 「通道与参数」卡：上半是通道列表，下半是参数表单
  // （原「通道」「参数设置」两张卡合并——参数总是作用于某一路，
  //   分开放反而要在两处来回找，合并后一眼看全）
  const paramsCard = makeCard('params', '通道与参数');
  const channelsSection = el('div', 'param-section param-section-channels');
  channelsSection.appendChild(channelsBox);
  paramsCard.body.appendChild(channelsSection);

  const paramsSection = el('div', 'param-section param-section-values');
  paramsSection.appendChild(el('div', 'param-section-title', '参数'));
  const paramsBody = el('div', 'param-body');
  paramsBody.appendChild(el('div', 'panel-hint', '展开后读取模块参数'));
  paramsSection.appendChild(paramsBody);
  const params = el('pre', 'win-params', '读取中…');
  paramsSection.appendChild(params);
  const paramsStatus = el('div', 'param-status');
  paramsSection.appendChild(paramsStatus);
  paramsCard.body.appendChild(paramsSection);

  // ---- 左参数栏 + 拖拽分隔线 + 右图表 ----
  const sidebar = el('div', 'win-sidebar');
  const splitter = el('div', 'win-splitter');
  splitter.title = '拖动调整参数栏宽度';
  const mainPane = el('div', 'win-main-pane');
  const chartEl = el('div', 'win-chart');
  mainPane.appendChild(chartEl);

  sidebar.append(opsCard.el, paramsCard.el);
  content.append(sidebar, splitter, mainPane);
  body.appendChild(content);
  node.appendChild(body);
  windowsEl.appendChild(node);

  const w = {
    key, el: node, chart: null, busy: false, busyCmd: false,
    settings: null, currentCid: null, settingsBusy: false,
    paramBusy: false, settingsAt: 0,
    // 活动栏状态：{open: 参数栏是否展开, view: 当前显示哪张卡}
    rail: loadRailState(key),
    state: { minimized: false, maximized: false },
    els: {
      title, state: title.querySelector('.win-state'), stats: statsMap, toolbar, chart: chartEl, params,
      rail: railBtns,
      cards: { ops: opsCard, params: paramsCard },
      paramsBody, paramsStatus,
      max: btnMax,
      channels: { box: channelsBox, list: channelList, add: addChannelBtn },
      sidebar, splitter, mainPane,
    },
  };

  // 参数栏宽度：拖拽分隔线调整，记进 localStorage 下次沿用
  initSplitter(w);

  // 多通道交互
  addChannelBtn.addEventListener('click', () => addChannel(w, addChannelBtn));

  // 交互
  btnMin.addEventListener('click', () => minimizeWindow(w));
  btnMax.addEventListener('click', () => toggleMaximize(w));
  btnClose.addEventListener('click', () => closeWindow(w));
  node.addEventListener('pointerdown', () => focusWindow(w), true);
  // 恢复上次的活动栏状态（展开与否 + 显示哪张卡）
  applyRailState(w);
  if (w.rail.open && w.rail.view === 'params') loadSettings(w, w.currentCid);
  makeDraggable(w, bar);
  return w;
}

function openModule(key) {
  let w = windows.get(key);
  if (!w) {
    w = createWindow(key);
    windows.set(key, w);
  }
  if (w.state.minimized) {
    w.state.minimized = false;
    w.el.classList.remove('minimized');
  }
  focusWindow(w);
  updateTaskbar();
  closePanel();
  refreshWindow(w);
}

function closeWindow(w) {
  if (w.chart) {
    try { w.chart.dispose(); } catch (e) { /* 忽略 */ }
    w.chart = null;
  }
  w.el.remove();
  windows.delete(w.key);
  updateTaskbar();
}

function minimizeWindow(w) {
  w.state.minimized = true;
  w.el.classList.add('minimized');
  updateTaskbar();
}

function toggleMaximize(w) {
  w.state.maximized = !w.state.maximized;
  w.el.classList.toggle('maximized', w.state.maximized);
  // 图标随状态切换：单框=最大化，双框=还原
  const svg = w.els.max && w.els.max.querySelector('svg');
  if (svg) svg.outerHTML = (w.state.maximized ? RESTORE_ICON : MAX_ICON);
  if (w.chart) setTimeout(() => w.chart && w.chart.resize(), 260);
}

function focusWindow(w) {
  windows.forEach((o) => o.el.classList.toggle('active', o === w));
  w.el.style.zIndex = ++zCounter;
  updateTaskbar();
}

/* 拖动：标题栏按下后跟随指针，限制在桌面范围内 */
function makeDraggable(w, handle) {
  let dx = 0, dy = 0, dragging = false, b = null;
  handle.addEventListener('pointerdown', (e) => {
    if (e.target.closest('.window-control')) return;
    if (w.state.maximized) return;
    if (e.button !== undefined && e.button !== 0) return;
    dragging = true;
    b = desktopEl.getBoundingClientRect();
    const r = w.el.getBoundingClientRect();
    dx = e.clientX - r.left;
    dy = e.clientY - r.top;
    w.el.classList.add('dragging');
    // 指针捕获失败（合成事件 / 极少数浏览器）不影响拖动本身
    try { handle.setPointerCapture(e.pointerId); } catch (err) { /* 忽略 */ }
    e.preventDefault();
  });
  handle.addEventListener('pointermove', (e) => {
    if (!dragging) return;
    const r = w.el.getBoundingClientRect();
    let x = e.clientX - dx - b.left;
    let y = e.clientY - dy - b.top;
    // 至少保留 80px 标题栏在可视区，避免窗口被拖出屏幕
    x = Math.min(Math.max(x, -r.width + 80), b.width - 80);
    y = Math.min(Math.max(y, 0), Math.max(0, b.height - 32));
    w.el.style.left = x + 'px';
    w.el.style.top = y + 'px';
  });
  const stop = (e) => {
    if (!dragging) return;
    dragging = false;
    w.el.classList.remove('dragging');
    try {
      if (handle.hasPointerCapture && handle.hasPointerCapture(e.pointerId)) {
        handle.releasePointerCapture(e.pointerId);
      }
    } catch (err) { /* 忽略 */ }
  };
  handle.addEventListener('pointerup', stop);
  handle.addEventListener('pointercancel', stop);
}

/* ---------- 参数卡：按内核 schema 动态渲染 ---------- */
async function loadSettings(w, cid) {
  if (!isParamViewOpen(w) || w.settingsBusy) return;
  w.settingsBusy = true;
  try {
    let url = `/api/modules/${encodeURIComponent(w.key)}/settings`;
    if (cid !== undefined && cid !== null && cid !== '') {
      url += `?channel_id=${encodeURIComponent(cid)}`;
    }
    const d = await api(url);
    w.settings = d;
    w.settingsAt = Date.now();
    if (d.channel_id !== undefined && d.channel_id !== null) {
      w.currentCid = d.channel_id;
    } else {
      // 当前通道被删除时回退到第一路，避免继续向已不存在的通道写参数
      const first = (d.channels || [])[0];
      const fallback = first ? first.id : null;
      if (fallback !== null && w.currentCid !== fallback) {
        w.currentCid = fallback;
        w.settingsBusy = false;
        return loadSettings(w, fallback);
      }
      w.currentCid = fallback;
    }
    renderSettings(w);
  } catch (e) {
    w.els.paramsBody.innerHTML = '';
    w.els.paramsBody.appendChild(
      el('div', 'panel-hint', '参数读取失败：' + e.message));
  } finally {
    w.settingsBusy = false;
  }
}

/** 参数卡内有焦点时不重建表单，避免打断正在输入的值 */
function paramsHasFocus(w) {
  if (!isParamViewOpen(w)) return false;
  const a = document.activeElement;
  if (!a) return false;
  return w.els.cards.params.el.contains(a) &&
    /^(INPUT|SELECT|TEXTAREA|BUTTON)$/.test(a.tagName);
}

/** 轮询/SSE 刷新时同步参数值：节流 2s，且不打断正在编辑的控件 */
function maybeRefreshSettings(w) {
  if (!isParamViewOpen(w) || w.settingsBusy || w.paramBusy) return;
  if (paramsHasFocus(w)) return;
  if (Date.now() - (w.settingsAt || 0) < 2000) return;
  loadSettings(w, w.currentCid);
}

function setParamStatus(w, text, kind) {
  const node = w.els.paramsStatus;
  if (!node) return;
  node.textContent = text || '';
  node.className = 'param-status' + (kind ? ' ' + kind : '');
}

function paramValueText(v) {
  if (v === undefined || v === null) return '';
  return String(v);
}

function buildParamControl(w, field, values) {
  const val = values[field.key];
  if (field.type === 'select') {
    const sel = document.createElement('select');
    sel.className = 'param-input param-select';
    (field.options || []).forEach((o) => {
      const opt = document.createElement('option');
      opt.value = String(o.value);
      opt.textContent = o.label !== undefined ? o.label : String(o.value);
      sel.appendChild(opt);
    });
    if (val !== undefined && val !== null) sel.value = String(val);
    sel.addEventListener('change', () => saveParam(w, field, sel.value, sel));
    return sel;
  }
  if (field.type === 'boolean') {
    const cb = document.createElement('input');
    cb.type = 'checkbox';
    cb.className = 'param-check';
    cb.checked = !!val;
    cb.addEventListener('change', () => saveParam(w, field, cb.checked, cb));
    return cb;
  }
  const inp = document.createElement('input');
  inp.type = 'number';
  inp.className = 'param-input param-number';
  if (field.min !== undefined) inp.min = String(field.min);
  if (field.max !== undefined) inp.max = String(field.max);
  if (field.step !== undefined) inp.step = String(field.step);
  inp.value = paramValueText(val);
  inp.addEventListener('change', () => {
    const num = Number(inp.value);
    if (!isFinite(num)) {
      toast((field.label || field.key) + ' 需要数字');
      inp.value = paramValueText(val);
      return;
    }
    saveParam(w, field, num, inp);
  });
  return inp;
}

function buildParamField(w, field, values) {
  const wrap = el('div', 'param-field');
  if (field.type === 'points') {
    wrap.appendChild(buildPointsEditor(w, field, values[field.key]));
    if (field.hint) wrap.appendChild(el('div', 'param-hint', field.hint));
    return wrap;
  }
  const row = el('div', 'param-row');
  row.appendChild(el('span', 'param-label', field.label || field.key));
  row.appendChild(buildParamControl(w, field, values));
  if (field.unit) row.appendChild(el('span', 'param-unit', field.unit));
  wrap.appendChild(row);
  if (field.hint) wrap.appendChild(el('div', 'param-hint', field.hint));
  return wrap;
}

/** pH 校准点表格：每组 [pH 值, ADC 原始值]，点数即校准模式 */
function buildPointsEditor(w, field, points) {
  const box = el('div', 'param-points-box');
  const head = el('div', 'param-row');
  head.appendChild(el('span', 'param-label', field.label || '校准点'));
  const max = field.max_points || 3;
  const list = el('div', 'param-points');
  const add = el('button', 'conn-mini', '＋ 添加点');
  add.type = 'button';
  const reset = el('button', 'conn-mini', '载入默认');
  reset.type = 'button';
  const apply = el('button', 'conn-apply', '应用校准');
  apply.type = 'button';
  const rows = Array.isArray(points) ? points : [];

  const syncAddState = () => {
    add.disabled = list.querySelectorAll('.param-point-row').length >= max;
  };

  const addRow = (p) => {
    if (list.querySelectorAll('.param-point-row').length >= max) {
      toast('最多 ' + max + ' 组校准点');
      return;
    }
    const r = el('div', 'param-point-row');
    const ph = document.createElement('input');
    ph.type = 'number';
    ph.step = '0.01';
    ph.className = 'param-input param-point';
    ph.placeholder = field.ph_label || 'pH 值';
    const adc = document.createElement('input');
    adc.type = 'number';
    adc.step = '1';
    adc.className = 'param-input param-point';
    adc.placeholder = field.adc_label || 'ADC 值';
    if (p) { ph.value = String(p[0]); adc.value = String(p[1]); }
    const del = el('button', 'conn-mini danger', '删除');
    del.type = 'button';
    del.addEventListener('click', () => {
      r.remove();
      syncAddState();
    });
    r.append(ph, adc, del);
    r._ph = ph;
    r._adc = adc;
    list.appendChild(r);
    syncAddState();
  };

  head.appendChild(add);
  if (Array.isArray(field.default_points) && field.default_points.length) {
    head.appendChild(reset);
  }
  head.appendChild(apply);
  box.appendChild(head);

  const cols = el('div', 'param-point-head');
  cols.append(
    el('span', 'param-point-col', field.ph_label || 'pH 值'),
    el('span', 'param-point-col', field.adc_label || 'ADC 原始值'),
    el('span', 'param-point-col param-point-col-op', '操作'));
  box.appendChild(cols);
  box.appendChild(list);
  rows.slice(0, max).forEach(addRow);

  add.addEventListener('click', () => addRow(null));
  reset.addEventListener('click', () => {
    list.innerHTML = '';
    (field.default_points || []).slice(0, max).forEach(addRow);
    syncAddState();
  });
  apply.addEventListener('click', () => {
    const vals = [];
    list.querySelectorAll('.param-point-row').forEach((r) => {
      const ph = Number(r._ph.value);
      const adc = Number(r._adc.value);
      if (isFinite(ph) && isFinite(adc)) vals.push([ph, adc]);
    });
    if (!vals.length) {
      toast('请至少填写一组校准点');
      return;
    }
    saveParam(w, field, vals, apply);
  });
  syncAddState();
  return box;
}

function settingsSignature(d) {
  try {
    return JSON.stringify([d.schema, d.values, d.channel_values,
                           d.channels, d.channel_id]);
  } catch (e) {
    return String(Date.now());
  }
}

function renderSettings(w) {
  const d = w.settings;
  const body = w.els.paramsBody;
  if (!body || !d) return;
  // 轮询/SSE 刷新时，若参数值没变则不重建表单，避免打断编辑与闪烁
  const sig = settingsSignature(d);
  if (w.settingsSig === sig) return;
  w.settingsSig = sig;
  body.innerHTML = '';
  const schema = Array.isArray(d.schema) ? d.schema : [];
  setParamStatus(w, '');
  if (!schema.length) {
    body.appendChild(el('div', 'panel-hint',
      '该模块无专属参数；采样间隔请在通道卡调整。'));
    return;
  }
  const hasChannel = schema.some((s) => s.scope === 'channel');
  if (hasChannel) {
    const row = el('div', 'param-row param-channel-row');
    row.appendChild(el('span', 'param-label', '当前通道'));
    const sel = document.createElement('select');
    sel.className = 'param-input param-select';
    (d.channels || []).forEach((ch) => {
      const opt = document.createElement('option');
      opt.value = String(ch.id);
      opt.textContent = ch.name;
      sel.appendChild(opt);
    });
    if (d.channel_id !== undefined && d.channel_id !== null) {
      sel.value = String(d.channel_id);
    }
    sel.addEventListener('change', () => {
      const cid = parseInt(sel.value, 10);
      w.currentCid = isFinite(cid) ? cid : null;
      loadSettings(w, w.currentCid);
    });
    row.appendChild(sel);
    body.appendChild(row);
  }
  [['module', '模块参数', d.values || {}],
   ['channel', '当前通道参数', d.channel_values || {}]].forEach(
    ([scope, title, values]) => {
      const fields = schema.filter((s) => s.scope === scope);
      if (!fields.length) return;
      body.appendChild(el('div', 'param-group-title', title));
      fields.forEach((f) => body.appendChild(buildParamField(w, f, values)));
    });
}

async function saveParam(w, field, value, ctrl) {
  if (w.paramBusy) return;
  w.paramBusy = true;
  if (ctrl) ctrl.disabled = true;
  if (w.els.paramsBody) w.els.paramsBody.classList.add('saving');
  setParamStatus(w, '保存中…');
  const payload = { key: field.key, value };
  if (field.scope === 'channel' && w.currentCid !== null &&
      w.currentCid !== undefined) {
    payload.channel_id = w.currentCid;
  }
  try {
    const d = await api(`/api/modules/${encodeURIComponent(w.key)}/settings`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (d.schema) {
      w.settings = Object.assign({}, w.settings, d);
      w.settingsAt = Date.now();
      renderSettings(w);
    } else {
      await loadSettings(w, w.currentCid);
    }
    setParamStatus(w, d.message || '已保存', 'ok');
    toast(d.message || ((field.label || field.key) + ' 已保存'));
    scheduleOverview();
  } catch (e) {
    setParamStatus(w, '保存失败：' + e.message, 'err');
    toast('参数保存失败：' + e.message);
    w.settingsSig = null;   // 强制回读并重建，丢弃未生效的输入
    await loadSettings(w, w.currentCid);
  } finally {
    w.paramBusy = false;
    if (w.els.paramsBody) w.els.paramsBody.classList.remove('saving');
    if (ctrl && ctrl.isConnected) ctrl.disabled = false;
  }
}

/* ---------- 任务栏窗口按钮 ---------- */
function updateTaskbar() {
  const seen = new Set();
  windows.forEach((w, key) => {
    seen.add(key);
    let btn = taskbarAppsEl.querySelector(`.taskbar-app[data-key="${cssEscape(key)}"]`);
    if (!btn) {
      btn = el('button', 'taskbar-app');
      btn.type = 'button';
      btn.dataset.key = key;
      btn.appendChild(el('span', 'app-dot'));
      btn.appendChild(el('span', 'app-label', (moduleMap.get(key) || {}).name || key));
      btn.addEventListener('click', () => {
        const win = windows.get(key);
        if (!win) return;
        if (win.state.minimized) {
          win.state.minimized = false;
          win.el.classList.remove('minimized');
          focusWindow(win);
          refreshWindow(win);
        } else if (win.el.classList.contains('active')) {
          minimizeWindow(win);
        } else {
          focusWindow(win);
        }
      });
      taskbarAppsEl.appendChild(btn);
    }
    const m = moduleMap.get(key);
    btn.querySelector('.app-label').textContent = (m && m.name) || key;
    btn.querySelector('.app-dot').className = 'app-dot' + dotClass(m).replace('dot', '');
    btn.classList.toggle('active', !w.state.minimized && w.el.classList.contains('active'));
    btn.classList.toggle('minimized', w.state.minimized);
    btn.title = ((m && m.name) || key) + (w.state.minimized ? '（已最小化）' : '');
  });
  taskbarAppsEl.querySelectorAll('.taskbar-app').forEach((n) => {
    if (!seen.has(n.dataset.key)) n.remove();
  });
}

/* ---------- 侧面板（模块列表 + 密钥 + 服务信息） ---------- */
function syncPanelList() {
  const seen = new Set();
  if (!modules.length) {
    setPanelModulesHint('未读取到模块');
    return;
  }
  const empty = panelModulesEl.querySelector('.panel-hint');
  if (empty) empty.remove();
  modules.forEach((m) => {
    seen.add(m.key);
    let node = panelModulesEl.querySelector(`.panel-module[data-key="${cssEscape(m.key)}"]`);
    if (!node) {
      node = el('button', 'panel-module');
      node.type = 'button';
      node.dataset.key = m.key;
      const icon = el('span', 'pm-icon');
      icon.appendChild(iconNode(m.name, m.key));
      node.appendChild(icon);
      node.appendChild(el('span', 'pm-name', m.name));
      node.appendChild(el('span', 'pm-sub'));
      node.addEventListener('click', () => openModule(m.key));
      panelModulesEl.appendChild(node);
    }
    node.querySelector('.pm-name').textContent = m.name;
    node.querySelector('.pm-sub').textContent =
      (m.collecting ? '采集中' : (m.connected ? '已连接' : '未连接')) + ' · ' + (m.total_points || 0) + ' 点';
  });
  panelModulesEl.querySelectorAll('.panel-module').forEach((n) => {
    if (!seen.has(n.dataset.key)) n.remove();
  });
}

function openPanel() {
  panelEl.classList.remove('hidden');
  startBtn.classList.add('active');
  startBtn.setAttribute('aria-expanded', 'true');
}

function closePanel() {
  panelEl.classList.add('hidden');
  startBtn.classList.remove('active');
  startBtn.setAttribute('aria-expanded', 'false');
}

function togglePanel() {
  if (panelEl.classList.contains('hidden')) openPanel();
  else closePanel();
}

/* ---------- 实时事件（SSE） ----------
   桌面 GUI / 网页 / CLI 任一处的修改都由内核广播；这里收到后立即刷新
   对应窗口，轮询退化为兜底（SSE 正常且刚有事件时不重复拉取）。 */
let sse = null;
let sseAlive = false;
let lastKernelEventAt = 0;
const dirtyKeys = new Set();       // 页面隐藏期间待刷新的窗口
const eventTimers = new Map();     // key -> 合并密集事件的定时器
let overviewTimer = null;

function startEventStream() {
  if (typeof EventSource === 'undefined') return;
  if (sse) {
    try { sse.close(); } catch (e) { /* 忽略 */ }
    sse = null;
  }
  let url = '/api/events';
  const tok = getToken();
  if (tok) url += '?token=' + encodeURIComponent(tok);
  try {
    sse = new EventSource(url);
  } catch (e) {
    sse = null;
    return;
  }
  sse.addEventListener('open', () => { sseAlive = true; });
  sse.addEventListener('error', () => { sseAlive = false; });
  sse.addEventListener('reset', () => {   // 落后太多：整页状态重新拉取
    sseAlive = true;
    refreshOverview();
    refreshAllWindows();
  });
  sse.addEventListener('kernel', (ev) => {
    sseAlive = true;
    lastKernelEventAt = Date.now();
    let data;
    try { data = JSON.parse(ev.data || '{}'); } catch (e) { return; }
    onKernelEvent(data);
  });
}

function onKernelEvent(ev) {
  const kind = ev.kind || '';
  if (kind === 'error') {
    const m = moduleMap.get(ev.key);
    toast(((m && m.name) || ev.key || '模块') + ' 设备错误：' +
      ((ev.data && ev.data.message) || '未知错误'));
  }
  if (kind === 'channels_changed' || kind === 'collection_changed' ||
      kind === 'channel_state' || kind === 'error') {
    scheduleOverview();
  }
  if (ev.key) scheduleWindowRefresh(ev.key);
}

/** 模块列表/图标状态刷新（500ms 去抖，避免连续事件打爆请求） */
function scheduleOverview() {
  if (overviewTimer) return;
  overviewTimer = setTimeout(() => {
    overviewTimer = null;
    refreshOverview();
  }, 500);
}

/** 单个窗口立即刷新（120ms 内同一窗口的密集事件合并为一次） */
function scheduleWindowRefresh(key, delay) {
  if (!windows.has(key)) return;
  if (document.hidden) {             // 隐藏时不刷新，回到前台再补
    dirtyKeys.add(key);
    return;
  }
  if (eventTimers.has(key)) return;
  eventTimers.set(key, setTimeout(() => {
    eventTimers.delete(key);
    const w = windows.get(key);
    if (!w) return;
    if (w.busy) { scheduleWindowRefresh(key, 150); return; }
    refreshWindow(w);
  }, delay === undefined ? 120 : delay));
}

/* ---------- 窗口数据刷新 ---------- */
function refreshAllWindows() {
  windows.forEach((w) => refreshWindow(w));
}

async function refreshWindow(w) {
  if (w.busy || w.state.minimized) return;
  w.busy = true;
  try {
    const [snap, series] = await Promise.all([
      api(`/api/modules/${encodeURIComponent(w.key)}`),
      api(`/api/modules/${encodeURIComponent(w.key)}/series?limit=${SERIES_LIMIT}`),
    ]);
    const m = moduleMap.get(w.key);
    if (m) {
      m.connected = snap.connected;
      m.collecting = snap.collecting;
      m.total_points = snap.total_points;
      m.name = snap.name || m.name;
    }
    w.els.state.textContent =
      (snap.collecting ? '采集中' : (snap.connected ? '已连接' : '未连接'));
    const yLabel = snap.y_label || '';
    const um = /\(([^()]*)\)\s*$/.exec(yLabel);
    const unit = um ? ' ' + um[1] : '';
    const latest = snap.latest && snap.latest.y !== undefined ? fmt(snap.latest.y) + unit : '—';
    w.els.stats.latest.textContent = latest;
    w.els.stats.state.textContent =
      (snap.collecting ? '采集中' : '已停止') + (snap.connected ? '' : ' · 未连接');
    w.els.stats.points.textContent = String(snap.total_points || 0);
    w.els.stats.ylabel.textContent = yLabel || '—';
    renderControls(w, snap.actions || []);
    syncChannels(w, snap, snap.connection);
    w.els.params.textContent = typeof snap.params === 'string'
      ? snap.params
      : JSON.stringify(snap.params || {}, null, 1);
    maybeRefreshSettings(w);
    drawChart(w, series.points || [], snap.x_label, yLabel, series.channels || []);
    syncWindowStates();
  } catch (e) {
    w.els.params.textContent = '读取失败：' + e.message;
  } finally {
    w.busy = false;
  }
}

function syncWindowStates() {
  windows.forEach((w, key) => {
    const m = moduleMap.get(key);
    if (!m) return;
    w.els.state.textContent = m.collecting ? '采集中' : (m.connected ? '已连接' : '未连接');
  });
  updateTaskbar();
}

const ACTION_LABEL = {
  start: '开始采集', stop: '停止采集', toggle: '开始/停止',
  clear: '清空数据', tare: '去皮', calibrate: '校准',
  zero_cal: '零点校准', cancel_zero_cal: '取消零点校准',
};

function renderControls(w, actions) {
  // 只保留无参数控制动作；set_unit / set_mode / set_calibration 等设置项
  // 由参数卡负责，避免点击后因缺少参数而失败
  const buttons = actions.filter(
    (a) => Object.prototype.hasOwnProperty.call(ACTION_LABEL, a));
  const key = buttons.join(',');
  if (w.els.toolbar.dataset.actions === key) return;
  w.els.toolbar.dataset.actions = key;
  w.els.toolbar.innerHTML = '';
  if (!buttons.length) {
    w.els.toolbar.appendChild(el('span', 'panel-hint', '该模块无可用控制动作'));
    return;
  }
  buttons.forEach((a) => {
    const btn = el('button', 'ctrl-btn', ACTION_LABEL[a]);
    btn.type = 'button';
    btn.addEventListener('click', () => sendAction(w, a, btn));
    w.els.toolbar.appendChild(btn);
  });
}

async function sendAction(w, action, btn) {
  if (w.busyCmd) return;
  w.busyCmd = true;
  if (btn) btn.disabled = true;
  const generic = ['start', 'stop', 'toggle'].includes(action);
  const url = generic
    ? `/api/modules/${encodeURIComponent(w.key)}/collect`
    : `/api/modules/${encodeURIComponent(w.key)}/command`;
  try {
    const d = await api(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action }),
    });
    toast(d.message || '已执行：' + (ACTION_LABEL[action] || action));
    await refreshWindow(w);
  } catch (e) {
    toast('命令失败：' + e.message);
  } finally {
    w.busyCmd = false;
    if (btn) btn.disabled = false;
  }
}

/* ---------- 多通道管理（新增 / 删除 / 连接 / 采样频率） ---------- */
function channelModeOptions(conn) {
  const modes = conn && conn.modes;
  if (modes && modes.length) return modes;
  return [{ text: '有线串口', enabled: true }, { text: '模拟器', enabled: true }];
}

function channelModeLabel(ch) {
  return ch && ch.mode === 'simulator' ? '模拟器' : '有线串口';
}

function fillChannelModes(select, conn) {
  const modes = channelModeOptions(conn);
  const sig = modes.map((m) => m.text + (m.enabled === false ? '!' : '')).join('|');
  if (select.dataset.sig === sig) return;
  select.dataset.sig = sig;
  const prev = select.value;
  select.innerHTML = '';
  modes.forEach((m) => {
    const o = document.createElement('option');
    o.value = m.text;
    o.textContent = m.text;
    if (m.enabled === false) o.disabled = true;
    select.appendChild(o);
  });
  if (prev && modes.some((m) => m.text === prev)) select.value = prev;
}

function fillChannelPorts(select, conn, current) {
  const ports = (conn && conn.ports) ? conn.ports.slice() : [];
  if (current && current !== '无可用串口' && !ports.includes(current)) ports.unshift(current);
  const sig = ports.join('|');
  if (select.dataset.sig === sig) return;
  select.dataset.sig = sig;
  select.innerHTML = '';
  if (!ports.length) {
    const o = document.createElement('option');
    o.value = '';
    o.textContent = '（无可用串口）';
    select.appendChild(o);
  } else {
    ports.forEach((p) => {
      const o = document.createElement('option');
      o.value = p;
      o.textContent = p;
      select.appendChild(o);
    });
  }
}

function makeChannelRow(w, ch) {
  const row = el('div', 'channel-row');
  row.dataset.cid = String(ch.id);
  const color = el('span', 'channel-color');
  const name = document.createElement('input');
  name.className = 'channel-name';
  name.type = 'text';
  name.placeholder = '通道名称';
  name.title = '通道名称';
  const mode = document.createElement('select');
  mode.className = 'channel-mode';
  mode.title = '连接方式';
  const port = document.createElement('select');
  port.className = 'channel-port';
  port.title = '串口设备';
  const rate = document.createElement('input');
  rate.className = 'channel-rate';
  rate.type = 'number';
  rate.min = '10';
  rate.step = '10';
  rate.title = '采样间隔（ms）';
  const unit = el('span', 'channel-unit', 'ms');
  const connect = el('button', 'conn-mini channel-connect', '连接');
  connect.type = 'button';
  const remove = el('button', 'conn-mini danger channel-remove', '删除');
  remove.type = 'button';
  row.append(color, name, mode, port, rate, unit, connect, remove);

  row._refs = { color, name, mode, port, rate, connect, remove };
  row._channel = ch;

  name.addEventListener('change', () => {
    const value = name.value.trim();
    if (!value || value === row._channel.name) return;
    updateChannel(w, row._channel, { name: value }, name);
  });
  mode.addEventListener('change', () => {
    const serial = mode.value.includes('串口');
    port.classList.toggle('hidden', !serial);
    updateChannel(w, row._channel, { mode: mode.value }, mode);
  });
  port.addEventListener('change', () => {
    updateChannel(w, row._channel, { port: port.value }, port);
  });
  rate.addEventListener('change', () => {
    const value = Math.max(10, parseInt(rate.value, 10) || 10);
    rate.value = String(value);
    if (value !== row._channel.sample_interval_ms) {
      updateChannel(w, row._channel, { sample_interval_ms: value }, rate);
    }
  });
  connect.addEventListener('click', () => {
    const ch = row._channel;
    if (ch.connected) {
      channelRequest(w, `/api/modules/${encodeURIComponent(w.key)}/channels/${ch.id}/disconnect`,
        'POST', null, connect);
      return;
    }
    const isSerial = mode.value.includes('串口');
    if (isSerial && !port.value) {
      toast('请选择串口后再连接');
      return;
    }
    updateChannel(w, ch, {
      mode: mode.value,
      port: isSerial ? port.value : '',
      connect: true,
    }, connect);
  });
  remove.addEventListener('click', () => removeChannel(w, row._channel, remove));
  return row;
}

function syncChannelRow(row, ch, conn) {
  const r = row._refs;
  row._channel = ch;
  r.color.style.background = ch.color || '#187aff';
  if (document.activeElement !== r.name && r.name.value !== ch.name) {
    r.name.value = ch.name || '';
  }
  fillChannelModes(r.mode, conn);
  const label = channelModeLabel(ch);
  if (document.activeElement !== r.mode && r.mode.value !== label) r.mode.value = label;
  const isSerial = r.mode.value.includes('串口');
  r.port.classList.toggle('hidden', !isSerial);
  fillChannelPorts(r.port, conn, ch.port);
  if (isSerial && document.activeElement !== r.port && ch.port && r.port.value !== ch.port) {
    r.port.value = ch.port;
  }
  if (document.activeElement !== r.rate) r.rate.value = String(ch.sample_interval_ms);
  r.connect.textContent = ch.connected ? '断开' : '连接';
  row.classList.toggle('channel-connected', !!ch.connected);
}

function syncChannels(w, snap, conn) {
  const box = w.els.channels;
  if (!box) return;
  const channels = snap.channels || [];
  const seen = new Set();
  channels.forEach((ch) => {
    seen.add(String(ch.id));
    let row = box.list.querySelector(`.channel-row[data-cid="${ch.id}"]`);
    if (!row) {
      row = makeChannelRow(w, ch);
      box.list.appendChild(row);
    }
    syncChannelRow(row, ch, conn);
  });
  box.list.querySelectorAll('.channel-row').forEach((row) => {
    if (!seen.has(row.dataset.cid)) row.remove();
  });
}

async function channelRequest(w, path, method, body, btn) {
  if (w.busyCmd) return;
  w.busyCmd = true;
  if (btn) btn.disabled = true;
  try {
    const d = await api(path, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: body === null || body === undefined ? undefined : JSON.stringify(body),
    });
    toast(d.message || '已更新');
    await refreshWindow(w);
  } catch (e) {
    toast('操作失败：' + e.message);
    await refreshWindow(w);
  } finally {
    w.busyCmd = false;
    if (btn) btn.disabled = false;
  }
}

function updateChannel(w, ch, fields, btn) {
  return channelRequest(w,
    `/api/modules/${encodeURIComponent(w.key)}/channels/${ch.id}`,
    'PATCH', fields, btn);
}

function addChannel(w, btn) {
  const n = w.els.channels.list.querySelectorAll('.channel-row').length + 1;
  channelRequest(w, `/api/modules/${encodeURIComponent(w.key)}/channels`,
    'POST', { name: '通道' + n, mode: '模拟器', connect: true }, btn);
}

function removeChannel(w, ch, btn) {
  if (!window.confirm(`确认删除「${ch.name}」？`)) return;
  channelRequest(w,
    `/api/modules/${encodeURIComponent(w.key)}/channels/${ch.id}`,
    'DELETE', null, btn);
}

async function sendCommand(w, action, params, btn) {
  if (w.busyCmd) return;
  w.busyCmd = true;
  if (btn) btn.disabled = true;
  try {
    const d = await api(`/api/modules/${encodeURIComponent(w.key)}/command`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action, params }),
    });
    toast(d.message || '已执行：' + (ACTION_LABEL[action] || action));
    await refreshWindow(w);
  } catch (e) {
    toast('命令失败：' + e.message);
    await refreshWindow(w);   // 失败也回读，让下拉回到真实状态
  } finally {
    w.busyCmd = false;
    if (btn) btn.disabled = false;
  }
}

/* ---------- ECharts 曲线（滚动窗口，自适应大小与暗色） ---------- */
function themeDark() {
  return resolveDarkMode();
}

function getChart(w) {
  if (!w.chart) {
    if (typeof echarts === 'undefined') {
      w.els.chart.innerHTML = '<div class="win-msg">图表库加载失败：请按 Ctrl+F5 强制刷新页面</div>';
      throw new Error('echarts 未加载');
    }
    w.chart = echarts.init(w.els.chart, null, { renderer: 'canvas' });
    // 容器是 flex 布局，尺寸变化不触发 window.resize，须监听容器本身
    new ResizeObserver(() => w.chart && w.chart.resize()).observe(w.els.chart);
  }
  return w.chart;
}

function drawChart(w, points, xLabel, yLabel, channels) {
  if (typeof echarts === 'undefined') return; // 库未加载时不重复刷错误提示
  // 容器尚无尺寸（最小化 / 布局未完成）时初始化会得到 0 尺寸画布
  if (w.els.chart.clientWidth === 0 || w.els.chart.clientHeight === 0) {
    if (w.chart) w.chart.resize();
    return;
  }
  const dark = themeDark();
  const axis = dark ? '#9aa0a8' : '#666';
  const split = dark ? 'rgba(255,255,255,0.12)' : 'rgba(0,0,0,0.08)';
  const c = getChart(w);

  const channelList = (Array.isArray(channels) ? channels : [])
    .filter((ch) => ch.visible !== false);   // 桌面端隐藏的通道网页端也隐藏
  const seriesList = channelList.length
    ? channelList.map((ch) => ({
        name: ch.name || ('通道' + ch.id),
        type: 'line',
        showSymbol: false,
        lineStyle: { color: ch.color || '#187aff', width: 2 },
        itemStyle: { color: ch.color || '#187aff' },
        emphasis: { focus: 'series' },
        data: (ch.points || []).map((p) => [p[0], Number(p[1])]),
      }))
    : [{
        name: yLabel || '数据',
        type: 'line',
        showSymbol: false,
        lineStyle: { color: '#187aff', width: 2 },
        itemStyle: { color: '#187aff' },
        data: (points || []).map((p) => [p[0], Number(p[1])]),
      }];
  const hasData = seriesList.some((s) => s.data.length >= 2);
  const showLegend = seriesList.length > 1;
  w._lastDraw = { points, xLabel, yLabel, channels: channelList };   // 系统主题切换时据此重绘

  const option = {
    backgroundColor: 'transparent',
    animation: false,
    grid: { left: 52, right: 16, top: showLegend ? 42 : 26, bottom: 32 },
    legend: showLegend ? {
      top: 0,
      left: 'center',
      textStyle: { color: axis, fontSize: 11 },
      data: seriesList.map((s) => s.name),
    } : undefined,
    title: hasData ? undefined : {
      text: '暂无数据（开始采集后这里会出现曲线）',
      left: 'center', top: 'middle',
      textStyle: { color: axis, fontSize: 12, fontWeight: 'normal' },
    },
    xAxis: {
      type: 'value',
      name: xLabel || '',
      nameLocation: 'end',
      nameTextStyle: { color: axis, fontSize: 11 },
      min: hasData ? (v) => v.min : 0,
      max: hasData ? (v) => (v.max === v.min ? v.min + 1 : v.max) : 1,
      axisLabel: { color: axis, fontSize: 11, formatter: fmt },
      axisLine: { lineStyle: { color: axis } },
      splitLine: { show: false },
    },
    yAxis: {
      type: 'value',
      name: yLabel || '',
      nameTextStyle: { color: axis, fontSize: 11, align: 'left' },
      scale: true,
      axisLabel: { color: axis, fontSize: 11, formatter: fmt },
      axisLine: { lineStyle: { color: axis } },
      splitLine: { lineStyle: { color: split } },
    },
    tooltip: {
      trigger: 'axis',
      confine: true,
      valueFormatter: (v) => fmt(Number(v)),
    },
    series: seriesList,
  };
  c.setOption(option, true);
}

/* ---------- 时钟 ---------- */
function updateClock() {
  const d = new Date();
  const p = (n) => String(n).padStart(2, '0');
  $('clock-time').textContent = p(d.getHours()) + ':' + p(d.getMinutes());
  $('clock-date').textContent =
    `${d.getMonth() + 1}月${d.getDate()}日 周${'日一二三四五六'[d.getDay()]}`;
}

/* ---------- 登录页（鉴权开启时拦截，参考路由器管理登录） ---------- */
const loginEl = $('login');
const loginInput = $('login-token');
const loginSubmitBtn = $('login-submit');
const loginHintEl = $('login-hint');

let pollingStarted = false;

function setLoginHint(text, kind) {
  loginHintEl.textContent = text;
  loginHintEl.className = 'login-hint' + (kind ? ' ' + kind : '');
}

function showLogin(errText) {
  loginEl.classList.remove('hidden');
  loginInput.value = '';
  loginInput.classList.remove('login-err');
  setLoginHint(errText || '密钥可在上位机「数据接口」设置页查看或重新生成',
               errText ? 'err' : '');
  setTimeout(() => loginInput.focus(), 60);
}

function closeLogin() {
  loginEl.classList.add('hidden');
}

/** 登录成功后把密钥写进地址栏：刷新 / 分享链接可直接进入 */
function putTokenInUrl(t) {
  try {
    const p = new URLSearchParams(location.search);
    p.set('token', t);
    history.replaceState(null, '', location.pathname + '?' + p.toString() + location.hash);
  } catch (e) { /* 忽略 */ }
}

/** 探测鉴权状态与已存密钥是否有效（独立 fetch，不触发 onAuthError 弹面板） */
async function probeAuth() {
  let resp;
  try {
    resp = await fetch('/api/auth/check', { headers: { 'X-Auth-Token': getToken() } });
  } catch (e) {
    throw new Error('无法连接数据接口');
  }
  if (resp.status === 401) return { ok: false, scope: 'auth', auth_required: true };
  if (!resp.ok) throw new Error('HTTP ' + resp.status);
  return resp.json();
}

/** 登录提交：校验通过才放行，并把密钥带进地址栏 */
async function doLogin() {
  const v = loginInput.value.trim();
  if (!v) {
    setLoginHint('请输入访问密钥', 'err');
    loginInput.focus();
    return;
  }
  loginSubmitBtn.disabled = true;
  try {
    const resp = await fetch('/api/auth/check', { headers: { 'X-Auth-Token': v } });
    if (resp.status === 401) throw new Error('密钥不正确，请重新输入');
    if (!resp.ok) throw new Error('服务异常（HTTP ' + resp.status + '）');
    setToken(v);
    putTokenInUrl(v);
    authState = 'ok';
    closeLogin();
    enterDashboard();
    toast('登录成功：地址已带上密钥，刷新或分享链接可直接进入');
  } catch (e) {
    setLoginHint(e.message, 'err');
    loginInput.classList.add('login-err');
    loginEl.classList.remove('shake');
    void loginEl.offsetWidth;   // 强制重排以重放抖动动画
    loginEl.classList.add('shake');
    loginInput.focus();
    loginInput.select();
  } finally {
    loginSubmitBtn.disabled = false;
  }
}

/** 登录放行后：同步密钥 UI 并启动数据轮询 */
function enterDashboard() {
  authScope = 'auth';
  tokenInput.value = getToken();
  updateAuthUI();
  if (getToken()) {
    setTokenHint('已保存密钥 ' + maskToken(getToken()) + '，局域网访问已通过校验', 'ok');
  }
  startPolling();
  refreshOverview();
}

/** 本机回环 / 局域网免密钥：不显示任何密钥 UI，直接进桌面 */
function enterDashboardNoAuth(scope) {
  authScope = scope || 'loopback';
  closeLogin();
  updateAuthUI();
  setTokenHint(authScope === 'loopback'
    ? '本机访问免密钥：读写均可直接操作（局域网设备才需要密钥）'
    : '局域网访问鉴权已关闭：读写操作均无需密钥');
  startPolling();
}

function startPolling() {
  if (pollingStarted) return;
  pollingStarted = true;
  refreshOverview();
  refreshWebSettings();          // 字体设置：进桌面后拉一次并填充下拉框
  refreshLogSettings();          // 运行日志设置：进桌面后拉一次
  startEventStream();            // 实时推送：任一端的修改立即反映到各端
  setInterval(refreshOverview, POLL_OVERVIEW_MS);
  // 局域网/鉴权状态：桌面端改了也要同步过来（比 refreshWebSettings 轻，
  // 只在真变了的时候才去拉完整设置）
  setInterval(pollLanState, POLL_OVERVIEW_MS);
  setInterval(() => {
    if (document.hidden) return;
    // SSE 正常且刚收到事件时跳过：事件已触发定向刷新，避免重复请求
    if (sseAlive && Date.now() - lastKernelEventAt < 5000) return;
    refreshAllWindows();
  }, POLL_DETAIL_MS);
}

function bindEvents() {
  startBtn.addEventListener('click', (e) => { e.stopPropagation(); togglePanel(); });
  // 切回前台：补刷后台期间攒下的窗口，并重建已关闭的事件流
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) return;
    if (dirtyKeys.size) {
      const keys = [...dirtyKeys];
      dirtyKeys.clear();
      keys.forEach((k) => scheduleWindowRefresh(k));
    }
    if (sse && sse.readyState === 2) startEventStream();
  });
  $('panel-close').addEventListener('click', closePanel);
  authBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    openPanel();
    tokenInput.focus();
    tokenInput.select();
  });
  tokenSubmitBtn.addEventListener('click', submitToken);
  tokenInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') { e.preventDefault(); submitToken(); }
  });
  // 外观：字体下拉框（切换即写服务端）
  if (fontSelectEl) fontSelectEl.addEventListener('change', onFontChange);
  // 外观：主题模式（Segmented）与强调色（预设色板 + 取色器）
  if (themeSegmentedEl) {
    themeSegmentedEl.addEventListener('click', (e) => {
      const btn = e.target.closest('button[data-theme-mode]');
      if (btn) onThemeModePick(btn.dataset.themeMode);
    });
  }
  if (accentSwatchesEl) {
    accentSwatchesEl.addEventListener('click', (e) => {
      const btn = e.target.closest('button.accent-swatch');
      if (btn) onAccentPick(btn.dataset.color);
    });
  }
  if (accentInputEl) {
    accentInputEl.addEventListener('change', () => onAccentPick(accentInputEl.value));
  }
  // 数据接口：重新生成局域网访问密钥
  if (tokenRegenBtn) tokenRegenBtn.addEventListener('click', onRegenerateToken);
  // 运行日志：开关 / 详细度 / 最大条数 / 下载
  if (logSwitchEl) logSwitchEl.addEventListener('change', () => onLogChange('switch'));
  if (logLevelEl) logLevelEl.addEventListener('change', () => onLogChange('level'));
  if (logMaxEl) logMaxEl.addEventListener('change', () => onLogChange('max'));
  if (logDownloadEl) logDownloadEl.addEventListener('click', onLogDownload);
  // 局域网访问开关（切换即重启服务重新绑定网卡）
  if (lanSwitchEl) lanSwitchEl.addEventListener('change', onLanChange);
  // 登录页
  loginSubmitBtn.addEventListener('click', doLogin);
  loginInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') { e.preventDefault(); doLogin(); }
  });
  loginInput.addEventListener('input', () => {
    loginInput.classList.remove('login-err');
    if (loginHintEl.classList.contains('err')) {
      setLoginHint('密钥可在上位机「数据接口」设置页查看或重新生成');
    }
  });
  document.addEventListener('pointerdown', (e) => {
    if (panelEl.classList.contains('hidden')) return;
    if (panelEl.contains(e.target) || startBtn.contains(e.target) || authBtn.contains(e.target)) return;
    closePanel();
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') closePanel();
  });
  // 系统主题切换时重绘曲线 + 更换模块图标（仅「跟随系统」模式响应）
  const mq = window.matchMedia('(prefers-color-scheme: dark)');
  const onTheme = () => {
    if (webThemeMode !== 'system') return;
    applyThemeMode('system');
  };
  if (mq.addEventListener) mq.addEventListener('change', onTheme);
  window.addEventListener('resize', () => {
    windows.forEach((w) => {
      if (w.chart) w.chart.resize();
      // 窗口变大出界时拉回可视区
      const b = desktopEl.getBoundingClientRect();
      const r = w.el.getBoundingClientRect();
      if (r.left > b.width - 80) w.el.style.left = Math.max(0, b.width - r.width) + 'px';
      if (r.top > b.height - 32) w.el.style.top = Math.max(0, b.height - 32) + 'px';
    });
  });
}

/** 启动门卫：先探测鉴权档位，再决定进桌面还是拦在登录页
 *
 * 服务端按「请求来源」判定鉴权：
 *   loopback —— 本机回环，读写免密钥，直接进
 *   off      —— 局域网 + 用户关闭鉴权，同样免密钥
 *   auth     —— 局域网 + 鉴权开启，必须带对密钥，否则登录页
 */
async function startup() {
  updateClock();
  setInterval(updateClock, 1000);
  bindEvents();
  updateAuthUI();
  tokenInput.value = getToken();
  let auth;
  try {
    auth = await probeAuth();
  } catch (e) {
    // 页面由同一服务托管，走到这里通常是代理/网络异常
    showLogin('无法连接数据接口：' + e.message);
    return;
  }
  const scope = auth.scope || (auth.auth_enabled ? 'auth' : 'off');
  if (scope !== 'auth') {          // 本机回环 / 鉴权关闭：免登录直接进
    enterDashboardNoAuth(scope);
    return;
  }
  authScope = 'auth';
  if (auth.ok) {                   // 已带正确密钥（URL / 上次保存）
    closeLogin();
    enterDashboard();
    if (urlTokenApplied) {
      setTimeout(() => toast('已通过链接自动登录，可直接控制实验'), 400);
    }
    return;
  }
  showLogin();                     // 局域网 + 鉴权开启且无有效密钥 → 登录页
}

startup();