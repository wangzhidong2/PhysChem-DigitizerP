# Copyright (c) 2026 wangzhidong2
# SPDX-License-Identifier: GPL-3.0-only

# === MODULE META ===
# key: force_sensor
# icon: F
# name: 力传感器
# category: physics
# class: ForceSensorWidget
# kernel: _kernel_force:ForceKernel
# ===================

# -*- coding: utf-8 -*-
"""力传感器模块 — HX711 力/质量传感器测量。

多路连接：每路独立选择串口/模拟器、独立去皮零点与标定系数、独立采样频率，
多路数据以主机统一时间戳叠加画在同一张图上（架构与电压模块一致，
见 docs/multi-channel-design.md）。
"""

import os
import importlib.util
from datetime import datetime
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout,
    QDialog,
)
from PySide6.QtCore import Qt, QTimer
from qfluentwidgets import (
    PushButton, ComboBox,
    BodyLabel, CaptionLabel, FluentIcon as FIF, MessageBoxBase,
    SubtitleLabel,
)
# 数字框必须用 core_ui 的修复版：库原生 SpinBox 的文字区未加入布局，
# 宽度恒为 1px，表现为「只有上下箭头、看不到数字」
from core_ui import DoubleSpinBox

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
)

log = get_logger("force_sensor")

# AI 分析实验：模块专属系统提示词（进入 AI 分析时随实验信息与数据发送给模型，
# 由 core.build_ai_system_prompt 组装进 system 消息）
AI_SYSTEM_PROMPT = (
    "你是一位资深物理实验指导教师与力学测量专家，正在协助分析 HX711（24 位 ADC）"
    "加应变片式力/质量传感器的实验数据。"
    "测量原理：质量(克) =（raw − 去皮 offset）× 标定系数 scale；offset 由空载去皮获得，"
    "scale 由已知砝码两点标定；显示单位 g/kg/N（N = 克 ÷ 1000 × 9.8）。未校准时显示"
    "原始 ADC 值。多路连接时各路传感器（不同 HX711 + 应变片）的 offset 与 scale 互相独立。"
    "数据特征：静态称重曲线应平稳，噪声通常在显示精度的 1~2 个单位内；加载与卸载对应"
    "台阶式变化；蠕变表现为读数缓慢下沉，温度漂移表现为零点或灵敏度随时间缓变；"
    "冲击、振动、自由落体等动态过程呈脉冲或振荡。"
    "常见误差来源：传感器蠕变与迟滞、温度漂移、平台振动、接线/接触电阻变化、超量程、"
    "标定砝码不准、未充分预热、去皮时未真正空载。"
    "分析要求：①评估零点漂移与噪声幅度，判断标定是否仍然有效；②识别加载/卸载台阶，"
    "给出幅值、稳定时间与超调；③动态过程给出峰值、变化速率与响应时间，并与 F=ma、"
    "重力模型对照；④区分随机误差与系统误差，建议多点标定、数字滤波（滑动平均/中值）、"
    "减振、预热与量程复核等改进措施。"
)

# 多路连接的默认曲线配色（按新建顺序轮换取未用色，界面上可单独改色）

# 颜色下拉中「自定义…」项的 userData 标记（选中后弹 Fluent 取色对话框）






class KnownWeightMessageBox(MessageBoxBase):
    """校准-已知质量输入弹窗 — 基于 Fluent-Widgets 原生 MessageBoxBase。

    WinUI3 掩码弹窗：居中浮窗 + 阴影 + 确定/取消按钮，样式随 Fluent 主题，
    与主程序其他 MessageBox 视觉一致。替代旧的原生 QInputDialog。
    exec() 返回 QDialog.Accepted 表示确认，self.weight 为输入的砝码质量（克）。
    """

    def __init__(self, default_weight=100.0, parent=None):
        super().__init__(parent)
        self.weight = default_weight

        self.yesButton.setText("确定")
        self.cancelButton.setText("取消")
        # 只固定宽度：竖向高度交由表单内容自适应
        self.widget.setFixedWidth(420)

        view = self.viewLayout
        view.addWidget(SubtitleLabel("校准 - 已知质量"))

        info = CaptionLabel("请放上已知质量的砝码，并输入砝码质量：")
        info.setWordWrap(True)
        view.addWidget(info)

        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(BodyLabel("砝码质量"))
        self.weight_input = DoubleSpinBox()
        self.weight_input.setRange(0.01, 100000)
        self.weight_input.setDecimals(2)
        self.weight_input.setValue(float(default_weight))
        self.weight_input.setMinimumWidth(160)
        self.weight_input.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.weight_input.setToolTip(
            "已知砝码的质量，范围 0.01 ~ 100000 克，保留 2 位小数")
        row.addWidget(self.weight_input)
        row.addWidget(CaptionLabel("克 (g)"), 1)
        view.addLayout(row)

    def validate(self):
        # 点击确定时才把输入读回 self.weight，输入非法（超范围/为空）则不关窗
        self.weight = self.weight_input.value()
        return True


