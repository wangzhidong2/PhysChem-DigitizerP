# Copyright (c) 2026 wangzhidong2
# SPDX-License-Identifier: GPL-3.0-only

# === MODULE META ===
# key: temperature_sensor
# icon: T
# icon_file: icon.svg
# name: 温度传感器
# category: physics
# class: TemperatureSensorWidget
# kernel: _kernel_temperature:TemperatureKernel
# ===================

# -*- coding: utf-8 -*-
"""DS18B20 温度传感器模块 — 单总线数字温度测量。

多路连接：每路独立选择串口/模拟器、独立温度偏移（单点校准）、独立采样
频率，多路温度以主机统一时间戳叠加画在同一张图上（架构与超声波/电压
模块一致，见 docs/multi-channel-design.md；DS18B20 为单探头固件，
多路 = 多个 ESP32）。
"""

import os
import importlib.util
from datetime import datetime
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QScrollArea,
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from qfluentwidgets import (
    PushButton, ComboBox, TitleLabel,
    BodyLabel, CaptionLabel, FluentIcon as FIF,
)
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
    ChannelPanelMixin,
    sync_kernel_channels,
    fluent_message_box,
    card_style,
    FluentCard,
    DoubleSpinBox,
    scroll_area_style,
    page_bg_style,
)

log = get_logger("temperature_sensor")

# AI 分析实验：模块专属系统提示词（进入 AI 分析时随实验信息与数据发送给模型，
# 由 core.build_ai_system_prompt 组装进 system 消息）
AI_SYSTEM_PROMPT = (
    "你是一位资深物理/化学实验指导教师与温度测量专家，正在协助分析 DS18B20 "
    "单总线数字温度传感器的实验数据。"
    "测量原理：DS18B20 内部集成温度敏感元件与可配置 9~12 位温度转换分辨率，"
    "直接输出数字温度值，量程 -55~+125℃，-10~+85℃ 范围内出厂精度 ±0.5℃，"
    "12 位分辨率 0.0625℃；"
    "单总线（1-Wire）通信，数据线需 4.7kΩ 上拉到 3.3V，12 位一次转换最长约 750ms。"
    "模块按「显示值 = 传感器读数 + 温度偏移」做单点校准（常用冰水混合物 0℃ 标定），"
    "多路连接时各路偏移互相独立。"
    "数据特征：恒温环境下读数波动通常小于 0.1℃；温度阶跃后按指数规律趋近新平衡"
    "（热时间常数取决于探头与介质）；探头未接好时可能读到 85℃（上电默认值）或"
    "-127℃（断线）。"
    "常见误差来源：自热效应、探头热接触不良、介质搅拌不足、导线过长与上拉电阻"
    "缺失、寄生供电导致转换失败、未等热平衡就记录、单点偏移无法修正斜率误差。"
    "分析要求：①评估稳定性（噪声、漂移、跳变）；②结合实验场景判断热平衡时间常数"
    "与测量滞后；③对升温/降温/恒温阶段做趋势或指数拟合；④给出探头安装、搅拌、"
    "采样间隔与校准（冰水/沸水两点）等改进建议。"
)


