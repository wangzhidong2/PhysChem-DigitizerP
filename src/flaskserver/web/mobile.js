/* ============================================================
   PhysChem 实验仪表盘 —— 移动端前端
   零依赖（仅本地 echarts.min.js）：模块列表 / 实时数据 / 曲线 /
   通道控制 / 实验参数 / 设置与密钥登录。
   与桌面版共用同一套 REST API 与访问密钥。
   ============================================================ */
'use strict';

const TOKEN_KEY = 'pcd_token';
const THEME_CACHE_KEY = 'pcd_theme_mode';
const ACCENT_CACHE_KEY = 'pcd_accent_color';
const ACCENT_PRESETS_DEFAULT = ['#0078d4', '#009688', '#107c10', '#ff8c00',
  '#e81123', '#8764b8', '#607d8b'];
const SERIES_LIMIT = 1000;
const LIST_POLL_MS = 3000;
const DETAIL_POLL_MS = 1000;

const $ = (id) => document.getElementById(id);
const enc = (v) => encodeURIComponent(v);

/* ---------- 状态 ---------- */
let modules = [];
let moduleMap = new Map();
let currentKey = null;
let currentSnap = null;
let lastDetail = null;          // { snap, series } 供主题切换重绘
let listTimer = null;
let detailTimer = null;
let detailBusy = false;
let cmdBusy = false;
let paramBusy = false;
let currentCid = null;
let settingsData = null;
let settingsSig = '';
let settingsAt = 0;
let chart = null;
const channelRows = new Map();  // cid -> 行控件引用
let authScope = 'auth';
let lanBusy = false;
let webThemeMode = 'system';
let webAccentColor = '#0078d4';
let accentPresets = ACCENT_PRESETS_DEFAULT.slice();
let toastTimer = null;
let lastDetailErr = '';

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

function el(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined) n.textContent = text;
  return n;
}

function fmt(v) {
  v = Number(v);
  if (!isFinite(v)) return '—';
  const a = Math.abs(v);
  if (a >= 1000) return v.toFixed(0);
  if (a >= 1) return v.toFixed(2);
  return v.toPrecision(2);
}

function fmtUptime(s) {
  s = Number(s) || 0;
  if (s < 60) return Math.round(s) + ' 秒';
  if (s < 3600) return Math.floor(s / 60) + ' 分钟';
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  return h + ' 小时' + (m ? ' ' + m + ' 分' : '');
}

/* ---------- 外观：主题模式 / 强调色（参考 WinUI 3） ---------- */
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

function themeDark() {
  return resolveDarkMode();
}

function hexToRgba(hex, alpha) {
  const m = /^#([0-9a-f]{6})$/i.exec(String(hex || ''));
  if (!m) return `rgba(0, 120, 212, ${alpha})`;
  const n = parseInt(m[1], 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
}

function applyAccentColor(color, cache = true) {
  let c = String(color || '').trim().toLowerCase();
  if (!/^#[0-9a-f]{6}$/.test(c)) c = '#0078d4';
  webAccentColor = c;
  document.documentElement.style.setProperty('--accent', c);
  document.documentElement.style.setProperty('--accent-soft', hexToRgba(c, 0.14));
  if (cache) {
    try { localStorage.setItem(ACCENT_CACHE_KEY, c); } catch (e) { /* 忽略 */ }
  }
  renderAccentSwatches();
  const inp = $('m-accent-color');
  if (inp && String(inp.value).toLowerCase() !== c) inp.value = c;
}

function renderAccentSwatches() {
  const box = $('m-accent-swatches');
  if (!box) return;
  const list = accentPresets.length ? accentPresets : ACCENT_PRESETS_DEFAULT;
  const sig = list.join(',') + '#' + webAccentColor;
  if (box.dataset.sig === sig) return;
  box.dataset.sig = sig;
  box.innerHTML = '';
  list.forEach((c) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'accent-swatch' +
      (String(c).toLowerCase() === webAccentColor ? ' active' : '');
    b.style.background = c;
    b.dataset.color = c;
    b.title = c;
    box.appendChild(b);
  });
}

function refreshThemeArtifacts() {
  if (lastDetail) drawChart(lastDetail.series, lastDetail.snap);
  const theme = resolveDarkMode() ? 'dark' : 'light';
  document.querySelectorAll('img[data-module-key]').forEach((img) => {
    img.src = `/api/modules/${enc(img.dataset.moduleKey)}/icon.svg?theme=${theme}`;
  });
}

function applyThemeMode(mode, cache = true) {
  webThemeMode = normalizeThemeMode(mode);
  document.documentElement.dataset.theme = resolveDarkMode() ? 'dark' : 'light';
  if (cache) {
    try { localStorage.setItem(THEME_CACHE_KEY, webThemeMode); } catch (e) { /* 忽略 */ }
  }
  const seg = $('m-theme-seg');
  if (seg) {
    seg.querySelectorAll('button[data-theme-mode]').forEach((b) => {
      b.classList.toggle('active', b.dataset.themeMode === webThemeMode);
    });
  }
  if (cache) refreshThemeArtifacts();
}

/* 先用本地缓存渲染外观，避免首屏闪烁（服务端值随后回填） */
try {
  applyThemeMode(localStorage.getItem(THEME_CACHE_KEY) || 'system', false);
  applyAccentColor(localStorage.getItem(ACCENT_CACHE_KEY) || '#0078d4', false);
} catch (e) { /* 忽略 */ }

function toast(msg) {
  const box = $('toast');
  if (!box) return;
  box.textContent = msg;
  box.classList.remove('hidden');
  void box.offsetWidth;         // 强制重排，连续提示也重放动画
  box.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    box.classList.remove('show');
    setTimeout(() => box.classList.add('hidden'), 220);
  }, 2200);
}

