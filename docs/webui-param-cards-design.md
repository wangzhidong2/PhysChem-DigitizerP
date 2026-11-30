# WebUI 模块参数卡片设计

## 1. 背景

网页仪表盘（`src/flaskserver/web/`）每个模块窗口早期只能操作通道通用字段
（名称 / 连接方式 / 串口 / 采样间隔 / 连接断开 / 删除）、控制动作
（采集 / 清空 / 去皮 / 校准）与只读 `params` 文本。

桌面端每个模块另有一整套专属参数未在网页开放：pH 校准点、力的单位与砝码质量、
电流的 ACS712 量程与换算参数、电压的 ADC 与分压/放大参数、超声速度采样窗口等。
网页端因此只能做基础采集，无法完成实验前的参数配置。

本设计把这些专属参数收进网页侧栏，并让网页与桌面端通过同一套内核 API
和事件总线双向同步。

## 2. 目标与非目标

### 目标

1. 网页端可编辑各模块专属参数，覆盖桌面端已有的全部可配置项；
2. 写入统一走内核方法（持久化 + 广播事件），不出现「网页改了桌面不知道」；
3. 窗口布局对齐 VSCode：图标栏常驻、侧栏可整体折叠、图表占满剩余空间；
4. 侧栏宽度可调，状态（展开/当前视图/宽度）按模块持久化；
5. 窄窗口下自动退化为上下排布，保证图表不被挤没。

### 非目标

- 不改变通用通道字段的连接管理语义（仍走 `/channels` 与 `connect`/`disconnect`）；
- 不新增权限分级或用户系统；
- 不引入前端框架或 CDN 依赖（保持零构建、离线可用）。

## 3. 交互设计

### 3.1 窗口结构

```text
.window
  .window-titlebar                          标题栏 / 最小化 / 最大化 / 关闭
  .window-body
    .window-rail                            常驻图标栏（44px）
      button.rail-btn[data-card=ops]        操作与状态
      button.rail-btn[data-card=params]     通道与参数
    .window-content
      .win-sidebar                           参数栏（默认 300px，可拖拽）
        section.win-card[data-card=ops]      操作与状态
        section.win-card[data-card=params]   通道与参数（含两分区）
      .win-splitter                           可拖拽分隔线
      .win-main-pane
        .win-chart                            图表（占满剩余空间）
```

VSCode 语义：

- 点某个图标 → 展开参数栏并切到该视图（同一时刻只显示一张卡）；
- 再点当前图标 → **整个参数栏折叠**，只剩图标栏，图表铺满；
- 点卡片标题 → 同样折叠整栏；
- 拖拽分隔线改宽度（200–720px），**双击恢复默认 300px**；
- 窗口窄于 860px 时改为上下排布（参数栏在上、最大高度 45%），分隔线隐藏。

状态持久化（`localStorage`，按模块 key 区分）：

| key | 内容 |
|---|---|
| `pcd.rail.<key>` | `{open: bool, view: 'ops'｜'params'}` |
| `pcd.split.<key>` | 参数栏宽度（整数 px） |

> 旧版 `pcd.cards.<key>`（三张卡各自折叠）已废弃：布局改为主视图切换，
> 三卡同时展开会互相挤压 300px 宽的侧栏。

### 3.2 「通道与参数」卡

参数总是作用于某一路通道，因此把原「通道」与「参数设置」两张卡合并：

```text
.win-card[data-card=params]
  .card-head                             标题「通道与参数」+ 折叠按钮
  .card-body
    .param-section.param-section-channels
      .win-conn .win-channels             通道列表 +「+ 新增通道」
    .param-section.param-section-values
      .param-section-title                「参数」
      .param-body                         动态渲染的参数表单
      .win-params                         原始 JSON（调试用）
      .param-status                        保存成功 / 失败提示
```

两分区之间用 1px 分隔线与上边距区分，整卡可滚动。

## 4. 后端设计

### 4.1 内核统一参数接口

`SensorKernel` 提供三个默认实现（不支持的模块返回空 schema / 明确错误）：

```python
def parameter_schema(self):          # -> [{'scope','key','label','type',...}]
def parameter_values(self, cid=None):# -> {'values':{}, 'channel_values':{}, 'channel_id':...}
def set_parameter(self, key, value, cid=None):  # -> {'ok': bool, ...}
@staticmethod
def _as_bool(value):                 # 网页布尔值安全转换
```

`KernelRegistry` 做转发：`settings(key, channel_id)` 聚合 schema/values/通道列表；
`set_parameter(key, pkey, value, channel_id)` 调内核并统一异常。

**关键**：`_as_bool` 必须是 `SensorKernel` 的静态方法，不是模块级函数 ——
所有内核的布尔参数都通过 `self._as_bool()` 转换。字符串 `"false"` / `"0"` /
`"off"` / `"no"` 必须解析为 False（直接用 `bool()` 会把 `"false"` 当成 True）。

