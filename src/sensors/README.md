# 传感器代码（./src/sensors/）

本目录存放各传感器的下位机固件（`.ino`）和上位机模块（`.py`），两者在同一子目录中。每个上位机模块由纯 Python 内核文件 `_kernel*.py` 里的 `PLUGIN = PluginSpec(...)` 声明元数据与 GUI 位置，主程序 `./src/main.py` 启动时自动扫描并加载，新增传感器不需要改主程序。

## 1.目录结构

```
src/sensors/
├── README.md                                # 本文件
├── ultrasonic/                              # HC-SR04 超声波（位移 + 速度共用目录）
│   ├── ultrasonic_displacement.py           # 位移测量 View
│   ├── _kernel_displacement.py              # 位移内核 + PLUGIN 声明
│   ├── ultrasonic_velocity.py               # 速度测量 View
│   ├── _kernel_velocity.py                  # 速度内核 + PLUGIN 声明
│   ├── assets/                              # 模块 SVG 图标
│   ├── HC-SR04esp32/HC-SR04esp32.ino        # ESP32 固件
│   ├── HC-SR04esp8266/HC-SR04esp8266.ino    # ESP8266 固件
│   └── csbwithbt/csbwithbt.ino              # ESP32-S3 + BLE 固件
├── ph/
│   ├── ph_sensor.py
│   ├── _kernel.py                           # pH 内核 + PLUGIN 声明
│   ├── assets/
│   └── ph_esp32/ph_esp32.ino                # ESP32-S3 固件
├── temperature/
│   ├── temperature_sensor.py
│   ├── _kernel_temperature.py               # 温度内核 + PLUGIN 声明
│   ├── assets/
│   └── ds18b20_esp32/ds18b20_esp32.ino      # ESP32-S3 固件（DS18B20）
├── force/
│   ├── force_sensor.py
│   ├── _kernel_force.py                     # 力传感器内核 + PLUGIN 声明
│   ├── assets/
│   ├── force/force.ino                      # ESP32-S3 固件
│   └── vendor-docs/                         # HX711 商家资料
├── voltage/
│   ├── voltage_sensor.py
│   ├── _kernel_voltage.py                   # 电压内核 + PLUGIN 声明
│   ├── assets/
│   ├── ESP32_Voltage_Sensor/ESP32_Voltage_Sensor.ino  # 内置 ADC
│   ├── HX711_Voltage/HX711_Voltage.ino                # HX711 24 位
│   └── ADS1115_Voltage/ADS1115_Voltage.ino            # ADS1115 16 位
├── current/
│   ├── current_sensor.py
│   ├── _kernel_current.py                   # 电流内核 + PLUGIN 声明
│   ├── assets/
│   └── ESP32_ADC_Raw_Data/ESP32_ADC_Raw_Data.ino      # ESP32-S3 固件
└── electronics/                             # 电学综合（欧姆定律 + 电功率）
    ├── README.md                             # 接线/校准说明
    ├── electronics_sensor.py
    ├── _kernel_electronics.py                # 电学综合内核 + PLUGIN 声明
    ├── VI_ESP32_ADC/VI_ESP32_ADC.ino         # 电压(内置ADC)+ACS712 一体固件
    ├── VI_ADS1115/VI_ADS1115.ino             # 电压(ADS1115 16位)+ACS712 一体固件
    ├── VI_HX711/VI_HX711.ino                 # 电压(HX711 24位)+ACS712 一体固件
    ├── V_ESP32_ADC/V_ESP32_ADC.ino           # 双板分测：电压板（内置 ADC）
    ├── V_ADS1115/V_ADS1115.ino               # 双板分测：电压板（ADS1115）
    ├── V_HX711/V_HX711.ino                   # 双板分测：电压板（HX711）
    └── I_ACS712/I_ACS712.ino                 # 双板分测：电流板（ACS712）
```

> 每个固件都放在**与其同名的 sketch 子目录**里（如 `force/force/force.ino`）——这是 Arduino IDE 的硬性要求，因此这些固件**可以直接在 IDE 里打开编译**，不必再新建 sketch 粘贴。新增固件请沿用此约定。

## 2.支持的传感器