class ForceSensorWidget(ChannelPanelMixin, QWidget):
    """力传感器（HX711）模块界面 - 支持多路连接、逐路去皮与校准、单位切换"""

    UNIT_LABELS = {"g": "克 (g)", "kg": "千克 (kg)", "N": "牛顿 (N)"}

    def __init__(self, kernel=None):
        super().__init__()
        # 内核由加载器注入；直接实例化时用同目录 _kernel_force.py 兜底
        self.kernel = kernel or self._create_default_kernel()
        self.channels = self.kernel.channels
        self._collecting = False  # 当前是否在采集（合并开始/停止按钮状态）
        self._rows = {}           # channel.id -> 行控件引用 dict
        self.sample_interval_ms = self.kernel.sample_interval_ms

        # 模块级共享设置（对全部通道生效，由内核持久化）
        self.current_unit = self.kernel.current_unit

        # 校准按钮流程状态（数学计算全部在内核完成）
        self.cal_step = 0
        self._pending_weight = self.kernel.cal_known_weight

        self.init_ui()
        # 恢复上次的通道列表（含模式/串口/颜色/去皮/校准）；无记录时建一路默认通道
        self._build_channels_from_kernel()

    @staticmethod
    def _create_default_kernel():
        """不经过 main.py 加载器时，直接加载同目录内核文件。"""
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            '_kernel_force.py')
        spec = importlib.util.spec_from_file_location(
            '_sensor_kernel_force', path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.ForceKernel()

    # ------------------------------------------------------------------
    # 配置（委托内核）
    # ------------------------------------------------------------------


    def convert_unit(self, value_grams):
        """将克值转换为当前单位值（换算在内核）。"""
        return self.kernel.convert_unit(value_grams)

    def get_unit_str(self, ch=None):
        """获取当前单位字符串（未校准通道显示 raw）"""
        return self.kernel.unit_str(ch)

    def get_chart_ylabel(self):
        """获取图表Y轴标签（按主通道的校准状态）"""
        return self.kernel.chart_ylabel()

    def _main_channel(self):
        """主通道：数据最多的一路（无数据时取第 1 路）。"""
        return self.kernel.main_channel()

    def init_ui(self):
        """双栏布局：左栏调参数/看数据，右栏图表铺满（骨架由公共层提供）。"""
        # 实时数据卡内的单位说明行（_live_extra_rows 返回它）：骨架先建左栏、
        # 左栏先建「设置」页再建「数据」页，所以必须在这里先创建好
        self.current_unit_label = CaptionLabel(
            f"单位: {self.UNIT_LABELS.get(self.current_unit, 'g')}（未校准则显示原始值）"
        )
        self._build_two_column_page("力", n_plots=1, chart_title="力-时间曲线")

    def _build_settings_cards(self, layout):
        """左栏「设置」页：连接控制 + 校准与去皮。"""
        # ========== 卡片1：连接控制（多路子卡，窄栏两行排布） ==========
        self._build_conn_card(
            layout,
            "增加一路 HX711 连接：\n"
            "每路可单独选择「有线串口 / 模拟器」，单独连接/断开，\n"
            "单独换曲线颜色；去皮与校准按路独立（不同传感器零点/灵敏度不同）")

        # ========== 卡片2：校准与去皮（按连接独立） ==========
        layout.addWidget(self._build_cal_card())

    def _live_extra_rows(self):
        """实时数据卡内、统计行上方的额外说明行（显示单位提示）。"""
        return [self.current_unit_label]

    def _build_cal_card(self):
        """校准与去皮卡：窄栏里状态标签换行、按钮各占一行，避免横向被裁切。"""
        content = QWidget()
        content.setObjectName("card")
        content.setStyleSheet(card_style())
        lay = QVBoxLayout(content)
        lay.setContentsMargins(20, 4, 20, 16)
        lay.setSpacing(12)

        # 多路时状态文本很长（每路一段零点/比例），窄栏里必须换行
        self.cal_status_label = BodyLabel("")
        self.cal_status_label.setWordWrap(True)
        self.update_cal_status_label()
        lay.addWidget(self.cal_status_label)

        # ---- 去皮 ----
        # 不设 QSS：保持 qfluentwidgets 原生按钮外观（浅色白底黑字/暗色深底白字，
        # 悬停与按下由 FluentStyle 自绘；自定义 QSS 会接管绘制、丢失原生交互反馈）
        tare_row = QHBoxLayout()
        tare_row.setSpacing(10)
        self.tare_btn = PushButton("去皮（TARE）")
        self.tare_btn.setFixedHeight(36)
        self.tare_btn.setToolTip("取最近 10 个采样点的平均值作为零点（offset），从测量值中扣除。\n"
                                 "连接设备后即可点，不必先开始采集；可反复点击重新去皮，\n"
                                 "没有「取消去皮」按钮。多路连接时对有数据流入的通道分别去皮\n"
                                 "（各路零点独立；有线串口同时通知各路固件）。")
        self.tare_btn.clicked.connect(self.tare_now)
        self.tare_btn.setEnabled(False)
        tare_row.addWidget(self.tare_btn)
        tare_row.addStretch()
        lay.addLayout(tare_row)

        # ---- 两点标定 ----
        # 标定进行中按钮文案会变长（「1. 力传感器 1 空载，点击记录零点」，
        # 实测自然宽度 238~269px），与去皮按钮并排会超出约 360px 的窄栏内宽，
        # 所以单独占一行
        cal_row = QHBoxLayout()
        cal_row.setSpacing(10)
        self.calibrate_btn = PushButton("校准（CALIBRATE）")
        self.calibrate_btn.setFixedHeight(36)
        self.calibrate_btn.setToolTip("两点标定：作用于「当前连接」下拉所选的一路\n"
                                      "（空载记录零点 → 放已知砝码记录 → 得出该路 scale）")
        self.calibrate_btn.clicked.connect(self.start_calibration)
        self.calibrate_btn.setEnabled(False)
        cal_row.addWidget(self.calibrate_btn)
        cal_row.addStretch()
        lay.addLayout(cal_row)

        # ---- 显示单位 ----
        unit_row = QHBoxLayout()
        unit_row.setSpacing(8)
        unit_row.addWidget(BodyLabel("显示单位:"))
        self.unit_combo = ComboBox()
        self.unit_combo.addItems(["克 (g)", "千克 (kg)", "牛顿 (N)"])
        unit_map = {"g": 0, "kg": 1, "N": 2}
        self.unit_combo.setCurrentIndex(unit_map.get(self.current_unit, 0))
        self.unit_combo.currentIndexChanged.connect(self.on_unit_changed)
        unit_row.addWidget(self.unit_combo)
        unit_hint = CaptionLabel("g = 9.8 m/s²")
        unit_row.addWidget(unit_hint)
        unit_row.addStretch()
        lay.addLayout(unit_row)

        card_cal = FluentCard("校准与去皮", content, expanded=True, icon=FIF.EDIT)
        self.card_cal = card_cal
        # header 右侧：「当前连接」下拉——去皮/校准状态与参数按路独立
        self._active_channel_combo = ComboBox()
        self._active_channel_combo.setMinimumWidth(110)
        self._active_channel_combo.setToolTip(
            "校准与去皮按连接独立：\n切换后显示所选路的校准状态；校准流程作用于所选路")
        self._active_channel_combo.currentIndexChanged.connect(
            self._on_active_channel_changed)
        card_cal.add_header_widget(self._active_channel_combo)
        return card_cal

    def on_unit_changed(self, index):
        unit_list = ["g", "kg", "N"]
        self.kernel.set_unit(unit_list[index])
        self._sync_module_settings()
        self.update_stats()
        self.update_chart()

    def _sync_module_settings(self):
        """把内核模块级设置（显示单位）同步回界面。"""
        self.current_unit = self.kernel.current_unit
        combo = getattr(self, 'unit_combo', None)
        if combo is not None:
            idx = {"g": 0, "kg": 1, "N": 2}.get(self.current_unit, 0)
            combo.blockSignals(True)
            combo.setCurrentIndex(idx)
            combo.blockSignals(False)
        main = self._main_channel()
        calibrated = main.calibrated if main is not None else False
        self.current_unit_label.setText(
            f"单位: {self.UNIT_LABELS.get(self.current_unit, 'g')}"
            + ("（未校准则显示原始值）" if not calibrated
               else f"（校准比例={main.scale:.6f}）")
        )
        for ch in self.channels:
            live = self._live_rows.get(ch.id)
            if live and ch.force_data:
                live['force_label'].setText(self._format_force_value(ch))

    # ============================================================
    # 多路连接管理：通道的增删 / 行控件 / 单路连接控制
    # ============================================================








    def _format_force_value(self, ch):
        """按该路校准状态与当前单位，格式化实时大字文本。"""
        if not ch.force_data and not ch.live_window:
            return "力/质量: --.-"
        if ch.force_data:
            converted = self.kernel.display_value(ch, value=ch.force_data[-1])
        else:
            converted = self.kernel.display_value(ch, raw=ch.live_window[-1])
        return f"力/质量: {converted:.4f} {self.get_unit_str(ch)}"






















    # ------------------------------------------------------------------
    # 当前连接（校准与去皮卡）
    # ------------------------------------------------------------------


    def _on_active_channel_changed(self, index):
        """「当前连接」切换：刷新校准状态显示，复位未完成的校准流程。"""
        self._reset_calibration_step()
        self.update_cal_status_label()

    def _reset_calibration_step(self):
        """校准流程中途换路/增删路时复位按钮文案（避免把 A 路零点标到 B 路）。"""
        if self.cal_step != 0:
            self.cal_step = 0
            self.kernel.calib_cancel()
            self.calibrate_btn.setText("校准（CALIBRATE）")

    # ------------------------------------------------------------------
    # 去皮与校准（每路独立）
    # ------------------------------------------------------------------
    def tare_now(self):
        """去皮：内核取各路最近采样的平均值作为新零点并通知真串口固件。

        多路连接时对所有有数据流入的通道分别去皮，各路零点独立；
        模拟器不发送 TARE 命令；可反复点击。
        """
        res = self.kernel.tare()
        if not res.get('ok'):
            fluent_message_box(self, "提示", res.get('message', '去皮失败'))
            return
        self.update_cal_status_label()
        self.update_stats()
        self.update_chart()
        # 逐路刷新实时行（去皮后显示值归零）
        for ch in self.channels:
            live = self._live_rows.get(ch.id)
            if live and ch.force_data:
                live['force_label'].setText(self._format_force_value(ch))

    def update_cal_status_label(self):
        """刷新校准状态标签（多路时逐路显示零点与标定状态）"""
        parts = []
        for ch in self.channels:
            if ch.calibrated:
                parts.append(f"{ch.name}: ✓ 已校准(比例={ch.scale:.6f}, 偏移={ch.offset})")
            else:
                parts.append(f"{ch.name}: 未校准(偏移={ch.offset})")
        if not parts:
            self.cal_status_label.setText("校准状态: 暂无通道")
            self.cal_status_label.setStyleSheet("color: #555; font-weight: bold;")
        else:
            calibrated_any = any(ch.calibrated for ch in self.channels)
            self.cal_status_label.setText("校准状态: " + "；".join(parts))
            self.cal_status_label.setStyleSheet(
                "color: #2e7d32; font-weight: bold;" if calibrated_any
                else "color: #555; font-weight: bold;")
        self._refresh_cal_card_height()

    def _refresh_cal_card_height(self):
        """状态文案换行后重算校准卡高度（FluentCard 构造时按 sizeHint 定高）。

        窄栏里多路状态文本会折成多行，不重算就会被裁切；而换行后的真实高度
        要到事件循环结算布局才准，所以下一拍再量一次（与电压模块同样处理）。
        """
        card = getattr(self, 'card_cal', None)
        if card is None:
            return
        card.refresh_height()
        QTimer.singleShot(0, self._refresh_cal_card_height_deferred)

    def _refresh_cal_card_height_deferred(self):
        """事件循环结算布局后，再按真实换行高度收敛校准卡。"""
        card = getattr(self, 'card_cal', None)
        if card is not None:
            card.refresh_height()

    def recompute_force_data(self):
        """零点变化后，按各通道已有 raw_data 重算 force_data"""
        if not any(ch.raw_data for ch in self.channels):
            return
        self.kernel.recompute_force_data()
        self.update_stats()
        self.update_chart()
        # 逐路刷新实时行（去皮后显示值归零）
        for ch in self.channels:
            live = self._live_rows.get(ch.id)
            if live and ch.force_data:
                live['force_label'].setText(self._format_force_value(ch))



    def start_calibration(self):
        """两点标定流程：作用于「当前连接」下拉所选的一路。

        按钮流程与砝码输入留在 View，标定数学全部由内核完成。
        """
        ch = self._active_channel_obj() or (self.channels[0] if self.channels else None)
        if ch is None:
            return
        if self.cal_step == 0:
            res = self.kernel.calib_begin(ch.id)
            if not res.get('ok'):
                fluent_message_box(self, "提示", res.get('message', '无法开始校准'))
                return
            self.cal_step = 1
            self.calibrate_btn.setText(f"1. {ch.name} 空载，点击记录零点")
        elif self.cal_step == 1:
            res = self.kernel.calib_record_zero(ch.id)
            if not res.get('ok'):
                fluent_message_box(self, "提示", res.get('message', '记录零点失败'))
                return
            self.cal_step = 2
            dlg = KnownWeightMessageBox(self.kernel.cal_known_weight, self)
            ok = dlg.exec() == QDialog.DialogCode.Accepted
            weight = dlg.weight
            if ok:
                self._pending_weight = weight
                self.calibrate_btn.setText(f"2. {ch.name} 已放{weight}g砝码，点击记录")
            else:
                self.kernel.calib_cancel(ch.id)
                self.cal_step = 0
                self.calibrate_btn.setText("校准（CALIBRATE）")
        elif self.cal_step == 2:
            weight = self._pending_weight or self.kernel.cal_known_weight
            res = self.kernel.calib_record_known(ch.id, weight)
            if res.get('ok'):
                self.update_cal_status_label()
                main = self._main_channel()
                if main is not None and main.calibrated:
                    self.current_unit_label.setText(
                        f"单位: {self.UNIT_LABELS.get(self.current_unit, 'g')}"
                        f"（校准比例={main.scale:.6f}）")
                fluent_message_box(self, "校准成功",
                    f"{ch.name} 校准完成！\n"
                    f"空载ADC: {res['raw_before']}\n"
                    f"加载ADC: {res['raw_after']}\n"
                    f"ADC差值: {res['diff']}\n"
                    f"校准比例: {res['scale']:.6f}\n"
                    f"砝码质量: {res['known']}g")
                # 按新标定系数重算该路已有数据
                self.recompute_force_data()
            else:
                fluent_message_box(self, "校准失败",
                                   res.get('message', '校准失败'))
            self.cal_step = 0
            self.calibrate_btn.setText("校准（CALIBRATE）")

    # ------------------------------------------------------------------
    # 采集控制
    # ------------------------------------------------------------------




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
        total = sum(len(ch.force_data) for ch in self.channels)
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

        if kind == EVENT_SAMPLE_PREVIEW and ch is not None:
            value = data.get('value')
            raw = data.get('raw')
            if value is None:
                return
            display = self.kernel.display_value(ch, value=value)
            unit = self.get_unit_str(ch)
            live = self._live_rows.get(ch.id)
            if live:
                live['force_label'].setText(
                    f"力/质量: {display:.4f} {unit}")
                live['raw_label'].setText(f"{ch.name} ADC: {int(raw)}")
            return

        if kind == EVENT_SAMPLE_RECORDED and ch is not None:
            value = data.get('value')
            raw = data.get('raw')
            if value is None:
                return
            display = self.kernel.display_value(ch, value=value)
            unit = self.get_unit_str(ch)
            time_str = datetime.now().strftime("%H:%M:%S.%f")[:-3]
            self.data_text.append(
                f"{time_str} | {ch.name} | ADC: {int(raw)} | "
                f"{unit}: {display:.4f}")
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
                    if msg == '设备就绪':
                        live['force_label'].setText("力/质量: 设备就绪")
                        live['raw_label'].setText(f"{ch.name}: 等待数据...")
                    else:
                        live['force_label'].setText("力/质量: 等待数据...")
                        live['raw_label'].setText(f"{ch.name}: {msg}")
                else:
                    live['force_label'].setText("力/质量: --.-")
                    live['raw_label'].setText(f"{ch.name} ADC: 已断开")
            any_connected = self.kernel.connected_any()
            self._set_collect_enabled(any_connected)
            self.tare_btn.setEnabled(any_connected)
            self.calibrate_btn.setEnabled(any_connected)
            return

        if kind == EVENT_COLLECTION_CHANGED:
            collecting = bool(data.get('collecting'))
            if collecting and not self._collecting:
                self._apply_started_ui()
            elif not collecting and self._collecting:
                self._apply_stopped_ui()
            return

        if kind == 'tare_done' and ch is not None:
            offset = data.get('offset')
            self.update_cal_status_label()
            live = self._live_rows.get(ch.id)
            if live:
                live['force_label'].setText(f"{ch.name}: 去皮完成")
            log.info("固件去皮完成（%s）：零点 offset=%s", ch.name, offset)
            return

        if kind == 'calibration_ready' and ch is not None:
            live = self._live_rows.get(ch.id)
            if live:
                live['force_label'].setText(f"{ch.name}: 请放置已知质量砝码")
            return

        if kind == EVENT_CHANNELS_CHANGED:
            sync_kernel_channels(self)
            if data.get('cleared'):
                self._apply_cleared_ui()
            self._sync_module_settings()
            self.update_cal_status_label()
            self.update_stats()
            self.update_chart()
            return

        if kind == EVENT_ERROR and ch is not None:
            message = data.get('message', '')
            log.error("%s 设备错误: %s", ch.name, message)
            fluent_message_box(self, "连接错误", f"{ch.name}: {message}")
            return

    def update_stats(self):
        """统计栏：每路有数据的通道各显示一行统计（按各自校准状态换算）。"""
        parts = []
        # 统计在内核里按「克值」增量累计；显示时整体乘单位系数即可
        # （线性变换：均值/极值/σ 同乘，不用再逐点换算一遍）
        factor = self.kernel.unit_factor()
        for ch in self.channels:
            stats = self.kernel.channel_stats(ch)
            if not stats.get('count'):
                continue
            unit = self.get_unit_str(ch)
            k = factor if ch.calibrated else 1.0
            parts.append(
                f"{ch.name}: 点数 {stats['count']} | "
                f"平均={stats['mean'] * k:.4f}{unit} | "
                f"最大={stats['max'] * k:.4f}{unit} | "
                f"最小={stats['min'] * k:.4f}{unit} | "
                f"σ={stats['std'] * abs(k):.4f}")
        if parts:
            self.stats_label.setText("统计: " + " ‖ ".join(parts))

    def update_chart(self):
        if not self.isVisible():
            return  # 页面隐藏时跳过重绘（定时器不停止，避免白耗 UI 线程）
        # 只画勾选显示的通道（图表卡顶部勾选行控制）；勾选不影响采集与统计
        active = [ch for ch in self.channels
                  if ch.force_data and ch.visible]
        if not active:
            # 有数据但全部取消勾选 → 清空图表；本来就没数据 → 保持原样
            if any(ch.force_data for ch in self.channels):
                self.chart.clear_chart()
            return
        ylabel = self.get_chart_ylabel()
        c = self.chart
        c.begin()
        # 每路一条曲线：颜色 = 各通道行色块上选的颜色，图例 = 通道名
        # 单位换算交给 ChartPanel 的 numpy 整批乘法（scale），不再逐点循环
        factor = self.kernel.unit_factor()
        for ch in active:
            c.plot(ch.time_data, ch.force_data, color=ch.color, width=2,
                   label=f'{ch.name} ({ylabel})', series_id=str(ch.id),
                   scale=factor if ch.calibrated else 1.0)
        c.set_labels('时间 (秒)', ylabel)
        c.set_title('力传感器实时数据（多路对比）' if len(active) > 1
                    else '力传感器实时数据')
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
        self.stats_label.setText("统计信息: 暂无数据")
        for ch in self.channels:
            live = self._live_rows.get(ch.id)
            if live:
                live['force_label'].setText("力/质量: --.-")
                live['raw_label'].setText(f"{ch.name} ADC: ------")
        self.chart.clear_chart()
        self.save_btn.setEnabled(False)







    def _live_row_spec(self, ch):
        return {'big_key': 'force_label', 'big_text': '力/质量: --.-',
                'secondary': [('raw_label', f'{ch.name} ADC: ------')]}

    def _sync_active_channel_controls(self, ch):
        self._reset_calibration_step()
        self.update_cal_status_label()

    def _on_channel_connection_changed(self, ch, connected):
        enabled = self.kernel.connected_any()
        self.tare_btn.setEnabled(enabled)
        self.calibrate_btn.setEnabled(enabled)
        live = self._live_rows.get(ch.id)
        if not live:
            return
        if connected:
            live['force_label'].setText('力/质量: 等待数据...')
        else:
            ch.live_window.clear()
            live['force_label'].setText('力/质量: --.-')
            live['raw_label'].setText(f'{ch.name} ADC: 已断开')

    def _on_connection_state_changed(self):
        enabled = self.kernel.connected_any()
        self.tare_btn.setEnabled(enabled)
        self.calibrate_btn.setEnabled(enabled)
