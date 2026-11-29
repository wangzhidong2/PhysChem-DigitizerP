# WebUI 模块参数卡片设计

## 1. 背景

网页仪表盘（`src/flaskserver/web/`）每个模块窗口目前只能操作：

- 通道通用字段：名称、连接方式、串口、采样间隔、连接/断开、删除；
- 控制动作：开始/停止、清空、去皮、校准等；
- 只读的 `params` 文本。

桌面端每个模块还有一整套专属参数未在网页开放：pH 校准点、力的单位/砝码质量/标定系数、电流的 ACS712 量程与换算参数、电压的 ADC 与分压/放大参数、超声速度的采样窗口等。网页端因此只能做基础采集，不能完成实验前的参数配置。

本次把通道设置与专属参数都收进可折叠卡片：卡片全部收起时窗口只显示图表；窗口左侧保留活动栏入口，可随时重新展开。

## 2. 目标与非目标

### 目标

1. 每个模块窗口改为「左侧活动栏 + 右侧主区」；主区包含操作卡、通道卡、参数卡与图表。
2. 操作卡、通道卡、参数卡均可独立折叠；全部折叠后主区只剩图表，图表自动铺满。
3. 参数卡按模块动态渲染，覆盖桌面端已有但网页端缺失的专属参数。
4. 网页写入与桌面端 GUI 双向同步：任一端修改，另一端通过现有 `/api/events` SSE 与内核事件总线刷新。
5. 不改动现有 REST 接口语义；新增接口与旧接口并存。

### 非目标

- 不把桌面端的“校准流程”完整搬到网页（如力的两点标定向导）。网页提供参数数值编辑与现有动作按钮；流程型校准仍在桌面端完成。
- 不改图表引擎、不改桌面端整体布局与主题系统。
- 不为新参数引入独立的配置文件；仍写入 `sensor_config.json`。

## 3. 交互设计

### 3.1 窗口结构

```text
┌──────────────────────────────────────────────┐
│ 标题栏  模块名 · 状态           最小化 最大化 关闭 │
├────┬─────────────────────────────────────────┤
│ 活 │  操作卡（统计 + 控制按钮）        [收起] │
│ 动 │  通道卡（通道列表 + 新增）        [收起] │
│ 栏 │  参数卡（模块级 / 当前通道级）    [收起] │
│    │  ┌───────────────────────────────────┐  │
│ ▶  │  │                                   │  │
│ ⛓  │  │             图表                   │  │
│ ⚙  │  │                                   │  │
│    │  └───────────────────────────────────┘  │
└────┴─────────────────────────────────────────┘
```

- 活动栏宽 44px，竖向固定在窗口左侧，包含三个入口：操作/状态、通道、参数。
- 点击入口切换对应卡片的展开/收起；卡片展开时入口高亮。
- 卡片收起后从主区移除（`display:none`），不保留空壳；活动栏入口始终可见，用于重新打开。
- 默认状态：操作卡与通道卡展开，参数卡收起，避免窗口首次打开过挤。
- 窄窗口（宽度 < 520px）：活动栏仍保持左侧 44px，卡片与图表单列纵向排布；图表最小高度 160px，卡片区域可滚动。

### 3.2 参数卡

- 顶部为模块名与「当前通道」下拉：仅当模块存在通道级参数时显示，默认第 1 路。
- 模块级参数区：单位、测量模式、RMS 窗口、采样窗口、砝码质量等，不随通道切换。
- 通道级参数区：ADC 位数、分压比、量程、校准点等，随「当前通道」切换。
- 字段类型由后端 schema 决定：
  - `number`：数字输入，带 min/max/step；
  - `select`：下拉；
  - `boolean`：复选框；
  - `points`：pH 校准点表格（pH 值 + ADC 值，可增删，1~3 行）。
- 保存时机：
  - number/select/boolean 在 `change` 时立即 POST 保存；
  - `points` 由「应用校准」按钮统一提交；
  - 保存中禁用对应控件，成功后卡内显示「已保存」，失败显示错误并回读真实值。
- 模块没有专属参数时（如超声位移），参数卡显示「该模块无专属参数，采样间隔请在通道卡设置」，不渲染空表单。

## 4. 后端设计

### 4.1 内核统一参数接口

在 `core.SensorKernel` 增加三个可选接口，默认返回空/不支持，不强制子类实现：

```python
def parameter_schema(self):
    """返回可网页编辑的参数描述列表。"""

def parameter_values(self, cid=None):
    """返回模块级参数 + 指定通道的通道级参数当前值。"""

def set_parameter(self, key, value, cid=None):
    """写入单个参数，返回 {ok, error?, message?, values?}。"""
```

`key` 使用稳定的英文小写蛇形名，前后端一致。`scope` 为 `module` 或 `channel`。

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
| 电压 | module | `current_unit` | select kV/V/mV | 显示单位 |
| 电压 | channel | `adc_bits` | select 8~24 | ADC 位数；切离 16/24 时自动关闭 ADS1115/HX711 模式 |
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
- 力 `calibrated` 在缺少有效 `scale` 时拒绝置 true（返回错误）。

### 4.4 REST 接口

新增两个端点，与旧 `/params` 并存：

```text
GET  /api/modules/<key>/settings?channel_id=<cid>
POST /api/modules/<key>/settings
```

GET 返回：

```json
{
  "ok": true,
  "key": "current_sensor",
  "channels": [{"id": 1, "name": "通道1"}],
  "channel_id": 1,
  "schema": [
    {"scope": "module", "key": "current_mode", "label": "测量模式",
     "type": "select", "options": [{"value": "DC", "label": "DC"}, ...]}
  ],
  "values": {"scope": "module", "current_mode": "DC", ...},
  "channel_values": {"acs_range": "5A", ...}
}
```