| 传感器 | 型号 | 开发板 | 上位机模块 |
|--------|------|--------|-----------|
| 超声波位移 | HC-SR04 | ESP32 / ESP8266 / ESP32-S3 | `ultrasonic_displacement.py` |
| 超声波速度 | HC-SR04 | （共享上述固件） | `ultrasonic_velocity.py` |
| pH | SEN0161 | ESP32-S3 | `ph_sensor.py` |
| 温度 | DS18B20 | ESP32-S3 | `temperature_sensor.py` |
| 力/质量 | HX711 | ESP32-S3 | `force_sensor.py` |
| 电压 | ESP32 内置 ADC / HX711 / ADS1115 | ESP32-S3 | `voltage_sensor.py` |
| 电流 | ACS712 | ESP32-S3 | `current_sensor.py` |
| 电学综合 | ESP32 ADC / ADS1115 / HX711 + ACS712 | ESP32-S3 | `electronics_sensor.py`（电压/电流同步采集，计算电阻与电功率） |

## 3.通用约定

- 波特率：115200
- 数据格式：`时间戳,测量值`（CSV）
- 固件启动时输出一行 `START`
- 上位机模块统一从 `core.py`（内核 API）和 `core_ui.py`（UI API）导入共享组件，不重复实现
- 内核文件 `_kernel*.py` 必须是纯 Python（只 import `core`），View 文件负责 Qt 界面；两者通过 `PLUGIN.view = 'xxx.py:WidgetClass'` 关联

## 4.上位机通用功能

### 4.1.图表引擎

设置页里能换图表引擎，换完已画的曲线自动重画，不用重新采集：

| 引擎 | 特点 |
|------|------|
| **pyqtgraph（默认）** | 能缩放拖动，鼠标放上去显示数值，实时监视用它最合适；图表分析面板也只有它有 |
| matplotlib | 出图好看，但没有分析面板 |

### 4.2.图表分析

图表卡左侧是分析栏，pyqtgraph 才有：

- 视图窗口：显示整个范围 / 滚动窗口，滚动窗口把 x 轴锁在最近 N 秒
- 曲线拟合：线性、二次、三次、对数、幂函数五种，拟合线用同色虚线画出来，方程和 R² 直接标在图上，定义域外的点不参与
- 离群点剔除：重新拟合后把残差最大的前 x% 点（默认 5%）去掉，剔错了能多级撤销，原始数据不受影响
- 清除离散点：清掉拟合时叠的散点层，换个拟合方式就恢复

## 5.添加新传感器

1. 在本目录下新建子目录（英文蛇形），放入：
   - 固件：`<目录>/<SketchName>/<SketchName>.ino`
   - 纯 Python 内核：`_kernel_xxx.py`（定义 `SensorKernel` / `MultiChannelKernel` 子类与 `PLUGIN` 声明）
   - View：`xxx_sensor.py`（`class XxxWidget(QWidget)`，构造函数支持 `__init__(self, kernel=None)`）
   - 可选图标：`assets/icon.svg`（及暗色 `icon_dark.svg`）
2. 在内核文件里声明 `PLUGIN = PluginSpec(...)`，示例：

```python
from core import (
    PluginSpec, UiSpec, SidebarPlacement, HomePlacement, SettingsPlacement,
    WebPlacement, McpPlacement,
)

PLUGIN = PluginSpec(
    id='temperature_sensor',          # 稳定 key（REST / MCP / CLI）
    name='温度传感器',                 # 显示名（侧边栏 / 主页 / 设置）
    description='DS18B20 温度采集与换算',
    icon='T',                         # 无 SVG 时的文字图标
    icon_file='icon.svg',             # assets/ 下的 SVG（可选）
    category='physics',               # physics / chemistry
    view='temperature_sensor.py:TemperatureSensorWidget',
    search_aliases=('temperature', 'DS18B20', '测温'),
    ui=UiSpec(
        sidebar=SidebarPlacement(show=True, order=50),          # top / bottom
        home=HomePlacement(show=True, group='physics', order=50),
        settings=SettingsPlacement(show=False),
        webui=WebPlacement(show=True, order=50),
        mcp=McpPlacement(show=True),
    ),
)
```

3. 如需在主页右栏追加插件卡片或设置页追加分区：使用 `HomePlacement(slot='rail', builder='ui_home.py:build_card')` 或 `SettingsPlacement(show=True, order=..., builder='ui_settings.py:build_group')`；builder 只在 GUI 中懒加载，函数返回 `FluentCard` / `SettingCardGroup` 等控件。
4. 重启 `./src/main.py`，模块自动出现在侧边栏、主页磁贴与内容栈；可用离屏回归测试验证声明驱动渲染：

```bash
QT_QPA_PLATFORM=offscreen python tests/test_plugin_declarations.py
```

完整字段、`UiSpec` 放置声明与 builder 约定见根目录 [AGENTS.md](../../AGENTS.md#添加新传感器模块) 与 [README.md](../../README.md#9扩展开发)。