### 4.2 各模块参数表

| 模块 | scope | key | 类型 | 说明 |
|---|---|---|---|---|
| pH | channel | `calibration_points` | points | 1~3 组（pH 值, ADC），提交后点数即校准模式 |
| pH | channel | `theoretical_slope_mv` | number | 单点校准理论斜率，默认 -280 |
| 力 | module | `unit` | select g/kg/N | 显示单位 |
| 力 | module | `cal_known_weight` | number | 校准砝码质量（g），默认 100 |
| 力 | channel | `offset` | number | 去皮零点 |
| 力 | channel | `scale` | number | 标定比例（克/计数） |
| 力 | channel | `calibrated` | boolean | 是否已校准 |
| 电流 | module | `current_mode` | select DC/AC | 测量模式 |
| 电流 | module | `current_unit` | select A/mA | 显示单位 |
| 电流 | module | `ac_rms_window` | number 5~500 | AC RMS 窗口点数 |
| 电流 | channel | `acs_range` | select 5A/20A/30A | 量程 |
| 电流 | channel | `vcc` | number | 供电电压，改变且未校零时零点跟随 VCC/2 |
| 电流 | channel | `v_quiescent` | number | 零点电压，手动修改视为已校零 |
| 电流 | channel | `divider_ratio` | number | 分压比 |
| 电流 | channel | `adc_bits` | select 8/10/12/14/16 | ADC 位数 |
| 电流 | channel | `zero_cal_active` | boolean | 零点校准状态 |
| 电压 | module | `current_unit` | select kV/V/mV | 显示单位（内核 `set_unit`） |
| 电压 | channel | `adc_bits` | select 8~24 | ADC 位数；切离 16/24 位自动关闭 ADS1115/HX711 |
| 电压 | channel | `divider_ratio` | number | 分压比 |
| 电压 | channel | `amp_ratio` | number | 放大倍数 |
| 电压 | channel | `hx711_mode` | boolean | true 时强制 24 位 |
| 电压 | channel | `hx711_avdd` | number | HX711 供电电压 |
| 电压 | channel | `hx711_channel` | select B/A | HX711 通道（增益） |
| 电压 | channel | `ads1115_mode` | boolean | true 时强制 16 位 |
| 电压 | channel | `ads1115_pga` | select | PGA 量程 |
| 电压 | channel | `ads1115_channel` | select | MUX 输入通道 |
| 电压 | channel | `tare_offset_v` | number | 去皮零点（V） |
| 电压 | channel | `tare_active` | boolean | 是否启用去皮 |
| 超声速度 | module | `window_size` | number | 速度采样窗口点数 |
| 温度 | channel | `offset_c` | number | 温度偏移（℃），范围 -10~10；显示值 = 传感器读数 + 偏移 |
| 超声位移 | — | — | — | 无专属参数 |

### 4.3 写入规则

所有写入必须经过内核方法，由内核负责：

1. 修改通道或模块字段；
2. `save_config()` 持久化；
3. `_publish(EVENT_CHANNELS_CHANGED, cid)` 广播；
4. 返回最新值。

禁止 Flask 层直接操作通道属性或绕过配置保存。

参数联动规则从 View 下沉到内核，避免网页与桌面两套逻辑：

- 电流 VCC 变化且该路未校零：`v_quiescent = vcc / 2`；
- 电流手动设置 `v_quiescent`：置 `zero_cal_active = True`；
- 电压 `hx711_mode=True`：强制 `adc_bits=24`；`ads1115_mode=True`：强制 `adc_bits=16`；
- 电压 ADC 位数切到非 24：关闭 `hx711_mode`；切到非 16：关闭 `ads1115_mode`；
- 力 `calibrated` 在缺少有效 `scale` 时拒绝置 true。

### 4.4 REST 接口

```text
GET  /api/modules/<key>/settings?channel_id=<cid>
POST /api/modules/<key>/settings
```

GET 返回：

```json
{
  "ok": true,
  "key": "voltage_sensor",
  "channels": [{"id": 1, "name": "通道1"}],
  "channel_id": 1,
  "schema": [
    {"scope": "module", "key": "current_unit", "label": "显示单位",
     "type": "select", "options": [{"value": "kV", "label": "千伏 (kV)"}]}
  ],
  "values": {"current_unit": "V"},
  "channel_values": {"divider_ratio": 1.0, "ads1115_mode": false}
}
```

POST 请求体：`{"key": "ads1115_mode", "value": true, "channel_id": 1}`

成功时附带最新 settings，前端无需再发一次 GET。失败返回 400/404 +
稳定错误码（`bad_value` / `channel_not_found` / `unsupported_parameter`）。

读操作按来源鉴权：本机回环免令牌，局域网来源需令牌（见 `flask-server-design.md`）。

### 4.5 桌面端同步

电流 / 电压 View 收到 `EVENT_CHANNELS_CHANGED` 时，除刷新统计与图表外，
还要检查「当前连接」下拉的项数：

