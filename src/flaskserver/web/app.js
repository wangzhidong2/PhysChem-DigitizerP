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
const SIDE_KEY = 'pcd_side_open';  // 参数侧边栏展开状态（全局记忆）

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
const toastEl = $('toast');

/* ---------- 状态 ---------- */
let modules = [];                 // /api/modules 的返回
const moduleMap = new Map();      // key -> 模块摘要
const windows = new Map();        // key -> 窗口对象
let zCounter = 10;
let urlTokenApplied = false;
let authState = 'unknown';       // 'ok' | 'err' | 'unknown'：最近一次请求的密钥校验结果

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
    setTokenHint('已清除密钥：写操作将无法通过校验');
  }
  await refreshOverview();
  refreshAllWindows();
  if (!v) return;                       // 清除密钥：保留上方提示
  if (authState === 'err') return;      // 校验失败：保留 onAuthError 写入的错误提示
  setTokenHint('已保存密钥 ' + maskToken(v) + '，写操作（开始/停止采集等）已可用', 'ok');
}

function setToken(t) {
  try {
    if (t) localStorage.setItem(TOKEN_KEY, t);
    else localStorage.removeItem(TOKEN_KEY);
  } catch (e) { /* localStorage 不可用时仅本次会话有效 */ }
  tokenInput.value = t || '';
  updateAuthUI();
  // 密钥变化后重建事件流（局域网模式下读操作也要带 token）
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
  if (fontHintEl) {
    fontHintEl.textContent = d.font_embedded
      ? `内嵌字体 ${d.font_name} 由服务端提供，手机等未安装该字体的设备也能正常显示`
      : '内嵌字体文件缺失，已回退系统字体（检查 assets/fonts/ 是否随程序分发）';
  }
}

/** 用户切换字体：写服务端并即时应用（写操作需访问密钥） */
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

/* ---------- 服务状态与模块列表 ---------- */
async function refreshOverview() {
  await Promise.allSettled([refreshHealth(), refreshModules()]);
}