/* ---------- 访问密钥 / API ---------- */
function getToken() {
  try { return localStorage.getItem(TOKEN_KEY) || ''; } catch (e) { return ''; }
}

function setToken(v) {
  try {
    if (v) localStorage.setItem(TOKEN_KEY, v);
    else localStorage.removeItem(TOKEN_KEY);
  } catch (e) { /* 隐私模式忽略 */ }
}

function tokenHeaders(extra) {
  const headers = Object.assign({}, extra || {});
  const tok = getToken();
  if (tok) headers['X-Auth-Token'] = tok;
  return headers;
}

/** 地址栏 ?token= 自动保存并从 URL 中去掉（避免密钥留在历史记录里） */
(function applyUrlToken() {
  try {
    const url = new URL(location.href);
    const tok = url.searchParams.get('token');
    if (!tok) return;
    setToken(tok);
    url.searchParams.delete('token');
    history.replaceState(null, '', url.pathname + (url.search || '') + url.hash);
  } catch (e) { /* 忽略 */ }
})();

async function api(path, opts) {
  const init = Object.assign({}, opts || {});
  init.headers = tokenHeaders((opts && opts.headers) || {});
  let resp;
  try {
    resp = await fetch(path, init);
  } catch (e) {
    throw new Error('无法连接数据接口');
  }
  let data = null;
  const ct = resp.headers.get('content-type') || '';
  if (ct.includes('application/json')) {
    try { data = await resp.json(); } catch (e) { data = null; }
  }
  if (resp.status === 401) {
    showLogin('访问密钥缺失或错误');
    throw new Error('访问密钥缺失或错误');
  }
  if (!resp.ok) {
    throw new Error((data && data.message) || ('HTTP ' + resp.status));
  }
  if (data === null) {
    try { data = await resp.json(); } catch (e) { data = {}; }
  }
  return data || {};
}

/* ---------- 登录 ---------- */
function showLogin(errText) {
  stopListPolling();
  stopDetailPolling();
  closeSheet();
  $('login').classList.remove('hidden');
  const hint = $('login-hint');
  if (errText) {
    hint.textContent = errText;
    hint.className = 'hint err';
  } else {
    hint.textContent = '密钥可在上位机「数据接口」卡片查看或重新生成';
    hint.className = 'hint';
  }
  setTimeout(() => { try { $('login-token').focus(); } catch (e) { /* */ } }, 60);
}

function hideLogin() {
  $('login').classList.add('hidden');
}

async function checkAuth() {
  try {
    const resp = await fetch('/api/auth/check', { headers: tokenHeaders() });
    if (resp.ok) {
      hideLogin();
      return true;
    }
    showLogin(resp.status === 401 ? '请输入访问密钥' : '');
    return false;
  } catch (e) {
    toast('无法连接数据接口');
    return false;
  }
}

async function submitLogin() {
  const tok = $('login-token').value.trim();
  if (!tok) {
    const hint = $('login-hint');
    hint.textContent = '请输入访问密钥';
    hint.className = 'hint err';
    return;
  }
  try {
    const resp = await fetch('/api/auth/check', {
      headers: { 'X-Auth-Token': tok },
    });
    if (!resp.ok) {
      const hint = $('login-hint');
      hint.textContent = '密钥错误，请重试';
      hint.className = 'hint err';
      return;
    }
    setToken(tok);
    $('token-input').value = tok;
    $('login-token').value = '';
    hideLogin();
    await startApp();
    if (currentKey) {
      await refreshDetail();
      startDetailPolling();
    }
  } catch (e) {
    const hint = $('login-hint');
    hint.textContent = '无法连接数据接口';
    hint.className = 'hint err';
  }
}

/* ---------- 服务状态 ---------- */
async function refreshHealth(silent) {
  try {
    const h = await api('/api/health');
    authScope = h.scope || authScope;
    const dot = $('health-dot');
    dot.className = 'dot on';
    $('health-text').textContent = '服务在线';
    const info = `模块 ${h.modules_n || 0} 个 · 运行 ${fmtUptime(h.uptime_s)}`
      + ` · ${h.lan_access ? '局域网访问已开' : '仅本机访问'}`;
    $('service-info').textContent = info;
    $('module-count').textContent = `${h.modules_n || 0} 个模块`;
    syncLanUI(!!h.lan_access);
  } catch (e) {
    $('health-dot').className = 'dot';
    $('health-text').textContent = '服务离线';
    if (!silent) toast('服务状态读取失败：' + e.message);
  }
}

function syncLanUI(on) {
  const sw = $('lan-switch');
  if (sw && !lanBusy) {
    sw.checked = on;
    sw.disabled = false;
  }
  $('lan-state').textContent = on ? '开启' : '关闭';
}

async function onLanToggle() {
  if (lanBusy) return;
  const want = $('lan-switch').checked;
  lanBusy = true;
  $('lan-switch').disabled = true;
  try {
    const d = await api('/api/settings/web', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ lan_access: want }),
    });
    toast(d.message || (want ? '局域网访问已开启' : '局域网访问已关闭'));
  } catch (e) {
    $('lan-switch').checked = !want;
    toast('切换失败：' + e.message);
  } finally {
    lanBusy = false;
    await refreshHealth(true);
  }
}

/* ---------- 首页：模块列表 ---------- */
function moduleStateText(m) {
  if (!m) return '未连接';
  if (m.collecting) return '采集中';
  return m.connected ? '已连接' : '未连接';
}

function moduleStateClass(m) {
  if (!m) return 'pill';
  if (m.collecting) return 'pill collecting';
  if (m.connected) return 'pill on';
  return 'pill';
}

