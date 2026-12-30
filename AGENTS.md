# AGENTS.md

本文件是给 AI 编码助手的**约束清单**。项目使用方法、架构讲解、传感器文档见 `README.md` 与各模块目录下的 `README.md`，不要在本文件里重复。

## 1. 硬性禁令

- **禁止 `print`**：日志一律 `from core import get_logger` + `log = get_logger('模块名')`。控制台始终输出；「运行日志」开关只决定是否额外写入 `logs.json`。
- **禁止直接 `import serial`**：串口一律走 `core.list_serial_ports()` / `core.SERIAL_AVAILABLE` / `core.serial_unavailable_hint()`。pyserial 是可选依赖，未装时各模块须自动降级到模拟器模式。
- **禁止用 matplotlib / pyqtgraph 原生控件画图**：不得创建 `Figure` / `FigureCanvas` / `pg.PlotWidget`，一律用 `core_ui.ChartPanel`，否则设置页的引擎热切换对该模块失效。
- **禁止构造原生 Qt 控件**：不得使用 `QLabel` / `QFrame` / `QGroupBox` / `QSpinBox` / `QDoubleSpinBox` / `QCheckBox`，一律用 FluentWidgets 对应组件。
- **禁止改 `main_legacy.py`**：迁移前的单文件存档，不再维护。新功能只改 `main.py` + 模块文件。
- **禁止基于 `NavButton` / `SidebarWidget` 开发**：迁移前的遗留侧边栏，`MainWindow` 已改用 `FluentWindow` 自带导航。
- **禁止在 `sensor_config.json` 之外散落校准数据**：校准参数统一经 `load_sensor_config()` / `save_sensor_config()` 读写。`save_sensor_config()` 内部有进程内锁 + 临时文件原子替换，禁止绕过它直接写该文件。
- **禁止把运行产物提交进仓库**：`sensor_config.json` / `app_config.json` / `logs.json` / `build/` / `dist/` 均已被 `.gitignore` 忽略。

## 1.5 公共层分工

```text
main.py         只做 UI：入口、MainWindow、Home、Sidebar、Settings
core.py         公共内核：日志、sensor_config、串口/模拟器传输、事件、SensorKernel、
                ChannelBase、MultiChannelKernel、KernelRegistry
core_ui.py      公共 UI：AppConfig、主题/字体/样式、ChartPanel、通用控件/对话框、
                ChannelPanelMixin（多通道连接卡公共实现）
module_loader.py 模块与插件扫描加载（不含 UI）
cli.py          终端命令行：HTTP 客户端 + 进程内控制台，纯标准库（见 README 6.12）
```

依赖方向固定：

- `main.py` → `core_ui.py` / `core.py` / `module_loader.py` / `cli.py`
- `core_ui.py` → `core.py`
- `module_loader.py` → `core.py`
- `cli.py` → `core.py`（仅 `--local` 与 GUI 进程内控制台）；跨进程时只走 flaskserver 的 REST 接口
- 传感器 View → `core.py`（内核 API）+ `core_ui.py`（UI API）
- 传感器 `_kernel*.py` → **只允许** `core.py`，禁止 `core_ui` / PySide6 / qfluentwidgets
- Flask / MCP / CLI → `core.KernelRegistry` → `SensorKernel`，**禁止**访问 QWidget 或通过 `mode_combo` / `port_combo` 反射

`core.py` 必须保持纯 Python：不得 import PySide6、qfluentwidgets；日志开关和配置持久化开关由 `core_ui` 注入。

`cli.py` 同样必须保持纯标准库：不得 import PySide6 / qfluentwidgets / core_ui / flask，
命令一律经 `core.KernelRegistry` 或 REST 接口执行；新增 CLI 命令只需在 `Console` 上加一个
`cmd_xxx` 方法并登记到 `_COMMANDS`，不要在里面直接操作 QWidget。

## 2. 新增传感器模块
**不改 `./src/main.py`**，只需两步：

### 2.1 建目录丢文件

