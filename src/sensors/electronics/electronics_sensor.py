# Copyright (c) 2026 wangzhidong2
# SPDX-License-Identifier: GPL-3.0-only

# === MODULE META ===
# key: electronics_sensor
# icon: E
# name: 电学综合
# category: physics
# class: ElectronicsSensorWidget
# kernel: _kernel_electronics:ElectronicsKernel
# ===================

# -*- coding: utf-8 -*-
"""电学综合模块 — 电压源与电流源各自独立连接/校准，派生 R、P、W、Q。

图表区下拉可切换：U-t、I-t、P-t、R-t、U-I（特性曲线）。
"""

import os
import importlib.util
from datetime import datetime
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout,
)
from qfluentwidgets import (
    ComboBox, BodyLabel, CaptionLabel, PushButton, PrimaryPushButton,
    FluentIcon as FIF, isDarkTheme,
)
# 数字框必须用 core_ui 的修复版（库原生 SpinBox 文字区宽 1px）
from core_ui import DoubleSpinBox

import sys as _sys, os as _os
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(
    _os.path.dirname(_os.path.abspath(__file__)))))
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
    card_style,
    FluentCard,
    apply_module_theme,
)

log = get_logger("electronics_sensor")

AI_SYSTEM_PROMPT = (
    "你是一位资深物理实验指导教师与电学测量专家，正在分析「电压 + 电流」电学综合实验数据。"
    "测量原理：电压路 ADC 原始值按采样方式换算——ESP32 内置 ADC 为 raw/(2^n-1)×3.3V，"
    "ADS1115 为 raw/32768×FSR(PGA)，HX711 为 raw/2^23×AVDD/Gain/2；再乘分压比、除放大倍数，"
    "可选扣除去皮零点。电流路用 ACS712 霍尔电流传感器：I=(ADC引脚电压×电流分压比-零电流电压)/灵敏度，"
    "灵敏度按量程为 185mV/A(5A)、100mV/A(20A)、66mV/A(30A)。两路样本按时间戳容差配对后派生："
    "等效电阻 R=U/I（电流近零时无意义）、电功率 P=U·I、累计电能 W=∫P dt（焦耳/瓦时）、"
    "累计电荷 Q=∫I dt（库仑/毫安时，采用梯形积分，断档超过阈值不计入）。"
    "常见误差来源：ACS712 零点温漂与未做零点校准、电流分压比填错、分压电阻精度与温漂、"
    "ADC 量化噪声与工频干扰、两路采样不同步导致 R/P 的点间抖动、显示单位换算错误。"
    "分析要求：①先用 R 的稳定性判断负载性质（纯电阻 R 平稳、电机/灯丝随温度漂移）；"
    "②用 U-I 曲线的线性度（R²）评估欧姆定律符合程度，斜率倒数即电阻；"
    "③电能与电荷是积分量，注意说明积分区间与断档处理；④区分真实物理变化与配对不同步/噪声；"
    "⑤给出零点校准、增大采样同步性、软件滤波、检查分压比与量程等具体改进建议。"
)


# 图表下拉：内部键 → 显示名
CHART_MODES = (
    ('ut', 'U-t 电压曲线'),
    ('it', 'I-t 电流曲线'),
    ('pt', 'P-t 功率曲线'),
    ('rt', 'R-t 电阻曲线'),
    ('ui', 'U-I 特性曲线'),
)