function moduleIcon(name, key) {
  const box = el('span', 'module-icon');
  const img = document.createElement('img');
  img.alt = '';
  img.dataset.moduleKey = key;
  img.src = `/api/modules/${enc(key)}/icon.svg?theme=${themeDark() ? 'dark' : 'light'}`;
  img.addEventListener('error', () => {
    box.textContent = iconText(name, key);
  });
  box.appendChild(img);
  return box;
}

function renderModules() {
  const list = $('module-list');
  list.innerHTML = '';
  $('home-empty').classList.toggle('hidden', modules.length > 0);
  modules.forEach((m) => {
    const item = document.createElement('button');
    item.type = 'button';
    item.className = 'module-item';
    item.addEventListener('click', () => openDetail(m.key));

    item.appendChild(moduleIcon(m.name, m.key));
    const main = el('span', 'module-main');
    main.appendChild(el('span', 'module-name', m.name || m.key));
    main.appendChild(el('span', 'module-sub',
      `${m.connected ? '已连接' : '未连接'} · ${m.total_points || 0} 点`));
    item.appendChild(main);
    item.appendChild(el('span', moduleStateClass(m), moduleStateText(m)));
    item.appendChild(el('span', 'module-arrow', '›'));
    list.appendChild(item);
  });
}

async function loadModules(silent) {
  try {
    const d = await api('/api/modules');
    modules = Array.isArray(d.modules) ? d.modules : [];
    moduleMap = new Map(modules.map((m) => [m.key, m]));
    renderModules();
  } catch (e) {
    if (!silent) toast('读取模块失败：' + e.message);
  }
}

function startListPolling() {
  stopListPolling();
  listTimer = setInterval(() => {
    if (document.hidden) return;
    if (currentKey) return;
    loadModules(true);
    refreshHealth(true);
  }, LIST_POLL_MS);
}

function stopListPolling() {
  if (listTimer) {
    clearInterval(listTimer);
    listTimer = null;
  }
}

/* ---------- 详情页导航 / 轮询 ---------- */
function showHome() {
  stopDetailPolling();
  currentKey = null;
  currentSnap = null;
  lastDetail = null;
  channelRows.clear();
  $('view-detail').classList.add('hidden');
  $('view-home').classList.remove('hidden');
  $('back-btn').classList.add('hidden');
  $('page-title').textContent = 'PhysChem';
  $('page-sub').textContent = '实验数据仪表盘';
  window.scrollTo(0, 0);
  startListPolling();
  loadModules(true);
  refreshHealth(true);
}

function openDetail(key) {
  const m = moduleMap.get(key) || { key, name: key };
  currentKey = key;
  currentSnap = null;
  lastDetail = null;
  lastDetailErr = '';
  currentCid = null;
  settingsData = null;
  settingsSig = '';
  settingsAt = 0;
  channelRows.clear();
  $('channel-list').innerHTML = '';
  $('param-list').innerHTML = '';
  $('detail-points').textContent = '0';
  $('detail-latest').textContent = '—';
  $('detail-label').textContent = '';
  $('detail-state').textContent = '读取中…';
  $('detail-dot').className = 'dot';
  $('detail-params').textContent = '';
  $('collect-btn').textContent = '开始采集';
  stopListPolling();
  $('view-home').classList.add('hidden');
  $('view-detail').classList.remove('hidden');
  $('back-btn').classList.remove('hidden');
  $('page-title').textContent = m.name || m.key;
  $('page-sub').textContent = m.key || '';
  window.scrollTo(0, 0);
  refreshDetail();
  loadSettings(undefined, true);
  startDetailPolling();
}

function startDetailPolling() {
  stopDetailPolling();
  detailTimer = setInterval(() => {
    if (document.hidden || !currentKey) return;
    refreshDetail();
  }, DETAIL_POLL_MS);
}

function stopDetailPolling() {
  if (detailTimer) {
    clearInterval(detailTimer);
    detailTimer = null;
  }
}

async function refreshDetail() {
  if (!currentKey || detailBusy) return;
  const key = currentKey;
  detailBusy = true;
  try {
    const [snap, series] = await Promise.all([
      api(`/api/modules/${enc(key)}`),
      api(`/api/modules/${enc(key)}/series?limit=${SERIES_LIMIT}`),
    ]);
    if (currentKey !== key) return;
    lastDetailErr = '';
    currentSnap = snap;
    lastDetail = { snap, series };
    renderDetail(snap, series);
  } catch (e) {
    if (currentKey === key && e.message !== lastDetailErr) {
      lastDetailErr = e.message;
      if (!/访问密钥/.test(e.message)) toast('刷新失败：' + e.message);
    }
  } finally {
    detailBusy = false;
  }
}

/* ---------- 详情页渲染 ---------- */
const ACTION_LABEL = {
  tare: '去皮', zero_cal: '零点校准', cancel_zero_cal: '取消零点校准',
  calibrate: '校准',
};

function statusText(snap) {
  if (!snap) return '未连接';
  if (snap.collecting) return '采集中';
  return snap.connected ? '已连接' : '未连接';
}

function renderDetail(snap, series) {
  $('detail-dot').className = 'dot'
    + (snap.collecting ? ' collecting' : (snap.connected ? ' on' : ''));
  $('detail-state').textContent = statusText(snap);
  $('detail-points').textContent = String(snap.total_points || 0);

  const yLabel = snap.y_label || '';
  const um = /\(([^()]*)\)\s*$/.exec(yLabel);
  const unit = um ? ' ' + um[1] : '';
  const latest = (snap.latest && snap.latest.y !== undefined &&
    snap.latest.y !== null) ? fmt(snap.latest.y) + unit : '—';
  $('detail-latest').textContent = latest;
  $('detail-label').textContent = yLabel || snap.name || '';

  const collecting = !!snap.collecting;
  const hasData = (snap.total_points || 0) > 0;
  $('collect-btn').textContent = collecting
    ? '暂停采集' : (hasData ? '继续采集' : '开始采集');

  $('detail-params').textContent = typeof snap.params === 'string'
    ? snap.params : JSON.stringify(snap.params || {}, null, 2);

  renderActions(snap.actions || []);
  renderChannels(snap.channels || [], snap.connection);
  drawChart(series, snap);
  maybeRefreshSettings();
}