async function refreshHealth() {
  try {
    const d = await api('/api/health');
    healthDot.className = 'dot ok';
    healthText.textContent = '服务正常';
    serviceInfoEl.textContent =
      `运行 ${Math.round(d.uptime_s || 0)} 秒 · 模块 ${d.modules_n} 个 · 局域网访问${d.lan_access ? '开启' : '关闭'}`;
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
/* 参数侧边栏开关图标（滑杆）：与最大化图标同尺寸，避免标题栏跳动 */
const SIDE_ICON = ('<svg viewBox="0 0 11 11" fill="none" stroke="currentColor">'
  + '<path d="M1 3.2h9M1 7.8h9" stroke-width="1"/>'
  + '<circle cx="3.8" cy="3.2" r="1.5" stroke-width="1"/>'
  + '<circle cx="7.2" cy="7.8" r="1.5" stroke-width="1"/></svg>');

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
  const btnParams = el('button', 'window-control params');
  const btnMin = el('button', 'window-control min', '─');
  const btnMax = el('button', 'window-control max');
  const btnClose = el('button', 'window-control close', '✕');
  btnParams.innerHTML = SIDE_ICON;
  btnMax.innerHTML = MAX_ICON;
  btnParams.title = '实验参数（展开 / 收起侧边栏）';
  btnMin.title = '最小化';
  btnMax.title = '最大化 / 还原';
  btnClose.title = '关闭';
  [btnParams, btnMin, btnMax, btnClose].forEach((b) => { b.type = 'button'; controls.appendChild(b); });
  bar.appendChild(controls);
  node.appendChild(bar);

  // 内容：主栏（实时数据/通道/图表） + 可折叠的实验参数侧边栏
  const content = el('div', 'window-content');
  const mainBox = el('div', 'win-main');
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
  mainBox.appendChild(stats);
  // 多通道管理：每路独立的模式/端口/采样频率/连接/删除
  const channelsBox = el('div', 'win-conn win-channels');
  const channelList = el('div', 'channel-list');
  const addChannelBtn = el('button', 'conn-apply', '+ 新增通道');
  addChannelBtn.type = 'button';
  addChannelBtn.title = '新增一路模拟器通道并立即连接';
  channelsBox.appendChild(el('span', 'conn-label', '通道'));
  channelsBox.appendChild(addChannelBtn);
  channelsBox.appendChild(channelList);
  mainBox.appendChild(channelsBox);
  const toolbar = el('div', 'win-toolbar');
  mainBox.appendChild(toolbar);
  const chartEl = el('div', 'win-chart');
  mainBox.appendChild(chartEl);
  const params = el('pre', 'win-params', '读取中…');
  mainBox.appendChild(params);
  content.appendChild(mainBox);

  // 实验参数侧边栏：字段全部由内核 param_schema 描述，前端不认识任何
  // 具体传感器；改完 POST 一次，内核广播后各端（含桌面 GUI）自行刷新。
  const side = el('aside', 'win-side');
  const sideHead = el('div', 'side-head');
  sideHead.appendChild(el('span', 'side-title', '实验参数'));
  const sideClose = el('button', 'side-close', '»');
  sideClose.type = 'button';
  sideClose.title = '收起参数栏';
  sideHead.appendChild(sideClose);
  const sideBody = el('div', 'side-body');
  const sideHint = el('div', 'side-hint', '读取中…');
  side.appendChild(sideHead);
  side.appendChild(sideBody);
  side.appendChild(sideHint);
  content.appendChild(side);
  node.appendChild(content);
  windowsEl.appendChild(node);

  const w = {
    key, el: node, chart: null, busy: false, busyCmd: false,
    state: { minimized: false, maximized: false, sideOpen: sideOpenByDefault() },
    els: {
      title, state: title.querySelector('.win-state'), stats: statsMap, toolbar, chart: chartEl, params,
      max: btnMax, paramsBtn: btnParams,
      side: { box: side, head: sideHead, body: sideBody, hint: sideHint, close: sideClose },
      channels: { box: channelsBox, list: channelList, add: addChannelBtn },
    },
  };
  if (w.state.sideOpen) node.classList.add('side-open');
  btnParams.classList.toggle('active', w.state.sideOpen);

  // 多通道交互
  addChannelBtn.addEventListener('click', () => addChannel(w, addChannelBtn));

  // 参数侧边栏交互（标题栏按钮展开/收起，栏头 » 收起）
  sideClose.addEventListener('click', () => toggleSidebar(w, false));
  btnParams.addEventListener('click', () => toggleSidebar(w));

  // 交互
  btnMin.addEventListener('click', () => minimizeWindow(w));
  btnMax.addEventListener('click', () => toggleMaximize(w));
  btnClose.addEventListener('click', () => closeWindow(w));
  node.addEventListener('pointerdown', () => focusWindow(w), true);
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
      kind === 'channel_state' || kind === 'params_changed' ||
      kind === 'error') {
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
    syncParams(w, snap);
    w.els.params.textContent = typeof snap.params === 'string'
      ? snap.params
      : JSON.stringify(snap.params || {}, null, 1);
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
  const key = actions.join(',');
  if (w.els.toolbar.dataset.actions === key) return;
  w.els.toolbar.dataset.actions = key;
  w.els.toolbar.innerHTML = '';
  if (!actions.length) {
    w.els.toolbar.appendChild(el('span', 'panel-hint', '该模块无可用控制动作'));
    return;
  }
  actions.forEach((a) => {
    const btn = el('button', 'ctrl-btn', ACTION_LABEL[a] || a);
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

/* ---------- 实验参数侧边栏 ----------
   字段完全由内核 param_schema 描述（键/标签/类型/范围/选项/单位），
   前端不认识任何具体传感器；写入统一走 POST /params，由内核按同一份
   schema 校验，再广播 EVENT_PARAMS_CHANGED 让桌面 GUI 回填控件。 */
function sideOpenByDefault() {
  try {
    const v = localStorage.getItem(SIDE_KEY);
    if (v !== null) return v === '1';
  } catch (e) { /* localStorage 不可用：按屏宽兜底 */ }
  return window.innerWidth >= 900;   // 手机等窄屏默认收起，先把图表留足
}

function toggleSidebar(w, open) {
  const next = open === undefined ? !w.state.sideOpen : !!open;
  if (next === w.state.sideOpen) return;
  w.state.sideOpen = next;
  w.el.classList.toggle('side-open', next);
  if (w.els.paramsBtn) w.els.paramsBtn.classList.toggle('active', next);
  try { localStorage.setItem(SIDE_KEY, next ? '1' : '0'); } catch (e) { /* 忽略 */ }
  // 侧栏占宽变化后容器尺寸变了，ECharts 不会自己感知
  if (w.chart) setTimeout(() => { if (w.chart) w.chart.resize(); }, 220);
}

/** 按 schema 字段描述创建一个输入控件（number / select / switch） */
function paramControl(field) {
  let input;
  if (field.type === 'select') {
    input = document.createElement('select');
    (field.options || []).forEach((o) => {
      const opt = document.createElement('option');
      opt.value = String(o.value);
      opt.textContent = o.label !== undefined ? String(o.label) : String(o.value);
      input.appendChild(opt);
    });
  } else if (field.type === 'switch') {
    input = document.createElement('input');
    input.type = 'checkbox';
  } else {
    input = document.createElement('input');
    input.type = 'number';
    if (field.min !== undefined) input.min = field.min;
    if (field.max !== undefined) input.max = field.max;
    input.step = field.step !== undefined ? field.step : 'any';
  }
  input.className = 'param-input' + (field.type === 'switch' ? ' param-check' : '');
  return input;
}

function makeParamField(w, field) {
  const row = el('div', 'param-row');
  const label = el('label', 'param-label', field.label || field.key);
  if (field.help) label.title = field.help;
  row.appendChild(label);
  const line = el('div', 'param-line');
  const input = paramControl(field);
  line.appendChild(input);
  if (field.unit) line.appendChild(el('span', 'param-unit', field.unit));
  row.appendChild(line);
  if (field.help) row.appendChild(el('div', 'param-help', field.help));
  input.addEventListener('change', () => commitParam(w, field, input));
  return { row, input, field };
}

/** 把内核当前值回填到控件；正在编辑（有焦点）的控件不抢 */
function applyParamValue(entry, value) {
  if (value === undefined || value === null) return;
  const input = entry.input;
  if (document.activeElement === input) return;
  if (entry.field.type === 'switch') {
    input.checked = !!value;
  } else if (String(input.value) !== String(value)) {
    input.value = String(value);
  }
}

/** 与窗口数据同频刷新：schema 变了才重建控件，否则只回填值 */
function syncParams(w, snap) {
  const side = w.els.side;
  if (!side) return;
  const schema = Array.isArray(snap.param_schema) ? snap.param_schema : [];
  const values = (snap.param_values && typeof snap.param_values === 'object')
    ? snap.param_values : {};
  const sig = schema.map((f) => f.key).join(',');
  if (w._paramSig !== sig) {
    w._paramSig = sig;
    side.body.innerHTML = '';
    w._paramEntries = [];
    schema.forEach((f) => {
      const entry = makeParamField(w, f);
      w._paramEntries.push(entry);
      side.body.appendChild(entry.row);
    });
    if (!schema.length) {
      side.body.appendChild(el('div', 'param-help', '该模块暂无可调参数'));
    }
  }
  (w._paramEntries || []).forEach((entry) => {
    applyParamValue(entry, values[entry.field.key]);
  });
  if (side.hint) {
    side.hint.textContent = schema.length
      ? '修改后立即写入内核，桌面端同步刷新'
      : '该模块暂无可调参数';
  }
}

/** 提交一个参数：写内核 → 回读真实值（失败也回读，避免界面与内核不一致） */
async function commitParam(w, field, input) {
  let value;
  if (field.type === 'switch') {
    value = input.checked;
  } else if (field.type === 'select') {
    const hit = (field.options || [])
      .find((o) => String(o.value) === String(input.value));
    value = hit ? hit.value : input.value;
  } else {
    const raw = input.value.trim();
    if (raw === '') { refreshWindow(w); return; }
    value = Number(raw);
    if (!isFinite(value)) {
      toast((field.label || field.key) + ' 必须是数字');
      refreshWindow(w);
      return;
    }
  }
  input.disabled = true;
  try {
    const d = await api(`/api/modules/${encodeURIComponent(w.key)}/params`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ params: { [field.key]: value } }),
    });
    toast(d.message || '参数已更新');
  } catch (e) {
    toast('参数未保存：' + e.message);
  } finally {
    input.disabled = false;
    await refreshWindow(w);
  }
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
  return window.matchMedia('(prefers-color-scheme: dark)').matches;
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
  if (resp.status === 401) return { ok: false, auth_enabled: true };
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
  tokenInput.value = getToken();
  updateAuthUI();
  setTokenHint('已保存密钥 ' + maskToken(getToken()) + '，写操作（开始/停止采集等）已可用', 'ok');
  startPolling();
  refreshOverview();
}

function startPolling() {
  if (pollingStarted) return;
  pollingStarted = true;
  refreshOverview();
  refreshWebSettings();          // 字体设置：进桌面后拉一次并填充下拉框
  startEventStream();            // 实时推送：任一端的修改立即反映到各端
  setInterval(refreshOverview, POLL_OVERVIEW_MS);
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
  // 系统主题切换时重绘曲线 + 更换模块图标（深/浅两套 SVG）
  const mq = window.matchMedia('(prefers-color-scheme: dark)');
  const onTheme = () => {
    windows.forEach((w) => {
      if (w.chart && w._lastDraw) {
        drawChart(w, w._lastDraw.points, w._lastDraw.xLabel, w._lastDraw.yLabel,
          w._lastDraw.channels);
      }
    });
    const theme = themeDark() ? 'dark' : 'light';
    document.querySelectorAll('img.icon-svg[data-module-key]').forEach((img) => {
      img.src = `/api/modules/${encodeURIComponent(img.dataset.moduleKey)}/icon.svg?theme=${theme}`;
    });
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

/** 启动门卫：先探测鉴权，再决定进桌面还是拦在登录页 */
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
  if (!auth.auth_enabled) {        // 鉴权关闭：免登录直接进
    closeLogin();
    authDot.className = 'dot ok';
    authText.textContent = '鉴权已关闭';
    authBtn.title = '服务未开启访问鉴权，所有操作无需密钥';
    setTokenHint('服务未开启访问鉴权：读、写操作均无需密钥');
    startPolling();
    return;
  }
  if (auth.ok) {                   // 已带正确密钥（URL / 上次保存）
    closeLogin();
    enterDashboard();
    if (urlTokenApplied) {
      setTimeout(() => toast('已通过链接自动登录，可直接控制实验'), 400);
    }
    return;
  }
  showLogin();                     // 鉴权开启且无有效密钥 → 登录页
}

startup();