在 `./src/sensors/` 下新建目录，放入上位机 `.py`（英文蛇形命名，如 `temperature_sensor.py`）与固件——**固件必须放在与其同名的 sketch 子目录**（`temperature_sensor/temperature_sensor.ino`），Arduino IDE 才能直接打开编译。

### 2.2 在内核文件里写 `PLUGIN = PluginSpec(...)` 声明

模块元数据与 GUI 位置统一在内核文件（纯 Python）里声明，不再在 View 文件头写
`MODULE META`：

```python
from core import (
    PluginSpec, UiSpec, SidebarPlacement, HomePlacement, SettingsPlacement,
    WebPlacement, McpPlacement,
)

PLUGIN = PluginSpec(
    id='temperature_sensor',
    name='温度传感器',
    description='DS18B20 温度采集与换算',
    icon='T',
    icon_file='icon.svg',
    category='physics',
    view='temperature_sensor.py:TemperatureSensorWidget',
    search_aliases=('temperature', 'DS18B20', '测温', '温度计', '1-Wire'),
    ui=UiSpec(
        sidebar=SidebarPlacement(show=True, order=50),
        home=HomePlacement(show=True, group='physics', order=50),
        settings=SettingsPlacement(show=False),
        webui=WebPlacement(show=True, order=50),
        mcp=McpPlacement(show=True),
    ),
)
```

| 字段 | 必填 | 说明 |
|------|------|------|
| `id` | 是 | 稳定模块 key（REST/MCP/CLI 用），如 `ph_sensor` |
| `name` | 是 | 显示名，用于侧边栏、主页磁贴与设置分组标题 |
| `description` | 否 | 说明文字，用于主页磁贴描述/搜索 |
| `icon` / `icon_file` | 否 | 文字回退图标与 `assets/` 下 SVG 文件名 |
| `category` | 否 | `physics` 或 `chemistry`，决定主页默认分组 |
| `view` | 是 | View 文件与类名，格式 `文件.py:类名`（相对内核目录） |
| `search_aliases` | 否 | 主页搜索别名（英文/型号/同义词） |
| `ui` | 是 | `UiSpec`：`sidebar` / `home` / `settings` / `webui` / `mcp` 放置声明 |

`ui` 内各放置声明的字段与含义：

| 声明 | 字段 | 说明 |
|------|------|------|
| `SidebarPlacement` | `show` / `position` / `order` / `label` | 侧边栏入口；`position` 为 `top`（默认）或 `bottom`，同区域按 `order` 升序；`label` 留空用 `name` |
| `HomePlacement` | `show` / `slot` / `group` / `order` / `description` / `title` / `icon` / `builder` | `slot='grid'`（默认）生成主页左栏磁贴；`slot='rail'` 生成主页右栏插件卡片，需要 `builder` |
| `SettingsPlacement` | `show` / `title` / `section` / `order` / `builder` | `show=True` 时在设置页追加一个分组，按 `order` 与核心设置分组统一排序 |
| `WebPlacement` | `show` / `order` | 网页仪表盘/外部接口的可见性与顺序声明 |
| `McpPlacement` | `show` | 是否向 MCP 暴露该模块 |

GUI 插件 builder 约定（`builder='相对路径.py:函数名'`，相对 `base_dir` 解析；传感器为模块目录，
系统插件为插件目录）：

```python
# 设置页分组 builder：返回一个控件（通常是 SettingCardGroup）
def build_group(parent, ctx=None):
    group = SettingCardGroup(ctx['plugin_spec'].settings_title, parent)
    group.addSettingCard(SettingCard(FIF.SETTING, '示例项', '说明', None))
    return group

# 主页右栏卡片 builder：返回一个控件（通常是 core_ui.FluentCard 子类）
def build_card(parent=None, ctx=None):
    return MyRailCard(parent=parent)
```

- builder 文件只在 GUI 真正构建界面时由 `module_loader.load_ui_builder()` 懒加载；内核文件与
  无头模式（headless / MCP local / CI）**禁止** import PySide6 或 qfluentwidgets。
- builder 的 `ctx` 主要字段：`window`、`home_page`（仅 rail）、`app_cfg`、`log`、
  `load_ui_builder`、`plugin`（系统插件实例；传感器为 `None`）、`plugin_spec`、
  `home` / `settings`（对应的 Placement 对象）、`base_dir`。