function renderActions(actions) {
  const box = $('actions-list');
  const card = $('actions-card');
  const list = actions.filter((a) => Object.prototype.hasOwnProperty.call(ACTION_LABEL, a));
  box.innerHTML = '';
  if (!list.length) {
    card.classList.add('hidden');
    return;
  }
  card.classList.remove('hidden');
  list.forEach((a) => {
    const btn = el('button', 'btn', ACTION_LABEL[a]);
    btn.type = 'button';
    btn.addEventListener('click', () => sendCommand(a, btn));
    box.appendChild(btn);
  });
}

async function onCollectClick() {
  if (!currentSnap || !currentKey || cmdBusy) return;
  const action = currentSnap.collecting ? 'stop' : 'start';
  cmdBusy = true;
  $('collect-btn').disabled = true;
  try {
    const d = await api(`/api/modules/${enc(currentKey)}/collect`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action }),
    });
    toast(d.message || (action === 'start' ? '已开始采集' : '已暂停采集'));
    await refreshDetail();
  } catch (e) {
    toast('操作失败：' + e.message);
  } finally {
    cmdBusy = false;
    $('collect-btn').disabled = false;
  }
}

async function onClearClick() {
  if (!currentKey || cmdBusy) return;
  if (!window.confirm('确认清除当前模块的全部实验数据？')) return;
  cmdBusy = true;
  try {
    const d = await api(`/api/modules/${enc(currentKey)}/command`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action: 'clear' }),
    });
    toast(d.message || '已清除数据');
    await refreshDetail();
  } catch (e) {
    toast('清除失败：' + e.message);
  } finally {
    cmdBusy = false;
  }
}

async function onCsvClick() {
  if (!currentKey) return;
  try {
    const resp = await fetch(`/api/modules/${enc(currentKey)}/export.csv`, {
      headers: tokenHeaders(),
    });
    if (resp.status === 401) {
      showLogin('访问密钥缺失或错误');
      return;
    }
    if (!resp.ok) {
      let msg = 'HTTP ' + resp.status;
      try { msg = (await resp.json()).message || msg; } catch (e) { /* */ }
      toast('导出失败：' + msg);
      return;
    }
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    const stamp = new Date().toISOString().replace(/[-:T]/g, '').slice(0, 14);
    a.href = url;
    a.download = `${currentKey}_data_${stamp}.csv`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
    toast('已导出 CSV');
  } catch (e) {
    toast('导出失败：' + e.message);
  }
}

async function sendCommand(action, btn) {
  if (!currentKey || cmdBusy) return;
  cmdBusy = true;
  if (btn) btn.disabled = true;
  try {
    const d = await api(`/api/modules/${enc(currentKey)}/command`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action }),
    });
    toast(d.message || '已执行');
    await refreshDetail();
  } catch (e) {
    toast('操作失败：' + e.message);
  } finally {
    cmdBusy = false;
    if (btn && btn.isConnected) btn.disabled = false;
  }
}

/* ---------- 通道 ---------- */
function makeChannelField(labelText, control) {
  const wrap = el('label', 'channel-field');
  wrap.appendChild(el('span', 'field-label', labelText));
  wrap.appendChild(control);
  return wrap;
}

function buildChannelRow(ch) {
  const row = el('div', 'channel-item');
  row.dataset.cid = String(ch.id);

  const head = el('div', 'channel-head');
  const color = el('span', 'channel-color');
  const name = document.createElement('input');
  name.className = 'input channel-name';
  name.type = 'text';
  name.placeholder = '通道名称';
  const state = el('span', 'pill');
  const connBtn = el('button', 'btn small');
  connBtn.type = 'button';
  const delBtn = el('button', 'btn small danger', '删除');
  delBtn.type = 'button';
  head.append(color, name, state, connBtn, delBtn);

  const body = el('div', 'channel-body');
  const mode = document.createElement('select');
  mode.className = 'input';
  const port = document.createElement('select');
  port.className = 'input';
  const rate = document.createElement('input');
  rate.className = 'input';
  rate.type = 'number';
  rate.min = '10';
  rate.step = '10';
  rate.inputMode = 'numeric';
  const portField = makeChannelField('串口（有线）', port);
  body.append(makeChannelField('连接方式', mode),
    portField, makeChannelField('采样间隔 (ms)', rate));

  row.append(head, body);
  const refs = {
    row, color, name, state, connBtn, delBtn, mode, port, rate, portField,
    channel: ch,
  };
  row._refs = refs;

  name.addEventListener('change', () => {
    const value = name.value.trim();
    if (!value || value === refs.channel.name) {
      name.value = refs.channel.name || '';
      return;
    }
    updateChannel(row, { name: value }, name);
  });
  mode.addEventListener('change', () => {
    const value = mode.value;
    refs.portField.classList.toggle('hidden', !value.includes('串口'));
    updateChannel(row, { mode: value }, mode);
  });
  port.addEventListener('change', () => {
    updateChannel(row, { port: port.value }, port);
  });
  rate.addEventListener('change', () => {
    const value = Math.max(10, parseInt(rate.value, 10) || 10);
    rate.value = String(value);
    if (value !== refs.channel.sample_interval_ms) {
      updateChannel(row, { sample_interval_ms: value }, rate);
    }
  });
  connBtn.addEventListener('click', () => {
    const ch2 = refs.channel;
    if (ch2.connected) {
      channelRequest(`/api/modules/${enc(currentKey)}/channels/${ch2.id}/disconnect`,
        'POST', null, connBtn);
      return;
    }
    const isSerial = mode.value.includes('串口');
    if (isSerial && !port.value) {
      toast('请选择串口后再连接');
      return;
    }
    channelRequest(`/api/modules/${enc(currentKey)}/channels/${ch2.id}`, 'PATCH', {
      mode: mode.value,
      port: isSerial ? port.value : '',
      connect: true,
    }, connBtn);
  });
  delBtn.addEventListener('click', () => {
    const ch2 = refs.channel;
    if (!window.confirm(`确认删除「${ch2.name}」？`)) return;
    channelRequest(`/api/modules/${enc(currentKey)}/channels/${ch2.id}`,
      'DELETE', null, delBtn);
  });
  return refs;
}

