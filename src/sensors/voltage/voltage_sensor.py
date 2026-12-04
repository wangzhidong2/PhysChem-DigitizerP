# Copyright (c) 2026 wangzhidong2
# SPDX-License-Identifier: GPL-3.0-only

# === MODULE META ===
# key: voltage_sensor
# icon: V
# name: 电压传感器
# category: physics
# class: VoltageSensorWidget
# kernel: _kernel_voltage:VoltageKernel
# ===================

# -*- coding: utf-8 -*-
"""电压传感器模块 — ADC 电压采集与分压电路换算，支持 ESP32 ADC 与 HX711 24位模式"""

import os
import importlib.util
from datetime import datetime
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QStackedWidget, QSplitter,
)
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont
from qfluentwidgets import (
    PushButton, ComboBox, TitleLabel, SubtitleLabel, PrimaryPushButton,
    SegmentedWidget, SmoothScrollArea, BodyLabel, CaptionLabel, SwitchButton,
    FluentIcon as FIF,
)
# 数字框必须用 core_ui 的修复版：库原生 SpinBox 的文字区未加入布局，
# 宽度恒为 1px，表现为「只有上下箭头、看不到数字」
from core_ui import DoubleSpinBox
import numpy as np

# 从公共模块导入共享代码
import sys as _sys, os as _os
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))))
from core import (
    get_logger,
    EVENT_SAMPLE_PREVIEW,
    EVENT_SAMPLE_RECORDED,
    EVENT_CHANNEL_STATE,
    EVENT_COLLECTION_CHANGED,
    EVENT_CHANNELS_CHANGED,
    EVENT_ERROR,
)
from core_ui import (
    sync_kernel_channels,
    fluent_message_box,
    ChannelPanelMixin,
    ChartPanel,
    ExpandableTextEdit,
    FlowWrapBox,
    SafeFlowLayout,
    card_style,
    FluentCard,
    scroll_area_style,
    page_bg_style,
    update_collect_btn,
)

log = get_logger("voltage_sensor")

# AI 分析实验：模块专属系统提示词（进入 AI 分析时随实验信息与数据发送给模型，
# 由 core.build_ai_system_prompt 组装进 system 消息）
AI_SYSTEM_PROMPT = (
    "你是一位资深物理实验指导教师与电子测量专家，正在协助分析电压采集实验数据"
    "（ESP32 内置 ADC / ADS1115 16 位 / HX711 24 位，信号可经分压与放大电路接入）。"
    "测量原理：ADC 端电压 V_adc = raw / 满量程 × 参考电压（内置 ADC 有符号模式量程 "
    "-VREF~+VREF，VREF=3.3V；ADS1115 为 raw/32768 × FSR(PGA)；HX711 为 "
    "raw/2^23 × AVDD/Gain/2，满量程差分输入 = ±0.5×(AVDD/Gain)）；被测电压 = V_adc × 分压比 ÷ 放大倍数，启用去皮时再减"
    "空载偏移。理论分辨率 = 参考电压/满量程 × 分压比 ÷ 放大倍数，有效分辨率受噪声限制。"
    "数据特征：稳压源应呈平直曲线；电池等电源呈缓慢下降趋势；ADC 量化台阶、随机噪声"
    "与工频干扰叠加在真实信号上。"
    "常见误差来源：分压电阻精度与温漂、ADC 非线性与噪声、参考电压漂移、未共地或"
    "接地环路、输入超量程、PGA/通道/增益配置与固件不一致、去皮基准选取不当。"
    "分析要求：①结合分压比与放大倍数评估量程与分辨率是否匹配被测信号；"
    "②用均值、标准差、峰峰值与漂移速率量化噪声与趋势，区分真实变化与量化/噪声；"
    "③数据呈台阶状时指出量化或参考跳变来源；④给出多点校准、软件滤波/多次平均、"
    "调整 PGA/增益、更换更高精度 ADC、改善接地与屏蔽等具体建议。"
)


# 多路连接的默认曲线配色（按新建顺序轮换取未用色，界面上可单独改色）

# 颜色下拉中「自定义…」项的 userData 标记（选中后弹 Fluent 取色对话框）