class TemperatureSensorWidget(ChannelPanelMixin, QWidget):
    """DS18B20 温度传感器模块界面（多路连接）"""

    def __init__(self, kernel=None):
        super().__init__()
        # 内核由加载器注入；直接实例化时用同目录 _kernel_temperature.py 兜底
        self.kernel = kernel or self._create_default_kernel()
        self.channels = self.kernel.channels
        self._collecting = False
        self._rows = {}              # channel.id -> 行控件引用 dict
        self.sample_interval_ms = self.kernel.sample_interval_ms

        self.init_ui()
        self._build_channels_from_kernel()

    @staticmethod
    def _create_default_kernel():
        """不经过 main.py 加载器时，直接加载同目录内核文件。"""
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            '_kernel_temperature.py')
        spec = importlib.util.spec_from_file_location(
            '_sensor_kernel_temperature', path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.TemperatureKernel()

    # ------------------------------------------------------------------
    # 配置（委托内核）
    # ------------------------------------------------------------------

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet(scroll_area_style())

        content = QWidget()
        content.setStyleSheet(page_bg_style())
        layout = QVBoxLayout(content)
        layout.setContentsMargins(24, 20, 24, 24)
        layout.setSpacing(16)

        # 页面标题：用 TitleLabel 自动适配主题
        title = TitleLabel("温度传感器")
        layout.addWidget(title)

        # ========== 卡片1：连接控制（可折叠，多路子卡布局） ==========
        self._build_conn_card(
            layout,
            "增加一路 DS18B20 连接：\n"
            "每路可单独选择「有线串口 / 模拟器」，单独连接/断开，\n"
            "单独换曲线颜色与温度偏移；多路数据叠加画在同一张图上\n"
            "（DS18B20 为单探头固件，多路 = 多个 ESP32）")

        # ========== 卡片2：温度偏移（单点校准，按连接独立） ==========
        card_cal_content = QWidget()
        card_cal_content.setObjectName("card")
        card_cal_content.setStyleSheet(card_style())
        cal_card_layout = QVBoxLayout(card_cal_content)
        cal_card_layout.setContentsMargins(20, 4, 20, 16)
        cal_card_layout.setSpacing(12)

        self.cal_status_label = BodyLabel("当前偏移: --")
        cal_card_layout.addWidget(self.cal_status_label)

        offset_row = QHBoxLayout()
        offset_row.setSpacing(8)
        offset_row.addWidget(BodyLabel("温度偏移:"))
        self.offset_spin = DoubleSpinBox()
        self.offset_spin.setRange(-10.0, 10.0)
        self.offset_spin.setDecimals(2)
        self.offset_spin.setSingleStep(0.1)
        self.offset_spin.setSuffix(" ℃")
        self.offset_spin.setMinimumWidth(150)
        self.offset_spin.setToolTip(
            "显示值 = 传感器读数 + 温度偏移。\n"
            "冰水单点校准：把探头放入冰水混合物（0℃），待读数稳定后，\n"
            "把偏移设为「0 − 当前读数」即可。\n"
            "每路连接的偏移独立。")
        offset_row.addWidget(self.offset_spin)

        self.apply_offset_btn = PushButton("应用偏移")
        self.apply_offset_btn.setFixedHeight(32)
        self.apply_offset_btn.clicked.connect(self.apply_offset)
        offset_row.addWidget(self.apply_offset_btn)
        offset_row.addStretch()
        cal_card_layout.addLayout(offset_row)

        self.cal_hint = CaptionLabel(
            "冰水混合物 0℃ 单点校准：偏移 = 0 − 当前读数；已采集曲线会同步平移")
        cal_card_layout.addWidget(self.cal_hint)

        card_cal = FluentCard("温度偏移校准", card_cal_content,
                              expanded=True, icon=FIF.EDIT)
        self.card_cal = card_cal
        # header 右侧：「当前连接」下拉——偏移按路独立，切换后显示所选路
        self._active_channel_combo = ComboBox()
        self._active_channel_combo.setMinimumWidth(110)
        self._active_channel_combo.setToolTip(
            "温度偏移按连接独立设置：\n切换后显示所选路的偏移，应用也作用于所选路")
        self._active_channel_combo.currentIndexChanged.connect(
            self._on_active_channel_changed)
        card_cal.add_header_widget(self._active_channel_combo)

        # ========== 卡片3：实时数据（可折叠，每路一行同屏） ==========
        self._build_data_card(stats_text="统计信息: 暂无数据")

        # 隐藏摘要标签：**不加入可见布局**——多路时单一汇总位会被各路
        # 数据轮流抢占，可见区只保留每路一行的实时明细。
        # 它的唯一职责是全屏浮动面板折叠态摘要（FloatingDataPanel 依赖
        # .text() 读文本，不 reparent 不要求可见），内容 = 最新活动一路。
        self.current_temp_label = BodyLabel("温度: --.-- ℃")
        self.current_temp_label.setFont(QFont("Cascadia Code", 14, QFont.Weight.Bold))
        self.current_temp_label.setStyleSheet("color: #0078d4;")
        self.current_temp_label.setParent(self)
        self.current_temp_label.hide()

        # 温度偏移 + 实时数据 并排同一行
        cards_row = QHBoxLayout()
        cards_row.setSpacing(16)
        cards_row.addWidget(card_cal, stretch=1, alignment=Qt.AlignmentFlag.AlignTop)
        cards_row.addWidget(self.card_data, stretch=1, alignment=Qt.AlignmentFlag.AlignTop)
        layout.addLayout(cards_row)

        # ========== 卡片4：温度-时间曲线（可全屏） ==========
        self._build_chart_card(layout, "温度-时间曲线", self.current_temp_label)

        # ========== 卡片5：操作按钮（可折叠） ==========
        self._build_action_card(layout)
        self._finish_page(layout, scroll, content, main_layout)

    # ============================================================
    # 多路连接管理：通道的增删 / 行控件 / 单路连接控制
    # ============================================================

    def _refresh_summary_text(self):
        """隐藏摘要标签取「最近一路有数据的通道」最新值（供全屏折叠摘要）。"""
        for ch in reversed(self.channels):
            if ch.temp_data:
                self.current_temp_label.setText(
                    f"{ch.name}: {ch.temp_data[-1]:.2f}℃")
                return
        self.current_temp_label.setText("温度: --.-- ℃")

    def _refresh_live_values(self):
        """按各通道最新数据刷新实时行（偏移/零点校准后立即生效，不等下一帧）。"""
        for ch in self.channels:
            live = self._live_rows.get(ch.id)
            if not live or not ch.temp_data:
                continue
            live['temp_label'].setText(f"{ch.temp_data[-1]:.2f} ℃")
            sensor = (ch.sensor_temp_data[-1]
                      if ch.sensor_temp_data else ch.temp_data[-1])
            live['sensor_label'].setText(
                f"{ch.name} 传感器读数: {sensor:.2f} ℃")
        self._refresh_summary_text()

    # ------------------------------------------------------------------
    # 当前连接（温度偏移卡）
    # ------------------------------------------------------------------

    def _on_active_channel_changed(self, index):
        """「当前连接」切换：偏移与状态显示切换为所选路。"""
        self._refresh_cal_text()

    def _update_cal_status_text(self):
        """只刷新偏移状态标签（实时采样时调用，不动输入框，避免打断用户输入）。"""
        ch = self._active_channel_obj()
        if ch is None:
            self.cal_status_label.setText("当前偏移: --")
            return
        text = f"{ch.name}: 偏移 {ch.offset_c:+.2f} ℃"
        if ch.sensor_temp_data and ch.temp_data:
            text += (f" | 传感器读数 {ch.sensor_temp_data[-1]:.2f} ℃"
                     f" | 校准后 {ch.temp_data[-1]:.2f} ℃")
        self.cal_status_label.setText(text)

    def _refresh_cal_text(self):
        """刷新偏移状态标签与输入框（作用于「当前连接」所选路）。"""
        ch = self._active_channel_obj()
        if ch is None:
            self.offset_spin.setEnabled(False)
            self.apply_offset_btn.setEnabled(False)
            self._update_cal_status_text()
            return
        self.offset_spin.setEnabled(True)
        self.apply_offset_btn.setEnabled(True)
        self._update_cal_status_text()
        self.offset_spin.blockSignals(True)
        self.offset_spin.setValue(ch.offset_c)
        self.offset_spin.blockSignals(False)

    def apply_offset(self):
        """应用偏移：校准值 = 传感器读数 + 偏移（作用于所选路）。"""
        ch = self._active_channel_obj() or (self.channels[0] if self.channels else None)
        if ch is None:
            return
        res = self.kernel.set_offset(ch.id, self.offset_spin.value())
        if not res.get('ok'):
            fluent_message_box(self, "错误", res.get('message', '偏移设置失败'))
            return
        self._refresh_cal_text()
        self.update_stats()
        self.update_chart()
        self._refresh_live_values()
        log.info("温度偏移已更新（%s）：%+.2f ℃", ch.name, res.get('offset_c', 0.0))

    # ------------------------------------------------------------------
    # 采集控制
    # ------------------------------------------------------------------

    def _apply_started_ui(self):
        """采集已开始：清空上一轮显示并切到采集状态。"""
        self._collecting = True
        self.data_text.clear()
        self._refresh_collect_btn()
        self.save_btn.setEnabled(False)
        log.info("开始采集（已连接 %d 路）",
                 sum(1 for ch in self.channels
                     if getattr(ch, 'connected', False)))
        self.current_temp_label.setText("温度: 采集中...")
        for ch in self.channels:
            live = self._live_rows.get(ch.id)
            if live:
                live['temp_label'].setText("采集中...")
                live['sensor_label'].setText(f"{ch.name} 传感器读数: 采集中...")

    def _apply_stopped_ui(self):
        """采集已停止：刷新按钮与汇总标签。"""
        self._collecting = False
        self._refresh_collect_btn()
        total = sum(len(ch.temp_data) for ch in self.channels)
        self.save_btn.setEnabled(total > 0)
        log.info("停止采集，共 %d 个数据点", total)
        if total > 0:
            main = max((ch for ch in self.channels if ch.temp_data),
                       key=lambda c: len(c.temp_data))
            avg = np.mean(main.temp_data)
            self.current_temp_label.setText(f"{main.name} 均值: {avg:.2f}℃")

    # ------------------------------------------------------------------
    # 内核事件 → UI（QTimer 在 GUI 线程消费，避免后台线程直接碰 QWidget）
    # ------------------------------------------------------------------

    def _handle_kernel_event(self, event):
        kind = event.kind
        cid = event.channel_id
        data = event.data or {}
        ch = self.kernel.get_channel(cid) if cid is not None else None

        if kind == EVENT_SAMPLE_PREVIEW and ch is not None:
            value = data.get('value')
            raw = data.get('raw')
            live = self._live_rows.get(ch.id)
            if live and value is not None:
                live['temp_label'].setText(f"{value:.2f} ℃")
                if raw is not None:
                    live['sensor_label'].setText(f"{ch.name} 传感器读数: {raw:.2f} ℃")
            if value is not None:
                self.current_temp_label.setText(f"{ch.name}: {value:.2f}℃")
                self._update_cal_status_text()
            return

        if kind == EVENT_SAMPLE_RECORDED and ch is not None:
            value = data.get('value')
            raw = data.get('raw')
            if value is None:
                return
            time_str = datetime.now().strftime("%H:%M:%S.%f")[:-3]
            self.data_text.append(
                f"{time_str} | {ch.name} | 传感器读数: {raw:.2f}℃ | "
                f"温度: {value:.2f}℃")
            self.data_text.verticalScrollBar().setValue(
                self.data_text.verticalScrollBar().maximum())
            self.update_stats()
            self._update_cal_status_text()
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
                    live['temp_label'].setText("--.-- ℃")
                    live['sensor_label'].setText(f"{ch.name}: {msg}")
                else:
                    live['temp_label'].setText("--.-- ℃")
                    live['sensor_label'].setText(f"{ch.name} 传感器读数: 已断开")
            self._refresh_summary_text()
            self._update_cal_status_text()
            self._set_collect_enabled(self.kernel.connected_any())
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
            else:
                # 其他端（网页/MCP）改了偏移、名称、颜色等：立即刷新本地显示
                self._refresh_cal_text()
                self._refresh_live_values()
                self.update_stats()
                self.update_chart()
            return

        if kind == EVENT_ERROR and ch is not None:
            message = data.get('message', '')
            log.error("%s 设备错误: %s", ch.name, message)
            fluent_message_box(self, "串口错误", f"{ch.name}: {message}")
            return

    def update_stats(self):
        """统计栏：每路有数据的通道各显示一行统计。"""
        parts = []
        for ch in self.channels:
            # 增量统计：只累计新增点，不再每次重算全部历史数据
            stats = self.kernel.channel_stats(ch)
            if not stats.get('count'):
                continue
            parts.append(
                f"{ch.name}: 点数 {stats['count']} | "
                f"平均 {stats['mean']:.2f}℃ | "
                f"最高 {stats['max']:.2f}℃ | "
                f"最低 {stats['min']:.2f}℃ | "
                f"σ={stats['std']:.3f}")
        if parts:
            self.stats_label.setText("统计: " + " ‖ ".join(parts))

    def update_chart(self):
        """更新温度图表（双引擎统一 API，多路叠加）。"""
        if not self.isVisible():
            return  # 页面隐藏时跳过重绘（定时器不停止，避免白耗 UI 线程）
        # 只画勾选显示的通道（图表卡顶部勾选行控制）；勾选不影响采集与统计
        active = [ch for ch in self.channels
                  if ch.temp_data and ch.visible]
        if not active:
            # 有数据但全部取消勾选 → 清空图表；本来就没数据 → 保持原样
            if any(ch.temp_data for ch in self.channels):
                self.chart.clear_chart()
            return
        c = self.chart
        c.begin()
        # 每路一条曲线：颜色 = 各通道行色块上选的颜色，图例 = 通道名
        for ch in active:
            c.plot(ch.time_data, ch.temp_data, color=ch.color, width=2,
                   label=ch.name, series_id=str(ch.id))
        c.set_labels('时间 (秒)', '温度 (℃)')
        c.set_title('DS18B20 温度 - 实时数据（多路对比）' if len(active) > 1
                    else 'DS18B20 温度 - 实时数据')
        c.legend()

        # 自动调整坐标轴范围（温度恒定也要留出边距）
        # 横轴取首末点；纵轴用增量统计的极值，都不再全量扫描数据
        x_lo = min(ch.time_data[0] for ch in active)
        x_hi = max(ch.time_data[-1] for ch in active)
        if x_hi > x_lo:
            c.set_xlim(x_lo, x_hi)
        temp_mins, temp_maxs = [], []
        for ch in active:
            stats = self.kernel.channel_stats(ch)
            if stats.get('count'):
                temp_mins.append(stats['min'])
                temp_maxs.append(stats['max'])
        if temp_mins:
            pad = max(0.5, 0.1 * (max(temp_maxs) - min(temp_mins)))
            c.set_ylim(min(temp_mins) - pad, max(temp_maxs) + pad)
        c.end()

    def _apply_cleared_ui(self):
        """数据已清空：重置本模块的数据展示控件。"""
        # 内核 clear 不清采集状态；按钮跟随内核，避免显示与实际相反
        self._collecting = bool(getattr(self.kernel, 'collecting', False))
        self._refresh_collect_btn()
        self.data_text.clear()
        self.stats_label.setText("统计信息: 暂无数据")
        for ch in self.channels:
            live = self._live_rows.get(ch.id)
            if live:
                live['temp_label'].setText("--.-- ℃")
                live['sensor_label'].setText(f"{ch.name} 传感器读数: ---- ℃")
        self.current_temp_label.setText("温度: --.-- ℃")
        self.chart.clear_chart()
        self.save_btn.setEnabled(False)
        self._refresh_cal_text()

    # ------------------------------------------------------------------
    # 多通道公共层差异钩子
    # ------------------------------------------------------------------

    def _channel_extra_params(self):
        return {'offset_c': 0.0}

    def _live_row_spec(self, ch):
        return {'big_key': 'temp_label', 'big_text': '--.-- ℃',
                'secondary': [('sensor_label', f'{ch.name} 传感器读数: ---- ℃')]}

    def _sync_active_channel_controls(self, ch):
        self._refresh_cal_text()

    def _on_channel_connection_changed(self, ch, connected):
        live = self._live_rows.get(ch.id)
        if not live:
            return
        live['temp_label'].setText('--.-- ℃')
        live['sensor_label'].setText(
            f'{ch.name}: 连接中...' if connected else f'{ch.name} 传感器读数: 已断开')