- 主页右栏卡片控件可选实现钩子：`autostart()`（主页启动时自动调用）与
  `ensure_lan_token()`（开启局域网鉴权前调用）。
- 系统插件（如 `src/flaskserver/__init__.py`）同样在入口声明 `PLUGIN = PluginSpec(...)`，
  并把入口类名写进 `kernel` 字段；`ui.settings.builder` / `ui.home.builder` 只在 GUI
  真正需要界面时加载，保证无头模式不 import Qt。
- 旧 `MODULE META` / `PLUGIN META` 注释识别区仍由加载器兼容兜底，但仓库内现有与新增模块
  必须使用内核 `PLUGIN` 声明，避免两份元数据漂移。

### 2.3 模块必须实现

- `self.chart = core_ui.ChartPanel(...)`，并在 `__init__` 里 `self.chart.set_ai_data_provider(self._ai_data)`。
- `apply_theme(self, theme)`：委托 `core_ui.apply_module_theme(self, theme)`，再调 `self.chart.apply_chart_theme(isDarkTheme())`。
- `_ai_data()`：返回 `{title, x_label, y_label, points, params, system_prompt}`，无数据返回 `None`；模块顶部定义 `AI_SYSTEM_PROMPT` 常量，经 `'system_prompt'` 键返回（旧键 `'prompt'` 兼容）。
- 用 `core_ui.stop_thread()` 回收自己起的通信线程，不要只调 `stop()`。

### 2.4 组件选型对照

| 用途 | 用什么 |
|------|--------|
| 静态表单标签（「连接方式:」） | `BodyLabel` |
| 次要说明 / 统计小字（原先硬编码 `#666` 的灰色小字） | `CaptionLabel`（不设硬编码颜色） |
| 数字输入 | **`from core_ui import SpinBox, DoubleSpinBox`**（见下方警告，**不要**从 `qfluentwidgets` 导入） |
| 模式开关 | `SwitchButton`，信号是 `checkedChanged`（**不是** `toggled`） |
| 普通卡片（连接控制 / 参数 / 实时数据 / 操作按钮） | `core_ui.FluentCard` |
| 图表卡（需要全屏 / 浮动面板） | `core_ui.CollapsibleCard` |
| 页面标题 | `TitleLabel` |
| 滚动区 / 页面背景 | `scroll_area_style()` / `page_bg_style()` |

**不要**再拼 `QWidget#card QLabel { color: ... }` 这类硬编码样式，Fluent 组件本身已随主题变色。

> ⚠️ **数字框必须从 `core_ui` 导入**，不能直接 `from qfluentwidgets import SpinBox`。
>
> 内嵌的 qfluentwidgets 1.11.3 有个缺陷：`SpinBoxBase.__init__` 只建了
> `hBoxLayout`，`InlineSpinBoxBase.__init__` 只往里加了两个 `SpinButton`，
> **`lineEdit` 从未加入布局**，因此文字区宽度恒为 1px —— 界面表现为
> 「只有上下箭头、看不见数字」，而且库样式表还设了
> `padding: 0px 80px 0 10px` 进一步压缩可用宽度。
>
> `core_ui` 里定义了 `_SpinTextFix` Mixin 并用同名类覆盖导出修复版
> （`class SpinBox(_SpinTextFix, _LibSpinBox)`），在 `resizeEvent` /
> `showEvent` / `setValue` 后重新定位文字区。**所有模块与 `main.py`
> 都已改为从 `core_ui` 导入**，新增模块照做即可。
>
> 排查方法：控件显示后检查 `spin.lineEdit().width()`，正常应 > 40px，
> 若为 1 就说明用错了导入源。（未显示的控件几何未布局，w 也可能是 1，
> 这是正常的 —— 必须 `show()` 之后再判断。）
>
> **宽度还要够放下文字**：修复版已按「数值 + 后缀」的像素宽度重写了
> `sizeHint` / `minimumSizeHint`，但如果你在模块里 `setFixedWidth()` 写死
> 一个偏小的值，仍然会截断（如 `1.00 x` 需要 84px 文字区，对应控件约
> 164px）。写死宽度前请先量一下：文字区需要 ≈ `fontMetrics()
> .horizontalAdvance(最长内容)`，控件宽度 ≈ 文字区 + 78。