function fillOptions(select, options, currentValue) {
  const sig = options.map((o) => `${o.value}|${o.label}|${o.disabled ? 1 : 0}`).join(',')
    + '#' + currentValue;
  if (select.dataset.sig === sig) return;
  select.dataset.sig = sig;
  select.innerHTML = '';
  options.forEach((o) => {
    const opt = document.createElement('option');
    opt.value = o.value;
    opt.textContent = o.label;
    if (o.disabled) opt.disabled = true;
    select.appendChild(opt);
  });
  if (options.some((o) => o.value === currentValue)) select.value = currentValue;
}

function channelModeLabel(ch) {
  return ch && ch.mode === 'simulator' ? '模拟器' : '有线串口';
}

function syncChannelRow(refs, ch, conn) {
  refs.channel = ch;
  const r = refs;
  r.color.style.background = ch.color || '#187aff';
  if (document.activeElement !== r.name && r.name.value !== (ch.name || '')) {
    r.name.value = ch.name || '';
  }
  r.state.textContent = ch.connected ? '已连接' : '未连接';
  r.state.className = 'pill' + (ch.connected ? ' on' : '');
  r.connBtn.textContent = ch.connected ? '断开' : '连接';
  r.connBtn.className = 'btn small' + (ch.connected ? '' : ' primary');

  const modes = (conn && Array.isArray(conn.modes) && conn.modes.length)
    ? conn.modes : [{ text: '有线串口', enabled: true }, { text: '模拟器', enabled: true }];
  const modeOpts = modes.map((m) => ({
    value: m.text, label: m.text, disabled: m.enabled === false,
  }));
  const curMode = channelModeLabel(ch);
  if (!modeOpts.some((o) => o.value === curMode)) {
    modeOpts.push({ value: curMode, label: curMode, disabled: false });
  }
  fillOptions(r.mode, modeOpts, curMode);
  const isSerial = r.mode.value.includes('串口');
  r.portField.classList.toggle('hidden', !isSerial);

  const ports = (conn && Array.isArray(conn.ports)) ? conn.ports.slice() : [];
  if (ch.port && !ports.includes(ch.port)) ports.unshift(ch.port);
  const portOpts = ports.length
    ? ports.map((p) => ({ value: p, label: p, disabled: false }))
    : [{ value: '', label: '（无可用串口）', disabled: false }];
  fillOptions(r.port, portOpts, ch.port || (ports[0] || ''));

  if (document.activeElement !== r.rate) {
    r.rate.value = String(ch.sample_interval_ms);
  }
}

function renderChannels(channels, conn) {
  const box = $('channel-list');
  const seen = new Set();
  channels.forEach((ch) => {
    const cid = String(ch.id);
    seen.add(cid);
    let refs = channelRows.get(cid);
    if (!refs) {
      refs = buildChannelRow(ch);
      channelRows.set(cid, refs);
      box.appendChild(refs.row);
    }
    syncChannelRow(refs, ch, conn);
  });
  for (const [cid, refs] of Array.from(channelRows.entries())) {
    if (!seen.has(cid)) {
      refs.row.remove();
      channelRows.delete(cid);
    }
  }
  $('channel-empty').classList.toggle('hidden', channels.length > 0);
}

async function channelRequest(path, method, body, btn) {
  if (!currentKey || cmdBusy) return;
  cmdBusy = true;
  if (btn) btn.disabled = true;
  try {
    const d = await api(path, {
      method,
      headers: body ? { 'Content-Type': 'application/json' } : {},
      body: body ? JSON.stringify(body) : undefined,
    });
    toast(d.message || '已更新');
  } catch (e) {
    toast('操作失败：' + e.message);
  } finally {
    cmdBusy = false;
    if (btn && btn.isConnected) btn.disabled = false;
  }
  await refreshDetail();
}

function updateChannel(row, fields, ctrl) {
  const ch = row._refs.channel;
  return channelRequest(
    `/api/modules/${enc(currentKey)}/channels/${ch.id}`, 'PATCH', fields, ctrl);
}

async function onAddChannel() {
  if (!currentKey || cmdBusy) return;
  const n = (currentSnap && currentSnap.channels ? currentSnap.channels.length : 0) + 1;
  cmdBusy = true;
  const btn = $('add-channel-btn');
  btn.disabled = true;
  try {
    const d = await api(`/api/modules/${enc(currentKey)}/channels`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: '通道' + n, mode: '模拟器', connect: true }),
    });
    toast(d.message || '已新增通道');
    await refreshDetail();
  } catch (e) {
    toast('新增通道失败：' + e.message);
  } finally {
    cmdBusy = false;
    btn.disabled = false;
  }
}