class VoltageSensorWidget(ChannelPanelMixin, QWidget):
    """电压传感器模块界面 - 支持ADC位数选择和电压分压放大比"""

    def __init__(self, kernel=None):
        super().__init__()
        # 内核由加载器注入；直接实例化时用同目录 _kernel_voltage.py 兜底
        self.kernel = kernel or self._create_default_kernel()
        self.channels = self.kernel.channels
        self._collecting = False  # 当前是否在采集（合并开始/停止按钮状态）
        self._rows = {}           # channel.id -> 行控件引用 dict

        # 模块级镜像（用于 UI 初值；实际以各路参数为准）
        self.sample_interval_ms = self.kernel.sample_interval_ms
        self.adc_bits = self.kernel.adc_bits
        self.divider_ratio = self.kernel.divider_ratio
        self.amp_ratio = self.kernel.amp_ratio
        self.hx711_mode = self.kernel.hx711_mode
        self.hx711_avdd = self.kernel.hx711_avdd
        self.hx711_channel = self.kernel.hx711_channel
        self.ads1115_mode = self.kernel.ads1115_mode
        self.ads1115_pga = self.kernel.ads1115_pga
        self.ads1115_channel = self.kernel.ads1115_channel

        # 换算常量由内核统一维护（View 只用于量程/下拉展示）
        self.ADC_BITS_OPTIONS = self.kernel.ADC_BITS_OPTIONS
        self.ADS1115_PGA_RANGES = self.kernel.ADS1115_PGA_RANGES
        self.ADS1115_CHANNELS = self.kernel.ADS1115_CHANNELS
        self.VREF = self.kernel.VREF

        self.init_ui()
        # 按内核已有通道重建 UI 行（内核负责配置恢复）
        self._build_channels_from_kernel()

    @staticmethod
    def _create_default_kernel():
        """不经过 main.py 加载器时，直接加载同目录内核文件。"""
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            '_kernel_voltage.py')
        spec = importlib.util.spec_from_file_location(
            '_sensor_kernel_voltage', path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.VoltageKernel()

    @property
    def current_unit(self):
        """电压显示单位（kV / V / mV），由内核持有，配置字段名保持不变。"""
        return self.kernel.current_unit

    @current_unit.setter
    def current_unit(self, unit):
        self.kernel.current_unit = unit

    # ------------------------------------------------------------------
    # 配置 / 换算（委托内核）
    # ------------------------------------------------------------------


    def _adc_param_source(self, channel=None):
        """取一路 ADC 参数字典（委托内核，View 只用于控件回显）。"""
        return self.kernel.adc_param_source(channel)

    def adc_to_vadc(self, adc_value, channel=None):
        return self.kernel.adc_to_vadc(adc_value, channel)

    def adc_to_voltage(self, adc_value, apply_tare=True, channel=None):
        return self.kernel.adc_to_voltage(
            adc_value, apply_tare=apply_tare, channel=channel)

    def to_current_unit(self, voltage_v):
        """伏特 → 当前单位（委托内核）"""
        return self.kernel.to_current_unit(voltage_v)

    def format_voltage(self, voltage_v):
        """格式化显示（委托内核）"""
        return self.kernel.format_voltage(voltage_v)

# ------------------------------------------------------------------
    # 页面骨架：双栏（左：设置/数据 切换 + 独立滚动，右：图表铺满）
    # ------------------------------------------------------------------

    def init_ui(self):
        """双栏布局：左栏调参数/看数据，右栏图表铺满。

        - 左栏「设置 / 数据」用内嵌 qfluentwidgets 原生 SegmentedWidget 切换，
          开始采集后自动切到「数据」页
        - 左栏窄，通道子卡与实时行改用紧凑排布（_compact_channels）
        - 图表区不再有全屏按钮（全屏功能已取消）
        """
        # 左栏是窄栏：通道子卡两行排布、实时行竖排、统计行挪到卡片外
        self._compact_channels = True

        # 图表控件先建：左栏「数据」页要放它的拟合/离群点分析面板
        self.chart = ChartPanel()
        self.chart.set_ai_data_provider(self._ai_data)
        self.chart.setMinimumHeight(240)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        page = QWidget()
        page.setStyleSheet(page_bg_style())
        outer = QVBoxLayout(page)
        outer.setContentsMargins(20, 16, 20, 16)
        outer.setSpacing(12)

        # 页面标题：用 TitleLabel 自动适配主题
        title = TitleLabel("电压")
        outer.addWidget(title)

        # 可拖动分栏：默认左侧 420px，右侧图表吃掉剩余宽度
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(10)
        self.splitter.addWidget(self._build_left_column())
        self.splitter.addWidget(self._build_chart_panel())
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setSizes([460, 820])
        outer.addWidget(self.splitter, 1)

        main_layout.addWidget(page)
        self._start_kernel_timers()

    # ------------------------------------------------------------------
    # 左栏：设置 / 数据 两页
    # ------------------------------------------------------------------

    def _build_left_column(self):
        """左栏：顶部「设置/数据」切换 + 下方两页（各自独立滚动）。"""
        left = QWidget()
        left.setMinimumWidth(450)
        v = QVBoxLayout(left)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(10)

        # 内嵌组件库原生 SegmentedWidget：选中项白底圆角 + 下方蓝色短条，
        # 颜色跟随主题色，亮暗切换自动生效
        self.mode_switch = SegmentedWidget()
        self.mode_switch.addItem('settings', '设置')
        self.mode_switch.addItem('live', '数据')
        self.mode_switch.currentItemChanged.connect(self._on_mode_switched)
        v.addWidget(self.mode_switch)

        self.left_stack = QStackedWidget()
        self.left_stack.addWidget(self._build_settings_page())
        self.left_stack.addWidget(self._build_live_page())
        v.addWidget(self.left_stack, 1)

        self.mode_switch.setCurrentItem('settings')
        return left

    def _as_scroll(self, host):
        """把左栏某一页包进独立滚动区（Fluent 平滑滚动条，非系统滑条）。"""
        scroll = SmoothScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet(scroll_area_style())
        scroll.setWidget(host)
        return scroll

    def _build_settings_page(self):
        """左栏「设置」页：连接控制 + ADC 与电路参数。"""
        host = QWidget()
        host.setStyleSheet(page_bg_style())
        pl = QVBoxLayout(host)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(12)

        # ========== 卡片1：连接控制（可折叠，多路子卡布局） ==========
        self._build_conn_card(
            pl,
            "增加一路 ESP32 连接：\n"
            "每路可单独选择「有线串口 / 模拟器」，单独连接/断开，\n"
            "单独换曲线颜色；多路数据叠加画在同一张图上")

        # ========== 卡片2：ADC 与电路参数（可折叠，按连接独立） ==========
        pl.addWidget(self._build_adc_card())
        pl.addStretch(1)
        return self._as_scroll(host)

    def _build_live_page(self):
        """左栏「数据」页：实时数据（每路一块）+ 统计 + 数据记录。"""
        host = QWidget()
        host.setStyleSheet(page_bg_style())
        vl = QVBoxLayout(host)
        vl.setContentsMargins(0, 0, 0, 0)
        vl.setSpacing(12)

        # ========== 卡片：实时数据（每路一块，块间留白） ==========
        self._build_data_card()
        self._live_layout.setSpacing(12)
        vl.addWidget(self.card_data)

        # 统计行：窄栏下不放进卡片（FluentCard 高度构造时即固定，
        # 多通道统计文本换行变高会被裁切），放到卡片下方随文本自适应
        if getattr(self, '_stats_external', False):
            self.stats_label.setWordWrap(True)
            vl.addWidget(self.stats_label)

        # ========== 卡片：数据记录（固定展开，不再做展开/收起） ==========
        self.data_text = ExpandableTextEdit()
        # 隐藏文本区自带的「数据记录 / 展开收起」标题行——卡片已给出标题
        self.data_text.set_embedded_mode(True)
        # 窄栏里不让最长一行把卡片顶宽，超出宽度走横向滚动
        self.data_text.set_auto_reserve_width(False)
        # 一行日志比栏宽长，换行显示避免右侧被裁掉
        self.data_text.set_wrap_lines(True)
        self.data_text.setMinimumHeight(168)
        vl.addWidget(FluentCard("数据记录", self.data_text, expanded=True,
                                icon=FIF.DOCUMENT))

        # ========== 拟合 / 离群点剔除（Fluent 原生可折叠卡片，默认收起） ==========
        # 面板本身按窄栏纵向排布设计，放左栏「数据」页
        panel = self.chart.get_analysis_panel()
        self.analysis_card = FluentCard("拟合与离群点", panel, expanded=False,
                                        icon=FIF.EDIT)
        # 拟合注解会随拟合方式换行，换行后卡片高度需要重算，否则底部被裁切
        for combo in panel.findChildren(ComboBox):
            combo.currentIndexChanged.connect(self._refresh_analysis_height)
        vl.addWidget(self.analysis_card)

        vl.addStretch(1)
        return self._as_scroll(host)

    # ------------------------------------------------------------------
    # 右栏：图表 + 数据控制区
    # ------------------------------------------------------------------

    def _build_chart_panel(self):
        """右栏：图表卡片（标题 + 数据控制区 + 通道勾选 + 图表，直接铺满）。

        不做折叠：整栏只有图表，折叠后只剩一片空白。
        """
        content = QWidget()
        content.setObjectName("card")
        content.setStyleSheet(card_style())
        v = QVBoxLayout(content)
        v.setContentsMargins(16, 10, 16, 12)
        v.setSpacing(10)

        # 标题行 + 数据控制区：开始/停止二合一 + 保存数据 + 清除数据
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        title_row.addWidget(SubtitleLabel("图表"))
        title_row.addStretch()

        self.collect_btn = PrimaryPushButton("开始采集")
        self.collect_btn.setFixedHeight(32)
        update_collect_btn(self.collect_btn, False)
        self.collect_btn.clicked.connect(self.toggle_collection)
        self.collect_btn.setEnabled(False)
        title_row.addWidget(self.collect_btn)

        self.save_btn = PushButton("保存数据")
        self.save_btn.setFixedHeight(32)
        self.save_btn.clicked.connect(self.save_data)
        self.save_btn.setEnabled(False)
        title_row.addWidget(self.save_btn)

        self.clear_btn = PushButton("清除数据")
        self.clear_btn.setFixedHeight(32)
        self.clear_btn.clicked.connect(self.clear_data)
        title_row.addWidget(self.clear_btn)

        v.addLayout(title_row)

        # 通道显示勾选（仅影响图表显示；采集/统计/保存不受影响）
        self._visibility_flow = SafeFlowLayout(isTight=True)
        self._visibility_flow.setHorizontalSpacing(14)
        self._visibility_flow.setVerticalSpacing(4)
        self._visibility_container = FlowWrapBox(self._visibility_flow)
        v.addWidget(self._visibility_container)

        # 图表（在 init_ui 里已建好，分析面板挂在左栏「数据」页）
        v.addWidget(self.chart, 1)

        self.card_chart = content
        return content

    # ------------------------------------------------------------------
    # 左栏页面切换 / 定时器
    # ------------------------------------------------------------------

    def _on_mode_switched(self, route_key):
        """「设置 / 数据」切换：第 0 页设置、第 1 页数据。"""
        stack = getattr(self, 'left_stack', None)
        if stack is not None:
            stack.setCurrentIndex(0 if route_key == 'settings' else 1)

    def _switch_mode(self, route_key):
        """切到左栏指定页（开始采集后自动跳到「数据」页）。"""
        sw = getattr(self, 'mode_switch', None)
        if sw is None:
            return
        if sw.currentRouteKey() == route_key:
            self._on_mode_switched(route_key)
        else:
            sw.setCurrentItem(route_key)

    def _refresh_analysis_height(self, *_args):
        """拟合方式切换后重算分析卡高度（注解换行会改变内容高度）。"""
        card = getattr(self, 'analysis_card', None)
        if card is not None:
            QTimer.singleShot(0, card.refresh_height)

    def _start_kernel_timers(self):
        """启动图表刷新与内核事件消费定时器（替代 _finish_page）。"""
        self.timer = QTimer()
        self.timer.timeout.connect(self.update_chart)
        self.timer.start(100)

        self._events = self.kernel.subscribe()
        self._event_timer = QTimer(self)
        self._event_timer.timeout.connect(self._drain_kernel_events)
        self._event_timer.start(50)

    # ------------------------------------------------------------------
    # 参数卡：ADC 与电路参数（窄栏竖排）
    # ------------------------------------------------------------------

    def _build_adc_card(self):
        """ADC 与电路参数卡：窄栏里每行只放一组控件，避免横向被裁切。"""
        content = QWidget()
        content.setObjectName("card")
        content.setStyleSheet(card_style())
        lay = QVBoxLayout(content)
        lay.setContentsMargins(20, 4, 20, 16)
        lay.setSpacing(10)

        # ---- ADC 位数 ----
        bits_row = QHBoxLayout()
        bits_row.setSpacing(8)
        bits_row.addWidget(BodyLabel("ADC 位数:"))
        self.adc_bits_combo = ComboBox()
        self.adc_bits_combo.addItems([
            "8 位 (-255~+255)",
            "10 位 (-1023~+1023)",
            "12 位 (-4095~+4095)  ESP32内置",
            "14 位 (-16383~+16383)",
            "16 位 (-65535~+65535)  ADS1115等",
            "18 位 (-262143~+262143)",
            "20 位 (-1048575~+1048575)",
            "22 位 (-4194303~+4194303)",
            "24 位 (-16777215~+16777215)  HX711等"
        ])
        bits_map = {0: 8, 1: 10, 2: 12, 3: 14, 4: 16, 5: 18, 6: 20, 7: 22, 8: 24}
        self.adc_bits_combo.setCurrentIndex(bits_map.get(self.adc_bits, 2))
        self.adc_bits_combo.currentIndexChanged.connect(self.on_adc_bits_changed)
        # 不给拉伸：按最长项取自然宽度，避免下拉框铺满整行
        bits_row.addWidget(self.adc_bits_combo)
        bits_row.addStretch()
        lay.addLayout(bits_row)

        ref_label = CaptionLabel("内置 ADC 参考电压 3.3 V")
        lay.addWidget(ref_label)

        self.range_label = BodyLabel(
            f"量程: -{self.VREF:.2f}V~+{self.VREF:.2f}V")
        self.range_label.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        lay.addWidget(self.range_label)

        # ---- HX711 模式行：仅 ADC 位数=24 时显示（容器包裹便于整体显隐） ----
        self.hx711_panel = QWidget()
        hx_box = QVBoxLayout(self.hx711_panel)
        hx_box.setContentsMargins(0, 0, 0, 0)
        hx_box.setSpacing(6)

        hx_row = QHBoxLayout()
        hx_row.setSpacing(8)
        # 该版本 SwitchButton 无描述文字（setText 只改 On/Off 标签），
        # 描述用独立标签放在开关旁
        self.hx711_check = SwitchButton()
        hx_row.addWidget(self.hx711_check)
        hx_row.addWidget(BodyLabel("HX711 模式（24位有符号）"), 1)
        hx_box.addLayout(hx_row)

        self.hx711_check.setChecked(self.hx711_mode)
        self.hx711_check.setToolTip(
            "启用后按 HX711 有符号 24 位 + AVDD/Gain 换算电压\n"
            "通道A=增益128，通道B=增益32")
        self.hx711_check.checkedChanged.connect(self.on_hx711_mode_changed)

        avdd_row = QHBoxLayout()
        avdd_row.setSpacing(8)
        avdd_row.addWidget(BodyLabel("AVDD:"))
        self.hx711_avdd_spin = DoubleSpinBox()
        self.hx711_avdd_spin.setRange(2.7, 5.5)
        self.hx711_avdd_spin.setDecimals(2)
        self.hx711_avdd_spin.setSingleStep(0.1)
        self.hx711_avdd_spin.setValue(self.hx711_avdd)
        self.hx711_avdd_spin.setSuffix(" V")
        # AVDD 是 HX711 的模拟电源引脚电压，同时充当 ADC 参考电压，直接决定换算结果
        self.hx711_avdd_spin.setToolTip(
            "AVDD：HX711 模拟电源引脚上的电压（2.6–5.5V）。它同时是 ADC 的参考电压，"
            "本模块的电压换算 V = raw/2²³ × (AVDD / Gain) 依赖此值。"
            "模块上该脚通常与 VCC 相连（片内稳压器旁路），请填模块供电的实测电压"
            "（万用表量 AVDD–GND）；它一般还给传感器提供桥路激励 E+，故称重测量是比例式的。"
        )
        self.hx711_avdd_spin.valueChanged.connect(self.on_hx711_avdd_changed)
        self.hx711_avdd_spin.setEnabled(self.hx711_mode)
        avdd_row.addWidget(self.hx711_avdd_spin, 1)
        hx_box.addLayout(avdd_row)

        hx_ch_row = QHBoxLayout()
        hx_ch_row.setSpacing(8)
        hx_ch_row.addWidget(BodyLabel("通道:"))
        self.hx711_channel_combo = ComboBox()
        self.hx711_channel_combo.addItems(["B (增益 32, ±80mV)", "A (增益 128, ±20mV)"])
        self.hx711_channel_combo.setCurrentIndex(0 if self.hx711_channel == 'B' else 1)
        self.hx711_channel_combo.currentIndexChanged.connect(self.on_hx711_channel_changed)
        self.hx711_channel_combo.setEnabled(self.hx711_mode)
        hx_ch_row.addWidget(self.hx711_channel_combo, 1)
        hx_box.addLayout(hx_ch_row)

        lay.addWidget(self.hx711_panel)
        # 仅 24 位时显示 HX711 选项；非 24 位时自动取消勾选
        self.hx711_panel.setVisible(self.adc_bits == 24)
        if self.adc_bits != 24 and self.hx711_mode:
            self.hx711_check.setChecked(False)

        # ---- ADS1115 模式行：仅 ADC 位数=16 时显示 ----
        # TI ADS1115：16位有符号补码 + 6档PGA + 4单端/2差分 MUX，I2C 接口
        # 数据手册 SBAS444E
        self.ads1115_panel = QWidget()
        ads_box = QVBoxLayout(self.ads1115_panel)
        ads_box.setContentsMargins(0, 0, 0, 0)
        ads_box.setSpacing(6)

        ads_row = QHBoxLayout()
        ads_row.setSpacing(8)
        self.ads1115_check = SwitchButton()
        ads_row.addWidget(self.ads1115_check)
        ads_row.addWidget(BodyLabel("ADS1115 模式（16位有符号补码）"), 1)
        ads_box.addLayout(ads_row)

        self.ads1115_check.setChecked(self.ads1115_mode)
        self.ads1115_check.setToolTip(
            "TI ADS1115 16位 I2C ADC\n"
            "有符号二进制补码（-32768~+32767）\n"
            "电压 = raw / 32768 × FSR\n"
            "6档PGA量程：±6.144V ~ ±0.256V\n"
            "4路单端或2路差分输入（MUX）"
        )
        self.ads1115_check.checkedChanged.connect(self.on_ads1115_mode_changed)

        pga_row = QHBoxLayout()
        pga_row.setSpacing(8)
        pga_row.addWidget(BodyLabel("PGA:"))
        self.ads1115_pga_combo = ComboBox()
        self.ads1115_pga_combo.addItems(list(self.ADS1115_PGA_RANGES.keys()))
        self.ads1115_pga_combo.setCurrentText(self.ads1115_pga)
        self.ads1115_pga_combo.currentIndexChanged.connect(self.on_ads1115_pga_changed)
        self.ads1115_pga_combo.setEnabled(self.ads1115_mode)
        pga_row.addWidget(self.ads1115_pga_combo, 1)
        ads_box.addLayout(pga_row)

        ads_ch_row = QHBoxLayout()
        ads_ch_row.setSpacing(8)
        ads_ch_row.addWidget(BodyLabel("通道:"))
        self.ads1115_channel_combo = ComboBox()
        self.ads1115_channel_combo.addItems(self.ADS1115_CHANNELS)
        self.ads1115_channel_combo.setCurrentText(self.ads1115_channel)
        self.ads1115_channel_combo.currentIndexChanged.connect(self.on_ads1115_channel_changed)
        self.ads1115_channel_combo.setEnabled(self.ads1115_mode)
        ads_ch_row.addWidget(self.ads1115_channel_combo, 1)
        ads_box.addLayout(ads_ch_row)

        lay.addWidget(self.ads1115_panel)
        # 仅 16 位时显示 ADS1115 选项；非 16 位时自动取消勾选
        self.ads1115_panel.setVisible(self.adc_bits == 16)
        if self.adc_bits != 16 and self.ads1115_mode:
            self.ads1115_check.setChecked(False)

        # ---- 分压比 / 放大倍数 ----
        params_hint_text = ("分压比 = (R1+R2)/R2，用于还原分压前的原始电压；\n"
                            "放大倍数 = 运放增益，用于还原放大前的信号电压")

        div_row = QHBoxLayout()
        div_row.setSpacing(8)
        divider_label = BodyLabel("分压比 (R1+R2)/R2:")
        divider_label.setToolTip(params_hint_text)
        div_row.addWidget(divider_label)
        self.divider_spin = DoubleSpinBox()
        self.divider_spin.setRange(1.0, 1000.0)
        self.divider_spin.setDecimals(2)
        self.divider_spin.setSingleStep(0.1)
        self.divider_spin.setValue(self.divider_ratio)
        self.divider_spin.setSuffix(" x")
        self.divider_spin.setFixedHeight(36)
        self.divider_spin.setToolTip(params_hint_text)
        self.divider_spin.valueChanged.connect(self.on_divider_changed)
        # 固定宽度（"1000.00 x" 需要约 164px，见 core_ui 数字框修复说明）
        self.divider_spin.setFixedWidth(164)
        div_row.addWidget(self.divider_spin)
        div_row.addStretch()
        lay.addLayout(div_row)

        amp_row = QHBoxLayout()
        amp_row.setSpacing(8)
        amp_label = BodyLabel("放大倍数:")
        amp_label.setToolTip(params_hint_text)
        amp_row.addWidget(amp_label)
        self.amp_spin = DoubleSpinBox()
        self.amp_spin.setRange(0.01, 1000.0)
        self.amp_spin.setDecimals(2)
        self.amp_spin.setSingleStep(0.1)
        self.amp_spin.setValue(self.amp_ratio)
        self.amp_spin.setSuffix(" x")
        self.amp_spin.setFixedHeight(36)
        self.amp_spin.setToolTip(params_hint_text)
        self.amp_spin.valueChanged.connect(self.on_amp_changed)
        self.amp_spin.setFixedWidth(164)
        amp_row.addWidget(self.amp_spin)
        amp_row.addStretch()
        lay.addLayout(amp_row)

        self.actual_range_label = BodyLabel(
            f"实际量程: -{self.VREF * self.divider_ratio / self.amp_ratio:.2f}V"
            f"~+{self.VREF * self.divider_ratio / self.amp_ratio:.2f}V")
        self.actual_range_label.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        lay.addWidget(self.actual_range_label)

        # ---- 显示单位 ----
        unit_row = QHBoxLayout()
        unit_row.setSpacing(8)
        unit_row.addWidget(BodyLabel("显示单位:"))
        self.unit_combo = ComboBox()
        self.unit_combo.addItems(["千伏 (kV)", "伏 (V)", "毫伏 (mV)"])
        unit_map = {'kV': 0, 'V': 1, 'mV': 2}
        self.unit_combo.setCurrentIndex(unit_map.get(self.current_unit, 1))
        self.unit_combo.currentIndexChanged.connect(self.on_unit_changed)
        unit_row.addWidget(self.unit_combo)
        unit_row.addStretch()
        lay.addLayout(unit_row)

        # ---- 去皮（状态一行 + 按钮整行，窄栏下不挤） ----
        tare_row = QHBoxLayout()
        tare_row.setSpacing(8)
        tare_row.addWidget(BodyLabel("去皮:"))
        self.tare_status_label = BodyLabel("未启用")
        self.tare_status_label.setStyleSheet("color: #888; font-weight: bold;")
        tare_row.addWidget(self.tare_status_label, 1)
        lay.addLayout(tare_row)

        self.tare_btn = PushButton("去皮（取最近 10 点均值为零点）")
        self.tare_btn.setFixedHeight(36)
        self.tare_btn.setToolTip(
            "取最近 10 个采样点的平均值作为零点，从测量值中扣除。\n"
            "随时可点（不必先开始采集，连上设备有数据即可）。\n"
            "可反复点击重新归零；多路连接时对有数据流入的通道分别去皮（各路零点独立）。")
        self.tare_btn.clicked.connect(self.tare_now)
        self.tare_btn.setEnabled(False)
        lay.addWidget(self.tare_btn)

        card = FluentCard("ADC 与电路参数", content, expanded=True, icon=FIF.SETTING)
        self.card_adc = card
        # header 右侧：「当前连接」下拉——ADC 参数按路独立，切换后编辑所选路
        self._active_channel_combo = ComboBox()
        self._active_channel_combo.setMinimumWidth(100)
        self._active_channel_combo.setToolTip(
            "ADC 与电路参数按连接独立设置：\n切换后下方控件显示并编辑所选连接的参数")
        self._active_channel_combo.currentIndexChanged.connect(
            self._on_active_channel_changed)
        card.add_header_widget(self._active_channel_combo)
        return card

    # ---- ADC 参数按路独立：当前选中路辅助 ----
    ADC_BITS_INDEX = {8: 0, 10: 1, 12: 2, 14: 3, 16: 4, 18: 5, 20: 6, 22: 7, 24: 8}


    def _write_adc_param(self, attr, value):
        """把改动写入当前选中路；若为第 1 路同步内核模块级镜像字段。"""
        ch = self._active_channel_obj()
        if ch is None and self.channels:
            ch = self.channels[0]
        if ch is not None:
            setattr(ch, attr, value)
            if self.channels and ch is self.channels[0]:
                setattr(self.kernel, attr, value)
        else:
            setattr(self.kernel, attr, value)  # 无路时（初始化期）写全局默认


    def _on_active_channel_changed(self, index):
        """「当前连接」切换：把控件值同步为所选路的参数。"""
        self._sync_adc_controls(self._active_channel_obj())

    def _sync_adc_controls(self, ch):
        """把 ADC 参数卡控件同步为通道 ch 的值（blockSignals 防递归）。"""
        if ch is None:
            return
        src = self._adc_param_source(ch)
        combo = self._active_channel_combo
        combo.blockSignals(True)
        idx = next((i for i in range(combo.count())
                    if combo.itemData(i) == ch.id), None)
        if idx is not None:
            combo.setCurrentIndex(idx)
        combo.blockSignals(False)

        self.adc_bits_combo.blockSignals(True)
        self.adc_bits_combo.setCurrentIndex(
            self.ADC_BITS_INDEX.get(src['adc_bits'], 2))
        self.adc_bits_combo.blockSignals(False)

        self.hx711_check.blockSignals(True)
        self.hx711_check.setChecked(src['hx711_mode'])
        self.hx711_check.blockSignals(False)
        self.hx711_avdd_spin.blockSignals(True)
        self.hx711_avdd_spin.setValue(src['hx711_avdd'])
        self.hx711_avdd_spin.blockSignals(False)
        self.hx711_channel_combo.blockSignals(True)
        self.hx711_channel_combo.setCurrentIndex(
            0 if src['hx711_channel'] == 'B' else 1)
        self.hx711_channel_combo.blockSignals(False)

        self.ads1115_check.blockSignals(True)
        self.ads1115_check.setChecked(src['ads1115_mode'])
        self.ads1115_check.blockSignals(False)
        self.ads1115_pga_combo.blockSignals(True)
        self.ads1115_pga_combo.setCurrentText(src['ads1115_pga'])
        self.ads1115_pga_combo.blockSignals(False)
        self.ads1115_channel_combo.blockSignals(True)
        self.ads1115_channel_combo.setCurrentText(src['ads1115_channel'])
        self.ads1115_channel_combo.blockSignals(False)

        self.divider_spin.blockSignals(True)
        self.divider_spin.setValue(src['divider_ratio'])
        self.divider_spin.blockSignals(False)
        self.amp_spin.blockSignals(True)
        self.amp_spin.setValue(src['amp_ratio'])
        self.amp_spin.blockSignals(False)

        self._sync_adc_mode_panels(src)
        self.update_range_display()

    def _sync_adc_mode_panels(self, src):
        """按所选路的 ADC 位数同步 HX711 / ADS1115 面板可见与可用态。"""
        is_24 = src['adc_bits'] == 24
        is_16 = src['adc_bits'] == 16
        self.hx711_panel.setVisible(is_24)
        self.hx711_avdd_spin.setEnabled(src['hx711_mode'])
        self.hx711_channel_combo.setEnabled(src['hx711_mode'])
        self.ads1115_panel.setVisible(is_16)
        self.ads1115_pga_combo.setEnabled(src['ads1115_mode'])
        self.ads1115_channel_combo.setEnabled(src['ads1115_mode'])

    def on_adc_bits_changed(self, index):
        bits_map = {0: 8, 1: 10, 2: 12, 3: 14, 4: 16, 5: 18, 6: 20, 7: 22, 8: 24}
        ch = self._active_channel_obj()
        self._write_adc_param('adc_bits', bits_map.get(index, 12))
        # HX711 选项仅 24 位时显示；切到非 24 位时自动取消 HX711 模式
        src = self._adc_param_source(ch)
        if src['adc_bits'] != 24 and src['hx711_mode']:
            self.hx711_check.setChecked(False)   # 触发 on_hx711_mode_changed 写回
        # ADS1115 选项仅 16 位时显示；切到非 16 位时自动取消 ADS1115 模式
        if src['adc_bits'] != 16 and src['ads1115_mode']:
            self.ads1115_check.setChecked(False)
        self._sync_adc_mode_panels(self._adc_param_source(ch))
        self.kernel.notify_change()
        self.update_range_display()

    def on_divider_changed(self, value):
        self._write_adc_param('divider_ratio', value)
        self.kernel.notify_change()
        self.update_range_display()

    def on_amp_changed(self, value):
        self._write_adc_param('amp_ratio', value)
        self.kernel.notify_change()
        self.update_range_display()

    def on_hx711_mode_changed(self, checked):
        """HX711 模式开关：启用后强制 ADC 位数=24，并切换至有符号换算"""
        ch = self._active_channel_obj()
        self._write_adc_param('hx711_mode', checked)
        self.hx711_avdd_spin.setEnabled(checked)
        self.hx711_channel_combo.setEnabled(checked)
        if checked:
            # 强制切到 24 位选项（触发 on_adc_bits_changed 写回当前路）
            self.adc_bits_combo.setCurrentIndex(8)
            self._write_adc_param('adc_bits', 24)
        self._sync_adc_mode_panels(self._adc_param_source(ch))
        self.kernel.notify_change()
        self.update_range_display()

    def on_hx711_avdd_changed(self, value):
        self._write_adc_param('hx711_avdd', value)
        self.kernel.notify_change()
        self.update_range_display()

    def on_hx711_channel_changed(self, index):
        self._write_adc_param('hx711_channel', 'B' if index == 0 else 'A')
        self.kernel.notify_change()
        self.update_range_display()

    def on_ads1115_mode_changed(self, checked):
        """ADS1115 模式开关：启用后强制 ADC 位数=16"""
        ch = self._active_channel_obj()
        self._write_adc_param('ads1115_mode', checked)
        self.ads1115_pga_combo.setEnabled(checked)
        self.ads1115_channel_combo.setEnabled(checked)
        if checked:
            self.adc_bits_combo.setCurrentIndex(4)  # 16 位（触发 on_adc_bits_changed 写回）
        self._sync_adc_mode_panels(self._adc_param_source(ch))
        self.kernel.notify_change()
        self.update_range_display()

    def on_ads1115_pga_changed(self, index):
        """切换 ADS1115 PGA 量程"""
        self._write_adc_param('ads1115_pga', self.ads1115_pga_combo.itemText(index))
        self.kernel.notify_change()
        self.update_range_display()

    def on_ads1115_channel_changed(self, index):
        """切换 ADS1115 输入通道（MUX）"""
        self._write_adc_param('ads1115_channel', self.ads1115_channel_combo.itemText(index))
        self.kernel.notify_change()
        self.update_range_display()

    def on_unit_changed(self, index):
        """切换显示单位：kV / V / mV。内部数据不变，仅刷新显示"""
        unit_map = {0: 'kV', 1: 'V', 2: 'mV'}
        self.current_unit = unit_map.get(index, 'V')
        self.kernel.notify_change()
        # 刷新实时数据/统计/图表的显示
        self.update_stats()
        self.update_chart()
        # 刷新去皮状态标签（单位变了显示值要跟着变）
        self.update_tare_status_label()
        # 单位切换后逐路刷新实时行（内部电压值不变，只换显示单位）
        for ch in self.channels:
            live = self._live_rows.get(ch.id)
            if not live:
                continue
            if ch.voltage_data:
                live['voltage_label'].setText(
                    f"{self.format_voltage(ch.voltage_data[-1])} {self.current_unit}")
            else:
                live['voltage_label'].setText(f"--.- {self.current_unit}")
        self._refresh_summary_text()

    def _sync_module_settings(self):
        """把内核模块级设置（显示单位）同步回界面控件。

        网页侧边栏 / CLI 改单位后由 ChannelPanelMixin._on_params_changed 调用，
        否则 self.current_unit 与下拉框会停在旧值。
        """
        self.current_unit = self.kernel.current_unit
        combo = getattr(self, 'unit_combo', None)
        if combo is not None:
            idx = {'kV': 0, 'V': 1, 'mV': 2}.get(self.current_unit, 1)
            combo.blockSignals(True)
            combo.setCurrentIndex(idx)
            combo.blockSignals(False)
        self.update_stats()
        self.update_tare_status_label()

    def update_tare_status_label(self):
        """刷新去皮状态标签：多路时逐路显示零点（各路独立）。"""
        actives = [ch for ch in self.channels if ch.tare_active]
        if actives:
            text = "已启用 (" + "; ".join(
                f"{ch.name} {self.format_voltage(ch.tare_offset_v)}{self.current_unit}"
                for ch in actives) + ")"
            self.tare_status_label.setText(text)
            self.tare_status_label.setStyleSheet("color: green; font-weight: bold;")
        else:
            self.tare_status_label.setText("未启用")
            self.tare_status_label.setStyleSheet("color: #888; font-weight: bold;")
        self._reflow_adc_params()

    def tare_now(self):
        """去皮（零点计算、历史数据重算由内核完成，这里只刷新界面）。"""
        res = self.kernel.tare_now()
        if not res.get('ok'):
            fluent_message_box(self, "提示",
                               res.get('message', '还没有收到数据'))
            return
        self.update_tare_status_label()
        self._refresh_after_recompute()

    def _refresh_after_recompute(self):
        """去皮重算后刷新统计 / 图表 / 实时行 / 汇总标签。"""
        self.update_stats()
        self.update_chart()
        for ch in self.channels:
            live = self._live_rows.get(ch.id)
            if live and ch.voltage_data:
                live['voltage_label'].setText(
                    f"{self.format_voltage(ch.voltage_data[-1])} {self.current_unit}")
        self._refresh_summary_text()



    def update_range_display(self):
        """量程标签按「当前连接」下拉所选路的参数刷新。"""
        src = self._adc_param_source(self._active_channel_obj())
        if src['hx711_mode']:
            gain = 128 if src['hx711_channel'] == 'A' else 32
            fs = src['hx711_avdd'] / gain / 2  # 满量程差分电压 = ±0.5×(AVDD/Gain)
            self.range_label.setText(f"量程: ±{fs*1000:.1f}mV (HX711 通道{src['hx711_channel']}, Gain{gain})")
            actual_max = fs * src['divider_ratio'] / src['amp_ratio']
            self.actual_range_label.setText(f"实际量程: ±{actual_max*1000:.2f}mV")
        elif src['ads1115_mode']:
            fsr = self.ADS1115_PGA_RANGES.get(src['ads1115_pga'], 2.048)
            self.range_label.setText(f"量程: ±{fsr:.3f}V (ADS1115 PGA={src['ads1115_pga']}, 通道{src['ads1115_channel']})")
            actual_max = fsr * src['divider_ratio'] / src['amp_ratio']
            self.actual_range_label.setText(f"实际量程: ±{actual_max:.3f}V")
        else:
            max_adc = self.ADC_BITS_OPTIONS.get(src['adc_bits'], 4095)
            full = self.VREF
            self.range_label.setText(f"量程: -{full:.2f}V~+{full:.2f}V (ADC -{max_adc}~+{max_adc})")
            actual_full = full * src['divider_ratio'] / src['amp_ratio']
            self.actual_range_label.setText(f"实际量程: -{actual_full:.2f}V~+{actual_full:.2f}V")
        self._reflow_adc_params()

    def _reflow_adc_params(self):
        """ADC 参数行文案/面板显隐变化后立即重排，并重算卡片高度。

        - FlowLayout 不会因子标签文字变化（sizeHint 变化）自动重排，
          量程文案变长后会叠在一起；
        - FluentCard 高度是构造时按 body.sizeHint 固定的，ADS1115 /
          HX711 面板显隐后不重算就会被裁切，表现为要折叠再展开才正常。
        """
        flow = getattr(self, 'params_flow', None)
        if flow is not None:
            flow.invalidate()
            # 同 _refresh_chart_visibility_row：FlowLayout.activate() 不会
            # 重排子项，必须显式按当前几何 setGeometry
            geo = flow.geometry()
            if geo.width() > 0 and geo.height() > 0:
                flow.setGeometry(geo)
        card = getattr(self, 'card_adc', None)
        if card is not None:
            card.refresh_height()
            # 面板显示/隐藏引起的布局失效要到事件循环才结算：
            # 立即量到的高度可能仍是上一个状态（切回 12 位时会停在
            # 16 位的高度）。下一拍再量一次，保证能增也能缩。
            QTimer.singleShot(0, self._refresh_adc_card_height)

    def _refresh_adc_card_height(self):
        """事件循环结算布局后，再按真实内容高度收敛 ADC 卡高度。"""
        card = getattr(self, 'card_adc', None)
        if card is not None:
            card.refresh_height()

    # ============================================================
    # 多路连接管理：通道的增删 / 行控件 / 单路连接控制
    # ============================================================








    def _refresh_summary_text(self):
        """摘要标签只为全屏浮动面板服务；本模块已取消全屏，走公共空实现。"""
        return


























    def _apply_started_ui(self):
        """采集已开始：清空上一轮显示并切到采集状态。"""
        self._collecting = True
        self.data_text.clear()
        log.info("开始采集（已连接 %d 路）",
                 sum(1 for ch in self.channels
                     if getattr(ch, 'connected', False)))
        self._refresh_collect_btn()
        self.save_btn.setEnabled(False)
        for ch in self.channels:
            live = self._live_rows.get(ch.id)
            if live:
                live['raw_label'].setText(f"{ch.name} ADC: 采集中...")
        # 开始采集后自动切到「数据」页（左栏），不用再手点
        self._switch_mode('live')


    def _apply_stopped_ui(self):
        """采集已停止：刷新按钮与保存可用性。"""
        self._collecting = False
        self._refresh_collect_btn()
        total = sum(len(ch.voltage_data) for ch in self.channels)
        self.save_btn.setEnabled(total > 0)
        log.info("停止采集，共 %d 个数据点", total)

    # ------------------------------------------------------------------
    # 内核事件 → UI（QTimer 在 GUI 线程消费，避免后台线程直接碰 QWidget）
    # ------------------------------------------------------------------

    def _handle_kernel_event(self, event):
        kind = event.kind
        cid = event.channel_id
        data = event.data or {}
        ch = self.kernel.get_channel(cid) if cid is not None else None
        unit = self.current_unit

        if kind == EVENT_SAMPLE_PREVIEW and ch is not None:
            value = data.get('value')
            raw = data.get('raw')
            if value is None or raw is None:
                return
            v_adc = self.adc_to_vadc(raw, ch)
            live = self._live_rows.get(ch.id)
            if live:
                live['raw_label'].setText(f"{ch.name} ADC: {int(raw)}")
                live['voltage_label'].setText(
                    f"{self.format_voltage(value)} {unit}")
                live['vadc_label'].setText(
                    f"ADC端电压: {self.format_voltage(v_adc)} {unit}")
            return

        if kind == EVENT_SAMPLE_RECORDED and ch is not None:
            value = data.get('value')
            raw = data.get('raw')
            if value is None or raw is None:
                return
            v_adc = self.adc_to_vadc(raw, ch)
            time_str = datetime.now().strftime("%H:%M:%S.%f")[:-3]
            display_text = (
                f"{time_str} | {ch.name} | ADC: {int(raw)} | "
                f"ADC端: {self.format_voltage(v_adc)} {unit} | "
                f"实际电压: {self.format_voltage(value)} {unit}")
            self.data_text.append(display_text)
            self.data_text.verticalScrollBar().setValue(
                self.data_text.verticalScrollBar().maximum())
            self.update_stats()
            return

        if kind == EVENT_CHANNEL_STATE and ch is not None:
            connected = bool(data.get('connected'))
            refs = self._rows.get(ch.id)
            if refs:
                refs['connect_btn'].setText("断开" if connected else "连接")
            live = self._live_rows.get(ch.id)
            if live:
                if connected:
                    msg = data.get('message') or '连接中...'
                    live['voltage_label'].setText(f"--.- {unit}")
                    live['raw_label'].setText(f"{ch.name}: {msg}")
                    live['vadc_label'].setText(f"ADC端电压: --.- {unit}")
                else:
                    live['voltage_label'].setText(f"--.- {unit}")
                    live['raw_label'].setText(f"{ch.name} ADC: 已断开")
                    live['vadc_label'].setText(f"ADC端电压: --.- {unit}")
            self._refresh_summary_text()
            self._set_collect_enabled(self.kernel.connected_any())
            self.tare_btn.setEnabled(self.kernel.connected_any())
            return

        if kind == EVENT_COLLECTION_CHANGED:
            collecting = bool(data.get('collecting'))
            if collecting and not self._collecting:
                self._apply_started_ui()
            elif not collecting and self._collecting:
                self._apply_stopped_ui()
            return

        if kind == EVENT_CHANNELS_CHANGED:
            sync_kernel_channels(self)
            if data.get('cleared'):
                self._apply_cleared_ui()
            # 网页端增删通道时刷新「当前连接」下拉；改通道参数时同步控件
            combo = getattr(self, '_active_channel_combo', None)
            if combo is None or combo.count() != len(self.channels):
                self._refresh_active_channel_combo()
            else:
                self._sync_adc_controls(self._active_channel_obj())
            self.update_tare_status_label()
            self.update_stats()
            self.update_chart()
            return

        if kind == EVENT_ERROR and ch is not None:
            message = data.get('message', '')
            log.error("%s 设备错误: %s", ch.name, message)
            fluent_message_box(self, "串口错误", f"{ch.name}: {message}")
            return

    def update_stats(self):
        """统计栏：每路有数据的通道各显示一行统计（点数/均值/极值/σ）。"""
        parts = []
        for ch in self.channels:
            # 增量统计：只累计新增点，不再每次重算全部历史数据
            stats = self.kernel.channel_stats(ch)
            if not stats.get('count'):
                continue
            u = self.current_unit
            parts.append(
                f"{ch.name}: 点数 {stats['count']} | "
                f"均={self.format_voltage(stats['mean'])}{u} | "
                f"最大={self.format_voltage(stats['max'])}{u} | "
                f"最小={self.format_voltage(stats['min'])}{u} | "
                f"σ={self.format_voltage(stats['std'])}{u}")
        if parts:
            self.stats_label.setText("统计: " + " ‖ ".join(parts))

    def update_chart(self):
        if not self.isVisible():
            return  # 页面隐藏时跳过重绘（定时器不停止，避免白耗 UI 线程）
        # 只画勾选显示的通道（图表卡顶部勾选行控制）；勾选不影响采集与统计
        active = [ch for ch in self.channels
                  if ch.voltage_data and ch.visible]
        if not active:
            # 有数据但全部取消勾选 → 清空图表；本来就没数据 → 保持原样
            if any(ch.voltage_data for ch in self.channels):
                self.chart.clear_chart()
            return
        c = self.chart
        c.begin()
        # 每路一条曲线：颜色 = 各通道行色块上选的颜色，图例 = 通道名
        # 单位换算交给 ChartPanel 的 numpy 整批乘法（scale），不再逐点循环
        scale = self.kernel.unit_factor()
        for ch in active:
            c.plot(ch.time_data, ch.voltage_data, color=ch.color, width=2,
                   label=f'{ch.name} ({self.current_unit})',
                   series_id=str(ch.id), scale=scale)
        c.set_labels('时间 (秒)', f'电压 ({self.current_unit})')
        c.set_title('电压传感器实时数据（多路对比）' if len(active) > 1
                    else '电压传感器实时数据')
        c.legend()
        # 横轴范围取各路首末点：time_data 单调递增，不必全量扫描
        x_lo = min(ch.time_data[0] for ch in active)
        x_hi = max(ch.time_data[-1] for ch in active)
        if x_hi > x_lo:
            c.set_xlim(x_lo, x_hi)
        c.end()




    def _apply_cleared_ui(self):
        """数据已清空：重置本模块的数据展示控件。"""
        # 内核 clear 不清采集状态；按钮跟随内核，避免显示与实际相反
        self._collecting = bool(getattr(self.kernel, 'collecting', False))
        self._refresh_collect_btn()
        self.data_text.clear()
        for ch in self.channels:
            live = self._live_rows.get(ch.id)
            if live:
                live['voltage_label'].setText(f"--.- {self.current_unit}")
                live['raw_label'].setText(f"{ch.name} ADC: ------")
                live['vadc_label'].setText(f"ADC端电压: --.- {self.current_unit}")
        self.stats_label.setText("统计信息: 暂无数据")
        self.chart.clear_chart()
        self.save_btn.setEnabled(False)







    # ---------------- 公共多通道层的模块差异钩子 ----------------
    def _channel_extra_params(self):
        return {'adc_params': self.kernel.adc_param_source(
            self._active_channel_obj())}

    def _live_row_spec(self, ch):
        unit = self.current_unit
        return {
            'big_key': 'voltage_label',
            'big_text': f"--.- {unit}",
            'secondary': [
                ('raw_label', f"{ch.name} ADC: ------"),
                ('vadc_label', "ADC端电压: --.- V"),
            ],
        }

    def _sync_active_channel_controls(self, ch):
        self._sync_adc_controls(ch)

    def _after_channels_built(self):
        self.update_tare_status_label()

    def _on_channel_connection_changed(self, ch, connected):
        self.tare_btn.setEnabled(self.kernel.connected_any())
        live = self._live_rows.get(ch.id)
        if not live:
            return
        unit = self.current_unit
        live['voltage_label'].setText(f"--.- {unit}")
        live['vadc_label'].setText(f"ADC端电压: --.- {unit}")
        if connected:
            live['raw_label'].setText(f"{ch.name}: 连接中...")
        else:
            live['raw_label'].setText(f"{ch.name} ADC: 已断开")

    def _on_connection_state_changed(self):
        self.tare_btn.setEnabled(self.kernel.connected_any())