### 2.5 内核 / View 分离（新模块必须遵守）

- 每个传感器目录必须同时提供 View 与内核，例如：
  ```text
  src/sensors/ph/
  ├─ ph_sensor.py   # View
  └─ _kernel.py     # PhKernel
  ```
- 内核文件纯 Python，**禁止** import `PySide6` / `qfluentwidgets`；只使用 `core` 的纯内核 API（`SensorKernel`、`SimulatorTransport`、`load_sensor_config` 等）。
- 内核负责：配置读写、串口/模拟器、解析换算、校准/去皮、采样节流、缓存、快照、CSV、专有命令。
- View 负责：控件、通道卡、实时行、图表、对话框、主题；数据与采集全部委托 `self.kernel`。
- View 构造函数统一为 `__init__(self, kernel=None)`，无注入时从同目录内核文件兜底。
- View 用 `kernel.subscribe()` + `QTimer` 在 GUI 线程消费事件，禁止后台线程直接操作 QWidget。
- View 本地修改内核状态（改名/改色/换模式/改采样间隔/校准/显隐等）后必须调用 `kernel.notify_change(cid)`（或 `kernel.update_channel(...)`），**禁止只 `save_config()`**：只存盘不发事件会导致网页/CLI 端看不到变化。`KernelRegistry` 会汇聚各内核事件并通过 `/api/events`（SSE）广播给网页端。
- 不再新起 `SerialThread` / `SimulatorThread`；统一用 `core.SerialTransport` / `core.SimulatorTransport`。
- PyInstaller spec 已收集 `src/sensors/<模块>/*.py`（含 `_kernel*.py`）与 `src/sensors/<模块>/assets/` 整目录，新增模块/内核/图标都无需改 spec；新增模块**额外资源**（非 assets 目录）才需要动 `PhysChem-DigitizerP.spec`。

### 2.6 多通道公共层（新模块直接复用）

- View：`class XWidget(core_ui.ChannelPanelMixin, QWidget)`。通道增删、连接子卡、实时行、端口刷新、显示勾选、单路/批量连接、采集按钮联动、CSV 保存、主题/退出清理均由 mixin 提供；模块只实现差异钩子：
  - `_live_row_spec(ch)`：实时行的 `big_key/big_text/secondary`；
  - `_channel_extra_params()`：新建通道传给内核的额外参数；
  - `_sync_active_channel_controls(ch)`：参数卡「当前连接」下拉联动；
  - `_on_channel_connection_changed(ch, connected)` / `_on_connection_state_changed()`：去皮/校准按钮与实时行文案；
  - `_after_channels_built()`：通道重建后的模块级收尾。
- 内核：`class XKernel(core.MultiChannelKernel)`。通道 id/默认名/配色、配置恢复、每路字段序列化、顶层镜像、CSV 长表由基类统一处理；模块实现：
  - `create_channel(cid, name, color, mode, port, sample_interval_ms, visible, params)`；
  - `channel_restore_params(item)`（把每路配置转成 `create_channel` 的额外参数）；
  - `after_restore_channels()`（通常调用 `self.mirror_first_channel(...)`）；
  - 按需覆盖 `csv_comments/csv_header/csv_row_values`。
- 通道数据模型继承 `core.ChannelBase`，只初始化自己的物理参数与数据序列，并把 `value_data/raw_data` 别名到模块自己的列表。
- 默认曲线配色统一用 `core.CHANNEL_COLORS`，不要在模块里复制一份。

## 3. 图表（`core_ui.ChartPanel`）

事务式 API，两种引擎行为一致：

```python
c = self.chart
c.begin()
c.plot(x, y, color='#0078d4', width=2, label='温度')
c.hline(0, color='#999', label='参考线')
c.set_labels('时间 (秒)', '温度 (°C)')
c.set_xlim(0, 60); c.set_ylim(-10, 110)
c.legend()
c.end()
```