/* ---------- 图表 ---------- */
function ensureChart() {
  if (typeof echarts === 'undefined') {
    $('chart').innerHTML = '<div class="empty">图表库加载失败，请强制刷新页面</div>';
    return null;
  }
  if (!chart) {
    const box = $('chart');
    chart = echarts.init(box, null, { renderer: 'canvas' });
    if (window.ResizeObserver) {
      new ResizeObserver(() => { if (chart) chart.resize(); }).observe(box);
    }
  }
  return chart;
}

function drawChart(series, snap) {
  if (!snap) return;
  const box = $('chart');
  if (!box || box.clientWidth === 0) {
    if (chart) chart.resize();
    return;
  }
  const c = ensureChart();
  if (!c) return;
  const dark = themeDark();
  const axis = dark ? '#9aa0a8' : '#666';
  const split = dark ? 'rgba(255,255,255,0.12)' : 'rgba(0,0,0,0.08)';

  const channelList = (series && Array.isArray(series.channels) ? series.channels : [])
    .filter((ch) => ch.visible !== false);
  const points = (series && Array.isArray(series.points)) ? series.points : [];
  const yLabel = snap.y_label || '';
  const xLabel = snap.x_label || '';
  const seriesList = channelList.length
    ? channelList.map((ch) => ({
        name: ch.name || ('通道' + ch.id),
        type: 'line',
        showSymbol: false,
        lineStyle: { color: ch.color || '#187aff', width: 2 },
        itemStyle: { color: ch.color || '#187aff' },
        data: (ch.points || []).map((p) => [Number(p[0]), Number(p[1])]),
      }))
    : [{
        name: yLabel || '数据',
        type: 'line',
        showSymbol: false,
        lineStyle: { color: '#187aff', width: 2 },
        itemStyle: { color: '#187aff' },
        data: points.map((p) => [Number(p[0]), Number(p[1])]),
      }];
  const hasData = seriesList.some((s) => s.data.length >= 2);
  const showLegend = seriesList.length > 1;

  const option = {
    backgroundColor: 'transparent',
    animation: false,
    grid: { left: 48, right: 14, top: showLegend ? 38 : 24, bottom: 30 },
    legend: showLegend ? {
      top: 0,
      left: 'center',
      textStyle: { color: axis, fontSize: 11 },
      data: seriesList.map((s) => s.name),
    } : undefined,
    title: hasData ? undefined : {
      text: '暂无数据',
      left: 'center',
      top: 'middle',
      textStyle: { color: axis, fontSize: 12, fontWeight: 'normal' },
    },
    xAxis: {
      type: 'value',
      name: xLabel,
      nameLocation: 'end',
      nameTextStyle: { color: axis, fontSize: 10 },
      min: hasData ? (v) => v.min : 0,
      max: hasData ? (v) => (v.max === v.min ? v.min + 1 : v.max) : 1,
      axisLabel: { color: axis, fontSize: 10, formatter: fmt },
      axisLine: { lineStyle: { color: axis } },
      splitLine: { show: false },
    },
    yAxis: {
      type: 'value',
      name: yLabel,
      nameTextStyle: { color: axis, fontSize: 10 },
      scale: true,
      axisLabel: { color: axis, fontSize: 10, formatter: fmt },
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

/* ---------- 实验参数 ---------- */
function setParamStatus(text, kind) {
  const node = $('param-status');
  if (!node) return;
  node.textContent = text || '';
  node.className = 'param-status' + (kind ? ' ' + kind : '');
}

function settingsSignature(d) {
  try {
    return JSON.stringify([d.schema, d.values, d.channel_values,
      d.channels, d.channel_id]);
  } catch (e) {
    return String(Date.now());
  }
}

function settingsIsFocused() {
  const box = $('param-list');
  const a = document.activeElement;
  if (!box || !a) return false;
  return box.contains(a) &&
    /^(INPUT|SELECT|TEXTAREA|BUTTON)$/.test(a.tagName);
}

async function loadSettings(cid, force) {
  if (!currentKey) return;
  if (!force && paramBusy) return;
  const key = currentKey;
  try {
    let url = `/api/modules/${enc(key)}/settings`;
    if (cid !== undefined && cid !== null && cid !== '') {
      url += `?channel_id=${enc(cid)}`;
    }
    const d = await api(url);
    if (currentKey !== key) return;
    settingsData = d;
    settingsAt = Date.now();
    if (d.channel_id !== undefined && d.channel_id !== null) {
      currentCid = d.channel_id;
    } else {
      const first = (d.channels || [])[0];
      const fallback = first ? first.id : null;
      if (fallback !== null && currentCid !== fallback && cid === undefined) {
        currentCid = fallback;
        return loadSettings(fallback, force);
      }
      currentCid = fallback;
    }
    renderSettings(force);
  } catch (e) {
    if (currentKey !== key) return;
    $('param-list').innerHTML = '';
    $('param-list').appendChild(el('div', 'hint err',
      '参数读取失败：' + e.message));
  }
}

function renderSettings(force) {
  const d = settingsData;
  if (!d) return;
  const sig = settingsSignature(d);
  if (!force && sig === settingsSig) return;
  if (!force && settingsIsFocused()) return;
  settingsSig = sig;

  const list = $('param-list');
  list.innerHTML = '';
  const schema = Array.isArray(d.schema) ? d.schema : [];
  const hasChannelScope = schema.some((s) => s.scope === 'channel');
  $('param-channel-row').classList.toggle('hidden', !hasChannelScope);

  if (hasChannelScope) {
    const sel = $('param-channel');
    sel.innerHTML = '';
    (d.channels || []).forEach((ch) => {
      const opt = document.createElement('option');
      opt.value = String(ch.id);
      opt.textContent = ch.name;
      sel.appendChild(opt);
    });
    if (d.channel_id !== undefined && d.channel_id !== null) {
      sel.value = String(d.channel_id);
    }
  }

  setParamStatus('');
  if (!schema.length) {
    list.appendChild(el('div', 'hint',
      '该模块无专属参数；采样间隔请在通道卡中调整。'));
    return;
  }
  [['module', '模块参数', d.values || {}],
   ['channel', '当前通道参数', d.channel_values || {}]].forEach(
    ([scope, title, values]) => {
      const fields = schema.filter((s) => s.scope === scope);
      if (!fields.length) return;
      list.appendChild(el('div', 'param-group-title', title));
      fields.forEach((f) => list.appendChild(buildParamField(f, values)));
    });
}

function buildParamField(field, values) {
  const wrap = el('div', 'param-field');
  if (field.type === 'points') {
    wrap.appendChild(buildPointsEditor(field, values[field.key]));
    if (field.hint) wrap.appendChild(el('div', 'hint', field.hint));
    return wrap;
  }
  const row = el('label', 'param-row');
  row.appendChild(el('span', 'param-label', field.label || field.key));
  const val = values[field.key];
  let ctrl;
  if (field.type === 'select') {
    ctrl = document.createElement('select');
    ctrl.className = 'input';
    (field.options || []).forEach((o) => {
      const opt = document.createElement('option');
      opt.value = String(o.value);
      opt.textContent = o.label !== undefined ? o.label : String(o.value);
      ctrl.appendChild(opt);
    });
    if (val !== undefined && val !== null) ctrl.value = String(val);
    ctrl.addEventListener('change', () => saveParam(field, ctrl.value));
  } else if (field.type === 'boolean') {
    ctrl = document.createElement('input');
    ctrl.type = 'checkbox';
    ctrl.className = 'check';
    ctrl.checked = !!val;
    ctrl.addEventListener('change', () => saveParam(field, ctrl.checked));
  } else if (field.type === 'text') {
    ctrl = document.createElement('input');
    ctrl.type = 'text';
    ctrl.className = 'input';
    ctrl.value = val === undefined || val === null ? '' : String(val);
    ctrl.addEventListener('change', () => saveParam(field, ctrl.value));
  } else {
    ctrl = document.createElement('input');
    ctrl.type = 'number';
    ctrl.className = 'input';
    ctrl.inputMode = 'decimal';
    if (field.min !== undefined) ctrl.min = String(field.min);
    if (field.max !== undefined) ctrl.max = String(field.max);
    if (field.step !== undefined) ctrl.step = String(field.step);
    ctrl.value = val === undefined || val === null ? '' : String(val);
    ctrl.addEventListener('change', () => {
      const num = Number(ctrl.value);
      if (!isFinite(num)) {
        toast((field.label || field.key) + ' 需要数字');
        ctrl.value = val === undefined || val === null ? '' : String(val);
        return;
      }
      saveParam(field, num);
    });
  }
  row.appendChild(ctrl);
  if (field.unit) row.appendChild(el('span', 'param-unit', field.unit));
  wrap.appendChild(row);
  if (field.hint) wrap.appendChild(el('div', 'hint', field.hint));
  return wrap;
}

function buildPointsEditor(field, points) {
  const box = el('div', 'points-box');
  const head = el('div', 'param-row');
  head.appendChild(el('span', 'param-label', field.label || '校准点'));
  const actions = el('div', 'btn-wrap');
  const add = el('button', 'btn small', '＋ 添加点');
  add.type = 'button';
  const reset = el('button', 'btn small', '载入默认');
  reset.type = 'button';
  const apply = el('button', 'btn small primary', '应用校准');
  apply.type = 'button';
  actions.append(add, reset, apply);
  head.appendChild(actions);
  box.appendChild(head);

  const list = el('div', 'points-list');
  box.appendChild(list);
  const rows = [];
  const max = field.max_points || 3;

  function syncAdd() { add.disabled = rows.length >= max; }

  function addRow(p) {
    if (rows.length >= max) {
      toast('最多 ' + max + ' 组校准点');
      return;
    }
    const r = el('div', 'point-row');
    const ph = document.createElement('input');
    ph.type = 'number';
    ph.step = '0.01';
    ph.inputMode = 'decimal';
    ph.className = 'input';
    ph.placeholder = field.ph_label || 'pH 值';
    const adc = document.createElement('input');
    adc.type = 'number';
    adc.step = '1';
    adc.inputMode = 'numeric';
    adc.className = 'input';
    adc.placeholder = field.adc_label || 'ADC 值';
    if (p) {
      ph.value = String(p[0]);
      adc.value = String(p[1]);
    }
    const del = el('button', 'btn small danger', '删除');
    del.type = 'button';
    del.addEventListener('click', () => {
      r.remove();
      const i = rows.indexOf(r);
      if (i >= 0) rows.splice(i, 1);
      syncAdd();
    });
    r.append(ph, adc, del);
    list.appendChild(r);
    rows.push(r);
    syncAdd();
  }

  if (Array.isArray(field.default_points) && field.default_points.length) {
    reset.addEventListener('click', () => {
      list.innerHTML = '';
      rows.length = 0;
      field.default_points.slice(0, max).forEach(addRow);
    });
  } else {
    reset.classList.add('hidden');
  }
  add.addEventListener('click', () => addRow(null));
  apply.addEventListener('click', () => {
    const vals = [];
    rows.forEach((r) => {
      const inputs = r.querySelectorAll('input');
      const ph = Number(inputs[0].value);
      const adc = Number(inputs[1].value);
      if (isFinite(ph) && isFinite(adc)) vals.push([ph, adc]);
    });
    if (!vals.length) {
      toast('请至少填写一组校准点');
      return;
    }
    saveParam(field, vals);
  });
  (Array.isArray(points) ? points : []).slice(0, max).forEach(addRow);
  return box;
}

async function saveParam(field, value) {
  if (!currentKey || paramBusy) return;
  paramBusy = true;
  setParamStatus('保存中…');
  const payload = { key: field.key, value };
  if (field.scope === 'channel' && currentCid !== null && currentCid !== undefined) {
    payload.channel_id = currentCid;
  }
  try {
    const d = await api(`/api/modules/${enc(currentKey)}/settings`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (d.schema) {
      settingsData = Object.assign({}, settingsData, d);
      settingsAt = Date.now();
      renderSettings(true);
    } else {
      await loadSettings(currentCid, true);
    }
    setParamStatus(d.message || '已保存', 'ok');
    toast(d.message || ((field.label || field.key) + ' 已保存'));
  } catch (e) {
    setParamStatus('保存失败：' + e.message, 'err');
    toast('参数保存失败：' + e.message);
    await loadSettings(currentCid, true);
  } finally {
    paramBusy = false;
  }
}

function maybeRefreshSettings() {
  if (!currentKey || paramBusy) return;
  if (settingsIsFocused()) return;
  if (Date.now() - settingsAt < 3000) return;
  loadSettings(currentCid, false);
}

/* ---------- 外观设置（与服务端 / 桌面版网页共享） ---------- */
async function refreshWebAppearance() {
  try {
    const d = await api('/api/settings/web');
    if (Array.isArray(d.accent_presets) && d.accent_presets.length) {
      accentPresets = d.accent_presets.slice();
    }
    if (d.theme_mode) applyThemeMode(d.theme_mode);
    if (d.accent_color) applyAccentColor(d.accent_color);
  } catch (e) { /* 保留本地缓存外观 */ }
}

async function onMobileThemePick(mode) {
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

async function onMobileAccentPick(color) {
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

async function onRegenerateTokenMobile() {
  if (!window.confirm('确认重新生成局域网访问密钥？\n旧密钥会立即失效（本机访问不受影响）。')) {
    return;
  }
  const btn = $('token-regen');
  if (btn) btn.disabled = true;
  try {
    const d = await api('/api/token/regenerate', { method: 'POST' });
    if (d.token) {
      setToken(d.token);
      $('token-input').value = d.token;
      $('token-regen-hint').textContent = '新密钥已填入上方输入框，旧密钥已失效';
      toast('局域网访问密钥已重新生成');
      if (currentKey) refreshDetail();
    }
  } catch (e) {
    toast('重新生成密钥失败：' + e.message);
  } finally {
    if (btn) btn.disabled = false;
  }
}

/* ---------- 设置弹层 ---------- */
function openSheet() {
  $('token-input').value = getToken();
  $('sheet').classList.remove('hidden');
  $('sheet-mask').classList.remove('hidden');
  refreshHealth(true);
  refreshWebAppearance();
}

function closeSheet() {
  $('sheet').classList.add('hidden');
  $('sheet-mask').classList.add('hidden');
}

async function saveTokenFromSheet() {
  const tok = $('token-input').value.trim();
  setToken(tok);
  const ok = await checkAuth();
  if (ok) {
    toast(tok ? '访问密钥已保存' : '已清除访问密钥');
    closeSheet();
    if (currentKey) {
      refreshDetail();
      startDetailPolling();
    } else {
      loadModules();
      startListPolling();
    }
  }
}

/* ---------- 启动 ---------- */
async function startApp() {
  await refreshWebAppearance();
  await refreshHealth();
  await loadModules();
  startListPolling();
}

async function boot() {
  $('token-input').value = getToken();
  const ok = await checkAuth();
  if (ok) {
    await startApp();
  }
  refreshHealth(true);
}

function bindEvents() {
  $('back-btn').addEventListener('click', showHome);
  $('refresh-btn').addEventListener('click', () => {
    if (currentKey) refreshDetail();
    else {
      loadModules();
      refreshHealth();
    }
  });
  $('menu-btn').addEventListener('click', openSheet);
  $('sheet-close').addEventListener('click', closeSheet);
  $('sheet-mask').addEventListener('click', closeSheet);
  $('collect-btn').addEventListener('click', onCollectClick);
  $('clear-btn').addEventListener('click', onClearClick);
  $('csv-btn').addEventListener('click', onCsvClick);
  $('add-channel-btn').addEventListener('click', onAddChannel);
  $('param-channel').addEventListener('change', () => {
    const cid = parseInt($('param-channel').value, 10);
    currentCid = isFinite(cid) ? cid : null;
    loadSettings(currentCid, true);
  });
  $('token-save').addEventListener('click', saveTokenFromSheet);
  $('token-regen').addEventListener('click', onRegenerateTokenMobile);
  $('lan-switch').addEventListener('change', onLanToggle);
  $('m-theme-seg').addEventListener('click', (e) => {
    const btn = e.target.closest('button[data-theme-mode]');
    if (btn) onMobileThemePick(btn.dataset.themeMode);
  });
  $('m-accent-swatches').addEventListener('click', (e) => {
    const btn = e.target.closest('button.accent-swatch');
    if (btn) onMobileAccentPick(btn.dataset.color);
  });
  $('m-accent-color').addEventListener('change', () => {
    onMobileAccentPick($('m-accent-color').value);
  });
  $('login-submit').addEventListener('click', submitLogin);
  $('login-token').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') submitLogin();
  });

  document.addEventListener('visibilitychange', () => {
    if (document.hidden) return;
    if (currentKey) refreshDetail();
    else {
      loadModules(true);
      refreshHealth(true);
    }
  });

  if (window.matchMedia) {
    const mq = window.matchMedia('(prefers-color-scheme: dark)');
    const onTheme = () => {
      if (webThemeMode !== 'system') return;
      applyThemeMode('system');
    };
    if (mq.addEventListener) mq.addEventListener('change', onTheme);
    else if (mq.addListener) mq.addListener(onTheme);
  }
}

bindEvents();
boot();