- 项数与内核通道数不一致 → 重建下拉（`_refresh_active_channel_combo()`）；
- 一致 → 同步当前路的控件值（`_sync_acs_controls()` / `_sync_adc_controls()`）。

桌面端参数槽函数统一改调内核 setter，使「桌面修改」也走同一条持久化与广播链路。

## 5. 前端设计

### 5.1 加载与刷新

- 首次切到「参数」视图时拉取 `/settings`，缓存到 `w.settings`；
- 窗口轮询时只在参数视图可见且未处于保存中才刷新；
- 保存期间锁定整张表单（`w.settingsBusy` / `w.paramBusy`），避免并发修改；
- 表单按**数据签名**刷新：值没变就不重建 DOM，避免打断正在编辑的输入框。

### 5.2 参数表单渲染

按 schema 的 `type` 渲染控件：

| type | 控件 |
|---|---|
| `number` | `input[type=number]`，带 min/max/step/unit |
| `select` | `select` + options |
| `boolean` | `input[type=checkbox]` |
| `text` | `input[type=text]` |
| `points` | pH 校准点专用表格（列头 + 载入默认 + 最多 3 组） |

`scope=module` 的字段渲染一次，`scope=channel` 的字段随「当前通道」切换重渲染。
保存结果通过 `.param-status` 提示；失败后回读 settings 恢复真实值。

### 5.3 样式

沿用现有 CSS 变量，亮/暗主题自动适配。关键类：

`.window-rail` / `.rail-btn` / `.win-sidebar` / `.win-splitter` /
`.win-main-pane` / `.win-card` / `.card-head` / `.param-section` /
`.param-grid` / `.param-row` / `.param-status`。

> 数字框使用 `core_ui` 导出的修复版（见 `AGENTS.md` 2.4）：
> 库原生 SpinBox 的 `lineEdit` 未加入布局，文字区恒为 1px，
> 修复版在 `resizeEvent` 后重新定位并按内容计算 `sizeHint`。

## 6. 错误处理

| 场景 | 处理 |
|---|---|
| 参数值越界 / 枚举非法 | 内核返回 `bad_value`，前端提示并回读 |
| 通道不存在 | 404 `channel_not_found`，参数卡回退第 1 路 |
| 模块无参数接口 | GET 返回空 schema，参数卡显示「无参数」文案 |
| 局域网无密钥 | 沿用 401 与登录流程 |
| 保存后事件丢失 | 下次窗口轮询（1 s）回读 settings 兜底 |
| 服务重启导致 SSE 断开 | 前端立即重建事件流，不等 3 s 自动重连 |

## 7. 验证

无自动化测试框架，按以下方式验证：

1. **内核逐参数回环**：实例化六个内核，遍历每个 schema 的所有参数，
   挑代表值写入并断言成功、回读一致（当前覆盖 29 个参数）；
2. **静态属性检查**：用 AST 提取参数方法体里的 `self.xxx`，
   与实例 `dir()` 比对，确保无「引用了但不存在」的属性
   （曾借此发现 `_as_bool` 与 `set_unit` 缺失）；
3. **Flask 接口**：真实 werkzeug 服务，验证 GET/POST 成功分支、404/400 错误路径、
   写入后回读生效；
4. **前后端接口交叉检查**：正则抽取前端所有 `api('/api/...')` 调用与后端
   `@app.route` 列表，确认无「前端调用但后端缺失」；
5. **前端语法**：`node --check src/flaskserver/web/app.js`；
6. **离屏渲染**：QWebEngine 截取活动栏展开 / 折叠 / 切视图三态与参数卡内容。

## 8. 文件影响

| 文件 | 变更 |
|---|---|
| `src/core.py` | `SensorKernel` 参数默认实现 + `_as_bool`；`KernelRegistry` 转发 |
| `src/sensors/ph/_kernel.py` | 校准点 / 理论斜率参数 |
| `src/sensors/force/_kernel_force.py` | 单位 / 砝码 / 零点 / 比例参数 |
| `src/sensors/current/_kernel_current.py` | ACS712 参数 + 联动 |
| `src/sensors/voltage/_kernel_voltage.py` | ADC/HX711/ADS1115 参数 + `set_unit` + 联动 |
| `src/sensors/ultrasonic/_kernel_velocity.py` | 采样窗口参数 |
| `src/sensors/current/current_sensor.py` | 参数槽函数改调内核 setter；事件分支补控件同步 |
| `src/sensors/voltage/voltage_sensor.py` | 同上；数字框宽度按内容定 |
| `src/flaskserver/server.py` | GET/POST `/api/modules/<key>/settings` |
| `src/flaskserver/web/app.js` | VSCode 式活动栏、两卡合并、拖拽分隔线、参数表单 |
| `src/flaskserver/web/style.css` | 侧栏 / 分隔线 / 分区 / 窄屏上下排布样式 |