- 多子图用 `ChartPanel(n_plots=N)`，各调用通过 `index` 参数寻址。
- 多曲线（多通道）必须给 `plot()` 传 `series_id=str(ch.id)`：分析面板的「拟合对象」按该 id 选择目标曲线；不传时退回用 `label`，改名后选择会失效。
- 切换引擎时 `ChartPanel` 自动重放最近一次事务，无需手动重绘。
- 分析面板（拟合 / 离群点剔除 / 滚动窗口）用 `get_analysis_panel()` 取得，仅 pyqtgraph 下可见，matplotlib / 占位模式下自动隐藏。
- **水平参考线不得直接加入图例**：`InfiniteLine` 没有 `opts` 属性，旧版 pyqtgraph 的 `ItemSample.paint` 会崩，并拖垮整棵控件树的绘制。

## 4. 主题

- 所有模块须实现 `apply_theme(theme)`，亮 ↔ 暗双向可切。
- `core_ui.apply_module_theme()` 用缓存的 `_orig_qss` 动态属性实现双向切换，**不要自己重写样式替换逻辑**。
- `FluentCard` 会被 `apply_module_theme` 跳过（它自带 Fluent 样式，套自定义 QSS 反而破坏背景）。

## 5. 环境与构建

- 用 uv：`uv sync` 建环境、`uv run ./src/main.py` 启动、`uv run ./src/test_serial.py` 诊断。
- 用 pip：`pip install -r requirements.txt`。
- **命令的工作目录必须是项目根目录**（`./src/main.py` 位于 `./src/`）：`sensor_config.json` / `app_config.json` / `logs.json` 均以 `./src/main.py` 所在目录（即 `./src/`）为基准路径。
- 本项目是脚本式应用（无 `build-system`），`pyproject.toml` 里已声明 `[tool.uv] package = false`，`uv build` 会被跳过；打包走 `PhysChem-DigitizerP.spec`：

```bash
uv sync
uv run pyinstaller --noconfirm PhysChem-DigitizerP.spec
```

- PyInstaller **必须用 onedir**（不是 onefile）：onefile 每次解压到临时目录，启动慢，且 `sensor_config.json` / `app_config.json` 无法跨次持久化。
- 传感器模块由 `importlib` 按 `__file__` 相对路径动态加载，PyInstaller 静态分析发现不了，**必须在 spec 的 `datas` 里作为数据文件收集**。
- `flaskserver/` 数据接口插件依赖 **`flask`（可选依赖）**，已在 `requirements.txt` / `pyproject.toml` 中列出。插件顶层**绝不** `import flask`，用 `importlib.util.find_spec` 延迟探测；未装时主页「数据接口」卡片灰显、不监听端口，主程序行为完全不变。打包时该目录同样整目录收集，并对 `flask` 做 `hiddenimports` 兜底（见 `PhysChem-DigitizerP.spec`）。
- 无 CI/CD、无 lint / 类型检查配置。`test_serial.py` 只是手动诊断工具；`tests/test_plugin_declarations.py` 是声明驱动渲染的离屏测试脚本（需已装依赖，Linux 加 `QT_QPA_PLATFORM=offscreen`）。

### 5.1 组件库内嵌（重要）

WinUI3 组件库**已随源码内嵌**，不是 pip 依赖：

```text
src/qfluentwidgets/     # PySide6-Fluent-Widgets 1.11.3（GPLv3）
src/qframelesswindow/   # PySideSix-Frameless-Window 0.8.2（LGPLv3，FluentWindow 依赖）
src/darkdetect/         # darkdetect 0.8.0（BSD-3，主题「跟随系统」依赖）
src/_vendor/            # 三个库的许可证原文 + 来源说明
src/_vendor_boot.py     # 加载引导：优先内嵌，缺失回退已安装
```

硬性约定：

- **`import qfluentwidgets` 之前必须先 `import _vendor_boot`**。`main.py` 与
  `core_ui.py` 已在顶部导入；新增的独立入口脚本也要照做，否则内嵌副本可能
  与 pip 已装版本混用（版本不匹配会崩）。