POST 请求体：

```json
{"key": "acs_range", "value": "20A", "channel_id": 2}
```

响应统一为 `{ok, message, values?, channel_values?}`；失败返回 400 与稳定错误码（`bad_value` / `channel_not_found` / `unsupported_parameter`）。

### 4.5 同步补齐

现有 SSE 链路已能广播事件，但检查发现：

- 电流 View 收到 `channels_changed` 时只调用 `_sync_module_settings()`，未重同步 `_sync_acs_controls()`；
- 电压 View 收到 `channels_changed` 时只刷新去皮/统计/图表，未重同步 `_sync_adc_controls()`。

本次在各 View 的 `EVENT_CHANNELS_CHANGED` 分支补一次“当前连接参数控件同步”。同时，桌面端参数槽函数改为调用新增的内核 setter，使“桌面修改”也走同一条持久化与广播链路。

## 5. 前端设计

### 5.1 结构

`createWindow()` 重构为：

```text
.window
  .window-titlebar
  .window-body
    .window-rail
      button.rail-btn[data-card=ops|channels|params]
    .window-main
      section.win-card[data-card=ops]      操作卡
      section.win-card[data-card=channels] 通道卡
      section.win-card[data-card=params]   参数卡
      .win-chart                            图表
```

- 卡片头部 `.card-head` 包含标题与折叠按钮；点击头部也可折叠。
- 折叠状态存窗口对象 `w.cards = {ops:true, channels:true, params:false}`，不持久化。
- 活动栏按钮点击：取反对应卡状态，更新 `hidden` class 与按钮 `active`。
- 窗口缩小/放大、卡片展开/收起后调用 `chart.resize()`；现有 `ResizeObserver` 已覆盖容器尺寸变化，保留即可。

### 5.2 参数表单渲染

- 窗口首次打开时拉取 `/settings`，缓存 `w.settings`。
- `refreshWindow()` 时若参数卡展开，并行拉取 settings，避免每秒轮询都请求；参数卡收起后不轮询。
- schema 按 `scope` 分组：
  - module 字段渲染一次；
  - channel 字段随 `channel_id` 重新渲染。
- 控件使用现有输入风格（`.channel-name` / `.channel-rate` 同源样式），不引入新依赖。
- 保存成功/失败通过卡片底部 `.param-status` 文案提示，失败后重新拉取 settings。

### 5.3 样式

新增 `.window-body`、`.window-rail`、`.rail-btn`、`.win-card`、`.card-head`、`.param-grid`、`.param-row`、`.param-status` 等类；沿用现有 CSS 变量，亮/暗主题自动适配。窄屏媒体查询中卡片与图表保持单列，活动栏不隐藏。

## 6. 错误处理

| 场景 | 处理 |
|---|---|
| 参数值越界/枚举非法 | 内核返回 `bad_value`，前端提示并回读 |
| 通道不存在 | 返回 404 `channel_not_found`，参数卡回退第 1 路 |
| 模块无参数接口 | GET 返回空 schema，参数卡显示空态文案 |
| 局域网无密钥 | 沿用现有 401 与登录流程 |
| 保存后事件丢失 | 下次窗口轮询（1 s）回读 settings 兜底 |

## 7. 验证

无自动化测试框架，按以下方式验证：

1. **内核读写回环**：用纯 Python 脚本实例化六个内核（不启动 GUI），对每个模块 GET schema/values，挑代表性参数写入并断言值变化、配置已保存、事件已发布。
2. **Flask 接口**：用 `app.test_client()` 构建服务与假 registry，验证 GET/POST `/settings` 的成功与错误分支。
3. **前端语法**：`node --check src/flaskserver/web/app.js`；检查 HTML 结构引用与 CSS 类名一致。
4. **桌面端同步**：静态检查各 View 的事件分支已补参数控件同步；如环境可用，启动 `uv run ./src/main.py` 冒烟（无显示环境时跳过 GUI，仅说明）。
5. **手动路径**：启动 Flask 独立服务或桌面端数据接口，打开浏览器，展开/收起三张卡、切换通道、修改参数，确认图表铺满、桌面端参数控件跟随变化。

## 8. 文件影响

| 文件 | 变更 |
|---|---|
| `src/core.py` | `SensorKernel` 增加参数接口默认实现；`KernelRegistry` 增加 settings 转发 |
| `src/sensors/ph/_kernel.py` | 参数 schema/values/set_parameter（校准点、理论斜率） |
| `src/sensors/force/_kernel_force.py` | 参数 schema/values/set_parameter（单位、砝码、零点、比例） |
| `src/sensors/current/_kernel_current.py` | 参数 schema/values/set_parameter + 参数联动 setter |
| `src/sensors/voltage/_kernel_voltage.py` | 参数 schema/values/set_parameter + `set_unit` + 参数联动 setter |
| `src/sensors/ultrasonic/_kernel_velocity.py` | 参数 schema/values/set_parameter（采样窗口） |
| `src/sensors/current/current_sensor.py` | 参数槽函数改调内核 setter；事件分支补通道参数同步 |
| `src/sensors/voltage/voltage_sensor.py` | 同上；单位切换改调内核 `set_unit` |
| `src/flaskserver/server.py` | 新增 GET/POST `/api/modules/<key>/settings` |
| `src/flaskserver/web/app.js` | 窗口结构重构、活动栏、卡片折叠、参数表单 |
| `src/flaskserver/web/style.css` | 活动栏、卡片、参数表单样式 |
| `src/flaskserver/README.md` | 补充 settings 接口与参数卡说明 |