class ElectronicsSensorWidget(ChannelPanelMixin, QWidget):
    """电学综合界面：电压源 / 电流源两路，各自连接与校准。"""

    def __init__(self, kernel=None):
        super().__init__()
        # 内核由加载器注入；直接实例化时用同目录内核文件兜底
        self.kernel = kernel or self._create_default_kernel()
        self.channels = self.kernel.channels
        self._collecting = False
        self._rows = {}
        self._syncing = False          # 控件回填时屏蔽写回信号
        self._chart_mode = 'ut'

        self.init_ui()
        self._build_channels_from_kernel()
        self._sync_param_cards()

    @staticmethod
    def _create_default_kernel():
        """不经过 main.py 加载器时，直接加载同目录内核文件。"""
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            '_kernel_electronics.py')
        spec = importlib.util.spec_from_file_location(
            '_sensor_kernel_electronics', path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.ElectronicsKernel()

    # ------------------------------------------------------------------
    # 页面骨架
    # ------------------------------------------------------------------
    def init_ui(self):
        """双栏：左栏设置/数据，右栏图表（单子图，下拉切换曲线）。"""
        self._build_two_column_page("电学综合", n_plots=1, chart_title="图表")

    def _build_chart_side(self, chart_title):
        """在图表栏标题下方插入「图表类型」下拉。"""
        side = super()._build_chart_side(chart_title)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(BodyLabel("图表:"))
        self.chart_mode_combo = ComboBox()
        self.chart_mode_combo.addItems([label for _k, label in CHART_MODES])
        self.chart_mode_combo.setCurrentIndex(
            [k for k, _l in CHART_MODES].index(self._chart_mode))
        self.chart_mode_combo.setMaximumWidth(190)
        self.chart_mode_combo.setToolTip(
            "切换图表内容：\n"
            "U-t / I-t / P-t / R-t 为时间曲线；\n"
            "U-I 为特性曲线（横轴电流、纵轴电压，斜率即电阻）")
        self.chart_mode_combo.currentIndexChanged.connect(
            self._on_chart_mode_changed)
        row.addWidget(self.chart_mode_combo)
        row.addStretch()
        layout = side.layout()
        if layout is not None:
            layout.insertLayout(1, row)   # 0 是标题行，插在它下面
        return side

    def _on_chart_mode_changed(self, index):
        if 0 <= index < len(CHART_MODES):
            self._chart_mode = CHART_MODES[index][0]
            self.update_chart()

    def _build_settings_cards(self, layout):
        """左栏「设置」页：连接控制 + 电压源参数 + 电流源参数。"""
        self._build_conn_card(
            layout,
            "电学综合固定两路：\n"
            "「电压源」与「电流源」各选自己的串口/模拟器，分别连接、分别校准；\n"
            "两路按时间戳配对后计算电阻、功率、电能与电荷")
        layout.addWidget(self._build_voltage_card())
        layout.addWidget(self._build_current_card())

    # ------------------------------------------------------------------
    # 参数卡（电压源 / 电流源）
    # ------------------------------------------------------------------
    @staticmethod
    def _new_card(title):
        content = QWidget()
        content.setObjectName("card")
        content.setStyleSheet(card_style())
        lay = QVBoxLayout(content)
        lay.setContentsMargins(20, 4, 20, 16)
        lay.setSpacing(10)
        card = FluentCard(title, content, expanded=True, icon=FIF.SETTING)
        return card, lay

    @staticmethod
    def _row(lay, text, widget, stretch=1):
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(BodyLabel(text))
        row.addWidget(widget, stretch)
        lay.addLayout(row)
        return row

    def _build_voltage_card(self):
        """电压源参数：采样方式、分压比、放大倍数、PGA/HX711、去皮。"""
        card, lay = self._new_card("电压源参数")

        self.v_source_combo = ComboBox()
        self.v_source_combo.addItems(
            list(self.kernel.V_SOURCE_OPTIONS.values()))
        self.v_source_combo.currentIndexChanged.connect(
            lambda i: self._write_role('voltage', 'v_source',
                                       list(self.kernel.V_SOURCE_OPTIONS)[i]))
        self._row(lay, "采样方式:", self.v_source_combo)
        lay.addWidget(CaptionLabel("必须与电压固件实际使用的采集方案一致"))

        self.divider_spin = DoubleSpinBox()
        self.divider_spin.setRange(0.001, 1000.0)
        self.divider_spin.setDecimals(3)
        self.divider_spin.setSingleStep(0.01)
        self.divider_spin.setSuffix(" ×")
        self.divider_spin.setToolTip("(R1+R2)/R2：实际电压 = ADC 端电压 × 分压比")
        self.divider_spin.valueChanged.connect(
            lambda v: self._write_role('voltage', 'divider_ratio', v))
        self._row(lay, "分压比:", self.divider_spin)

        self.amp_spin = DoubleSpinBox()
        self.amp_spin.setRange(0.001, 1000.0)
        self.amp_spin.setDecimals(3)
        self.amp_spin.setSingleStep(0.01)
        self.amp_spin.setSuffix(" ×")
        self.amp_spin.setToolTip("有放大电路时填写，实际电压再除以倍数")
        self.amp_spin.valueChanged.connect(
            lambda v: self._write_role('voltage', 'amp_ratio', v))
        self._row(lay, "放大倍数:", self.amp_spin)

        self.pga_combo = ComboBox()
        self.pga_combo.addItems(list(self.kernel.ADS1115_PGA_RANGES))
        self.pga_combo.currentIndexChanged.connect(
            lambda i: self._write_role('voltage', 'ads1115_pga',
                                       list(self.kernel.ADS1115_PGA_RANGES)[i]))
        self._row(lay, "ADS1115 PGA:", self.pga_combo)

        self.vbits_combo = ComboBox()
        bits = sorted(self.kernel.ADC_BITS_OPTIONS)
        self.vbits_combo.addItems([f"{b} 位" for b in bits])
        self.vbits_combo.currentIndexChanged.connect(
            lambda i: self._write_role('voltage', 'v_adc_bits', bits[i]))
        self._row(lay, "内置 ADC 位数:", self.vbits_combo)

        self.hx711_avdd_spin = DoubleSpinBox()
        self.hx711_avdd_spin.setRange(0.1, 30.0)
        self.hx711_avdd_spin.setDecimals(2)
        self.hx711_avdd_spin.setSingleStep(0.1)
        self.hx711_avdd_spin.setSuffix(" V")
        self.hx711_avdd_spin.valueChanged.connect(
            lambda v: self._write_role('voltage', 'hx711_avdd', v))
        self._row(lay, "HX711 AVDD:", self.hx711_avdd_spin)

        self.hx711_ch_combo = ComboBox()
        self.hx711_ch_combo.addItems(["B (增益 32)", "A (增益 128)"])
        self.hx711_ch_combo.currentIndexChanged.connect(
            lambda i: self._write_role('voltage', 'hx711_channel',
                                       'B' if i == 0 else 'A'))
        self._row(lay, "HX711 通道:", self.hx711_ch_combo)

        self.v_range_label = CaptionLabel("量程: —")
        lay.addWidget(self.v_range_label)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.tare_btn = PushButton("电压去皮")
        self.tare_btn.setToolTip("取最近 10 个样本的电压均值作为零点")
        self.tare_btn.clicked.connect(self.tare_voltage)
        btn_row.addWidget(self.tare_btn)
        self.tare_clear_btn = PushButton("取消去皮")
        self.tare_clear_btn.clicked.connect(self.clear_tare)
        btn_row.addWidget(self.tare_clear_btn)
        btn_row.addStretch()
        lay.addLayout(btn_row)

        self.v_status_label = CaptionLabel("去皮: 关闭")
        self.v_status_label.setWordWrap(True)
        lay.addWidget(self.v_status_label)
        return card

    def _build_current_card(self):
        """电流源参数：ACS712 量程、VCC、零电流电压、分压比、位数、零点校准。"""
        card, lay = self._new_card("电流源参数")

        self.acs_combo = ComboBox()
        self._acs_keys = list(self.kernel.ACS712_RANGES)
        self.acs_combo.addItems([self.kernel.ACS712_RANGES[k]['desc']
                                 for k in self._acs_keys])
        self.acs_combo.currentIndexChanged.connect(
            lambda i: self._write_role('current', 'acs_range',
                                       self._acs_keys[i]))
        self._row(lay, "ACS712 量程:", self.acs_combo)

        self.vcc_spin = DoubleSpinBox()
        self.vcc_spin.setRange(0.1, 30.0)
        self.vcc_spin.setDecimals(2)
        self.vcc_spin.setSingleStep(0.1)
        self.vcc_spin.setSuffix(" V")
        self.vcc_spin.valueChanged.connect(
            lambda v: self._write_role('current', 'vcc', v))
        self._row(lay, "供电 VCC:", self.vcc_spin)

        self.vq_spin = DoubleSpinBox()
        self.vq_spin.setRange(0.0, 30.0)
        self.vq_spin.setDecimals(4)
        self.vq_spin.setSingleStep(0.001)
        self.vq_spin.setSuffix(" V")
        self.vq_spin.setToolTip("零电流时 ACS712 的输出电压；点「零点校准」自动写入")
        self.vq_spin.valueChanged.connect(
            lambda v: self._write_role('current', 'v_quiescent', v))
        self._row(lay, "零电流电压:", self.vq_spin)

        self.idiv_spin = DoubleSpinBox()
        self.idiv_spin.setRange(0.001, 1000.0)
        self.idiv_spin.setDecimals(3)
        self.idiv_spin.setSingleStep(0.01)
        self.idiv_spin.setSuffix(" ×")
        self.idiv_spin.setToolTip("ACS712 输出到 ADC 之间的分压还原比")
        self.idiv_spin.valueChanged.connect(
            lambda v: self._write_role('current', 'i_divider_ratio', v))
        self._row(lay, "电流分压比:", self.idiv_spin)

        self.ibits_combo = ComboBox()
        ibits = sorted(self.kernel.ADC_BITS_OPTIONS)
        self.ibits_combo.addItems([f"{b} 位" for b in ibits])
        self.ibits_combo.currentIndexChanged.connect(
            lambda i: self._write_role('current', 'i_adc_bits', ibits[i]))
        self._row(lay, "电流 ADC 位数:", self.ibits_combo)

        self.i_range_label = CaptionLabel("可测电流: —")
        self.i_range_label.setWordWrap(True)
        lay.addWidget(self.i_range_label)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.zero_btn = PushButton("零点校准")
        self.zero_btn.setToolTip("回路断开（零电流）时点击：取最近 10 个样本的\n"
                                 "ACS712 输出电压均值作为零电流电压")
        self.zero_btn.clicked.connect(self.zero_cal_current)
        btn_row.addWidget(self.zero_btn)
        self.zero_clear_btn = PushButton("取消零点")
        self.zero_clear_btn.clicked.connect(self.cancel_zero_cal_current)
        btn_row.addWidget(self.zero_clear_btn)
        btn_row.addStretch()
        lay.addLayout(btn_row)

        self.i_status_label = CaptionLabel("零点: VCC/2")
        self.i_status_label.setWordWrap(True)
        lay.addWidget(self.i_status_label)
        return card

    # ------------------------------------------------------------------
    # 参数写入 / 回填
    # ------------------------------------------------------------------
    def _role_channel(self, role):
        return self.kernel.channel_by_role(role)

    def _write_role(self, role, key, value):
        """把控件值写回内核（内核负责校验、重算与广播）。"""
        if self._syncing:
            return
        ch = self._role_channel(role)
        if ch is None:
            return
        res = self.kernel.set_parameter(key, value, ch.id)
        if not res.get('ok'):
            fluent_message_box(self, "参数未生效",
                               res.get('message', '未知错误'))
        self._sync_param_cards()
        self.update_stats()
        self.update_chart()

    def _sync_param_cards(self):
        """按内核当前值回填两张参数卡（屏蔽写回信号，避免循环触发）。"""
        self._syncing = True
        try:
            vch = self._role_channel('voltage')
            if vch is not None:
                keys = list(self.kernel.V_SOURCE_OPTIONS)
                if vch.v_source in keys:
                    self.v_source_combo.setCurrentIndex(keys.index(vch.v_source))
                self.divider_spin.setValue(vch.divider_ratio)
                self.amp_spin.setValue(vch.amp_ratio)
                if vch.ads1115_pga in self.kernel.ADS1115_PGA_RANGES:
                    self.pga_combo.setCurrentIndex(
                        list(self.kernel.ADS1115_PGA_RANGES).index(
                            vch.ads1115_pga))
                vbits = sorted(self.kernel.ADC_BITS_OPTIONS)
                if vch.v_adc_bits in vbits:
                    self.vbits_combo.setCurrentIndex(vbits.index(vch.v_adc_bits))
                self.hx711_avdd_spin.setValue(vch.hx711_avdd)
                self.hx711_ch_combo.setCurrentIndex(
                    0 if vch.hx711_channel == 'B' else 1)
                self.v_status_label.setText(
                    f"去皮: {'开' if vch.v_tare_active else '关'}"
                    f"（零点 {vch.v_tare_offset:.6g}V）")

            ich = self._role_channel('current')
            if ich is not None:
                if ich.acs_range in self._acs_keys:
                    self.acs_combo.setCurrentIndex(
                        self._acs_keys.index(ich.acs_range))
                self.vcc_spin.setValue(ich.vcc)
                self.vq_spin.setValue(ich.v_quiescent)
                self.idiv_spin.setValue(ich.i_divider_ratio)
                ibits = sorted(self.kernel.ADC_BITS_OPTIONS)
                if ich.i_adc_bits in ibits:
                    self.ibits_combo.setCurrentIndex(ibits.index(ich.i_adc_bits))
                self.i_status_label.setText(
                    f"零点: {ich.v_quiescent:.6g}V"
                    f"（{'已校准' if ich.i_zero_cal_active else 'VCC/2'}）")
        finally:
            self._syncing = False
        self._update_range_labels()
        self._refresh_calib_buttons()

    def _update_range_labels(self):
        """量程 / 分辨率 / 可测电流范围提示。"""
        vch = self._role_channel('voltage')
        if vch is not None:
            fs, counts = self.kernel.voltage_full_scale(vch)
            actual = fs * vch.divider_ratio / vch.amp_ratio
            res = actual / counts if counts else 0.0
            self.v_range_label.setText(
                f"量程: ±{actual:.4g}V（ADC端 ±{fs:.4g}V，"
                f"分辨率≈{res:.3g}V/计数）")
        ich = self._role_channel('current')
        if ich is not None:
            lo, hi, _max_adc = self.kernel.current_measurable_range(ich)
            sens = self.kernel.sensitivity_of(ich)
            self.i_range_label.setText(
                f"可测电流: {lo:.3g}A ~ {hi:.3g}A"
                f"（灵敏度 {sens * 1000:.0f}mV/A）")

    def _refresh_calib_buttons(self):
        vch = self._role_channel('voltage')
        ich = self._role_channel('current')
        self.tare_btn.setEnabled(bool(vch and vch.connected))
        self.tare_clear_btn.setEnabled(bool(vch and vch.v_tare_active))
        self.zero_btn.setEnabled(bool(ich and ich.connected))
        self.zero_clear_btn.setEnabled(
            bool(ich and ich.i_zero_cal_active))

    # ---- 校准按钮 ----
    def _run_command(self, action, cid=None):
        params = {} if cid is None else {'channel_id': cid}
        res = self.kernel.sensor_command(action, params) or {}
        if not res.get('ok'):
            fluent_message_box(self, "操作未完成",
                               res.get('message', '未知错误'))
        else:
            log.info("%s: %s", action, res.get('message', ''))
        self._sync_param_cards()
        self.update_stats()
        self.update_chart()
        return res

    def tare_voltage(self):
        vch = self._role_channel('voltage')
        self._run_command('tare', vch.id if vch else None)

    def clear_tare(self):
        vch = self._role_channel('voltage')
        self._run_command('clear_tare', vch.id if vch else None)

    def zero_cal_current(self):
        ich = self._role_channel('current')
        self._run_command('zero_cal', ich.id if ich else None)

    def cancel_zero_cal_current(self):
        ich = self._role_channel('current')
        self._run_command('cancel_zero_cal', ich.id if ich else None)

    def reset_energy(self):
        self._run_command('reset_energy')

    # ------------------------------------------------------------------
    # 固定两路：禁止增删
    # ------------------------------------------------------------------
    def add_channel(self):
        fluent_message_box(self, "提示",
                           "电学综合固定为「电压源 + 电流源」两路，不支持新增连接")

    def _delete_channel(self, ch):
        fluent_message_box(self, "提示",
                           "电压源/电流源两路固定存在，不能删除")

    # ------------------------------------------------------------------
    # 实时行 / 派生量汇总
    # ------------------------------------------------------------------
    def _live_row_spec(self, ch):
        if ch.role == 'voltage':
            return {
                'big_key': 'value_label',
                'big_text': '--.- V',
                'secondary': [
                    ('raw_label', f"{ch.name} ADC: ------"),
                ],
            }
        return {
            'big_key': 'value_label',
            'big_text': '--.- A',
            'secondary': [
                ('raw_label', f"{ch.name} ADC: ------"),
            ],
        }

    def _live_extra_rows(self):
        """实时数据卡里的派生量汇总（电阻 / 功率 / 电能 / 电荷）。"""
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 6, 0, 0)
        lay.setSpacing(4)
        self.derived_label = BodyLabel("等效电阻: —    电功率: —")
        self.energy_label = CaptionLabel("累计电能: —    累计电荷: —")
        lay.addWidget(self.derived_label)
        lay.addWidget(self.energy_label)
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.energy_reset_btn = PushButton("电能/电荷归零")
        self.energy_reset_btn.setToolTip("保留曲线，从当前点重新开始累计")
        self.energy_reset_btn.clicked.connect(self.reset_energy)
        btn_row.addWidget(self.energy_reset_btn)
        btn_row.addStretch()
        lay.addLayout(btn_row)
        return (box,)

    # ------------------------------------------------------------------
    # 格式化
    # ------------------------------------------------------------------
    @staticmethod
    def _fmt(value, unit, nd=4):
        if value is None:
            return '—'
        if value == 0:
            value = 0.0          # 避免显示成 -0
        return f"{value:.{nd}g}{unit}"

    @staticmethod
    def _fmt_current(i):
        """电流按数量级自动选 A / mA。"""
        if i is None:
            return '—'
        if i == 0:
            i = 0.0
        if abs(i) < 1.0:
            return f"{i * 1000:.2f}mA"
        return f"{i:.4f}A"

    def _update_derived_labels(self):
        lv = self.kernel.latest_values()
        self.derived_label.setText(
            f"等效电阻: {self._fmt(lv['r'], 'Ω')}"
            f"    电功率: {self._fmt(lv['p'], 'W')}")
        self.energy_label.setText(
            f"累计电能: {lv['wh']:.6g}Wh（{lv['w_j']:.6g}J）"
            f"    累计电荷: {lv['mah']:.6g}mAh（{lv['q_c']:.6g}C）")

    def _update_live_row(self, ch, data):
        live = self._live_rows.get(ch.id)
        if not live:
            return
        raw = data.get('raw')
        value = data.get('value')
        if raw is not None:
            live['raw_label'].setText(f"{ch.name} ADC: {int(raw)}")
        if value is None:
            return
        if ch.role == 'voltage':
            live['value_label'].setText(f"{value:.4f} V")
        else:
            live['value_label'].setText(self._fmt_current(value))

    # ------------------------------------------------------------------
    # 内核事件 → UI（QTimer 在 GUI 线程消费）
    # ------------------------------------------------------------------
    def _handle_kernel_event(self, event):
        kind = event.kind
        cid = event.channel_id
        data = event.data or {}
        ch = self.kernel.get_channel(cid) if cid is not None else None

        if kind == EVENT_SAMPLE_PREVIEW and ch is not None:
            self._update_live_row(ch, data)
            self._update_derived_labels()
            return

        if kind == EVENT_SAMPLE_RECORDED and ch is not None:
            self._update_live_row(ch, data)
            self._update_derived_labels()
            self._append_record(ch, data)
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
                    live['raw_label'].setText(
                        f"{ch.name}: {data.get('message') or '连接中...'}")
                else:
                    live['raw_label'].setText(f"{ch.name}: 已断开")
                    live['value_label'].setText('--.-')
            self._set_collect_enabled(self.kernel.connected_any())
            self._refresh_calib_buttons()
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
            self._sync_param_cards()
            if data.get('cleared'):
                self._apply_cleared_ui()
            self.update_stats()
            self.update_chart()
            return

        if kind == EVENT_ERROR and ch is not None:
            message = data.get('message', '')
            log.error("%s 设备错误: %s", ch.name, message)
            fluent_message_box(self, "串口错误", f"{ch.name}: {message}")
            return

    def _append_record(self, ch, data):
        """数据记录：一行同时给出本路读数与当前派生量。"""
        value = data.get('value')
        if value is None:
            return
        lv = self.kernel.latest_values()
        time_str = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        if ch.role == 'voltage':
            head = (f"{time_str} | {ch.name} | ADC: {int(data.get('raw', 0))} "
                    f"| U: {value:.4f} V")
        else:
            head = (f"{time_str} | {ch.name} | ADC: {int(data.get('raw', 0))} "
                    f"| I: {self._fmt_current(value)}")
        self.data_text.append(
            f"{head} ‖ R: {self._fmt(lv['r'], 'Ω')}"
            f" P: {self._fmt(lv['p'], 'W')}"
            f" W: {lv['wh']:.4g}Wh Q: {lv['mah']:.4g}mAh")
        self.data_text.verticalScrollBar().setValue(
            self.data_text.verticalScrollBar().maximum())

    def _apply_cleared_ui(self):
        """数据已清空：重置本模块的数据展示控件。"""
        # 内核 clear 不清采集状态；按钮跟随内核，避免显示与实际相反
        self._collecting = bool(getattr(self.kernel, 'collecting', False))
        self._refresh_collect_btn()
        self.data_text.clear()
        self.stats_label.setText("统计信息: 暂无数据")
        self.derived_label.setText("等效电阻: —    电功率: —")
        self.energy_label.setText("累计电能: —    累计电荷: —")
        for ch in self.channels:
            live = self._live_rows.get(ch.id)
            if live:
                live['value_label'].setText(
                    '--.- V' if ch.role == 'voltage' else '--.- A')
                live['raw_label'].setText(f"{ch.name} ADC: ------")
        self.chart.clear_chart()
        self._chart_had_data = False
        self.save_btn.setEnabled(False)

    def _apply_started_ui(self):
        self._collecting = True
        self._refresh_collect_btn()
        self.save_btn.setEnabled(False)
        self._switch_mode('live')
        log.info("开始采集（电压源%dms / 电流源%dms）",
                 self._role_channel('voltage').sample_interval_ms
                 if self._role_channel('voltage') else 0,
                 self._role_channel('current').sample_interval_ms
                 if self._role_channel('current') else 0)

    def _apply_stopped_ui(self):
        self._collecting = False
        self._refresh_collect_btn()
        self.save_btn.setEnabled(self.kernel.latest_values()['points_n'] > 0)
        log.info("停止采集，共 %d 组配对数据",
                 self.kernel.latest_values()['points_n'])

    # ------------------------------------------------------------------
    # 统计 / 图表
    # ------------------------------------------------------------------
    def update_stats(self):
        parts = []
        for ch in self.channels:
            stats = self.kernel.channel_stats(ch)
            if not stats.get('count'):
                continue
            if ch.role == 'voltage':
                unit, fmt = 'V', (lambda v: f"{v:.4f}")
            else:
                unit = 'A'
                fmt = lambda v: f"{v:.5f}"
            parts.append(
                f"{ch.name}: 点数 {stats['count']} | "
                f"均={fmt(stats['mean'])}{unit} | "
                f"最大={fmt(stats['max'])}{unit} | "
                f"最小={fmt(stats['min'])}{unit} | "
                f"σ={fmt(stats['std'])}{unit}")
        lv = self.kernel.latest_values()
        if parts:
            self.stats_label.setText("统计: " + " ‖ ".join(parts))

    def update_chart(self):
        if not self.isVisible():
            return                      # 页面隐藏时跳过重绘
        k = self.kernel
        vch = self._role_channel('voltage')
        ich = self._role_channel('current')
        c_v = vch.color if vch else '#0078d4'
        c_i = ich.color if ich else '#e74c3c'

        mode = self._chart_mode
        c = self.chart

        if mode == 'ui':
            xs, ys = k.d_i, k.d_u
            has = len(xs) >= 2
        elif mode == 'rt':
            pairs = [(k.d_t[i], k.d_r[i]) for i in range(len(k.d_t))
                     if k.d_r[i] is not None]
            has = len(pairs) >= 2
            if has:
                xs = [p[0] for p in pairs]
                ys = [p[1] for p in pairs]
        elif mode == 'pt':
            xs, ys = k.d_t, k.d_p
            has = len(xs) >= 2
        elif mode == 'it':
            xs, ys = k.d_t, k.d_i
            has = len(xs) >= 2
        else:                            # 'ut'
            xs, ys = k.d_t, k.d_u
            has = len(xs) >= 2

        if not has:
            if getattr(self, '_chart_had_data', False):
                self.chart.clear_chart()
                self._chart_had_data = False
            return
        self._chart_had_data = True

        title, color, label, xl, yl = {
            'ut': ('U-t 电压曲线', c_v, '电压 U', '时间 (秒)', '电压 (V)'),
            'it': ('I-t 电流曲线', c_i, '电流 I', '时间 (秒)', '电流 (A)'),
            'pt': ('P-t 功率曲线', '#8e44ad', '功率 P', '时间 (秒)', '功率 (W)'),
            'rt': ('R-t 电阻曲线', '#f39c12', '等效电阻 R', '时间 (秒)', '电阻 (Ω)'),
            'ui': ('U-I 特性曲线（斜率即电阻）', c_v, 'U-I', '电流 (A)', '电压 (V)'),
        }[mode]

        c.begin()
        c.plot(xs, ys, color=color, width=2, label=label, series_id=mode)
        c.set_labels(xl, yl)
        c.set_title(title)
        c.legend()
        lo, hi = min(xs), max(xs)
        if hi > lo:
            c.set_xlim(lo, hi)
        c.end()

    # ------------------------------------------------------------------
    # 主题
    # ------------------------------------------------------------------
    def apply_theme(self, theme):
        apply_module_theme(self, theme)
        self.chart.apply_chart_theme(isDarkTheme())

    # ------------------------------------------------------------------
    # 公共多通道层的模块差异钩子
    # ------------------------------------------------------------------
    def _channel_extra_params(self):
        return {}

    def _sync_active_channel_controls(self, ch):
        self._sync_param_cards()

    def _after_channels_built(self):
        # 通道卡重建后同步参数卡与校准按钮可用性
        self._sync_param_cards()

    def _on_channel_connection_changed(self, ch, connected):
        self._refresh_calib_buttons()
        live = self._live_rows.get(ch.id)
        if not live:
            return
        if connected:
            live['raw_label'].setText(f"{ch.name}: 连接中...")
        else:
            live['raw_label'].setText(f"{ch.name}: 已断开")
            live['value_label'].setText('--.-')

    def _on_connection_state_changed(self):
        self._refresh_calib_buttons()