- **不要**把 `PySide6-Fluent-Widgets` 加回 `requirements.txt` / `pyproject.toml`
  的依赖列表——那会让用户又多装一份，违背内嵌的初衷。
- **不要删** `src/qfluentwidgets/`（尤其 `_rc/`，FluentIcon 的 SVG/QSS 资源都在里面）。
- 升级组件库：拷新目录覆盖三个包，删掉其中的 `__pycache__` / `*.pyc`，
  同步更新 `src/_vendor/README.md` 的版本号与许可证文件。
- 打包时 spec 会走 `src/qfluentwidgets` 整目录收集；内嵌目录缺失才回退
  `collect_data_files('qfluentwidgets')`（见 spec 里的 `_vendored_qfw` 分支）。

## 6. 约定

- 串口波特率固定 **115200**（固件与 Python 两侧硬编码）。
- 固件输出格式固定 `timestamp,value`（CSV）。
- 校准弹窗若为非模态或需要 `exec()`，返回后用 `deleteLater()` 释放，**不要**用 `WA_DeleteOnClose`（会立即销毁 C++ 对象，后续访问控件报 `RuntimeError: Internal C++ object already deleted`）。
- 新代码的标识符用英文；**保留**既有中文注释与中文命名。
- 文档与注释用中文。

## 7. 已知陷阱

### 路径与 Arduino sketch 命名

代码目录已全部改为英文（`./src/sensors/` 及其各传感器子目录），`git` 不再转义路径，`git status` 直接可读。仅商家原始资料（`sensors/force/vendor-docs/` 内的 PDF / DOC）保留中文文件名——不参与构建，无需处理。

**每个固件都放在与其同名的 sketch 子目录里**（Arduino IDE 硬性要求：sketch 目录名 = `.ino` 文件名）：

- 现状**全部符合**，可直接在 Arduino IDE 打开编译，不必再粘贴烧录。例如 `./src/sensors/force/force/force.ino`、`./src/sensors/ultrasonic/HC-SR04esp32/HC-SR04esp32.ino`、`./src/sensors/electronics/VI_ADS1115/VI_ADS1115.ino`。
- 原含空格的 `ph esp32.ino` 已改为 `./src/sensors/ph/ph_esp32/ph_esp32.ino`，空格问题一并消除。
- **新增固件必须沿用** `./src/sensors/<device>/<SketchName>/<SketchName>.ino`，否则 Arduino IDE 打不开、只能用「粘贴烧录」。

### 退出确认框

**禁止在 `closeEvent` 内直接 `exec()`**：父窗口处于关闭状态时弹模态框会无法激活、按钮点击无响应（界面看似卡死，定时器仍在跑）。

正确做法见 `MainWindow.closeEvent` / `_prompt_exit`：

1. `event.ignore()` 取消本次关闭；
2. `QTimer.singleShot(0, ...)` 延迟到正常事件循环弹**顶层 `Dialog`**；
3. 确认后置 `_exit_confirmed` 并再次 `close()`。

### 线程回收

- 断开模块线程一律用 `core_ui.stop_thread()`：内部 `stop()` + 限时 `wait(2000)`，超时的线程收进 `_retired_threads` 保活，避免 QThread 被回收时 fail-fast 崩溃。
- 通信线程的 `running` 初值须为 `True`，并在 `run()` 首行检查，防止 `stop()` 先于 `run()` 执行导致线程永不退出、`wait()` 卡死。
- `AIRequestThread` 不挂 parent，发送中关窗可自动收尾，避免 QThread 析构崩溃。

### Qt 告警与任务栏

- `main._install_qt_warning_filter()` 只屏蔽两条已知无害告警（`QFont::setPointSize: Point size <= 0`、`QWidgetWindow ... must be a top level window`），其余照常输出。
- `_apply_taskbar_identity(window)` **必须在 `window.show()` 之前**调用（写入 `PKEY_AppUserModel_*`），否则任务栏显示宿主 `python.exe` 的「Python」名称与图标。
