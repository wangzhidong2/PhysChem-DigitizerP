#!/usr/bin/env python3
# Copyright (c) 2026 wangzhidong2
# SPDX-License-Identifier: GPL-3.0-only

# -*- coding: utf-8 -*-
"""
PhysChem-DigitizerP 主程序

功能：
- 主页（HomePageWidget）
- 侧边栏（SidebarWidget）+ 导航按钮（NavButton）
- 设置（SettingsWidget）
- 动态模块加载：通过 module_loader 扫描 sensors/ 目录并加载各传感器模块

新增传感器模块时无需修改本文件，只需在 sensors/ 下新建子目录并放入
带识别区的 .py 文件即可被自动发现并注册。
"""

import sys
import os
import re
import html
import webbrowser
from pathlib import Path
from urllib.parse import quote

# 无头模式分流：必须在任何 Qt / qfluentwidgets / core_ui 导入之前判断，
# 否则无 GUI 环境会在 import 阶段就崩。命中后直接把控制权交给 headless.py，
# 本模块后续的重型 UI import 一行都不会执行。
#   python src/main.py headless
if len(sys.argv) > 1 and sys.argv[1].lower() == 'headless':
    import headless
    sys.exit(headless.main())

# MCP 服务分流：同样在 Qt 导入之前判断
#   python src/main.py mcp
#   ./PhysChem-DigitizerP mcp        （打包版）
if len(sys.argv) > 1 and sys.argv[1].lower() == 'mcp':
    _base = os.path.dirname(os.path.abspath(__file__))
    if _base not in sys.path:
        sys.path.insert(0, _base)
    from flaskserver import mcp_server
    sys.exit(mcp_server.main())

# 组件库加载引导：优先用 src/ 内嵌副本（src/qfluentwidgets 等），
# 内嵌目录缺失时自动回退到 pip 已安装的同名库。必须在 qfluentwidgets
# 之前导入，见 _vendor_boot.py 头部说明。
import _vendor_boot  # noqa: E402

from PySide6.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QFrame, QTextBrowser,
    QFileDialog, QGraphicsDropShadowEffect,
)
from PySide6.QtCore import (Qt, Signal, QSize, QRect, QRectF, QTimer, QUrl,
                            QEvent, QObject, QProcess)
from PySide6.QtGui import (QFont, QIcon, QPixmap, QPainter, QColor, QPen,
                           QFontMetrics, QGuiApplication, QDesktopServices,
                           QShortcut, QKeySequence)

# FluentWidgets — WinUI3 风格组件库（社区版，GPLv3 + 商业双协议）
# 文档：https://qfluentwidgets.com/
# 导入时它会向 stdout 打印一行 Pro 推广横幅；应用要求控制台默认完全静默
# （运行日志开关关闭时），这里在导入期间临时重定向 stdout 吞掉
import io as _io
import contextlib as _contextlib
with _contextlib.redirect_stdout(_io.StringIO()):
    from qfluentwidgets import (
        FluentWindow, FluentIcon as FIF, NavigationItemPosition,
        PushButton,
        ComboBox, InfoBar, InfoBarIcon, InfoBarPosition, BodyLabel,
        TitleLabel, SubtitleLabel, CaptionLabel, StrongBodyLabel, SettingCard, SettingCardGroup, ExpandGroupSettingCard, isDarkTheme,
        SwitchSettingCard, SwitchButton, MessageBox, MessageBoxBase, Dialog,
        qconfig, LineEdit, SearchLineEdit,
        CardWidget, IconWidget, PillToolButton, CheckBox,
        ToolTipFilter, TransparentToolButton, TransparentPushButton,
        SmoothScrollArea, RoundMenu, Action,
    )


class ZhSwitchSettingCard(SwitchSettingCard):
    """中文开关设置卡片。

    SwitchSettingCard.setValue 用 self.tr('On'/'Off') 设置开关文字，
    无中文翻译器时回退英文。此处覆写为硬编码中文。
    """

    def setValue(self, isChecked: bool):
        if self.configItem:
            qconfig.set(self.configItem, isChecked)
        self.switchButton.setChecked(isChecked)
        self.switchButton.setText("开" if isChecked else "关")


# 公共内核（纯 Python）：配置、日志、内核注册表、传感器配置导入导出
from core import (
    clear_sensor_config, export_sensor_config, import_sensor_config,
    get_logger, get_log_file_path, set_config_persistence, KernelRegistry,
)
# 公共 UI：主题、字体、样式、图表、通用控件
from core_ui import (
    patch_combobox_arrow_flip, FluentCard,
    page_bg_style, scroll_area_style, _theme_colors, app_cfg,
    ChartPanel, chart_engine_available, resolve_chart_engine,
    reset_all_config,
    DEFAULT_THEME_COLOR, system_accent_color, set_app_theme_color,
    current_theme_mode, set_app_theme_mode, restore_app_theme,
    setup_logging, set_log_enabled, set_log_level, set_log_max_entries,
    set_data_record_max_lines,
    # 应用字体：内嵌 MiSans 注册 / 解析 / 应用 / 系统字体选择器
    load_embedded_font, apply_app_font,
    available_font_families, FontComboBox,
    # FlowLayout 安全子类（takeAt 返回 QLayoutItem，避免 PySide6 运行时警告）
    SafeAdaptiveFlowLayout,
    # 数字框必须用 core_ui 的修复版：库原生 SpinBox 的文字区未加入布局，
    # 宽度恒为 1px，表现为「只有上下箭头、看不到数字」
    SpinBox, DoubleSpinBox,
)
# 模块扫描 / 内核加载 / 插件加载
from module_loader import scan_modules, load_plugins
# 纯 Python 二维码生成（手机扫码访问局域网数据接口）
from qr_code import qr_matrix
# 终端命令行控制台（纯标准库）：GUI 从终端启动时可直接敲命令，见 cli.py
import cli as cli_console

log = get_logger("main")


# ============================================================
# 模块图标工具
# ============================================================
def make_text_icon(text: str, size: int = 128) -> QIcon:
    """把识别区里的文字（如 V/F/x/pH/v/A）画成方形 QIcon。

    传感器模块识别区写的是文字图标（# icon: V），
    FluentIcon 枚举里没有对应"电压/电流/pH/力/超声波"的图标，
    所以直接用文字渲染成图标，保留模块化设计。

    Args:
        text: 图标文字（1-3 个字符，如 "V"、"pH"）
        size: 画布像素尺寸（实际显示时按比例缩放）

    Returns:
        QIcon: 带 theme（Normal/Active/Selected）的文字图标
    """
    icon = QIcon()
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)

    # 字号自适应：从大字号起用 QFontMetrics 测量，缩到刚好填满画布（留 8% 边距）。
    # 这样 "V"、"pH"、"x" 都能最大化显示，不会因固定比例而偏小。
    # 之前用 0.55/0.40 固定比例，单字符偏小、多字符更小，实测不够大。
    font = QFont("Segoe UI", int(size * 0.9))
    font.setBold(True)
    margin = int(size * 0.08)  # 上下左右各留 8% 边距
    target = QSize(size - margin * 2, size - margin * 2)
    fm = QFontMetrics(font)
    while font.pointSize() > 4:
        br = fm.boundingRect(text)
        if br.width() <= target.width() and br.height() <= target.height():
            break
        font.setPointSize(font.pointSize() - 2)
        fm = QFontMetrics(font)
    p.setFont(font)

    # 三种状态：Normal(主题文字色)/Active(强调色)/Selected(白色，选中时背景已是 accent)
    # Normal 颜色随主题：深色模式下导航背景变暗，文字图标用浅色
    _normal_color = "#f3f3f3" if isDarkTheme() else "#1a1a1a"
    for mode, color in (
        (QIcon.Normal, QColor(_normal_color)),
        (QIcon.Active, QColor("#005fb8" if not isDarkTheme() else "#60cdff")),
        (QIcon.Selected, QColor("#ffffff")),
    ):
        p.setCompositionMode(QPainter.CompositionMode_Clear)
        p.eraseRect(0, 0, size, size)
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        p.setPen(color)
        p.drawText(QRect(0, 0, size, size), Qt.AlignCenter, text)
        icon.addPixmap(pix, mode, QIcon.Off)
        icon.addPixmap(pix, mode, QIcon.On)

    p.end()
    return icon


def make_svg_icon(svg_path: str, size: int = 128) -> QIcon:
    """把模块 assets/ 目录下的 SVG 图标渲染成方形 QIcon。

    模块图标为 SVG 矢量图（模块目录 assets/ 文件夹），替代文字渲染；
    深/浅两套文件（icon.svg 黑字 / icon_dark.svg 白字）由
    module_icon_path() 按主题选择，本函数只负责按文件原色渲染。

    Args:
        svg_path: SVG 文件绝对路径
        size: 画布像素尺寸（实际显示时按比例缩放）

    Returns:
        QIcon: 渲染失败返回空 QIcon，调用方应回退 make_text_icon()
    """
    from PySide6.QtCore import QRectF
    from PySide6.QtSvg import QSvgRenderer
    renderer = QSvgRenderer(svg_path)
    if not renderer.isValid():
        log.warning("SVG 图标无效: %s", svg_path)
        return QIcon()
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    renderer.render(p, QRectF(0, 0, size, size))
    p.end()
    icon = QIcon()
    for mode in (QIcon.Normal, QIcon.Active, QIcon.Selected):
        icon.addPixmap(pix, mode, QIcon.Off)
        icon.addPixmap(pix, mode, QIcon.On)
    return icon


def module_icon_path(info, theme=None):
    """解析模块的 SVG 图标路径（按主题选择深/浅两套）。

    优先用识别区 icon_file 指定的文件名（同一目录多个模块时区分图标），
    否则用默认的 icon.svg。深色主题下优先选同名 ``*_dark.svg`` 变体
    （透明底白字，黑底白字效果），不存在则回退浅色文件（黑字）。
    文件不存在返回 None（调用方回退文字图标）。

    Args:
        info: scan_modules() 返回的模块信息 dict（须含 file_path）
        theme: 'light' / 'dark'，None 表示按当前主题（isDarkTheme()）

    Returns:
        str | None: SVG 文件绝对路径
    """
    assets = os.path.join(os.path.dirname(info['file_path']), 'assets')
    name = info.get('icon_file') or 'icon.svg'
    dark = isDarkTheme() if theme is None else (theme == 'dark')
    if dark:
        dark_path = os.path.join(assets, name[:-4] + '_dark.svg')
        if os.path.isfile(dark_path):
            return dark_path
    path = os.path.join(assets, name)
    return path if os.path.isfile(path) else None


def make_module_icon(info) -> QIcon:
    """模块统一入口：有 SVG 用 SVG，否则回退识别区文字图标。"""
    svg = module_icon_path(info)
    if svg:
        icon = make_svg_icon(svg)
        if not icon.isNull():
            return icon
    return make_text_icon(info.get('icon', '?'))


# ============================================================
# 主页模块搜索关键词别名（中文名之外的英文/型号/同义词）
# ============================================================
_MODULE_SEARCH_ALIASES = {
    '力传感器': ('force', 'HX711', '质量', '重量', '称重'),
    '温度传感器': ('temperature', 'DS18B20', '测温', '温度计', '1-Wire'),
    '电压传感器': ('voltage', 'ADC', 'ADS1115', 'HX711', 'ESP32', '分压', '采集'),
    '电学综合': ('electronics', '欧姆定律', '电阻', '电功率', '功率',
                 'ohm', 'power', 'ACS712', 'ADS1115', 'HX711', '伏安'),
    '电流传感器': ('current', 'ACS712', 'ADC', '电流采集'),
    '超声波位移': ('displacement', 'ultrasonic', 'HC-SR04', '距离', '位移', '回波'),
    '超声波速度': ('velocity', 'ultrasonic', 'HC-SR04', '速度', '回声定位'),
    'pH传感器': ('ph', '酸碱度', '酸碱', 'acidity', '溶液'),
}


def _html_highlight(text, needle, color):
    """把 text 中与 needle 匹配的片段包上主题色 span（其余部分做 HTML 转义）。"""
    if not needle:
        return html.escape(text)
    low_text, low_needle = text.lower(), needle.lower()
    out, start = [], 0
    while True:
        idx = low_text.find(low_needle, start)
        if idx < 0:
            out.append(html.escape(text[start:]))
            break
        out.append(html.escape(text[start:idx]))
        out.append('<span style="color:%s;">%s</span>'
                   % (color, html.escape(text[idx:idx + len(needle)])))
        start = idx + len(low_needle)
    return ''.join(out)


def _match_snippet(text, needle, width=12):
    """取匹配位置附近的一小段文字，用于磁贴上的「匹配：…」提示。"""
    idx = text.lower().find(needle.lower())
    if idx < 0:
        return text[:width]
    start = max(0, idx - 2)
    snippet = text[start:start + width]
    if start > 0:
        snippet = '…' + snippet
    if start + width < len(text):
        snippet += '…'
    return snippet


class HomeSearchEdit(SearchLineEdit):
    """主页模块搜索框：右侧显示 Ctrl+K 快捷键胶囊，聚焦或输入时隐藏。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setPlaceholderText("搜索模块")
        self.kbd_hint = QLabel("Ctrl K", self)
        self.kbd_hint.setObjectName("search_kbd_hint")
        self.kbd_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.kbd_hint.setFixedHeight(22)
        self.kbd_hint.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.hBoxLayout.insertWidget(
            0, self.kbd_hint, 0,
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.textChanged.connect(self._sync_kbd_hint)
        self.apply_theme()
        self._sync_kbd_hint()

    def apply_theme(self):
        """按当前主题刷新快捷键胶囊配色。"""
        dark = isDarkTheme()
        fg = "#c8c8c8" if dark else "#666666"
        bg = "rgba(255, 255, 255, 0.08)" if dark else "#f6f6f6"
        border = "rgba(255, 255, 255, 0.18)" if dark else "#dcdcdc"
        self.kbd_hint.setStyleSheet(
            "QLabel#search_kbd_hint { color: %s; background: %s;"
            " border: 1px solid %s; border-radius: 6px; padding: 0px 6px;"
            " font-size: 11px; }" % (fg, bg, border))

    def _sync_kbd_hint(self, text=None):
        if text is None:
            text = self.text()
        self.kbd_hint.setVisible(
            not (text or '').strip() and not self.hasFocus())

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self._sync_kbd_hint()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self._sync_kbd_hint()


# ============================================================
# 主页模块磁贴（文件夹卡片）
# ============================================================
class ModuleFolderTile(CardWidget):
    """主页模块磁贴：WinUI 风格图标徽章 + 模块名 + 右上角图钉。

    - 图标沿用侧边栏同款 SVG / 文字图标；徽章做成 WinUI 应用图标的样子：
      圆角渐变底 + 1px 描边 + 很轻的投影，亮/暗主题切换时由 `apply_theme()`
      重算样式
    - 磁贴为横向条目：图标徽章在左、模块名在右（WinUI 卡片式布局）；简短说明
      改为悬停时的 Fluent 提示（ToolTipFilter），不再占卡片版面
    - 点击磁贴任意位置 → 进入对应传感器模块（CardWidget.clicked）
    - 右上角 PillToolButton（FIF.PIN）为 toggle：选中态自动填充主题色，
      置顶的模块排在本组最前面；状态持久化到 app_config.json
    - 外观完全由 FluentWidgets 渲染：CardWidget 自带圆角边框 + 悬停
      背景动画，亮/暗主题自动适配
    """

    def __init__(self, name: str, icon_text: str, pinned: bool = False, parent=None,
                 icon_info: dict = None, desc: str = ''):
        super().__init__(parent)
        self.setBorderRadius(12)
        self.setFixedHeight(76)       # 图标在左、名称在右的横向条目高度
        self.setMinimumWidth(184)
        self.setClickEnabled(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._name = name
        self._icon_text = icon_text or '?'
        self._icon_info = icon_info   # 模块 info：刷新时按主题重选深/浅 SVG
        self._desc = desc or '传感器数据采集'   # 供主页搜索匹配 + 悬停提示

        # 横向布局：图标徽章在左，模块名在右
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 10, 12, 10)
        lay.setSpacing(12)

        # 图钉：绝对定位在右上角，不占布局高度；未置顶时悬停才显示。
        # 用 raise_() 保证浮在图标徽章之上。
        self.pin_btn = PillToolButton(FIF.PIN, self)
        self.pin_btn.setFixedSize(24, 24)
        self.pin_btn.setChecked(pinned)
        self.pin_btn.setToolTip("取消置顶" if pinned else "置顶")
        self.pin_btn.installEventFilter(ToolTipFilter(self.pin_btn))
        self.pin_btn.setVisible(pinned)
        self.pin_btn.raise_()

        # 键盘可达性：磁贴可 Tab 聚焦、方向键在磁贴间移动、Enter/Space 打开，
        # 右键（或菜单键）弹出「打开模块 / 置顶」菜单
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)
        self._nav_handler = None
        self._runtime_state = ''
        self._state_tip = ''

        # 图标徽章：WinUI 风格渐变小圆角方块 + 薄投影；居中图标
        self.icon_badge = QWidget(self)
        self.icon_badge.setObjectName("tile_icon_badge")
        self.icon_badge.setFixedSize(56, 56)
        self._badge_shadow = QGraphicsDropShadowEffect(self.icon_badge)
        self._badge_shadow.setBlurRadius(10)
        self._badge_shadow.setOffset(0, 2)
        self.icon_badge.setGraphicsEffect(self._badge_shadow)
        badge_lay = QHBoxLayout(self.icon_badge)
        badge_lay.setContentsMargins(0, 0, 0, 0)
        self.icon_widget = IconWidget(self._make_icon(), self.icon_badge)
        self.icon_widget.setFixedSize(28, 28)
        badge_lay.addWidget(self.icon_widget, 0, Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.icon_badge, 0, Qt.AlignmentFlag.AlignVCenter)

        # 运行状态小圆点：贴在图标徽章右下角（已连接=绿点，采集中=橙点）
        self.state_dot = QLabel(self.icon_badge)
        self.state_dot.setFixedSize(14, 14)
        self.state_dot.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.state_dot.move(40, 40)
        self.state_dot.setVisible(False)
        self.state_dot.raise_()

        # 模块名（图标右侧，垂直居中）；搜索时在其下方显示别名/说明匹配提示
        self.name_label = StrongBodyLabel(name, self)
        self.name_label.setObjectName("tile_name")
        self.name_label.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.name_label.setWordWrap(False)
        self.match_label = CaptionLabel("", self)
        self.match_label.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        _f = self.match_label.font()
        _f.setPixelSize(11)
        self.match_label.setFont(_f)
        self.match_label.setVisible(False)
        self._match_text = ''
        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(1)
        text_col.addStretch(1)
        text_col.addWidget(self.name_label)
        text_col.addWidget(self.match_label)
        text_col.addStretch(1)
        lay.addLayout(text_col, 1)

        # 说明不再占卡片版面，改为悬停时的 Fluent 提示
        self._update_tooltip()
        self.installEventFilter(ToolTipFilter(self))

        self.apply_theme()

    def apply_theme(self):
        """按当前主题刷新图标徽章：WinUI 风格渐变底 + 细描边 + 薄阴影。"""
        if isDarkTheme():
            top, bottom = "rgba(255, 255, 255, 26)", "rgba(255, 255, 255, 8)"
            border = "rgba(255, 255, 255, 20)"
            shadow = QColor(0, 0, 0, 90)
        else:
            top, bottom = "#FFFFFF", "#E8EDF4"
            border = "rgba(0, 0, 0, 18)"
            shadow = QColor(0, 0, 0, 28)
        self.icon_badge.setStyleSheet(
            "QWidget#tile_icon_badge {"
            "  background: qlineargradient(x1:0, y1:0, x2:0, y2:1,"
            "    stop:0 %s, stop:1 %s);"
            "  border: 1px solid %s;"
            "  border-radius: 14px;"
            "}" % (top, bottom, border))
        self._badge_shadow.setColor(shadow)
        # 搜索别名/说明匹配提示用主题强调色
        self.match_label.setStyleSheet(
            "color: %s;" % _theme_colors()['accent'])
        self._apply_state_dot()

    def _update_tooltip(self):
        """磁贴悬停提示：模块说明 + 当前运行状态 + 右键提示。"""
        lines = [self._desc]
        if self._state_tip:
            lines.append("当前状态：%s" % self._state_tip)
        lines.append("右键可置顶 / 取消置顶")
        self.setToolTip('\n'.join(lines))

    def _apply_state_dot(self):
        """绘制运行状态点：采集中橙色、已连接绿色、否则隐藏。"""
        state = self._runtime_state
        if not state:
            self.state_dot.setVisible(False)
            return
        dark = isDarkTheme()
        ring = "#202329" if dark else "#ffffff"
        color = "#e0a23c" if state == 'collecting' else "#2ecc71"
        self.state_dot.setStyleSheet(
            "QLabel { background-color: %s; border: 2px solid %s;"
            " border-radius: 7px; }" % (color, ring))
        self.state_dot.setVisible(True)
        self.state_dot.raise_()

    def set_runtime_state(self, connected, collecting):
        """更新模块运行状态（主页定时轮询内核状态后调用）。"""
        state = ('collecting' if collecting
                 else ('connected' if connected else ''))
        if state == self._runtime_state:
            return
        self._runtime_state = state
        self._state_tip = {'collecting': '采集中',
                           'connected': '已连接'}.get(state, '')
        self._apply_state_dot()
        self._update_tooltip()

    def _apply_match_text(self):
        """按磁贴实际可用宽度省略匹配提示，避免文字被卡片边缘裁切。"""
        if not getattr(self, '_match_text', ''):
            self.match_label.setVisible(False)
            return
        avail = max(40, self.width() - 10 - 12 - 56 - 12) if self.width() > 80 else 88
        fm = QFontMetrics(self.match_label.font())
        self.match_label.setText(
            fm.elidedText(self._match_text, Qt.TextElideMode.ElideRight, avail))
        self.match_label.setToolTip(self._match_text)
        self.match_label.setVisible(True)

    def set_search_match(self, needle, hint=''):
        """按当前搜索词渲染磁贴：命中名称时高亮名称，否则显示匹配关键词。"""
        if not needle:
            self.name_label.setTextFormat(Qt.TextFormat.PlainText)
            self.name_label.setText(self._name)
            self._match_text = ''
            self._apply_match_text()
            return
        if needle.lower() in self._name.lower():
            self.name_label.setTextFormat(Qt.TextFormat.RichText)
            self.name_label.setText(
                _html_highlight(self._name, needle, _theme_colors()['accent']))
        else:
            self.name_label.setTextFormat(Qt.TextFormat.PlainText)
            self.name_label.setText(self._name)
        self._match_text = ('匹配：%s' % hint) if hint else ''
        self._apply_match_text()

    def resizeEvent(self, event):
        """图钉固定贴在磁贴右上角（绝对定位，不参与布局）。"""
        super().resizeEvent(event)
        self.pin_btn.move(self.width() - self.pin_btn.width() - 6, 6)
        self.pin_btn.raise_()
        if hasattr(self, 'match_label'):
            self._apply_match_text()

    def _sync_pin_visibility(self):
        """按置顶/悬停/焦点状态决定图钉是否显示（键盘聚焦时也可见）。"""
        fw = QApplication.focusWidget()
        keep = (self.pin_btn.isChecked()
                or self.underMouse()
                or fw is self or fw is self.pin_btn)
        self.pin_btn.setVisible(keep)
        if keep:
            self.pin_btn.raise_()

    def enterEvent(self, event):
        """鼠标进入时显示置顶按钮（未置顶的磁贴平时不显示图钉）。"""
        self.pin_btn.setVisible(True)
        self.pin_btn.raise_()
        super().enterEvent(event)

    def leaveEvent(self, event):
        """鼠标离开时隐藏未置顶磁贴的图钉；已置顶或仍有焦点时保持显示。"""
        QTimer.singleShot(0, self._sync_pin_visibility)
        super().leaveEvent(event)

    def focusInEvent(self, event):
        """键盘聚焦：显示图钉并重绘焦点环。"""
        super().focusInEvent(event)
        self._sync_pin_visibility()
        self.update()

    def focusOutEvent(self, event):
        """失去焦点（含焦点移到图钉子按钮）：延迟同步图钉可见性并重绘。"""
        super().focusOutEvent(event)
        QTimer.singleShot(0, self._sync_pin_visibility)
        self.update()

    def paintEvent(self, event):
        """卡片底色绘制后叠加键盘焦点环（主题强调色 2px 圆角描边）。"""
        super().paintEvent(event)
        if not self.hasFocus():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor(_theme_colors()['accent']))
        pen.setWidth(2)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        radius = self.borderRadius
        painter.drawRoundedRect(
            QRectF(self.rect()).adjusted(1, 1, -1, -1), radius, radius)
        painter.end()

    def keyPressEvent(self, event):
        """Enter/Space 打开模块；方向键交给主页在磁贴网格间移动焦点。"""
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
            event.accept()
            return
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right,
                   Qt.Key.Key_Up, Qt.Key.Key_Down):
            handler = self._nav_handler
            if handler is not None and handler(self, key):
                event.accept()
                return
        super().keyPressEvent(event)

    def mouseReleaseEvent(self, event):
        """只让左键触发打开模块，避免右键/菜单键误打开。"""
        if event.button() == Qt.MouseButton.LeftButton:
            super().mouseReleaseEvent(event)
        else:
            self.isPressed = False
            self._updateBackgroundColor()
            QWidget.mouseReleaseEvent(self, event)

    def _show_context_menu(self, pos):
        """右键菜单：打开模块 / 置顶或取消置顶（键盘菜单键同样可用）。"""
        menu = RoundMenu(parent=self)
        pinned = self.pin_btn.isChecked()
        open_act = Action(FIF.FOLDER, "打开模块")
        open_act.triggered.connect(lambda *_: self.clicked.emit())
        menu.addAction(open_act)
        menu.addSeparator()
        pin_act = Action(FIF.UNPIN if pinned else FIF.PIN,
                         "取消置顶" if pinned else "置顶")
        pin_act.triggered.connect(
            lambda *_: self.pin_btn.setChecked(not self.pin_btn.isChecked()))
        menu.addAction(pin_act)
        menu.exec(self.mapToGlobal(pos))

    def _make_icon(self) -> QIcon:
        """按当前主题生成图标：深/浅 SVG 优先，无效或缺文件回退文字图标。"""
        if self._icon_info:
            svg = module_icon_path(self._icon_info)
            if svg:
                icon = make_svg_icon(svg)
                if not icon.isNull():
                    return icon
        return make_text_icon(self._icon_text, size=128)

    def refresh_icon(self):
        """按当前主题重绘图标（主题切换时调用）。"""
        self.icon_widget.setIcon(self._make_icon())


def lan_ip():
    """本机在局域网中的出口 IP；离线/无网卡时返回空串。"""
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(('8.8.8.8', 80))   # UDP connect 不发包，只为让系统选出出口网卡
        return s.getsockname()[0]
    except OSError:
        return ''
    finally:
        s.close()


# 主页右栏「依赖状态」卡片要检查的 Python 依赖与版本下限（与 pyproject.toml 一致）
_HOME_DEPENDENCIES = (
    {'label': 'PySide6', 'module': 'PySide6',
     'dists': ('PySide6', 'PySide6-Essentials'), 'min': '6.8.0',
     'optional': False, 'spec': 'PySide6>=6.8.0'},
    {'label': 'numpy', 'module': 'numpy', 'dists': ('numpy',), 'min': '1.26.0',
     'optional': False, 'spec': 'numpy>=1.26.0'},
    {'label': 'pyserial', 'module': 'serial', 'dists': ('pyserial',), 'min': '3.5',
     'optional': True, 'spec': 'pyserial>=3.5'},
    {'label': 'matplotlib', 'module': 'matplotlib', 'dists': ('matplotlib',),
     'min': '3.8.0', 'optional': True, 'spec': 'matplotlib>=3.8.0'},
    {'label': 'pyqtgraph', 'module': 'pyqtgraph', 'dists': ('pyqtgraph',),
     'min': '0.13.7', 'optional': True, 'spec': 'pyqtgraph>=0.13.7'},
    {'label': 'flask', 'module': 'flask', 'dists': ('flask',), 'min': '3.1.0',
     'optional': True, 'spec': 'flask>=3.1.0'},
    {'label': 'mcp', 'module': 'mcp', 'dists': ('mcp',), 'min': '2.3',
     'optional': True, 'spec': 'mcp>=2.3'},
)


def _version_key(version):
    """把版本号转成可比较的整数元组（取前导数字段，兼容预发布后缀）。"""
    m = re.match(r'\s*(\d+(?:\.\d+)*)', str(version or ''))
    if not m:
        return ()
    return tuple(int(p) for p in m.group(1).split('.'))


def _version_less(current, minimum):
    """current 是否低于 minimum；任一版本无法解析时不判过低。"""
    cur, base = _version_key(current), _version_key(minimum)
    if not cur or not base:
        return False
    n = max(len(cur), len(base))
    return (cur + (0,) * (n - len(cur))) < (base + (0,) * (n - len(base)))


def _pip_install_command(spec):
    """返回可复制的 pip 安装命令（使用当前解释器，避免装到其它 Python）。"""
    exe = sys.executable or 'python'
    if any(ch.isspace() for ch in exe):
        exe = '"%s"' % exe
    return '%s -m pip install "%s"' % (exe, spec)


def probe_dependency(module_name, dist_names):
    """检查依赖是否可导入，并尽量取回版本号。

    用 find_spec 而不真的 import：避免在主页构建时把 numpy / matplotlib
    这类重库拉起来；版本优先取已安装发行包的 metadata。
    """
    from importlib import invalidate_caches, metadata, util
    try:
        invalidate_caches()   # 刚通过 pip 安装的包需要清理导入缓存才能被发现
        if util.find_spec(module_name) is None:
            return False, ""
    except (ImportError, ValueError):
        return False, ""
    version = ""
    for name in dist_names:
        try:
            version = metadata.version(name)
            break
        except Exception:
            continue
    return True, version


class DependencyRow(QWidget):
    """依赖状态卡片的一行：状态/版本 + 复制命令 + 点击直接 pip install。"""

    installRequested = Signal(str)
    copyRequested = Signal(str)

    def __init__(self, info, found, version, parent=None):
        super().__init__(parent)
        self.info = info
        self.key = info['label']
        self._found = bool(found)
        self._version = version or ''
        self._installing = False
        self._state = 'missing'
        self._actionable = False
        self.setObjectName("dep_row")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 1, 0, 1)
        lay.setSpacing(5)

        self.dot = QLabel(self)
        self.dot.setFixedSize(8, 8)
        self.dot.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        lay.addWidget(self.dot)

        self.name_label = BodyLabel(info['label'], self)
        self.name_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        lay.addWidget(self.name_label)

        self.optional_pill = None
        if info.get('optional'):
            self.optional_pill = CaptionLabel("可选", self)
            self.optional_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.optional_pill.setFixedHeight(18)
            self.optional_pill.setToolTip("可选依赖：缺失不影响基础采集，仅对应功能不可用")
            lay.addWidget(self.optional_pill)

        lay.addStretch(1)

        self.status_label = CaptionLabel("", self)
        self.status_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.status_label.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        lay.addWidget(self.status_label)

        cmd = _pip_install_command(info['spec'])
        self.copy_btn = TransparentToolButton(FIF.COPY, self)
        self.copy_btn.setFixedSize(22, 22)
        self.copy_btn.setIconSize(QSize(13, 13))
        self.copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_btn.setToolTip("复制安装命令：\n%s" % cmd)
        self.copy_btn.clicked.connect(lambda _=False: self.copyRequested.emit(cmd))
        lay.addWidget(self.copy_btn)

        self.install_btn = PushButton("安装", self)
        self.install_btn.setFixedHeight(24)
        self.install_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.install_btn.clicked.connect(lambda _=False: self._request_install())
        lay.addWidget(self.install_btn)

        self.set_state(found, version)

    def _compute_state(self):
        if (self._found and self._version and self.info.get('min')
                and _version_less(self._version, self.info['min'])):
            return 'outdated'
        return 'ok' if self._found else 'missing'

    def set_state(self, found, version, installing=False):
        """更新这一行的安装状态并刷新文字/按钮/颜色。"""
        self._found = bool(found)
        self._version = version or ''
        self._installing = bool(installing)
        self._state = 'installing' if self._installing else self._compute_state()
        self._actionable = self._state in ('missing', 'outdated')
        self._apply_state()

    def _request_install(self):
        if self._actionable and not self._installing:
            self.installRequested.emit(self.key)

    def mouseReleaseEvent(self, event):
        if (event.button() == Qt.MouseButton.LeftButton
                and self._actionable and not self._installing):
            self.installRequested.emit(self.key)
        super().mouseReleaseEvent(event)

    def _apply_state(self):
        dark = isDarkTheme()
        c = _theme_colors()
        ok_c = '#6ccf7a' if dark else '#2e7d32'
        warn_c = '#e0a23c' if dark else '#b26a00'
        err_c = '#ff6b6b' if dark else '#d13438'

        info = self.info
        min_v = info.get('min', '')
        req = ('要求 ≥ %s' % min_v) if min_v else ''
        cmd = _pip_install_command(info['spec'])

        if self._installing:
            dot_c, status_c = c['accent'], c['accent']
            text = '安装中…'
            tip = '正在执行：%s' % cmd
        elif self._found and self._state == 'outdated':
            dot_c = status_c = warn_c
            text = '版本过低 · %s' % (self._version or '?')
            tip = '当前 %s，%s；点击直接更新' % (self._version or '未知', req)
        elif self._found:
            dot_c = status_c = ok_c
            text = ('版本正常 · %s' % self._version) if self._version else '已安装'
            tip = ('版本满足要求（%s）' % req) if req else '已安装'
        else:
            dot_c = status_c = warn_c if info.get('optional') else err_c
            text = '未安装'
            tip = (('%s；' % req) if req else '') + '点击直接安装'

        self.dot.setStyleSheet(
            "background-color: %s; border-radius: 4px;" % dot_c)
        self.status_label.setText(text)
        self.status_label.setStyleSheet("color: %s;" % status_c)
        self.status_label.setToolTip(tip)
        self.name_label.setToolTip(tip)
        self.setToolTip(tip)

        self.install_btn.setVisible(self._state != 'ok')
        self.install_btn.setEnabled(self._actionable)
        self.install_btn.setText(
            '安装中' if self._installing
            else ('更新' if self._state == 'outdated' else '安装'))
        self.install_btn.setToolTip(
            '正在安装…' if self._installing else '直接运行：\n%s' % cmd)
        self.setCursor(Qt.CursorShape.PointingHandCursor if self._actionable
                       else Qt.CursorShape.ArrowCursor)

        if self.optional_pill is not None:
            if dark:
                pill_css = ("color:#c8c8c8; background:rgba(255,255,255,0.08);"
                            " border:1px solid rgba(255,255,255,0.14);")
            else:
                pill_css = ("color:#666666; background:rgba(0,0,0,0.045);"
                            " border:1px solid rgba(0,0,0,0.08);")
            self.optional_pill.setStyleSheet(
                "padding: 0px 6px; border-radius: 8px; font-size: 11px; " + pill_css)

        hover = ''
        if self._actionable:
            hover = ("QWidget#dep_row:hover { background: %s; }"
                     % ("rgba(255,255,255,0.07)" if dark else "rgba(0,0,0,0.04)"))
        self.setStyleSheet(
            "QWidget#dep_row { background: transparent; border-radius: 6px; } " + hover)

    def apply_theme(self):
        self._apply_state()


# ============================================================
# 局域网访问二维码
# ============================================================
class QRCodeWidget(QWidget):
    """把 QR 码矩阵绘制成黑白方块（固定白底黑块，暗色主题下也能扫）。"""

    def __init__(self, text='', parent=None):
        super().__init__(parent)
        self._matrix = []
        self.setFixedSize(236, 236)
        if text:
            self.set_text(text)

    def set_text(self, text):
        try:
            self._matrix = qr_matrix(text)
        except Exception as e:
            log.warning("生成二维码失败: %s", e)
            self._matrix = []
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor('#ffffff'))
        matrix = self._matrix
        if not matrix:
            painter.end()
            return
        n = len(matrix)
        border = 4   # 标准静区：4 个模块宽
        total = n + border * 2
        scale = min(self.width(), self.height()) / float(total)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor('#000000'))
        for y, row in enumerate(matrix):
            for x, dark in enumerate(row):
                if not dark:
                    continue
                x0 = int(round((x + border) * scale))
                x1 = int(round((x + border + 1) * scale))
                y0 = int(round((y + border) * scale))
                y1 = int(round((y + border + 1) * scale))
                painter.drawRect(x0, y0, x1 - x0, y1 - y0)
        painter.end()


class LanQrDialog(MessageBoxBase):
    """局域网访问二维码弹窗：手机扫码直接打开仪表盘并自动登录。"""

    def __init__(self, url, has_token, parent=None):
        super().__init__(parent)
        self._url = url
        self.yesButton.hide()
        self.cancelButton.setText("关闭")
        self.cancelButton.setMinimumWidth(80)
        self.widget.setFixedWidth(400)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(10)
        icon = IconWidget(FIF.QRCODE.icon(), self)
        icon.setFixedSize(28, 28)
        header.addWidget(icon, 0, Qt.AlignmentFlag.AlignVCenter)
        title = SubtitleLabel("手机扫码访问", self)
        _f = title.font()
        _f.setPixelSize(16)
        title.setFont(_f)
        header.addWidget(title, 1, Qt.AlignmentFlag.AlignVCenter)
        close_btn = TransparentToolButton(FIF.CLOSE, self)
        close_btn.setFixedSize(28, 28)
        close_btn.setToolTip("关闭")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self.reject)
        header.addWidget(close_btn, 0, Qt.AlignmentFlag.AlignTop)
        self.viewLayout.addLayout(header)

        qr = QRCodeWidget(url, self)
        qr_row = QHBoxLayout()
        qr_row.setContentsMargins(0, 4, 0, 4)
        qr_row.addStretch(1)
        qr_row.addWidget(qr)
        qr_row.addStretch(1)
        self.viewLayout.addLayout(qr_row)

        if has_token:
            hint_text = ("手机连接同一局域网后扫码即可打开仪表盘，二维码已包含访问密钥，"
                         "扫码后自动登录。请勿把二维码或链接分享给他人。")
        else:
            hint_text = "手机连接同一局域网后扫码即可打开仪表盘（当前未开启访问密钥）。"
        hint = CaptionLabel(hint_text, self)
        hint.setWordWrap(True)
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.viewLayout.addWidget(hint)

        url_row = QHBoxLayout()
        url_row.setContentsMargins(0, 0, 0, 0)
        url_row.setSpacing(8)
        edit = LineEdit(self)
        edit.setText(url)
        edit.setCursorPosition(0)
        edit.setReadOnly(True)
        edit.setFont(QFont("Consolas", 10))
        edit.setToolTip(url)
        url_row.addWidget(edit, 1)
        self._copy_btn = PushButton("复制", self)
        self._copy_btn.setFixedHeight(30)
        self._copy_btn.setToolTip("复制完整链接（含访问密钥）")
        self._copy_btn.clicked.connect(self._copy_url)
        url_row.addWidget(self._copy_btn)
        self.viewLayout.addLayout(url_row)
        self.viewLayout.addStretch(1)

    def _copy_url(self):
        clip = QGuiApplication.clipboard()
        if clip:
            clip.setText(self._url)
        try:
            self._copy_btn.setText("已复制")
        except RuntimeError:
            return
        QTimer.singleShot(1200, self._reset_copy_btn)

    def _reset_copy_btn(self):
        try:
            self._copy_btn.setText("复制")
        except RuntimeError:
            pass


# ============================================================
# 主页
# ============================================================
class HomePageWidget(QWidget):
    """主页面 —— 左侧主内容（头部 + 搜索 + 模块网格）+ 右侧数据接口 / 依赖状态栏。

    左栏顶部一张卡片集中展示应用图标、名称、版本，以及「项目信息」
    「使用说明」两个入口：点击仍分别打开 `ProjectInfoDialog` 与可滚动的
    `ManualDialog`，功能与原来的整行入口卡完全一致，但不再各占一行。

    右栏固定展示「数据接口」与「依赖状态」两张卡片（与滚动区分离，不随
    模块列表滚动）；数据接口插件缺失时只隐藏数据接口卡片，依赖状态卡片
    仍在，方便直接看到缺了哪些依赖。

    模块区保留资源管理器磁贴风格：中性图标徽章 + 模块名 + 简短说明
    + 右上角图钉（置顶）。网格由 SafeAdaptiveFlowLayout 驱动，随窗口
    宽度自动换行铺满；图钉状态持久化在 app_config.json 的
    General.PinnedModules。
    """

    module_clicked = Signal(str)
    # 数据接口状态变化（网页端切换「局域网访问」后服务会重启）：由插件在
    # Flask 请求线程里 emit，经 Qt 队列投递回 GUI 线程刷新数据接口卡片
    data_state_changed = Signal()

    def __init__(self):
        super().__init__()
        self._modules = []  # [(icon, name, category, icon_svg, desc), ...]
        self._tiles = {}    # name -> ModuleFolderTile（磁贴跨重建复用）
        self._project_dialog = None  # 项目信息卡片（首次打开时创建并复用）
        self._manual_dialog = None   # 操作说明弹窗（首次打开时创建并复用）
        # 自绘 Gitee / GitCode logo（FluentWidgets 没有内置）
        self._img_dir = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "assets", "images")
        # 头部卡片与数量胶囊（主题切换时统一重刷中性色）
        self._hero = None
        self._version_pill = None
        self._count_pills = []
        self._data_rail = None  # 右栏容器（数据接口 + 依赖状态两张卡片）
        self._deps_card = None
        self._dep_rows = []      # DependencyRow 列表
        self._dep_summary = None
        self._dep_refresh_btn = None
        self._dep_install_proc = None   # 正在运行的 pip QProcess（同时只允许一个）
        self._dep_install_key = None
        self._dep_install_label = ''
        self._dep_install_log = []
        # 磁贴运行状态：由主窗口注入状态提供函数，仅主页可见时轮询
        self._state_provider = None
        self._runtime_states = {}
        self._state_timer = QTimer(self)
        self._state_timer.setInterval(600)
        self._state_timer.timeout.connect(self._refresh_tile_states)
        self._rail_narrow = None   # 右栏是否已折叠到下方（窄窗口适配）
        self.data_state_changed.connect(self._refresh_data_card)
        self.init_ui()
        self._apply_responsive_layout()

    def set_modules(self, modules):
        """设置模块列表并重建模块卡片区域。

        Args:
            modules: list of (icon, name, category, icon_info[, desc])
        """
        self._modules = modules
        self._rebuild_module_cards()

    def set_state_provider(self, provider):
        """注入模块运行状态查询函数（返回 {模块名: (connected, collecting)}）。"""
        self._state_provider = provider
        self._refresh_tile_states()
        if self.isVisible():
            self._state_timer.start()

    def _refresh_tile_states(self):
        """轮询各模块内核状态并刷新磁贴状态点。"""
        provider = self._state_provider
        if provider is None:
            return
        try:
            states = provider() or {}
        except Exception as e:
            log.warning("获取模块运行状态失败: %s", e)
            return
        if states == self._runtime_states:
            return
        self._runtime_states = dict(states)
        for name, tile in self._tiles.items():
            connected, collecting = states.get(name, (False, False))
            try:
                tile.set_runtime_state(connected, collecting)
            except RuntimeError:
                continue

    def _focus_adjacent_tile(self, tile, key):
        """方向键焦点导航：在可见磁贴中找当前方向上最近的磁贴并聚焦。"""
        tiles = [t for t in self._tiles.values() if t.isVisible()]
        if len(tiles) < 2:
            return False
        origin = tile.mapTo(self.content, tile.rect().center())
        best, best_score = None, None
        for cand in tiles:
            if cand is tile:
                continue
            c = cand.mapTo(self.content, cand.rect().center())
            dx, dy = c.x() - origin.x(), c.y() - origin.y()
            if key == Qt.Key.Key_Left:
                if dx >= -1:
                    continue
                score = -dx + abs(dy) * 3
            elif key == Qt.Key.Key_Right:
                if dx <= 1:
                    continue
                score = dx + abs(dy) * 3
            elif key == Qt.Key.Key_Up:
                if dy >= -1:
                    continue
                score = -dy + abs(dx) * 3
            else:
                if dy <= 1:
                    continue
                score = dy + abs(dx) * 3
            if best_score is None or score < best_score:
                best, best_score = cand, score
        if best is None:
            return False
        best.setFocus(Qt.FocusReason.TabFocusReason)
        return True

    def showEvent(self, event):
        """主页显示时立即刷新并启动状态轮询。"""
        super().showEvent(event)
        if self._state_provider is not None:
            self._refresh_tile_states()
            if not self._state_timer.isActive():
                self._state_timer.start()

    def hideEvent(self, event):
        """主页隐藏时停止轮询，避免后台空转。"""
        super().hideEvent(event)
        self._state_timer.stop()

    def init_ui(self):
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # 主体两栏：左侧为可滚动主内容（头部 + 搜索 + 模块网格），右侧为固定的
        # 「数据接口」栏；插件缺失时整栏隐藏，左侧自动铺满
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self._body_layout = body

        self.scroll = SmoothScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet(scroll_area_style())

        self.content = QWidget()
        self.content.setObjectName("home_content")
        # 只给页面容器本身铺背景：裸样式会级联到卡片内部的 QWidget / QLabel，
        # 在白色卡片上留下灰色文字底（数据接口展开行、磁贴标题都受影响）
        self.content.setStyleSheet(
            "QWidget#home_content { background: %s; }"
            % _theme_colors()['page_bg'])
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(28, 18, 28, 24)
        self.content_layout.setSpacing(14)

        # ========== 应用信息头部（项目信息 / 使用说明入口） ==========
        self.content_layout.addWidget(self._build_hero())

        # ========== 搜索栏（Ctrl+K 聚焦，输入即过滤模块） ==========
        self.content_layout.addWidget(self._build_search_bar())
        self._empty_state = QWidget(self.content)
        empty_row = QHBoxLayout(self._empty_state)
        empty_row.setContentsMargins(2, 0, 2, 0)
        empty_row.setSpacing(10)
        self._empty_hint = CaptionLabel(
            "没有找到匹配的模块，试试其他关键词", self._empty_state)
        self._empty_hint.setTextFormat(Qt.TextFormat.PlainText)
        empty_row.addWidget(self._empty_hint)
        self._empty_clear_btn = PushButton("清除搜索", self._empty_state)
        self._empty_clear_btn.setFixedHeight(28)
        self._empty_clear_btn.setToolTip("清空搜索词并恢复全部模块")
        self._empty_clear_btn.clicked.connect(self._clear_search)
        empty_row.addWidget(self._empty_clear_btn)
        empty_row.addStretch(1)
        self._empty_state.setVisible(False)
        self.content_layout.addWidget(self._empty_state)

        # ========== 传感器模块（图标磁贴网格，按物理/化学分组） ==========
        self._phys_title = self._build_section_header("物理实验模块")
        self._chem_title = self._build_section_header("化学实验模块")

        # isTight=True：搜索时隐藏的磁贴不占布局位置，网格立即重排
        self._phys_flow = SafeAdaptiveFlowLayout(isTight=True)
        self._phys_flow.setHorizontalSpacing(10)
        self._phys_flow.setVerticalSpacing(10)
        self._phys_flow.setWidgetMinimumWidth(184)

        self._chem_flow = SafeAdaptiveFlowLayout(isTight=True)
        self._chem_flow.setHorizontalSpacing(10)
        self._chem_flow.setVerticalSpacing(10)
        self._chem_flow.setWidgetMinimumWidth(184)

        self.content_layout.addWidget(self._phys_title)
        self.content_layout.addLayout(self._phys_flow)
        self.content_layout.addSpacing(10)
        self.content_layout.addWidget(self._chem_title)
        self.content_layout.addLayout(self._chem_flow)

        # 分组标题是在头部之后创建的，统一在这里补一次主题装饰色
        self._apply_theme_styles()
        self.content_layout.addStretch()
        self.scroll.setWidget(self.content)
        body.addWidget(self.scroll, 1)

        # ========== 右栏：数据接口卡片（插件存在时才显示；见 _refresh_data_card） ==========
        self._data_rail = QWidget(self)
        self._data_rail.setObjectName("home_data_rail")
        self._data_rail.setFixedWidth(380)
        rail_layout = QVBoxLayout(self._data_rail)
        rail_layout.setContentsMargins(0, 18, 20, 24)
        rail_layout.setSpacing(12)
        self._rail_layout = rail_layout
        self._data_card = self._build_data_card()
        rail_layout.addWidget(self._data_card)
        rail_layout.addWidget(self._build_deps_card())
        rail_layout.addStretch(1)
        body.addWidget(self._data_rail)

        main_layout.addLayout(body)

    #: 窗口内容宽度低于此值时，右栏（数据接口 + 依赖状态）折叠到模块区下方
    #: （左栏三列磁贴约需 660px + 右栏 380px，再窄会挤压磁贴）
    HOME_NARROW_WIDTH = 1000

    def resizeEvent(self, event):
        """窗口尺寸变化时切换右栏位置（右侧固定栏 / 下方折叠）。"""
        super().resizeEvent(event)
        self._apply_responsive_layout()

    def _apply_responsive_layout(self):
        """窄窗口时把右栏折叠到模块区下方，宽窗口时恢复右侧固定栏。"""
        rail = getattr(self, '_data_rail', None)
        if rail is None:
            return
        narrow = self.width() < self.HOME_NARROW_WIDTH
        if narrow == self._rail_narrow:
            return
        self._rail_narrow = narrow
        if narrow:
            # 从两栏主体移出，插到模块网格下方（滚动区末尾 stretch 之前）
            self._body_layout.removeWidget(rail)
            rail.setMinimumWidth(0)
            rail.setMaximumWidth(16777215)
            self._rail_layout.setContentsMargins(0, 6, 0, 0)
            self.content_layout.insertWidget(
                max(0, self.content_layout.count() - 1), rail)
        else:
            # 从滚动内容中移出，放回主体右侧并恢复固定宽度
            self.content_layout.removeWidget(rail)
            self._rail_layout.setContentsMargins(0, 18, 20, 24)
            rail.setFixedWidth(380)
            self._body_layout.addWidget(rail)
        rail.show()
        self.content_layout.activate()
        self.content.updateGeometry()
        self._apply_theme_styles()

    def _build_search_bar(self):
        """模块搜索栏：Ctrl+K 聚焦，输入即过滤磁贴，Esc 清空。"""
        bar = QWidget(self)
        row = QHBoxLayout(bar)
        row.setContentsMargins(2, 0, 2, 0)
        row.setSpacing(10)

        self._search_edit = HomeSearchEdit(bar)
        self._search_edit.setFixedWidth(320)
        self._search_edit.textChanged.connect(self._apply_search_filter)
        self._search_edit.returnPressed.connect(self._open_first_match)
        esc = QShortcut(QKeySequence("Esc"), self._search_edit)
        esc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        esc.activated.connect(self._clear_search)
        row.addWidget(self._search_edit)
        self._search_summary = CaptionLabel("共 0 个模块", bar)
        row.addWidget(self._search_summary)
        row.addStretch(1)
        return bar

    def focus_search(self):
        """聚焦搜索框并全选，供主窗口的 Ctrl+K 快捷键调用。"""
        self._search_edit.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self._search_edit.selectAll()

    def _clear_search(self):
        """清空搜索并取消焦点，恢复全部模块磁贴。"""
        self._search_edit.clear()
        self._search_edit.clearFocus()
        self._search_edit._sync_kbd_hint()

    def _apply_search_filter(self, text=''):
        """按关键词过滤磁贴：匹配模块名、说明、分组名与别名，忽略大小写。"""
        raw = (text or '').strip()
        needle = raw.lower()
        cats = {m[1]: m[2] for m in self._modules}
        counts = {'physics': 0, 'chemistry': 0}
        for name, tile in self._tiles.items():
            cat = cats.get(name, 'physics')
            desc = getattr(tile, '_desc', '')
            cat_text = '物理实验' if cat == 'physics' else '化学实验'
            aliases = _MODULE_SEARCH_ALIASES.get(name, ())
            hay = ' '.join((name, desc, cat_text) + tuple(aliases)).lower()
            match = (not needle) or (needle in hay)
            tile.setVisible(match)
            if not match:
                tile.set_search_match('', '')
                continue
            counts[cat] = counts.get(cat, 0) + 1
            if not needle or needle in name.lower():
                tile.set_search_match(raw, '')
                continue
            # 名称未命中：在别名/分组/说明里找一个匹配片段作为提示
            hint = ''
            for kw in aliases:
                if needle in kw.lower():
                    hint = kw
                    break
            if not hint and needle in cat_text.lower():
                hint = cat_text
            if not hint and needle in desc.lower():
                hint = _match_snippet(desc, raw)
            tile.set_search_match(raw, hint)

        for header, flow, cat in (
            (self._phys_title, self._phys_flow, 'physics'),
            (self._chem_title, self._chem_flow, 'chemistry'),
        ):
            header.setVisible(counts[cat] > 0)
            header._count_label.setText('%d 个' % counts[cat])
            flow.invalidate()

        total = counts['physics'] + counts['chemistry']
        self._search_summary.setText(
            ("找到 %d 个模块" % total) if needle else ("共 %d 个模块" % total))
        if needle and total == 0:
            shown = raw if len(raw) <= 24 else raw[:24] + '…'
            self._empty_hint.setText(
                '没有找到匹配「%s」的模块，试试其它关键词' % shown)
        self._empty_state.setVisible(bool(needle) and total == 0)
        self.content_layout.activate()

    def _open_first_match(self):
        """回车打开当前搜索结果中的第一个模块（按置顶与分组顺序）。"""
        if not self._search_edit.text().strip():
            return
        pinned = set(app_cfg.pinnedModules.value or [])
        for cat in ('physics', 'chemistry'):
            mods = [m for m in self._modules if m[2] == cat]
            mods.sort(key=lambda m: (0 if m[1] in pinned else 1, m[1]))
            for mod in mods:
                tile = self._tiles.get(mod[1])
                if tile is not None and tile.isVisible():
                    self.on_module_clicked(mod[1])
                    return

    def _build_hero(self):
        """应用信息头部：图标 + 名称/版本 + 项目信息/使用说明入口。"""
        hero = QWidget(self)
        hero.setObjectName("home_hero")
        row = QHBoxLayout(hero)
        row.setContentsMargins(22, 16, 18, 16)
        row.setSpacing(16)

        icon_path = os.path.join(self._img_dir, "icon.ico")
        app_icon = QIcon(icon_path)
        if app_icon.isNull():
            app_icon = FIF.INFO.icon()
        logo = IconWidget(app_icon, hero)
        logo.setFixedSize(56, 56)
        row.addWidget(logo, 0, Qt.AlignmentFlag.AlignVCenter)

        col = QVBoxLayout()
        col.setSpacing(3)
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        title_row.addWidget(SubtitleLabel("PhysChem-DigitizerP", hero))
        self._version_pill = CaptionLabel("v%s" % APP_VERSION, hero)
        self._version_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._version_pill.setFixedHeight(20)
        title_row.addWidget(self._version_pill)
        title_row.addStretch(1)
        col.addLayout(title_row)
        col.addWidget(CaptionLabel(
            "低成本 · 高精度 物理化学实验数据采集系统", hero))
        row.addLayout(col, 1)

        project_btn = TransparentPushButton(FIF.INFO, "项目信息", hero)
        project_btn.setFixedHeight(34)
        project_btn.setIconSize(QSize(16, 16))
        project_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        project_btn.setToolTip("查看项目简介与 GitHub / Gitee / GitCode 仓库地址")
        project_btn.clicked.connect(self._open_project_dialog)
        row.addWidget(project_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        manual_btn = TransparentPushButton(FIF.BOOK_SHELF, "使用说明", hero)
        manual_btn.setFixedHeight(34)
        manual_btn.setIconSize(QSize(16, 16))
        manual_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        manual_btn.setToolTip("打开使用说明书（可滚动阅读）")
        manual_btn.clicked.connect(self._open_manual_dialog)
        row.addWidget(manual_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        self._hero = hero
        self._apply_theme_styles()
        return hero

    def _build_section_header(self, title):
        """分组标题：标题 + 模块数量胶囊。"""
        header = QWidget(self)
        row = QHBoxLayout(header)
        row.setContentsMargins(2, 4, 2, 0)
        row.setSpacing(8)

        label = StrongBodyLabel(title, header)
        # 只改字体大小，不用 QSS 覆盖：Fluent 标签的颜色规则随主题自动切换，
        # 整体 setStyleSheet 会把深色模式下的白色文字覆盖成黑色
        _f = label.font()
        _f.setPixelSize(16)
        _f.setBold(True)
        label.setFont(_f)
        row.addWidget(label, 0, Qt.AlignmentFlag.AlignVCenter)

        pill = CaptionLabel("0 个", header)
        pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pill.setFixedHeight(20)
        row.addWidget(pill, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addStretch(1)

        self._count_pills.append(pill)
        header._count_label = pill
        return header

    def _apply_theme_styles(self):
        """按当前主题刷新头部背景、版本胶囊与数量胶囊（统一中性灰）。"""
        c = _theme_colors()
        dark = isDarkTheme()
        subtle = "rgba(255, 255, 255, 24)" if dark else "rgba(0, 0, 0, 14)"
        softer = "rgba(255, 255, 255, 20)" if dark else "rgba(0, 0, 0, 10)"

        if self._hero is not None:
            self._hero.setStyleSheet(
                "QWidget#home_hero {"
                "  background: %s;"
                "  border: 1px solid %s;"
                "  border-radius: 14px;"
                "}" % (c['card_bg'], c['card_border']))
        if self._data_rail is not None:
            # 右栏底色与页面一致，左侧一条细线与主内容分隔
            self._data_rail.setStyleSheet(
                "QWidget#home_data_rail {"
                "  background: %s;"
                "  border-left: 1px solid %s;"
                "}" % (c['page_bg'], c['card_border']))
        if self._version_pill is not None:
            self._version_pill.setStyleSheet(
                "padding: 1px 8px; border-radius: 9px; background: %s;"
                "color: %s;" % (subtle, c['text_secondary']))
        for pill in self._count_pills:
            pill.setStyleSheet(
                "padding: 1px 8px; border-radius: 9px; background: %s;"
                "color: %s;" % (softer, c['text_secondary']))

    def _open_project_dialog(self):
        """打开「项目信息」卡片（弹窗，复用同一实例）。"""
        if self._project_dialog is None:
            self._project_dialog = ProjectInfoDialog(self.window())
        self._project_dialog.refresh()
        self._project_dialog.exec()

    def _open_manual_dialog(self):
        """打开「使用说明」弹窗（复用同一实例，打开前同步当前主题）。"""
        if self._manual_dialog is None:
            self._manual_dialog = ManualDialog(self.window())
        self._manual_dialog.apply_theme()
        self._manual_dialog.exec()

    def set_data_plugin(self, plugin):
        """注入数据接口插件（None = 插件缺失，整张卡片不显示）。"""
        self._data_plugin = plugin
        if plugin is not None:
            # 网页端也能切「局域网访问」：服务重启后从 Flask 线程发信号，
            # 经队列回到 GUI 线程刷新卡片（不能直接跨线程操作控件）
            plugin.on_state_change = self.data_state_changed.emit
        self._refresh_data_card()

    def _build_data_card(self):
        """数据接口可折叠卡片（放在主页右栏，默认展开）。

        展开时显示运行状态 / 地址 / 密钥 / 局域网 / 鉴权 / 打开仪表盘等完整内容，
        右上角箭头仍可折叠成一条状态栏；服务生命周期只由开关决定，与卡片展开
        状态解耦。
        """
        card = FluentCard("数据接口", expanded=True, icon=FIF.IOT)
        self._data_card = card  # 先持有引用，供构建过程中的 _make_addr_row 等使用
        self._restart_busy = False

        # ---- header 右侧：状态点 + 状态文字 + 打开仪表盘 + 启停开关（折叠时可见） ----
        # 状态点与文字合成一个控件再挂到 header：右栏较窄，避免原生
        # add_header_widget 的 19px 档间距把标题挤掉
        self._data_status_dot = QLabel(card)
        self._data_status_dot.setFixedSize(10, 10)
        self._data_status_text = CaptionLabel("未运行", card)
        status_box = QWidget(card)
        status_lay = QHBoxLayout(status_box)
        status_lay.setContentsMargins(0, 0, 0, 0)
        status_lay.setSpacing(6)
        status_lay.addWidget(self._data_status_dot)
        status_lay.addWidget(self._data_status_text)
        status_lay.addStretch(1)
        # 服务运行时在折叠态直接给一个打开仪表盘的入口，无需展开卡片
        self._open_dash_btn = TransparentToolButton(FIF.GLOBE, card)
        self._open_dash_btn.setFixedSize(28, 28)
        self._open_dash_btn.setIconSize(QSize(16, 16))
        self._open_dash_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._open_dash_btn.setToolTip("在浏览器打开数据仪表盘")
        self._open_dash_btn.clicked.connect(self._open_browser)
        self._open_dash_btn.setVisible(False)
        self._sw_server = SwitchButton("")
        # 卡片标题已经写明「数据接口」，开关内不再重复文字，只保留状态色
        self._sw_server.setOnText("")
        self._sw_server.setOffText("")
        self._sw_server.setToolTip("开启 / 关闭数据接口")
        self._sw_server.checkedChanged.connect(self._on_server_switch)
        card.add_header_widget(status_box)
        card.add_header_widget(self._open_dash_btn)
        card.add_header_widget(self._sw_server)

        # ---- 内容区（展开后显示） ----
        intro = CaptionLabel("把实验数据开放给 AI Agent 与浏览器仪表盘")
        intro.setWordWrap(True)
        card.add_widget(intro)

        self._addr_rows = {}
        self._addr_rows['local'] = self._make_addr_row(
            "本机", self._local_url(), copy=True)
        self._lan_row = self._make_addr_row(
            "局域网", self._lan_url(), copy=True)
        self._addr_rows['lan'] = self._lan_row
        self._token_row = self._make_addr_row(
            "局域网密钥", '', copy=True, regen=True)  # 局域网+鉴权都开启才显示

        self._sw_lan = SwitchButton("局域网访问")
        self._sw_lan.setOnText("局域网访问")
        self._sw_lan.checkedChanged.connect(self._on_lan_switch)
        card.add_widget(self._sw_lan)

        self._sw_auth = SwitchButton("局域网访问需密钥")
        self._sw_auth.setOnText("局域网访问需密钥")
        self._sw_auth.setToolTip(
            "本机回环访问始终免密钥；开启后局域网设备必须带密钥才能读写")
        self._sw_auth.setChecked(bool(app_cfg.serverAuth.value))
        self._sw_auth.checkedChanged.connect(self._on_auth_switch)
        card.add_widget(self._sw_auth)

        self._sw_autostart = SwitchButton("启动时自动开启")
        self._sw_autostart.setOnText("启动时自动开启")
        self._sw_autostart.setToolTip(
            "程序启动后自动在 127.0.0.1 上开启数据接口（仅本机，不对局域网开放）")
        self._sw_autostart.setChecked(bool(app_cfg.serverAutoStart.value))
        self._sw_autostart.checkedChanged.connect(self._on_autostart_switch)
        card.add_widget(self._sw_autostart)

        # ---- 打开仪表盘（仅服务运行中可见） ----
        # 说明文字与按钮合并成一个按钮：点击即用默认浏览器打开仪表盘，
        # 不再需要跑到行尾去点「打开仪表盘」。
        open_row = QHBoxLayout()
        open_row.setSpacing(8)
        self._open_btn = PushButton(FIF.GLOBE, "在浏览器打开")
        self._open_btn.setToolTip("用默认浏览器打开数据仪表盘（自动带上访问密钥）")
        self._open_btn.clicked.connect(self._open_browser)
        open_row.addWidget(self._open_btn)
        # 手机扫码：开启局域网访问后才显示，二维码内含访问密钥可直接登录
        self._qr_btn = PushButton(FIF.QRCODE, "手机扫码")
        self._qr_btn.setToolTip("显示二维码，手机扫码直接打开仪表盘")
        self._qr_btn.clicked.connect(self._show_lan_qr)
        self._qr_btn.setVisible(False)
        open_row.addWidget(self._qr_btn)
        open_row.addStretch()
        self._open_row = QWidget()
        self._open_row.setLayout(open_row)
        card.add_widget(self._open_row)

        # ---- flask 未装提示（默认隐藏） ----
        self._hint = CaptionLabel("")
        self._hint.setVisible(False)
        card.add_widget(self._hint)

        # 行距放宽一点，地址/开关行不至于太挤；内容齐了重算一次卡片高度
        card.body.setContentsMargins(20, 12, 20, 16)
        card.body.setSpacing(12)
        card._adjustViewSize()
        return card

    def _build_deps_card(self):
        """右栏「依赖状态」卡片：显示版本是否符合要求，支持复制命令与一键安装。"""
        card = FluentCard("依赖状态", expanded=True, icon=FIF.LIBRARY)
        self._deps_card = card
        self._dep_rows = []

        for info in _HOME_DEPENDENCIES:
            found, ver = probe_dependency(info['module'], info['dists'])
            row = DependencyRow(info, found, ver, card)
            row.installRequested.connect(self._install_dependency)
            row.copyRequested.connect(self._copy_to_clipboard)
            self._dep_rows.append(row)
            card.add_widget(row)

        summary = CaptionLabel("", card)
        summary.setToolTip("已安装且版本满足要求的依赖数量")
        card.add_header_widget(summary)
        self._dep_summary = summary
        self._dep_refresh_btn = TransparentToolButton(FIF.SYNC, card)
        self._dep_refresh_btn.setFixedSize(28, 28)
        self._dep_refresh_btn.setIconSize(QSize(15, 15))
        self._dep_refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._dep_refresh_btn.setToolTip("重新检测依赖（安装完成后可手动刷新）")
        self._dep_refresh_btn.clicked.connect(self._refresh_deps_card)
        card.add_header_widget(self._dep_refresh_btn)

        card.body.setContentsMargins(20, 4, 20, 12)
        card.body.setSpacing(4)
        card._adjustViewSize()
        self._update_deps_summary()
        return card

    def _update_deps_summary(self):
        """更新标题栏「已满足 / 总数」胶囊。"""
        if self._dep_summary is None:
            return
        ok_count = sum(
            1 for row in self._dep_rows if getattr(row, '_state', '') == 'ok')
        self._dep_summary.setText(
            "%d / %d 已满足" % (ok_count, len(self._dep_rows)))

    def _refresh_deps_card(self, *_):
        """重新探测全部依赖并刷新状态（手动刷新/安装结束后调用）。"""
        for row in self._dep_rows:
            info = row.info
            found, ver = probe_dependency(info['module'], info['dists'])
            installing = (self._dep_install_proc is not None
                          and row.key == self._dep_install_key)
            row.set_state(found, ver, installing=installing)
        self._update_deps_summary()
        if self._dep_refresh_btn is not None:
            self._dep_refresh_btn.setEnabled(self._dep_install_proc is None)
        if self._deps_card is not None:
            try:
                self._deps_card._adjustViewSize()
            except Exception:
                pass
        return True

    def _install_dependency(self, key):
        """点击依赖行/安装按钮：直接异步执行当前解释器的 pip install。"""
        row = next((r for r in self._dep_rows if r.key == key), None)
        if row is None:
            return
        if self._dep_install_proc is not None:
            InfoBar.info(
                title="安装进行中", content="请等待当前依赖安装完成",
                duration=2500, position=InfoBarPosition.TOP,
                parent=self.window())
            return
        if getattr(sys, 'frozen', False):
            InfoBar.warning(
                title="无法在打包版内安装",
                content="请点击复制按钮，在终端执行安装命令",
                duration=4500, position=InfoBarPosition.TOP,
                parent=self.window())
            return

        spec = row.info['spec']
        cmd = _pip_install_command(spec)
        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        proc.readyReadStandardOutput.connect(self._read_dep_install_output)
        proc.finished.connect(self._on_dep_install_finished)
        proc.errorOccurred.connect(self._on_dep_install_error)

        self._dep_install_proc = proc
        self._dep_install_key = key
        self._dep_install_label = row.info['label']
        self._dep_install_log = []

        row.set_state(row._found, row._version, installing=True)
        self._update_deps_summary()
        if self._dep_refresh_btn is not None:
            self._dep_refresh_btn.setEnabled(False)
        InfoBar.info(
            title="正在安装 %s" % row.info['label'], content=spec,
            duration=2500, position=InfoBarPosition.TOP,
            parent=self.window())
        log.info("开始安装依赖: %s（%s）", row.info['label'], cmd)
        proc.start(sys.executable, ['-m', 'pip', 'install', spec])

    def _read_dep_install_output(self):
        """收集 pip 输出（合并 stderr），用于失败时展示原因。"""
        proc = self._dep_install_proc
        if proc is None:
            return
        try:
            data = bytes(proc.readAllStandardOutput())
        except Exception:
            return
        if data:
            self._dep_install_log.append(data.decode('utf-8', 'replace'))

    def _on_dep_install_error(self, *args):
        """QProcess 启动失败（如找不到 pip/解释器）时恢复界面。"""
        if self._dep_install_proc is None:
            return
        err = args[0] if args else None
        if err != QProcess.ProcessError.FailedToStart:
            return
        label = self._dep_install_label or self._dep_install_key or '依赖'
        proc = self._dep_install_proc
        self._dep_install_proc = None
        self._dep_install_key = None
        self._dep_install_log = []
        proc.deleteLater()
        log.warning("依赖安装无法启动 pip: %s", label)
        InfoBar.error(
            title="安装失败", content="%s：无法启动 pip" % label,
            duration=5000, position=InfoBarPosition.TOP,
            parent=self.window())
        self._refresh_deps_card()

    def _on_dep_install_finished(self, *args):
        """pip 执行结束：按退出码提示结果并重新检测依赖状态。"""
        if self._dep_install_proc is None:
            return
        self._read_dep_install_output()
        proc = self._dep_install_proc
        exit_code = args[0] if args else -1
        status = args[1] if len(args) > 1 else QProcess.ExitStatus.NormalExit
        output = ''.join(self._dep_install_log)
        label = self._dep_install_label or self._dep_install_key or '依赖'
        installed_key = self._dep_install_key
        ok = (exit_code == 0
              and status == QProcess.ExitStatus.NormalExit)
        proc.deleteLater()
        self._dep_install_proc = None
        self._dep_install_key = None
        self._dep_install_log = []
        if ok:
            log.info("依赖安装成功: %s\n%s", label, output[-2000:])
            # mcp 只由独立进程（flaskserver/mcp_server.py）使用，安装后启动即可用；
            # 其余依赖已在本进程导入/探测过，需要重启才能重新加载。
            if installed_key == 'mcp':
                done_msg = "mcp 已安装，可直接启动 MCP 服务（无需重启程序）"
            else:
                done_msg = "%s 已安装，重启程序后生效" % label
            InfoBar.success(
                title="安装完成",
                content=done_msg,
                duration=4000, position=InfoBarPosition.TOP,
                parent=self.window())
        else:
            tail = [ln.strip() for ln in output.splitlines() if ln.strip()]
            detail = tail[-1] if tail else ('pip 退出码 %s' % exit_code)
            if len(detail) > 160:
                detail = detail[:160] + '…'
            log.warning("依赖安装失败: %s (exit=%s)\n%s",
                        label, exit_code, output[-4000:])
            InfoBar.error(
                title="安装失败",
                content="%s 安装失败：%s" % (label, detail),
                duration=7000, position=InfoBarPosition.TOP,
                parent=self.window())
        self._refresh_deps_card()

    def _make_addr_row(self, name, url, copy=False, regen=False):
        """卡片内容区的一行「名称 + 只读地址 + 复制(+重生)」。

        复制按钮在点击时读取输入框当前文本（地址会随端口/密钥动态刷新）。
        """
        row = QWidget()
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        cap = CaptionLabel(name)
        cap.setFixedWidth(56)
        h.addWidget(cap)
        edit = LineEdit()
        edit.setText(url)
        edit.setCursorPosition(0)  # 右栏较窄，确保长地址从开头显示而不是停在末尾
        edit.setReadOnly(True)
        edit.setFont(QFont("Consolas", 10))
        h.addWidget(edit, stretch=1)
        if copy:
            btn = PushButton("复制")
            btn.setFixedHeight(30)
            btn.clicked.connect(
                lambda _=False, e=edit: self._copy_to_clipboard(e.text()))
            h.addWidget(btn)
        if regen:
            rbtn = PushButton("重生")
            rbtn.setFixedHeight(30)
            rbtn.clicked.connect(self._regen_token)
            h.addWidget(rbtn)
            self._token_regen_btn = rbtn
        row._edit = edit
        self._data_card.add_widget(row)
        return row

    def _refresh_data_card(self):
        """按插件可用性与服务状态刷新数据接口卡片（含动态显示规则）。"""
        plugin = getattr(self, '_data_plugin', None)
        if self._data_card is None:
            return
        # 只控制数据接口卡片显隐：右栏里还有「依赖状态」卡片，不能整栏隐藏
        self._data_card.setVisible(plugin is not None)
        if plugin is None:
            return
        ok, hint = plugin.available()
        running = plugin.is_running()
        color = "#2e7d32" if running else "#9e9e9e"
        self._data_status_dot.setStyleSheet(
            "background-color: %s; border-radius: 5px;" % color)
        # 折叠态只显示状态，完整地址在展开后的「本机」行里，避免头部过长
        self._data_status_text.setText("运行中" if running else "未运行")
        self._data_status_text.setToolTip(plugin.url if running else "")
        self._open_dash_btn.setVisible(running)
        self._open_dash_btn.setToolTip(
            ("在浏览器打开 %s" % plugin.url) if running
            else "数据接口未运行")
        # 开关状态回填（不发信号）
        self._sw_server.blockSignals(True); self._sw_server.setChecked(running); self._sw_server.blockSignals(False)
        self._sw_server.setEnabled(ok)
        lan_on = bool(app_cfg.serverLanAccess.value)
        self._sw_lan.blockSignals(True); self._sw_lan.setChecked(lan_on); self._sw_lan.blockSignals(False)
        self._sw_lan.setEnabled(ok)
        self._sw_autostart.blockSignals(True)
        self._sw_autostart.setChecked(bool(app_cfg.serverAutoStart.value))
        self._sw_autostart.blockSignals(False)
        self._sw_autostart.setEnabled(ok)
        # 局域网地址行：仅局域网开关 = 开 且有 IP
        lan_url = self._lan_url()
        lan_ready = bool(running and lan_on and lan_url)
        self._lan_row.setVisible(lan_on and bool(lan_url))
        self._lan_row._edit.setText(lan_url)
        self._lan_row._edit.setCursorPosition(0)
        # 手机扫码按钮：仅在服务运行 + 局域网访问开 + 有 IP 时显示
        self._qr_btn.setVisible(lan_ready)
        self._qr_btn.setToolTip(
            "显示二维码：手机扫码直接打开仪表盘"
            + ("并自动登录（二维码含访问密钥）"
               if bool(app_cfg.serverAuth.value) else ""))
        # 密钥行：只有「局域网开 + 鉴权开」才有意义——本机回环永远免密钥；
        # 局域网关着时端口只绑回环，令牌既用不上也不该打扰用户
        auth_on = bool(app_cfg.serverAuth.value)
        token_row_visible = running and lan_on and auth_on
        self._token_row.setVisible(token_row_visible)
        self._sw_auth.setEnabled(ok)
        self._sw_auth.setVisible(lan_on)
        # 只有真要展示时才去取令牌：plugin.token 在令牌为空时会现场生成并落盘，
        # 局域网关着时不该顺手生成一个用不上的密钥
        if token_row_visible:
            self._token_row._edit.setText(self._data_plugin.token or '')
            self._token_row._edit.setCursorPosition(0)
        # 「在浏览器打开」整行：仅服务运行中
        self._open_row.setVisible(running)
        # flask 未装提示
        self._hint.setText(hint)
        self._hint.setVisible(not ok)
        # 行显隐变了，重算卡片高度（否则展开高度停在旧行数，内容被截断）
        try:
            self._data_card._adjustViewSize()
        except Exception:
            pass

    # ---- 数据接口卡片：地址/URL 帮手 ----
    def _copy_to_clipboard(self, text: str):
        """把文本拷到系统剪贴板。"""
        clip = QGuiApplication.clipboard()
        if clip and text:
            clip.setText(text)

    def _local_url(self):
        return 'http://127.0.0.1:%s' % app_cfg.serverPort.value

    def _lan_url(self):
        ip = lan_ip()
        if not ip:
            return ''
        return 'http://%s:%s' % (ip, app_cfg.serverPort.value)

    def _lan_qr_url(self):
        """返回 (手机扫码 URL, 是否带访问密钥)。开启鉴权时自动附带 ?token=。"""
        url = self._lan_url()
        if not url:
            return '', False
        if bool(app_cfg.serverAuth.value):
            try:
                token = self._data_plugin.token or ''
            except Exception:
                token = ''
            if token:
                sep = '&' if '?' in url else '?'
                return '%s%stoken=%s' % (url, sep, quote(token, safe='')), True
        return url, False

    def _show_lan_qr(self):
        """弹出局域网访问二维码（含 token 时手机扫码直接登录）。"""
        if not self._data_plugin.is_running():
            return
        if not self._lan_url():
            InfoBar.warning(title="无法生成二维码", content="未检测到局域网地址",
                            duration=3000, position=InfoBarPosition.TOP,
                            parent=self.window())
            return
        if bool(app_cfg.serverAuth.value):
            self._ensure_lan_token()
        url, has_token = self._lan_qr_url()
        if not url:
            InfoBar.warning(title="无法生成二维码", content="未检测到局域网地址",
                            duration=3000, position=InfoBarPosition.TOP,
                            parent=self.window())
            return
        dialog = LanQrDialog(url, has_token, self.window())
        dialog.exec()

    # ---- 数据接口卡片：控件行为 ----
    def _on_server_switch(self, checked):
        """开 → 启动服务；关 → 停止。flask 未装时置灰不会进到这里。"""
        if self._restart_busy:
            return
        if checked:
            ok, msg = self._data_plugin.start(
                port=app_cfg.serverPort.value,
                allow_lan=app_cfg.serverLanAccess.value,
                enable_cors=app_cfg.serverCors.value)
            if not ok:
                InfoBar.error(title="启动失败", content=msg, duration=3000,
                              position=InfoBarPosition.TOP, parent=self.window())
                self._sw_server.blockSignals(True); self._sw_server.setChecked(False); self._sw_server.blockSignals(False)  # 回弹
        else:
            self._data_plugin.stop()
        self._refresh_data_card()

    def _on_lan_switch(self, checked):
        """切局域网：先风险确认，确认后写配置并重启服务以重新绑定网卡。"""
        if self._restart_busy:
            return
        ip = lan_ip()
        if checked and not ip:
            InfoBar.warning(title="无法开启", content="未检测到局域网网卡",
                            duration=3000, position=InfoBarPosition.TOP,
                            parent=self.window())
            self._sw_lan.blockSignals(True); self._sw_lan.setChecked(False); self._sw_lan.blockSignals(False)
            return
        if checked:
            box = MessageBox(
                "开启局域网访问？",
                "同一网络内的设备将能访问本机数据接口。\n"
                "本机访问始终免密钥；局域网设备默认需要密钥（见下方开关）。\n"
                "请仅在可信网络中开启。",
                self.window())
            if not box.exec():
                self._sw_lan.blockSignals(True); self._sw_lan.setChecked(False); self._sw_lan.blockSignals(False)
                return
            # 让局域网一开就有可用令牌：钩子会把令牌生成并写进配置，
            # 避免「开了局域网但鉴权行还没密钥」的空档
            self._ensure_lan_token()
        # 重启服务以重新绑定网卡；期间禁用相关开关防连点
        self._restart_busy = True
        switches = (self._sw_server, self._sw_lan, self._sw_auth,
                    self._sw_autostart)
        for sw in switches:
            sw.setEnabled(False)
        if self._data_plugin.is_running():
            # 统一走插件的 set_lan_access：与网页端共用同一条串行通道
            # （内部有防抢占锁 + 失败回滚），不要在这里自己 stop/start。
            # 也不能在调用前预写 app_cfg.serverLanAccess：插件靠它取
            # 「旧值」做失败回滚，提前写成新值会让回滚按新配置重绑。
            ok, msg = self._data_plugin.set_lan_access(bool(checked))
            if not ok:
                InfoBar.error(title="切换失败", content=msg, duration=3000,
                              position=InfoBarPosition.TOP, parent=self.window())
                # 回滚开关显示到配置的真实值
                self._sw_lan.blockSignals(True)
                self._sw_lan.setChecked(bool(app_cfg.serverLanAccess.value))
                self._sw_lan.blockSignals(False)
        else:
            # 服务未运行：只保存配置，下次启动按它绑定网卡
            qconfig.set(app_cfg.serverLanAccess, bool(checked))
        self._restart_busy = False
        for sw in switches:
            sw.setEnabled(True)
        self._refresh_data_card()

    def _on_auth_switch(self, checked):
        """切「局域网访问需密钥」开关：写配置并重启服务使其生效。"""
        if self._restart_busy:
            return
        app_cfg.serverAuth.value = bool(checked)
        self._restart_busy = True
        switches = (self._sw_server, self._sw_lan, self._sw_auth,
                    self._sw_autostart)
        for sw in switches:
            sw.setEnabled(False)
        if self._data_plugin.is_running():
            self._data_plugin.stop()
            ok, msg = self._data_plugin.start(
                port=app_cfg.serverPort.value,
                allow_lan=app_cfg.serverLanAccess.value,
                enable_cors=app_cfg.serverCors.value)
            if not ok:
                InfoBar.error(title="重启失败", content=msg, duration=3000,
                              position=InfoBarPosition.TOP, parent=self.window())
                self._sw_server.blockSignals(True); self._sw_server.setChecked(False); self._sw_server.blockSignals(False)
        self._restart_busy = False
        for sw in switches:
            sw.setEnabled(True)
        self._refresh_data_card()

    def _on_autostart_switch(self, checked):
        """「启动时自动开启」只写配置：本次运行的启停仍由服务开关决定。"""
        app_cfg.serverAutoStart.value = bool(checked)
        self._refresh_data_card()

    def _ensure_lan_token(self):
        """局域网访问打开时确保已有一枚令牌（仅生成一次，不覆盖已有密钥）。

        令牌只对非回环来源生效；本机访问永远免密钥，所以普通启动路径
        不会也不该触碰令牌。
        """
        plugin = getattr(self, '_data_plugin', None)
        if plugin is None:
            return
        try:
            if not plugin.token:
                plugin.regenerate_token()
        except Exception as e:
            log.warning("生成局域网访问密钥失败: %s", e)

    def _regen_token(self):
        """重生成局域网访问密钥（仅局域网+鉴权开启时可用），旧密钥立即失效。"""
        if not self._data_plugin.is_running():
            return
        token = self._data_plugin.regenerate_token()
        self._data_plugin.stop()
        self._data_plugin.start(port=app_cfg.serverPort.value,
                                allow_lan=app_cfg.serverLanAccess.value,
                                enable_cors=app_cfg.serverCors.value,
                                token=token)
        self._refresh_data_card()
        InfoBar.success(title="密钥已重生", content="旧密钥立即失效（本机访问不受影响）",
                        duration=2000, position=InfoBarPosition.TOP,
                        parent=self.window())

    def _open_browser(self):
        """用默认浏览器打开仪表盘。

        本机回环访问免密钥，地址里不再拼 ?token=（避免密钥留在浏览器历史里）；
        只有在本机通过局域网地址打开、且鉴权开启时才需要带上密钥。
        """
        url = self._data_plugin.url or self._local_url()
        if app_cfg.serverAuth.value and not url.startswith('http://127.0.0.1'):
            token = self._data_plugin.token or ''
            if token:
                sep = '&' if '?' in url else '?'
                url = f"{url}{sep}token={token}"
        QDesktopServices.openUrl(QUrl(url))

    def _autostart_data_server(self):
        """启动程序时自动开启本地数据接口（仅回环，不碰局域网）。

        只监听 127.0.0.1 意味着局域网连不上，因此不需要令牌、也不弹浏览器。
        配置里若显式打开了「局域网访问」，则按其设置启动（设置页也有一份开关，
        用户既然开了就是知情选择）。失败只提示不阻塞启动。
        """
        plugin = getattr(self, '_data_plugin', None)
        if plugin is None:
            return
        ok, hint = plugin.available()
        if not ok:
            log.info("数据接口未自动启动：%s", hint)
            return
        if plugin.is_running():
            return
        if not bool(app_cfg.serverAutoStart.value):
            return
        ok, msg = plugin.start(
            port=app_cfg.serverPort.value,
            allow_lan=app_cfg.serverLanAccess.value,
            enable_cors=app_cfg.serverCors.value)
        if ok:
            log.info("数据接口已自动启动（本机回环）: %s", msg)
        else:
            log.warning("数据接口自动启动失败: %s", msg)
            InfoBar.warning(title="数据接口未能自动开启", content=msg,
                            duration=4000, position=InfoBarPosition.TOP,
                            parent=self.window())
        self._refresh_data_card()

    def _load_platform_icon(self, svg_name, fallback=FIF.CODE):
        """加载本地 SVG 平台 logo，失败回退 FluentIcon。"""
        path = os.path.join(self._img_dir, svg_name)
        pix = QPixmap(path)
        if not pix.isNull():
            return QIcon(pix)
        return fallback

    def _rebuild_module_cards(self):
        """根据 self._modules 重建磁贴网格（置顶优先，物理/化学分组）。

        磁贴控件跨重建复用（self._tiles），只做取回 + 重排序；
        图钉状态以 app_cfg.pinnedModules 为准（配置重载/主题切换安全）。
        """
        # 清空两个网格（不删除磁贴）
        # SafeAdaptiveFlowLayout.takeAt() 按 Qt 契约返回 QLayoutItem
        for flow in (self._phys_flow, self._chem_flow):
            while flow.count():
                item = flow.takeAt(0)
                w = item.widget() if item is not None else None
                if w is not None:
                    w.setParent(None)

        pinned = set(app_cfg.pinnedModules.value or [])

        def _sort_key(m):
            return (0 if m[1] in pinned else 1, m[1])

        phys = [m for m in self._modules if m[2] == 'physics']
        chem = [m for m in self._modules if m[2] == 'chemistry']
        phys.sort(key=_sort_key)
        chem.sort(key=_sort_key)

        for title, flow, mods in (
            (self._phys_title, self._phys_flow, phys),
            (self._chem_title, self._chem_flow, chem),
        ):
            title.setVisible(bool(mods))
            title._count_label.setText("%d 个" % len(mods))
            for mod in mods:
                icon_text, name, _cat, icon_info = mod[:4]
                desc = mod[4] if len(mod) > 4 else ''
                tile = self._tiles.get(name)
                if tile is None:
                    tile = ModuleFolderTile(
                        name, icon_text, pinned=(name in pinned),
                        icon_info=icon_info, desc=desc)
                    tile.clicked.connect(
                        lambda n=name: self.on_module_clicked(n))
                    tile.pin_btn.toggled.connect(
                        lambda checked, n=name: self._on_pin_toggled(n, checked))
                    self._tiles[name] = tile
                    connected, collecting = self._runtime_states.get(
                        name, (False, False))
                    tile.set_runtime_state(connected, collecting)
                else:
                    # 复用时同步图钉状态（blockSignals 防触发重排）
                    tile.pin_btn.blockSignals(True)
                    tile.pin_btn.setChecked(name in pinned)
                    tile.pin_btn.blockSignals(False)
                    tile.pin_btn.setToolTip(
                        "取消置顶" if name in pinned else "置顶")
                    tile.pin_btn.setVisible(
                        bool(name in pinned) or tile.underMouse())
                    tile.apply_theme()
                tile._nav_handler = self._focus_adjacent_tile
                flow.addWidget(tile)

        # 重建后同步当前搜索条件与数量统计（置顶重排时也走这里）
        self._apply_search_filter(self._search_edit.text())

    def _on_pin_toggled(self, name, checked):
        """图钉切换：更新置顶列表（持久化到 app_config.json）并重排磁贴。"""
        # 键盘操作（焦点在磁贴或其图钉上）时重排后把焦点还给该磁贴，
        # 否则 Tab/方向键连续操作会因控件重排丢失焦点
        fw = QApplication.focusWidget()
        focus_tile = None
        for tile in self._tiles.values():
            if fw is tile or (fw is not None and tile.isAncestorOf(fw)):
                focus_tile = tile
                break
        keyboard_focus = bool(focus_tile is not None
                              and not focus_tile.pin_btn.underMouse())
        pinned = list(app_cfg.pinnedModules.value or [])
        if checked and name not in pinned:
            pinned.append(name)
        elif not checked and name in pinned:
            pinned.remove(name)
        try:
            qconfig.set(app_cfg.pinnedModules, pinned)
        except Exception as e:
            log.warning("保存置顶配置失败: %s", e)
        self._rebuild_module_cards()
        if keyboard_focus and focus_tile.isVisible():
            QTimer.singleShot(
                0, lambda t=focus_tile: t.setFocus(
                    Qt.FocusReason.TabFocusReason))

    def _copy_to_clipboard(self, text: str):
        """把文本拷到系统剪贴板，并在状态栏给一个轻提示。"""
        clip = QGuiApplication.clipboard()
        if clip:
            clip.setText(text)
        try:
            InfoBar.success(
                title="已复制",
                content=text,
                orient=Qt.Orientation.Horizontal,
                isClosable=True,
                position=InfoBarPosition.BOTTOM_RIGHT,
                duration=1500,
                parent=self,
            )
        except Exception:
            pass

    def on_module_clicked(self, module_name):
        # 从搜索结果进入模块后清空关键词，返回主页时恢复完整模块列表
        if self._search_edit.text():
            self._search_edit.clear()
        self.module_clicked.emit(module_name)

    def apply_theme(self, theme):
        """主题切换：刷新页面背景、头部渐变与磁贴图标/徽章。

        磁贴为 FluentWidgets 原生组件（CardWidget/PillToolButton/
        StrongBodyLabel），亮暗主题自动适配；文字图标（make_text_icon）
        的 Normal 状态颜色随主题变化，需按新主题重绘；图标徽章与
        头部渐变按 `_theme_colors()` 重新着色。
        """
        self.scroll.setStyleSheet(scroll_area_style())
        self.content.setStyleSheet(
            "QWidget#home_content { background: %s; }"
            % _theme_colors()['page_bg'])
        self._apply_theme_styles()
        for tile in self._tiles.values():
            try:
                tile.refresh_icon()
                tile.apply_theme()
            except Exception as e:
                log.warning("磁贴主题刷新失败 [%s]: %s", tile._name, e)
        for row in getattr(self, '_dep_rows', []):
            try:
                row.apply_theme()
            except Exception as e:
                log.warning("依赖状态主题刷新失败 [%s]: %s", row.key, e)
        if self._project_dialog is not None:
            self._project_dialog.apply_theme()
        search_edit = getattr(self, '_search_edit', None)
        if search_edit is not None:
            try:
                search_edit.apply_theme()
            except Exception:
                pass
            # 重新渲染搜索高亮/匹配提示颜色，适配新主题
            self._apply_search_filter(search_edit.text())


# ============================================================
# 自由软件声明（「项目信息」卡片与设置页共用，Fluent 原生 InfoBar）
# ============================================================
def build_free_software_infobar(parent, pixel_size=None):
    """构建自由软件声明条：红色背景 + 信息 i 图标的常驻 InfoBar。

    duration=-1 不自动消失；position=NONE 由调用方嵌入布局而非浮动弹出。
    点 × 走原生 close → deleteLater，仅本次会话/当前弹窗隐藏；不写任何
    配置，下次启动（或下次打开弹窗）重新创建，声明依旧显示。
    正文用纯文本：InfoBar 按字符宽度自动换行，不能传富文本 HTML。

    pixel_size：标题与正文的字号（正文 = 该值，标题 = 该值 + 1）。
    传 None 用 Fluent 默认字号（设置页）；「项目信息」弹窗传入更小的
    值，避免声明条在窄弹窗里显得过大。
    """
    notice = InfoBar(
        InfoBarIcon.ERROR, "自由软件声明",
        "本软件是自由软件，你可以自由使用、修改和分发；"
        "分发时请遵守许可证约定，保留版权与许可声明。\n"
        "官方目前没有提供付费服务，如果你认为你的自由受到了侵害，"
        "请提交 Issue 给我，并与卖家协商解决。",
        orient=Qt.Orientation.Vertical,
        isClosable=True,
        duration=-1,
        position=InfoBarPosition.NONE,
        parent=parent,
    )
    # 图标用信息 i 而非错误 ×：QSS type 保持 Error（红色背景不变），
    # 仅把图标绘制源换成标准 Fluent Info 图标（亮/暗主题自动配色）。
    notice.iconWidget.icon = FIF.INFO
    notice.iconWidget.update()
    # 文本左对齐：InfoBar 默认把标题/正文以 AlignTop 加入布局，
    # 非零对齐使标签按内容宽度在条内居中；改为左对齐并同步标签内部对齐。
    for label in (notice.titleLabel, notice.contentLabel):
        notice.textLayout.setAlignment(
            label, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        label.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    # 可选字号覆盖：必须走内联 QSS。Fluent 的 InfoBar 样式表里对
    # #titleLabel / #contentLabel 写了 font-size，QSS 优先级高于
    # QWidget.setFont()，只调 setFont 完全看不到变化（试过，无效）。
    if pixel_size:
        notice.titleLabel.setStyleSheet(
            "font-size: %dpx; font-weight: 600;" % (pixel_size + 1))
        notice.contentLabel.setStyleSheet("font-size: %dpx;" % pixel_size)
    # 收紧内边距：默认 6px 外边距 + 36px 关闭按钮，在弹窗里显得松散
    notice.hBoxLayout.setContentsMargins(8, 8, 8, 8)
    notice.textLayout.setContentsMargins(1, 4, 0, 4)
    notice.textLayout.setSpacing(4)
    notice.closeButton.setFixedSize(26, 26)
    notice.closeButton.setIconSize(QSize(10, 10))
    # InfoBar 自带的 _adjustText() 是按「宽/9」估字符数硬折行的，折行点跟字号
    # 和控件宽度都脱钩：改小字号后每行仍按旧字符数折，右侧留大片空白；窗口一
    # 缩放又整体错位。改成 QLabel 自己的换行，交给 Qt 按实际像素宽度排。
    notice._adjustText = lambda: None
    notice.titleLabel.setWordWrap(True)
    notice.contentLabel.setWordWrap(True)
    notice.titleLabel.setText(notice.title)
    notice.contentLabel.setText(notice.content)
    # 移除 InfoBar 自带的 QGraphicsOpacityEffect：它只服务 duration>=0 的
    # 淡出动画，本声明条 duration=-1、点 × 直接 close→deleteLater，用不到。
    # 保留时它会与弹窗中心容器的投影特效（MessageBoxBase.setShadowEffect）
    # 形成嵌套图形特效，首次显示被绘制到投影源位图的偏移处，整条声明错位
    # （关闭后库在 done() 里移除投影特效，所以第二次打开又恢复正常）。
    notice.setGraphicsEffect(None)
    return notice


# ============================================================
# 弹窗标题行右上角关闭按钮（等效取消/返回）
# ============================================================
def add_titlebar_close_button(dialog, layout, title_widget):
    """在弹窗标题行右上角加 × 关闭按钮（等效取消按钮）。

    qfluentwidgets 的 Dialog / MessageBoxBase 是无系统标题栏的自绘弹窗，
    没有关闭钮；把标题控件从原布局移出（widget 不销毁），与 × 组成
    「标题 + 弹性 + ×」同一行后插回布局顶部。× 点击调 reject()——
    与库内 cancelButton 的行为一致（Dialog.__onCancelButtonClicked /
    MessageBoxBase.__onCancelButtonClicked 均 reject）。
    """
    close_btn = TransparentToolButton(FIF.CLOSE, dialog)
    close_btn.setFixedSize(28, 28)
    close_btn.setToolTip("关闭")
    close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
    close_btn.clicked.connect(dialog.reject)
    for i in range(layout.count()):
        item = layout.itemAt(i)
        if item is not None and item.widget() is title_widget:
            layout.takeAt(i)
            break
    title_row = QHBoxLayout()
    title_row.setContentsMargins(0, 0, 0, 0)
    title_row.setSpacing(8)
    title_row.addWidget(title_widget, 1, Qt.AlignmentFlag.AlignVCenter)
    title_row.addWidget(close_btn, 0, Qt.AlignmentFlag.AlignTop)
    layout.insertLayout(0, title_row)
    return close_btn


# ============================================================
# 「项目信息」卡片（主页聚合按钮弹出）
# ============================================================
#: 应用版本号（「项目信息」弹窗与设置页「关于」共用，避免两处各写一份）
APP_VERSION = "2.2.0"


class ProjectInfoDialog(MessageBoxBase):
    """项目信息卡片：项目简介 + 标签 + 自由软件声明 + 三平台仓库地址。

    主页把「项目介绍」与「项目地址」聚合为一行按钮，详情收在本卡片里；
    底部按钮改写为「返回」，点它（或 Esc）关回主页。卡片内容超出高度时
    在内部滚动区滚动，地址行的复制 / 访问按钮行为保持与原卡片一致。
    """

    #: 三平台仓库地址（名称, URL, SVG 文件名；SVG 缺失时回退 FluentIcon）
    REPOS = (
        ("GitHub", "https://github.com/wangzhidong2/PhysChem-DigitizerP",
         "github.svg", FIF.GITHUB),
        ("Gitee", "https://gitee.com/wangzhidong2/PhysChem-DigitizerP",
         "gitee.svg", FIF.CODE),
        ("GitCode", "https://gitcode.com/wangzhidong2/PhysChem-DigitizerP",
         "gitcode.svg", FIF.CODE),
    )

    #: 标签文案（统一中性灰胶囊，颜色由 apply_theme 按亮/暗主题设置）
    TAGS = ("GPL-3.0 开源", "教学实验", "模块化架构")

    #: 内容超出时的最大高度上限（小屏 / 高 DPI 时内部滚动，不撑破弹窗）
    MAX_SCROLL_H = 320

    #: 声明条字号（正文 px；标题为 +1）。与「项目简介」正文（约 12px）对齐，
    #: 比 Fluent 默认的 14px 收一档，窄弹窗里不喧宾夺主
    NOTICE_PIXEL_SIZE = 12

    def __init__(self, parent=None):
        super().__init__(parent)
        self._svg_dir = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "assets", "images")
        self._tag_labels = []
        self._separators = []      # 地址卡片内的行间细线，供 apply_theme 统一上色
        self._fitted = False

        # 只需「返回」：隐藏确定按钮，取消按钮改文案
        self.yesButton.hide()
        self.cancelButton.setText("返回")
        self.cancelButton.setMinimumWidth(80)
        # 弹框宽度自适应屏幕：理想 680（容下整条仓库 URL，约 55 字符），
        # 小屏 / 高 DPI 缩放时不超出屏幕，避免左右内容被裁掉
        screen = QGuiApplication.primaryScreen()
        avail_w = screen.availableGeometry().width() if screen else 1280
        self.widget.setFixedWidth(min(680, int(avail_w * 0.9)))

        # 头部：应用图标 + 名称 + 版本副标题，让「关于」类弹窗有明确的身份区，
        # 而不是一行光秃秃的「项目信息」。× 仍在标题行右上角，行为同
        # add_titlebar_close_button：走 reject（等效「返回」）。
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(12)

        app_icon = IconWidget(
            QIcon(os.path.join(self._svg_dir, "icon.ico")), self)
        app_icon.setFixedSize(40, 40)
        header.addWidget(app_icon, 0, Qt.AlignmentFlag.AlignVCenter)

        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(2)
        app_name = SubtitleLabel("PhysChem-DigitizerP", self)
        _f = app_name.font()
        _f.setPixelSize(16)
        app_name.setFont(_f)
        title_col.addWidget(app_name)

        version = CaptionLabel(
            "v%s    低成本理化实验数字化采集系统" % APP_VERSION, self)
        version.setStyleSheet("font-size: 11px;")
        title_col.addWidget(version)
        header.addLayout(title_col, 1)

        close_btn = TransparentToolButton(FIF.CLOSE, self)
        close_btn.setFixedSize(28, 28)
        close_btn.setToolTip("关闭")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self.reject)
        header.addWidget(close_btn, 0, Qt.AlignmentFlag.AlignTop)
        self.viewLayout.addLayout(header)

        # 内容超高（小屏 / 高 DPI）时内部滚动，不撑破弹窗
        self.content = QWidget()
        self.content.setObjectName("projectBody")   # 供 apply_theme 的背景 QSS 定位
        body = QVBoxLayout(self.content)
        body.setContentsMargins(16, 12, 16, 12)
        body.setSpacing(8)

        # 自由软件声明置于卡片顶部（最需要先被看到的一段）。不设 AlignLeft：
        # 交给 QLabel 自动换行后必须让出确定宽度，否则 sizeHint 会按整段文字
        # 的自然宽度撑爆弹窗；撑满后与下方地址卡片宽度也对齐。
        body.addWidget(self._build_notice())
        body.addSpacing(6)

        body.addWidget(self._section_title("项目简介"))
        desc = BodyLabel(
            "PhysChem-DigitizerP —— 基于 Arduino/ESP32 的低成本理化实验"
            "数字化采集系统。为中学和大学物理/化学实验室提供低成本、"
            "高精度的传感器解决方案；采用模块化架构，新增传感器只需"
            "丢文件，无需修改主程序。", self.content)
        desc.setWordWrap(True)
        desc.setFont(QFont("Segoe UI", 9))
        body.addWidget(desc)

        body.addLayout(self._build_tags())
        body.addSpacing(6)

        body.addWidget(self._section_title("项目地址"))
        body.addWidget(self._build_repo_group())

        # 末尾伸缩项放在滚动区之外（见 _fit_scroll 的说明），这里不留空白

        self._scroll = SmoothScrollArea(self)
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        self._scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._scroll.setWidget(self.content)
        self._scroll.setMinimumHeight(160)
        self._scroll.setMaximumHeight(self.MAX_SCROLL_H)
        self.viewLayout.addWidget(self._scroll)
        self.viewLayout.addStretch()
        self.viewLayout.addWidget(self._build_autoshow_box())
        self.apply_theme()

    def _build_autoshow_box(self):
        """「下次启动不再弹出」复选框：直接读写 app_config.json。

        勾选态与配置项 ShowIntroOnStartup 语义相反（勾选 = 不再自动弹出），
        映射只在 _on_autoshow_toggled 里做一次。
        """
        self._autoshow = CheckBox("下次启动不再弹出", self)
        self._autoshow.setFont(QFont("Segoe UI", 9))
        self._autoshow.setChecked(not bool(app_cfg.showIntroOnStartup.value))
        self._autoshow.setToolTip(
            "勾选后启动不再自动弹出；随时可从主页「项目信息」重新打开")
        self._autoshow.toggled.connect(self._on_autoshow_toggled)
        return self._autoshow

    def _on_autoshow_toggled(self, checked):
        """勾选 = 下次启动不再弹出，故写入配置时取反。"""
        try:
            qconfig.set(app_cfg.showIntroOnStartup, not bool(checked))
        except Exception as e:
            log.warning("保存启动弹出配置失败: %s", e)

    # ---- 高度自适应 ----
    def showEvent(self, event):
        """首次显示后按内容量一次高度，避免出现多余的滚动条。"""
        super().showEvent(event)
        if not self._fitted:
            self._fitted = True
            QTimer.singleShot(0, self._fit_scroll)

    def _fit_scroll(self):
        """把滚动区高度收到内容自然高度（超出上限才滚动）。

        改用布局整体的 sizeHint()：showEvent 后的 singleShot(0) 时刻
        content 宽度已由 widgetResizable 确定，布局会按该宽度计算
        heightForWidth，自动换行控件（InfoBar、WordWrap 简介）的高度
        因此准确。旧实现逐 item 累加 widget.sizeHint()，忽略
        heightForWidth，首次打开会算出偏小高度导致内容重叠（issue #13）。
        """
        layout = self.content.layout()
        if layout is None:
            return
        layout.activate()
        total = layout.sizeHint().height()
        self._scroll.setFixedHeight(min(total, self.MAX_SCROLL_H))


    # ---- 内容构建 ----
    def _build_notice(self):
        """自由软件声明条：与设置页顶部共用同一个 InfoBar 构建函数。

        置于卡片顶部——这是最需要先被看到的一段；红色背景 + 信息 i 图标，
        随 Fluent 主题自动换色，无需手动刷新。
        """
        self._notice = build_free_software_infobar(
            self.content, pixel_size=self.NOTICE_PIXEL_SIZE)
        return self._notice

    def _build_tags(self):
        """标签胶囊行（中性灰，颜色随主题在 apply_theme 里刷新）。"""
        row = QHBoxLayout()
        row.setSpacing(8)
        for text in self.TAGS:
            tag = QLabel(text, self.content)
            tag.setFont(QFont("Segoe UI", 8))
            row.addWidget(tag)
            self._tag_labels.append(tag)
        row.addStretch()
        return row

    def _section_title(self, text):
        """分区标题：比正文重一档，配合上方留白切出阅读层次。"""
        label = StrongBodyLabel(text, self.content)
        _f = label.font()
        _f.setPixelSize(13)
        label.setFont(_f)
        return label

    def _build_separator(self, parent):
        """卡片内的行间细线；颜色随主题走，存进列表供 apply_theme 统一刷。"""
        line = QFrame(parent)
        line.setFrameShape(QFrame.HLine)
        line.setFixedHeight(1)
        self._separators.append(line)
        return line

    def _build_repo_group(self):
        """三个平台地址收进一张卡片，行间细线分隔，视觉上是一个整体。"""
        card = CardWidget(self.content)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 2, 14, 2)
        lay.setSpacing(0)
        for i, (name, url, svg, fallback) in enumerate(self.REPOS):
            if i:
                lay.addWidget(self._build_separator(card))
            lay.addWidget(self._build_repo_row(card, name, url, svg, fallback))
        return card

    def _build_repo_row(self, parent, name, url, svg, fallback=FIF.CODE):
        """一行「平台名 + 只读 URL + 复制 + 访问」，返回整行容器。"""
        row_widget = QWidget(parent)
        row = QHBoxLayout(row_widget)
        row.setContentsMargins(0, 8, 0, 8)
        row.setSpacing(8)

        # 不设固定宽度：CaptionLabel 按内容取自然宽度（GitHub/GitCode 长度不同）
        name_label = CaptionLabel(name, row_widget)
        name_label.setFixedWidth(56)     # 三行平台名等宽，地址框左边缘对齐
        row.addWidget(name_label)

        url_edit = LineEdit(row_widget)
        url_edit.setText(url)
        url_edit.setReadOnly(True)
        url_edit.setFont(QFont("Consolas", 9))
        url_edit.setCursor(Qt.CursorShape.IBeamCursor)
        url_edit.setFixedHeight(30)      # 与右侧按钮同高，行内基线对齐
        url_edit.setMinimumWidth(280)    # 加宽，完整显示整个 URL
        url_edit.setToolTip("点击全选，Ctrl+C 复制")
        row.addWidget(url_edit, stretch=1)

        copy_btn = PushButton("复制", row_widget)
        copy_btn.setFixedSize(64, 30)    # 固定宽，三个按钮列上下对齐
        copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        copy_btn.clicked.connect(
            lambda _=False, u=url: self._copy_to_clipboard(u))
        row.addWidget(copy_btn)

        # 访问按钮：平台 logo + 「访问」文字（纯图标辨识度低，用户看不出能点）
        open_btn = PushButton("访问", row_widget)
        open_btn.setFixedSize(78, 30)    # 图标 + 文字，固定宽保证跨行对齐
        open_btn.setIcon(self._load_icon(svg, fallback))
        open_btn.setToolTip("在浏览器中打开 %s" % name)
        open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        open_btn.clicked.connect(lambda _=False, u=url: webbrowser.open(u))
        row.addWidget(open_btn)
        return row_widget

    def _load_icon(self, svg_name, fallback=FIF.CODE):
        """加载本地 SVG 平台 logo，失败回退 FluentIcon。"""
        pix = QPixmap(os.path.join(self._svg_dir, svg_name))
        return QIcon(pix) if not pix.isNull() else fallback

    # ---- 行为 ----
    def _copy_to_clipboard(self, text):
        """复制到剪贴板，并在本卡片右下方轻提示（不依赖主页）。"""
        clip = QGuiApplication.clipboard()
        if clip and text:
            clip.setText(text)
        try:
            InfoBar.success(
                title="已复制", content=text,
                orient=Qt.Orientation.Horizontal, isClosable=True,
                position=InfoBarPosition.BOTTOM_RIGHT,
                duration=1500, parent=self)
        except Exception as e:
            log.warning("复制提示失败: %s", e)

    def refresh(self):
        """每次打开前同步主题与「启动时自动显示」勾选态。

        主题可能在两次打开之间切过；配置项也可能被外部改写（如手改
        app_config.json），所以打开前以配置为准回填复选框。
        """
        self.apply_theme()
        if hasattr(self, '_autoshow'):
            self._autoshow.blockSignals(True)
            self._autoshow.setChecked(not bool(app_cfg.showIntroOnStartup.value))
            self._autoshow.blockSignals(False)

    def apply_theme(self):
        """按当前主题刷新内容区与滚动区样式，亮 ↔ 暗双向可切。

        背景必须同时落在 `#projectBody`（内容区）与 QScrollArea 上：
        只给 QScrollArea 设 QSS 时，内层 QWidget 仍带系统浅色调色板并
        自绘背景，暗色主题下会出现"浅底 + 浅字"。滚动条也在这里统一
        配色，避免落到默认外观。
        """
        c = _theme_colors()
        # 内容区与弹窗卡片同色，避免白色卡片里出现一块灰色文字底
        self.content.setStyleSheet(
            "#projectBody { background: %s; }" % c['card_bg'])
        # 标签胶囊统一中性灰，避免弹窗里出现多种装饰色
        tag_bg = ("rgba(255, 255, 255, 24)" if isDarkTheme()
                  else "rgba(0, 0, 0, 10)")
        for tag in self._tag_labels:
            tag.setStyleSheet(
                "background-color: %s; color: %s;"
                "border-radius: 9px; padding: 3px 10px;"
                % (tag_bg, c['text_secondary']))
        # 地址卡片内的行间细线统一上色，暗色主题下不会残留亮白细线
        for line in self._separators:
            line.setStyleSheet(
                "background: %s; border: none;" % c['separator'])
        # 声明条已是 Fluent 原生 InfoBar，随主题自动换色，无需手动刷新
        self._scroll.setStyleSheet("""
            QScrollArea {{
                border: 1px solid {sep};
                border-radius: 6px;
                background: {bg};
            }}
            QScrollBar:vertical {{
                background: transparent;
                width: 10px;
                margin: 0;
            }}
            QScrollBar::handle:vertical {{
                background: {handle};
                border-radius: 4px;
                min-height: 32px;
            }}
            QScrollBar::handle:vertical:hover {{ background: {handle_hover}; }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0;
            }}
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
                background: transparent;
            }}
        """.format(sep=c['separator'], bg=c['card_bg'],
                   handle=c['text_hint'], handle_hover=c['text_secondary']))


class ManualDialog(MessageBoxBase):
    """操作说明弹窗：内嵌渲染 docs/user-manual.md，内容超出时在弹窗内滚动。

    与「项目信息」弹窗保持一致：顶部身份区 + 右上角关闭按钮，底部按钮
    改写为「返回」。说明书由 QTextBrowser 以 Markdown 渲染，支持标题、
    列表与表格；主题切换后重新渲染以适配亮 / 暗配色。
    """

    #: 阅读区高度上限（小屏按可用高度收缩，其余情况固定高度并出现滚动条）
    MAX_READ_H = 520

    def __init__(self, parent=None):
        super().__init__(parent)
        self._manual_text = self._load_manual()

        # 只需「返回」：隐藏确定按钮，取消按钮改文案
        self.yesButton.hide()
        self.cancelButton.setText("返回")
        self.cancelButton.setMinimumWidth(80)

        # 宽度自适应屏幕：说明书表格较多，比项目信息弹窗略宽
        screen = QGuiApplication.primaryScreen()
        avail_w = screen.availableGeometry().width() if screen else 1280
        avail_h = screen.availableGeometry().height() if screen else 800
        self.widget.setFixedWidth(min(860, int(avail_w * 0.9)))

        # 头部：图标 + 标题 + 副标题（与项目信息弹窗同款身份区）
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(12)

        icon = IconWidget(FIF.BOOK_SHELF, self)
        icon.setFixedSize(40, 40)
        header.addWidget(icon, 0, Qt.AlignmentFlag.AlignVCenter)

        title_col = QVBoxLayout()
        title_col.setContentsMargins(0, 0, 0, 0)
        title_col.setSpacing(2)
        app_name = SubtitleLabel("操作说明", self)
        _f = app_name.font()
        _f.setPixelSize(16)
        app_name.setFont(_f)
        title_col.addWidget(app_name)

        caption = CaptionLabel(
            "PhysChem 理化实验数字化采集系统 · 使用手册", self)
        caption.setStyleSheet("font-size: 11px;")
        title_col.addWidget(caption)
        header.addLayout(title_col, 1)

        close_btn = TransparentToolButton(FIF.CLOSE, self)
        close_btn.setFixedSize(28, 28)
        close_btn.setToolTip("关闭")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self.reject)
        header.addWidget(close_btn, 0, Qt.AlignmentFlag.AlignTop)
        self.viewLayout.addLayout(header)

        self.browser = QTextBrowser(self)
        self.browser.setOpenExternalLinks(True)
        self.browser.setFrameShape(QFrame.NoFrame)
        self.browser.setMinimumHeight(320)
        self.browser.setFixedHeight(
            min(self.MAX_READ_H, max(320, int(avail_h * 0.62))))
        self.viewLayout.addWidget(self.browser)
        self.viewLayout.addStretch()

        self.apply_theme()

    @staticmethod
    def _manual_path():
        """说明书路径：源码运行取项目根目录，打包后取 _MEIPASS（spec 已收集）。"""
        base = getattr(sys, '_MEIPASS', None)
        if not base:
            base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        return os.path.join(base, 'docs', 'user-manual.md')

    def _load_manual(self):
        """读取 Markdown 说明书；文件缺失时给出提示而不是空白弹窗。"""
        try:
            with open(self._manual_path(), encoding='utf-8') as f:
                return f.read()
        except Exception as e:
            log.warning("读取操作说明失败: %s", e)
            return ("# 操作说明\n\n未找到说明书文件（docs/user-manual.md）。\n\n"
                    "源码运行时请确认项目根目录下的 docs/user-manual.md 存在。")

    def _doc_css(self, c):
        """QTextDocument 的 Markdown 渲染样式（标题层级 / 表格 / 引用）。"""
        return (
            "h1 { font-size: 20px; margin: 2px 0 10px 0; }"
            "h2 { font-size: 16px; margin: 16px 0 6px 0; }"
            "h3 { font-size: 14px; margin: 12px 0 4px 0; }"
            "p, li { font-size: 13px; line-height: 1.6; }"
            "table { border-collapse: collapse; margin: 6px 0; }"
            "th, td { border: 1px solid %s; padding: 4px 8px; font-size: 12px; }"
            "th { background: %s; }"
            "code { background: %s; font-family: Consolas, monospace; }"
            "blockquote { color: %s; }"
            % (c['separator'], c['hover_bg'], c['hover_bg'], c['text_secondary']))

    def apply_theme(self):
        """按当前主题刷新阅读区配色，并重新渲染 Markdown 文档样式。"""
        c = _theme_colors()
        self.browser.setStyleSheet("""
            QTextBrowser {{
                background: {bg};
                color: {fg};
                border: 1px solid {sep};
                border-radius: 6px;
                padding: 4px 8px;
                selection-background-color: {accent};
            }}
            QScrollBar:vertical {{
                background: transparent;
                width: 10px;
                margin: 0;
            }}
            QScrollBar::handle:vertical {{
                background: {handle};
                border-radius: 4px;
                min-height: 32px;
            }}
            QScrollBar::handle:vertical:hover {{ background: {handle_hover}; }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0;
            }}
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
                background: transparent;
            }}
        """.format(bg=c['content_bg'], fg=c['text_primary'], sep=c['separator'],
                   accent=c['accent'], handle=c['text_hint'],
                   handle_hover=c['text_secondary']))

        scroll = self.browser.verticalScrollBar().value()
        self.browser.document().setDefaultStyleSheet(self._doc_css(c))
        self.browser.setMarkdown(self._manual_text)
        self.browser.verticalScrollBar().setValue(scroll)


# ============================================================
# 侧边栏导航按钮
# ============================================================
class NavButton(QPushButton):
    """现代化风格侧边栏导航按钮"""

    def __init__(self, icon_text, label, tooltip="", parent=None):
        super().__init__(parent)
        self.icon_text = icon_text
        self.label = label
        self.tooltip = tooltip
        self._is_selected = False
        self._is_collapsed = False
        self._theme = "light"

        self.setCheckable(False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(tooltip)
        self.setFixedHeight(40)
        self.setMinimumWidth(40)

        self._update_style()

    def set_selected(self, selected):
        self._is_selected = selected
        self._update_style()

    def set_collapsed(self, collapsed):
        self._is_collapsed = collapsed
        self._update_style()

    def set_theme(self, theme):
        self._theme = theme
        self._update_style()

    def _update_style(self):
        if self._theme == "dark":
            bg = "#2d2d2d"
            bg_hover = "#3d3d3d"
            bg_selected = "#3d3d3d"
            text_color = "#ffffff"
        else:
            bg = "transparent"
            bg_hover = "#e9e9e9"
            bg_selected = "#e9e9e9"
            text_color = "#1a1a1a"

        border_radius = "8px"
        if self._is_selected:
            self.setStyleSheet(f"""
                QPushButton {{
                    background-color: {bg_selected};
                    border: none;
                    border-radius: {border_radius};
                    color: {text_color};
                    font-size: 14px;
                    font-weight: 500;
                    text-align: left;
                    padding-left: 14px;
                }}
            """)
        else:
            self.setStyleSheet(f"""
                QPushButton {{
                    background-color: {bg};
                    border: none;
                    border-radius: {border_radius};
                    color: {text_color};
                    font-size: 14px;
                    text-align: left;
                    padding-left: 14px;
                }}
                QPushButton:hover {{ background-color: {bg_hover}; }}
            """)

    def paintEvent(self, event):
        super().paintEvent(event)

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        if self._theme == "dark":
            icon_color = QColor("#ffffff") if not self._is_selected else QColor("#60cdff")
            text_color = QColor("#ffffff")
            indicator_color = QColor("#60cdff")
        else:
            icon_color = QColor("#1a1a1a") if not self._is_selected else QColor("#0067c0")
            text_color = QColor("#1a1a1a")
            indicator_color = QColor("#0067c0")

        rect = self.rect()

        # 选中态左侧蓝色指示条
        if self._is_selected:
            indicator_width = 3
            indicator_height = 16
            indicator_x = 0
            indicator_y = (rect.height() - indicator_height) // 2
            painter.setBrush(indicator_color)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(indicator_x, indicator_y, indicator_width, indicator_height, 2, 2)

        # 图标
        icon_size = 20
        icon_x = 12 if not self._is_collapsed else (rect.width() - icon_size) // 2
        icon_y = (rect.height() - icon_size) // 2

        font = QFont("Segoe MDL2 Assets", 14)
        painter.setFont(font)
        painter.setPen(icon_color)
        painter.drawText(QRect(icon_x, icon_y, icon_size, icon_size), Qt.AlignmentFlag.AlignCenter, self.icon_text)

        # 展开时绘制文字
        if not self._is_collapsed:
            painter.setPen(text_color)
            label_font = QFont("Segoe UI", 10)
            painter.setFont(label_font)
            text_x = 42
            text_rect = QRect(text_x, 0, rect.width() - text_x - 8, rect.height())
            painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.label)

        painter.end()


# ============================================================
# 侧边栏
# ============================================================
class SidebarWidget(QWidget):
    """现代化风格可折叠侧边栏组件（动态接收模块列表）"""

    module_changed = Signal(int)

    def __init__(self):
        super().__init__()
        self.is_collapsed = False
        self.expanded_width = 220
        self.collapsed_width = 60
        self.current_index = 0
        self.theme = "light"
        self.nav_buttons = []
        # modules 列表：[(icon, name, desc), ...]
        # 第 0 项固定为主页，最后一项固定为设置
        self.modules = []
        self.init_ui()

    def init_ui(self):
        self.setFixedWidth(self.expanded_width)
        self.setStyleSheet("background-color: #f0f0f0; border: none;")

        self.main_layout = QVBoxLayout()
        self.main_layout.setContentsMargins(8, 8, 8, 8)
        self.main_layout.setSpacing(2)

        # 顶部汉堡菜单按钮
        self.hamburger_btn = QPushButton()
        self.hamburger_btn.setFixedSize(44, 44)
        self.hamburger_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.hamburger_btn.setToolTip("折叠/展开侧边栏")
        self.hamburger_btn.setStyleSheet("""
            QPushButton {
                background-color: transparent;
                border: none;
                border-radius: 8px;
            }
            QPushButton:hover { background-color: #e9e9e9; }
        """)
        self.hamburger_btn.clicked.connect(self.toggle_collapse)
        self.main_layout.addWidget(self.hamburger_btn, alignment=Qt.AlignmentFlag.AlignLeft)

        # 导航容器
        self.nav_container = QWidget()
        self.nav_layout = QVBoxLayout()
        self.nav_layout.setContentsMargins(0, 4, 0, 0)
        self.nav_layout.setSpacing(2)
        self.nav_container.setLayout(self.nav_layout)
        self.main_layout.addWidget(self.nav_container)

        self.setLayout(self.main_layout)
        self._update_hamburger_icon()

    def set_modules(self, modules):
        """设置模块列表并重建导航按钮。

        Args:
            modules: list of (icon, name, desc)
                    不含主页和设置，主页自动加在第 0 位，设置自动加在末尾
        """
        # 清空旧按钮
        while self.nav_layout.count():
            item = self.nav_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.nav_buttons = []

        # 主页始终在第 0 位
        all_modules = [("🏠", "主页", "项目介绍与功能导航")] + list(modules)
        all_modules.append(("⚙", "设置", "应用设置与偏好"))

        self.modules = all_modules

        for icon, name, desc in all_modules:
            btn = NavButton(icon, name, desc)
            btn.set_theme(self.theme)
            btn.set_collapsed(self.is_collapsed)
            btn.clicked.connect(lambda checked, idx=len(self.nav_buttons): self.on_nav_clicked(idx))
            self.nav_buttons.append(btn)
            self.nav_layout.addWidget(btn)

        self.nav_layout.addStretch()

        # 设置按钮移到底部（最后一个 NavButton）
        if self.nav_buttons:
            self.nav_layout.removeWidget(self.nav_buttons[-1])
            self.main_layout.addWidget(self.nav_buttons[-1])

        self.set_current_row(0)

    def toggle_collapse(self):
        self.is_collapsed = not self.is_collapsed
        if self.is_collapsed:
            self.setFixedWidth(self.collapsed_width)
        else:
            self.setFixedWidth(self.expanded_width)
        for btn in self.nav_buttons:
            btn.set_collapsed(self.is_collapsed)
        self._update_hamburger_icon()

    def _update_hamburger_icon(self):
        pixmap = QPixmap(20, 20)
        pixmap.fill(Qt.GlobalColor.transparent)

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        if self.theme == "dark":
            color = QColor("#ffffff")
        else:
            color = QColor("#1a1a1a")

        painter.setPen(color)
        font = QFont("Segoe MDL2 Assets", 14)
        painter.setFont(font)
        painter.drawText(QRect(0, 0, 20, 20), Qt.AlignmentFlag.AlignCenter, "\uE700")
        painter.end()

        self.hamburger_btn.setIcon(QIcon(pixmap))
        self.hamburger_btn.setIconSize(QSize(20, 20))

    def set_current_row(self, row):
        if 0 <= row < len(self.nav_buttons):
            self.current_index = row
            for i, btn in enumerate(self.nav_buttons):
                btn.set_selected(i == row)

    def get_current_row(self):
        return self.current_index

    def on_nav_clicked(self, index):
        self.set_current_row(index)
        self.module_changed.emit(index)

    def apply_theme(self, theme):
        self.theme = theme
        if theme == "dark":
            self.setStyleSheet("background-color: #202020; border: none;")
            self.hamburger_btn.setStyleSheet("""
                QPushButton {
                    background-color: transparent;
                    border: none;
                    border-radius: 8px;
                }
                QPushButton:hover { background-color: #3d3d3d; }
            """)
        else:
            self.setStyleSheet("background-color: #f0f0f0; border: none;")
            self.hamburger_btn.setStyleSheet("""
                QPushButton {
                    background-color: transparent;
                    border: none;
                    border-radius: 8px;
                }
                QPushButton:hover { background-color: #e9e9e9; }
            """)
        for btn in self.nav_buttons:
            btn.set_theme(theme)
        self._update_hamburger_icon()


# ============================================================
# 设置（主题切换 + 关于信息）
# ============================================================
class SettingsWidget(QWidget):
    """设置页 —— 主题切换 / 关于。

    用 FluentWidgets 的 SettingCardGroup + SettingCard 系列组件搭建，
    样式自动适配亮/暗主题。当前分组：
    - 外观：应用主题（亮/深/跟随系统）、主题色
    - 图表：绘图引擎切换
    - 数据与配置：保存配置开关、传感器配置管理、恢复默认设置
    - 运行日志：日志开关、详细度
    - 关于：项目名、版本、许可证
    - 源码 & 反馈：仓库与 issue 链接
    """

    theme_change_requested = Signal(str)  # 'light' / 'dark'
    engine_change_requested = Signal(str)  # 'matplotlib' / 'pyqtgraph'

    APP_VERSION = APP_VERSION          # 引用模块级常量，版本号只维护一处

    def __init__(self):
        super().__init__()
        # 主题模式：浅色 / 深色 / 跟随系统
        self._theme_combo_items = ["浅色模式", "深色模式", "跟随系统"]
        self._theme_combo_values = ["light", "dark", "auto"]
        self._notice = None              # 顶部「自由软件声明」InfoBar（init_ui 里创建，关闭即销毁）
        # 当前主题模式（从配置派生：qconfig.themeMode 存于 app_config.json；
        # qconfig.theme 会把 AUTO 解析成 LIGHT/DARK，无法据此区分「跟随系统」）
        self._theme_mode = current_theme_mode()
        # 「清除用户设置」程序内开启保存开关时，跳过开启确认框（用户已确认过）
        self._suppress_persistence_confirm = False
        # 自定义主题色（默认蓝色；「跟随系统主题色」模式下系统色不落盘，此值保留）
        self._custom_theme_color = qconfig.get(qconfig.themeColor).name()
        self._theme_color_combo = None   # 主题色模式下拉框（懒创建引用）
        self._theme_color_preview = None # 当前主题色预览色块
        self._pick_color_btn = None      # 「选择颜色」按钮
        self.init_ui()
        # 按当前 FluentWidgets 主题同步下拉框选中项
        self._sync_theme_combo_from_current()

    def init_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._scroll = SmoothScrollArea(self)
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._scroll.setStyleSheet(scroll_area_style())

        self._content = QWidget()
        self._content.setStyleSheet(page_bg_style())
        # 最小宽度：窗口过窄时出横向滚动条，而不是把卡片的文字压到不可见
        self._content.setMinimumWidth(720)
        layout = QVBoxLayout(self._content)
        layout.setContentsMargins(24, 20, 24, 24)
        layout.setSpacing(16)

        # 页面标题：用 TitleLabel 自动适配主题
        title = TitleLabel("设置")
        layout.addWidget(title)

        # 自由软件声明（与「项目信息」卡片共用同一条 InfoBar，关闭选择不跨会话保存）
        self._notice = build_free_software_infobar(self._content)
        # 整体靠左、不撑满：addWidget 带非零对齐标志后声明条按内容宽度
        # （sizeHint）放置并靠左，不再随页面拉伸；窗口缩放时仍自动换行。
        layout.addWidget(self._notice, 0, Qt.AlignmentFlag.AlignLeft)

        # ===== 外观分组（主题） =====
        group_appearance = SettingCardGroup("外观", self._content)
        self._theme_card = self._build_theme_card(group_appearance)
        group_appearance.addSettingCard(self._theme_card)
        group_appearance.addSettingCard(self._build_theme_color_card())
        group_appearance.addSettingCard(self._build_font_card())
        layout.addWidget(group_appearance)

        # ===== 图表分组 =====
        group_chart = SettingCardGroup("图表", self._content)
        group_chart.addSettingCard(self._build_engine_card())
        layout.addWidget(group_chart)

        # ===== 数据与配置分组 =====
        group_data = SettingCardGroup("数据与配置", self._content)
        group_data.addSettingCard(self._build_persistence_card())
        group_data.addSettingCard(self._build_record_card())
        group_data.addSettingCard(self._build_config_management_card())
        group_data.addSettingCard(self._build_reset_all_card())
        layout.addWidget(group_data)

        # ===== 数据接口分组（flaskserver 插件的不常改项） =====
        group_api = SettingCardGroup("数据接口", self._content)
        group_api.addSettingCard(self._build_api_autostart_card())
        group_api.addSettingCard(self._build_api_port_card())
        group_api.addSettingCard(self._build_api_lan_card())
        group_api.addSettingCard(self._build_api_auth_card())
        group_api.addSettingCard(self._build_api_cors_card())
        group_api.addSettingCard(self._build_api_token_card())
        layout.addWidget(group_api)

        # ===== 运行日志分组 =====
        group_log = SettingCardGroup("运行日志", self._content)
        group_log.addSettingCard(self._build_log_card())
        group_log.addSettingCard(self._build_log_detail_card())
        layout.addWidget(group_log)

        # ===== 关于分组 =====
        group_about = SettingCardGroup("关于", self._content)
        group_about.addSettingCard(self._build_about_card(
            FIF.APPLICATION, "应用名称", "PhysChem-DigitizerP"))
        group_about.addSettingCard(self._build_about_card(
            FIF.INFO, "版本", f"v{self.APP_VERSION}"))
        group_about.addSettingCard(self._build_about_card(
            FIF.COPY, "版权", "Copyright © 2026 wangzhidong2"))
        group_about.addSettingCard(self._build_about_card(
            FIF.CERTIFICATE, "开源许可证", "GPL-3.0-only",
            "本应用遵循 GPL-3.0-only 协议开源"))
        layout.addWidget(group_about)

        # ===== 内嵌字体（致谢 + 官网链接） =====
        # 两家字体的许可条款都要求「在软件中特别注明使用了该字体」
        # （MiSans FAQ「是否可以用作嵌入式字体」、HarmonyOS Sans 许可 2.1 条），
        # 这栏同时满足署名要求与致谢
        group_fonts = SettingCardGroup("内嵌字体", self._content)
        credit = CaptionLabel("感谢对应字体提供方的免费支持", group_fonts)
        credit.setAlignment(Qt.AlignmentFlag.AlignLeft
                            | Qt.AlignmentFlag.AlignVCenter)
        # 插在标题之后（vBoxLayout 的 0 是标题，1 是标题下方的间距）
        group_fonts.vBoxLayout.insertWidget(1, credit)
        for family, vendor, url in (
            ("MiSans",
             "小米科技有限责任公司（Xiaomi）",
             "https://hyperos.mi.com/font/zh"),
            ("HarmonyOS Sans SC",
             "华为终端有限公司（Huawei Device Co., Ltd.）",
             "https://developer.huawei.com/consumer/cn/design/resource-V1/"),
        ):
            group_fonts.addSettingCard(
                self._build_font_credit_card(family, vendor, url))
        layout.addWidget(group_fonts)

        # ===== 开源信息（可折叠卡片） =====
        layout.addWidget(self._build_open_source_card())

        # ===== 源码与反馈分组 =====
        # 自绘 Gitee / GitCode logo（FluentWidgets 没有内置）
        _img_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "images")
        gitee_icon = self._load_icon(os.path.join(_img_dir, "gitee.svg")) or FIF.CODE
        gitcode_icon = self._load_icon(os.path.join(_img_dir, "gitcode.svg")) or FIF.CODE

        group_repo = SettingCardGroup("源码 & 反馈", self._content)
        group_repo.addSettingCard(self._build_repo_card(
            FIF.GITHUB, "GitHub 仓库",
            "https://github.com/wangzhidong2/PhysChem-DigitizerP"))
        group_repo.addSettingCard(self._build_repo_card(
            gitee_icon, "Gitee 仓库",
            "https://gitee.com/wangzhidong2/PhysChem-DigitizerP"))
        group_repo.addSettingCard(self._build_repo_card(
            gitcode_icon, "GitCode 仓库",
            "https://gitcode.com/wangzhidong2/PhysChem-DigitizerP"))
        group_repo.addSettingCard(self._build_feedback_card(
            FIF.FEEDBACK, "问题反馈", "提交 Issue / 功能建议", [
                ("GitHub Issue",
                 "https://github.com/wangzhidong2/PhysChem-DigitizerP/issues"),
                ("GitCode Issue",
                 "https://gitcode.com/wangzhidong2/PhysChem-DigitizerP/issues"),
            ]))
        layout.addWidget(group_repo)

        layout.addStretch()
        self._scroll.setWidget(self._content)
        outer.addWidget(self._scroll)

    def _build_theme_card(self, parent):
        """主题切换卡片：自定义 SettingCard，内嵌一个 ComboBox。

        支持亮色 / 深色 / 跟随系统三种模式。
        """
        card = SettingCard(FIF.PALETTE, "应用主题",
                           "切换亮色 / 深色模式 / 跟随系统", parent)
        combo = ComboBox(card)
        combo.addItems(self._theme_combo_items)
        combo.setMinimumWidth(160)
        combo.currentIndexChanged.connect(self._on_theme_combo_changed)
        card.hBoxLayout.addWidget(combo)
        card.hBoxLayout.addSpacing(16)
        self._theme_combo = combo
        return card

    def _build_font_card(self):
        """应用字体卡片：内嵌下拉框，字体名用其自身字形渲染。

        下拉框列出系统已安装的**全部字体**（Qt6 在中文系统上直接给出
        本地化名称：微软雅黑 / 宋体 / 楷体 / 隶书…），每个条目用该字体
        自己的字形书写，选中即应用——与 Word 的字体框同思路，不局限预设。

        MiSans 以 assets/fonts/MiSans-Regular.ttf 独立文件随程序分发，
        启动时注册进 Qt，因此不依赖本机是否装过该字体。
        结果写入 app_config.json 的 General.FontFamily，下次启动沿用。

        等宽字体（数据记录 / 原始数据读数）不随此项变化——见 core.MONO_FONT_FAMILY。
        """
        card = SettingCard(FIF.FONT, "应用字体",
                           "从下拉框选择系统已装字体，字体名以该字体本身显示",
                           None)
        combo = FontComboBox(str(app_cfg.fontFamily.value or ''), card)
        combo.setFixedHeight(30)
        # 只响应用户点选：activated 在代码设值时不会触发，避免自己触发自己
        combo.activated.connect(
            lambda _i: self._on_font_family_changed(combo.currentFamily()))
        card.hBoxLayout.addWidget(combo)
        card.hBoxLayout.addSpacing(16)
        self._font_combo = combo
        self._refresh_font_preview()
        return card

    def _on_font_family_changed(self, family):
        """应用并持久化字体选择。

        存的是用户原始输入（未做可用性回退），换到装该字体的机器上
        仍能生效；本机缺失时 core 会回退内嵌 MiSans 并记警告。
        """
        family = '' if family is None else str(family).strip()
        if family == str(app_cfg.fontFamily.value or ''):
            self._refresh_font_preview()
            return
        qconfig.set(app_cfg.fontFamily, family)     # 落盘
        # 就地重刷已创建的控件（保留各自字号/字重，等宽字体不动）
        apply_app_font(family, refresh_widgets=True)
        self._refresh_font_preview()
        self._scroll.setStyleSheet(scroll_area_style())
        self._content.setStyleSheet(page_bg_style())
        # 图表里的轴标签是引擎自己画的，需按新字体重绘
        window = self.window()
        if hasattr(window, 'refresh_chart_fonts'):
            try:
                window.refresh_chart_fonts()
            except Exception as e:
                log.warning("刷新图表字体失败: %s", e)
        families = available_font_families()
        if family and family not in families:
            InfoBar.warning(
                title="字体不可用", content=f"未找到「{family}」，已回退内嵌 MiSans",
                duration=3000, position=InfoBarPosition.TOP, parent=self)
        else:
            InfoBar.success(
                title="字体已切换", content=family or "系统默认",
                duration=2000, position=InfoBarPosition.TOP, parent=self)

    def _refresh_font_preview(self):
        """让下拉框回到当前配置的字体（未设置则显示「系统默认」）。"""
        combo = getattr(self, '_font_combo', None)
        if combo is None:
            return
        combo.setCurrentFamily(str(app_cfg.fontFamily.value or ''))

    def _build_theme_color_card(self):
        """主题色卡片：跟随系统主题色 / 自定义主题色（默认蓝色）。

        - 「跟随系统主题色」：读取并跟随 Windows 系统强调色
          （任务栏/开始菜单强调色，监听 DWM 广播实时更新；系统色不落盘）
        - 「自定义主题色」：点击「选择颜色」弹取色器，选择即持久化
        """
        card = SettingCard(
            FIF.PALETTE, "主题色",
            "跟随系统主题色或自定义（默认蓝色）", None)
        self._theme_color_combo = ComboBox(card)
        self._theme_color_combo.addItems(["跟随系统主题色", "自定义主题色"])
        self._theme_color_combo.setMinimumWidth(150)
        self._theme_color_combo.setCurrentIndex(
            0 if app_cfg.themeColorMode.value == "system" else 1)
        self._theme_color_combo.currentIndexChanged.connect(
            self._on_theme_color_combo_changed)
        card.hBoxLayout.addWidget(self._theme_color_combo)
        card.hBoxLayout.addSpacing(10)

        # 当前主题色预览色块
        self._theme_color_preview = QLabel()
        self._theme_color_preview.setFixedSize(24, 20)
        self._theme_color_preview.setToolTip("当前主题色")
        card.hBoxLayout.addWidget(self._theme_color_preview)

        # 取色按钮（仅自定义主题色模式下可用）
        self._pick_color_btn = PushButton("选择颜色", card)
        self._pick_color_btn.setFixedHeight(30)
        self._pick_color_btn.clicked.connect(self._on_pick_theme_color)
        card.hBoxLayout.addWidget(self._pick_color_btn)
        card.hBoxLayout.addSpacing(16)
        self._sync_theme_color_controls()
        return card

    def _sync_theme_color_controls(self):
        """同步主题色预览色块与取色按钮状态（模式切换/取色后调用）。"""
        if self._pick_color_btn is not None:
            self._pick_color_btn.setEnabled(
                app_cfg.themeColorMode.value != "system")
        if self._theme_color_preview is not None:
            color = (system_accent_color()
                     if app_cfg.themeColorMode.value == "system"
                     else self._custom_theme_color or DEFAULT_THEME_COLOR)
            self._theme_color_preview.setStyleSheet(
                f"background-color: {color}; border-radius: 4px;"
                " border: 1px solid #808080;")

    def _on_theme_color_combo_changed(self, idx: int):
        """主题色模式切换：system=读取系统强调色（不落盘）；custom=恢复自定义色。"""
        mode = "system" if idx == 0 else "custom"
        if mode == app_cfg.themeColorMode.value:
            return
        qconfig.set(app_cfg.themeColorMode, mode)   # 落盘模式
        if mode == "system":
            set_app_theme_color(system_accent_color(), save=False)
        else:
            set_app_theme_color(
                self._custom_theme_color or DEFAULT_THEME_COLOR, save=False)
        self._sync_theme_color_controls()

    def _on_pick_theme_color(self):
        """自定义主题色取色：弹出 WinUI3 风格取色对话框。"""
        from qfluentwidgets.components.dialog_box import ColorDialog
        current = QColor(self._custom_theme_color or DEFAULT_THEME_COLOR)
        dialog = ColorDialog(current, "选择主题色", self)
        dialog.colorChanged.connect(self._on_custom_theme_color_changed)
        dialog.exec()

    def _on_custom_theme_color_changed(self, color: QColor):
        """取色完成：记录自定义色并切到自定义模式（选择即持久化）。"""
        self._custom_theme_color = color.name()
        # ComboBox 同步到「自定义主题色」（blockSignals 防递归）
        if self._theme_color_combo is not None:
            self._theme_color_combo.blockSignals(True)
            self._theme_color_combo.setCurrentIndex(1)
            self._theme_color_combo.blockSignals(False)
        qconfig.set(app_cfg.themeColorMode, "custom")
        set_app_theme_color(self._custom_theme_color, save=True)
        self._sync_theme_color_controls()

    def _build_persistence_card(self):
        """配置持久化开关卡片：FluentWidgets 原生 SwitchSettingCard。

        与 AppConfig.configPersistenceEnabled 双向绑定：
        - 拨动开关 → qconfig.set() 自动写入 app_config.json
        - 配置变化（含程序内 set）→ 开关 UI 自动同步
        关闭后：不读取 sensor_config.json 旧配置（core.load_sensor_config
        返回空），不写入新配置（save_sensor_config 静默丢弃），
        本次运行的所有更改退出后销毁。
        """
        card = ZhSwitchSettingCard(
            FIF.SAVE, "保存配置",
            "关闭后不读取已保存的校准配置，本次所有更改退出程序时销毁",
            configItem=app_cfg.configPersistenceEnabled,
        )
        # setChecked 内部 _updateText 读 onText/offText，同步设中文避免闪烁
        card.switchButton.setOnText("开")
        card.switchButton.setOffText("关")
        self._persistence_card = card
        card.checkedChanged.connect(self._on_persistence_changed)
        return card

    def _on_persistence_changed(self, checked: bool):
        """开关切换处理。

        开 → 关：无风险，直接生效（此后不再写盘）。
        关 → 开：当前会话是「默认值 + 本次随手修改」的状态，恢复写入后
        下一次任何模块 save_config() 会把这套状态写进磁盘，可能覆盖
        之前校准好的数据，因此先弹确认框；拒绝则切回关闭。
        （「清除用户设置」程序内开启时跳过确认：磁盘配置已删，无覆盖风险）
        """
        set_config_persistence(bool(checked))
        if not checked:
            return
        if self._suppress_persistence_confirm:
            self._suppress_persistence_confirm = False
            return
        # 确认是否覆盖：从关闭切到开启
        box = MessageBox(
            "开启配置保存",
            "开启后将恢复保存配置。当前会话内的更改会随下次修改写入磁盘，"
            "可能覆盖之前保存的校准数据。\n是否继续？",
            self,
        )
        box.yesButton.setText("确定")
        box.cancelButton.setText("取消")
        if not box.exec():
            # 拒绝：切回关闭（qconfig.set 会同步翻转开关 UI 并落盘）
            qconfig.set(app_cfg.configPersistenceEnabled, False)

    def _build_api_port_card(self):
        """监听端口设置卡片（1024–65535，默认 8765；运行中修改下次启动生效）。"""
        card = SettingCard(FIF.GLOBE, "监听端口",
                           "数据接口的 HTTP 端口（重启服务后生效）", None)
        spin = SpinBox(card)
        spin.setRange(1024, 65535)
        spin.setValue(int(app_cfg.serverPort.value))
        spin.setMinimumWidth(120)
        spin.valueChanged.connect(
            lambda v: setattr(app_cfg.serverPort, 'value', int(v)))
        card.hBoxLayout.addWidget(spin)
        card.hBoxLayout.addSpacing(16)
        return card

    def _build_api_lan_card(self):
        """允许局域网访问开关卡片（开启前弹风险确认框）。"""
        card = SettingCard(FIF.WIFI, "允许局域网访问",
                           "开启后同一网络的设备可访问数据接口（含控制）", None)
        sw = SwitchButton(card)
        sw.setOnText("开"); sw.setOffText("关")
        sw.setChecked(bool(app_cfg.serverLanAccess.value))
        sw.checkedChanged.connect(self._on_setting_lan_changed)
        card.hBoxLayout.addWidget(sw)
        card.hBoxLayout.addSpacing(16)
        return card

    def _on_setting_lan_changed(self, checked):
        """设置页局域网开关：同样先风险确认，再写配置。"""
        if checked:
            box = MessageBox(
                "开启局域网访问？",
                "同一网络内的设备将能访问本机数据接口（含控制）。\n"
                "本机访问始终免密钥；局域网设备默认需要密钥（见下方开关）。\n"
                "请仅在可信网络中开启。",
                self)
            if not box.exec():
                # 回弹（sender 是 SwitchButton）
                sw = self.sender()
                if sw is not None:
                    sw.blockSignals(True); sw.setChecked(False); sw.blockSignals(False)
                return
            # 开了局域网就备好密钥，避免设置页显示「无密钥」的空档
            win = self.window()
            ensure = getattr(win, '_ensure_lan_token', None)
            if callable(ensure):
                ensure()
        app_cfg.serverLanAccess.value = bool(checked)

    def _build_api_autostart_card(self):
        """启动时自动开启本地数据接口卡片（只绑回环，不碰局域网）。"""
        card = SettingCard(
            FIF.PLAY, "启动时自动开启数据接口",
            "程序启动后自动在 127.0.0.1 上监听，仅本机可用，不需要密钥", None)
        sw = SwitchButton(card)
        sw.setOnText("开"); sw.setOffText("关")
        sw.setChecked(bool(app_cfg.serverAutoStart.value))
        sw.checkedChanged.connect(
            lambda c: setattr(app_cfg.serverAutoStart, 'value', bool(c)))
        card.hBoxLayout.addWidget(sw)
        card.hBoxLayout.addSpacing(16)
        return card

    def _build_api_auth_card(self):
        """局域网访问是否需要令牌（本机永远不需要）。"""
        card = SettingCard(
            FIF.CERTIFICATE, "局域网访问需密钥",
            "本机回环访问始终免密钥；开启后局域网设备必须带密钥", None)
        sw = SwitchButton(card)
        sw.setOnText("开"); sw.setOffText("关")
        sw.setChecked(bool(app_cfg.serverAuth.value))
        sw.checkedChanged.connect(
            lambda c: setattr(app_cfg.serverAuth, 'value', bool(c)))
        card.hBoxLayout.addWidget(sw)
        card.hBoxLayout.addSpacing(16)
        return card

    def _build_api_cors_card(self):
        """允许跨域 (CORS) 开关卡片。"""
        card = SettingCard(FIF.CODE, "允许跨域 (CORS)",
                           "允许网页前端跨域调用数据接口（默认关闭）", None)
        sw = SwitchButton(card)
        sw.setOnText("开"); sw.setOffText("关")
        sw.setChecked(bool(app_cfg.serverCors.value))
        sw.checkedChanged.connect(
            lambda c: setattr(app_cfg.serverCors, 'value', bool(c)))
        card.hBoxLayout.addWidget(sw)
        card.hBoxLayout.addSpacing(16)
        return card

    def _build_api_token_card(self):
        """重新生成局域网访问令牌卡片（本机访问不受影响）。"""
        card = SettingCard(FIF.CERTIFICATE, "重新生成局域网密钥",
                           "旧密钥立即失效，已连接的局域网设备需更新（本机不受影响）",
                           None)
        btn = PushButton("重新生成", card)
        btn.setFixedHeight(30)
        btn.clicked.connect(self._on_regenerate_token)
        card.hBoxLayout.addWidget(btn)
        card.hBoxLayout.addSpacing(16)
        return card

    def _on_regenerate_token(self):
        """重生成局域网访问密钥并持久化；服务运行中则带新密钥重启。"""
        from core_ui import app_cfg as _cfg
        token = None
        window = self.window()
        plugin = getattr(window, 'data_plugin', None)
        if plugin is not None:
            token = plugin.regenerate_token()
            if plugin.is_running():
                plugin.stop()
                ok, msg = plugin.start(
                    port=_cfg.serverPort.value,
                    allow_lan=_cfg.serverLanAccess.value,
                    enable_cors=_cfg.serverCors.value,
                    token=token)
                if not ok:
                    log.warning("数据接口带新密钥重启失败: %s", msg)
        InfoBar.success(title="密钥已重生", content="旧密钥立即失效（本机访问不受影响）",
                        duration=2000, position=InfoBarPosition.TOP,
                        parent=self)

    def _build_log_card(self):
        """运行日志卡片：控制台始终输出；开关控制是否写入 logs.json。

        控制台保留原有启动/模块/配置等提示；开启（默认）时额外把运行日志以
        JSON Lines 追加写入项目目录 logs.json（跨会话、超上限裁剪最旧记录）。
        """
        card = SettingCard(
            FIF.HISTORY, "运行日志",
            "控制台始终显示运行日志；开启后同时写入项目目录 logs.json（默认开启）",
            None)
        self._log_switch = SwitchButton(card)
        self._log_switch.setOnText("开")
        self._log_switch.setOffText("关")
        self._log_switch.setChecked(bool(app_cfg.logEnabled.value))
        self._log_switch.checkedChanged.connect(self._on_log_switch_changed)
        card.hBoxLayout.addWidget(self._log_switch)
        card.hBoxLayout.addSpacing(10)

        self._open_log_btn = PushButton("打开日志", card)
        self._open_log_btn.setFixedHeight(30)
        self._open_log_btn.setToolTip("用系统默认程序打开项目目录下的 logs.json")
        self._open_log_btn.clicked.connect(self._on_open_log_clicked)
        card.hBoxLayout.addWidget(self._open_log_btn)
        card.hBoxLayout.addSpacing(16)
        return card

    def _build_log_detail_card(self):
        """日志详细度卡片：详细度下拉 + 最大保留条数（随即时生效并持久化）。"""
        card = SettingCard(
            FIF.FONT, "日志详细度",
            "控制台与日志文件的详细度：简略=仅警告/错误；标准=应用事件；详细=含串口原始数据", None)
        self._log_level_values = ["warning", "info", "debug"]
        self._log_level_combo = ComboBox(card)
        self._log_level_combo.addItems(["简略", "标准", "详细"])
        current = str(app_cfg.logLevel.value).lower()
        self._log_level_combo.setCurrentIndex(
            self._log_level_values.index(current)
            if current in self._log_level_values else 1)
        self._log_level_combo.currentIndexChanged.connect(self._on_log_level_changed)
        card.hBoxLayout.addWidget(self._log_level_combo)
        card.hBoxLayout.addSpacing(10)

        self._log_max_spin = SpinBox(card)
        self._log_max_spin.setRange(100, 200000)
        self._log_max_spin.setSingleStep(100)
        try:
            max_entries = int(app_cfg.logMaxEntries.value)
        except (TypeError, ValueError):
            max_entries = 5000      # 配置文件被手工改坏时回退默认值
        self._log_max_spin.setValue(max_entries)
        self._log_max_spin.setSuffix(" 条")
        self._log_max_spin.setToolTip("logs.json 最大保留条数，超出后自动裁剪最旧记录")
        # 最宽内容 "200000 条" 实测要 112px 文字区；控件宽度 = 左内边距 8 +
        # 文字区 + 间隙 4 + 两个箭头 62 + 右边距 4 ≈ 190，取 200 留余量
        # （默认 120px 时文字区只剩 41px，"5000 条" 会被截成 "50("）。
        self._log_max_spin.setMinimumWidth(200)
        self._log_max_spin.valueChanged.connect(self._on_log_max_changed)
        card.hBoxLayout.addWidget(self._log_max_spin)
        card.hBoxLayout.addSpacing(16)
        self._sync_log_detail_enabled()
        return card

    def _sync_log_detail_enabled(self):
        """详细度控件仅在运行日志开启时可用。"""
        enabled = bool(app_cfg.logEnabled.value)
        if getattr(self, '_log_level_combo', None) is not None:
            self._log_level_combo.setEnabled(enabled)
        if getattr(self, '_log_max_spin', None) is not None:
            self._log_max_spin.setEnabled(enabled)

    def _on_log_switch_changed(self, checked: bool):
        qconfig.set(app_cfg.logEnabled, bool(checked))
        set_log_enabled(bool(checked))
        self._sync_log_detail_enabled()

    def _on_log_level_changed(self, idx: int):
        if not (0 <= idx < len(self._log_level_values)):
            return
        level = self._log_level_values[idx]
        qconfig.set(app_cfg.logLevel, level)
        set_log_level(level)

    def _on_log_max_changed(self, value: int):
        qconfig.set(app_cfg.logMaxEntries, int(value))
        set_log_max_entries(int(value))

    def _on_open_log_clicked(self):
        """用系统默认程序打开 logs.json；文件不存在时提示先开启日志。"""
        path = get_log_file_path()
        if not os.path.exists(path):
            InfoBar.warning(
                title="暂无日志文件",
                content="请先开启「运行日志」并产生记录后重试",
                orient=Qt.Orientation.Horizontal,
                isClosable=True,
                position=InfoBarPosition.BOTTOM_RIGHT,
                duration=2500,
                parent=self,
            )
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def _build_record_card(self):
        """数据记录保留行数：模块页「数据记录」框最多显示最近 N 行。

        数据行在采集期间持续追加，QTextDocument 的排版开销随行数线性增长，
        必须封顶才不会「越跑越卡」。此处只限制界面显示条数，内核数据与
        CSV 导出完整不受影响。
        """
        card = SettingCard(
            FIF.DOCUMENT, "数据记录保留行数",
            "模块页「数据记录」框只显示最近多少行；仅影响界面显示，"
            "数据与 CSV 导出不受影响", None)
        self._record_max_spin = SpinBox(card)
        self._record_max_spin.setRange(100, 100000)
        self._record_max_spin.setSingleStep(100)
        try:
            record_max = int(app_cfg.dataRecordMaxLines.value)
        except (TypeError, ValueError):
            record_max = 2000      # 配置文件被手工改坏时回退默认值
        self._record_max_spin.setValue(record_max)
        self._record_max_spin.setSuffix(" 行")
        self._record_max_spin.setToolTip("超出后丢弃最旧的行；调小可让长时间采集更流畅")
        # 最宽内容 "100000 行" 的文字区 + 箭头，取 200 留余量
        # （AGENTS.md：写死宽度前先量文字区，默认 120px 会截断数字）
        self._record_max_spin.setMinimumWidth(200)
        self._record_max_spin.valueChanged.connect(self._on_record_max_changed)
        card.hBoxLayout.addWidget(self._record_max_spin)
        card.hBoxLayout.addSpacing(16)
        return card

    def _on_record_max_changed(self, value: int):
        """记录行数即时生效：写配置并同步所有已打开的记录框。"""
        set_data_record_max_lines(int(value))

    def _build_config_management_card(self):
        """传感器配置管理卡片：清除、导出、导入传感器校准配置。"""
        card = SettingCard(
            FIF.SETTING, "传感器配置管理",
            "清除、导入或导出传感器校准配置（sensor_config.json）", None)
        for text, handler in (
            ("清除", self._on_clear_config_clicked),
            ("导出", self._on_export_config_clicked),
            ("导入", self._on_import_config_clicked),
        ):
            btn = PushButton(text, card)
            btn.setFixedHeight(34)
            btn.clicked.connect(handler)
            card.hBoxLayout.addWidget(btn)
            card.hBoxLayout.addSpacing(8)
        card.hBoxLayout.addSpacing(16)
        return card

    def _on_export_config_clicked(self):
        """导出配置：弹出系统文件夹选择对话框，将 sensor_config.json 复制到目标目录。"""
        folder = QFileDialog.getExistingDirectory(
            self, "选择导出目录", "",
            QFileDialog.Option.ShowDirsOnly | QFileDialog.Option.DontResolveSymlinks,
        )
        if not folder:
            return  # 用户取消
        ok, msg = export_sensor_config(folder)
        if ok:
            box = MessageBox(
                "导出成功",
                f"配置已导出到 {msg}",
                self,
            )
            box.hideYesButton()
            box.cancelButton.setText("关闭")
            box.cancelButton.setStyleSheet("color: #28a745;")
            box.exec()
        else:
            box = MessageBox(
                "导出失败",
                msg,
                self,
            )
            box.hideYesButton()
            box.cancelButton.setText("关闭")
            box.cancelButton.setStyleSheet("color: #dc3545;")
            box.exec()

    def _on_import_config_clicked(self):
        """导入配置：弹出系统文件选择对话框，将选中的 JSON 文件写入 sensor_config.json。"""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "选择配置文件", "",
            "JSON 文件 (*.json);;所有文件 (*)",
        )
        if not file_path:
            return  # 用户取消
        ok, msg = import_sensor_config(file_path)
        if ok:
            box = MessageBox(
                "导入成功",
                f"{msg}，重启程序后生效",
                self,
            )
            box.hideYesButton()
            box.cancelButton.setText("关闭")
            box.cancelButton.setStyleSheet("color: #28a745;")
            box.exec()
        else:
            box = MessageBox(
                "导入失败",
                msg,
                self,
            )
            box.hideYesButton()
            box.cancelButton.setText("关闭")
            box.cancelButton.setStyleSheet("color: #dc3545;")
            box.exec()

    def _on_clear_config_clicked(self):
        """清除用户设置：确认后清空 sensor_config.json，保存开关置为开。"""
        box = MessageBox(
            "清除用户设置",
            "将删除已保存的所有传感器校准配置，恢复默认值。\n是否继续？",
            self,
        )
        box.yesButton.setText("确定")
        box.cancelButton.setText("取消")
        if not box.exec():
            return
        ok = clear_sensor_config()
        if ok:
            # 保存开关置为开：跳过开启确认框（磁盘配置已删，无覆盖风险）
            self._suppress_persistence_confirm = True
            qconfig.set(app_cfg.configPersistenceEnabled, True)
            set_config_persistence(True)
            self._suppress_persistence_confirm = False
            box = MessageBox(
                "已清除",
                "用户配置已删除，重启程序后全部恢复默认值",
                self,
            )
            box.hideYesButton()
            box.cancelButton.setText("关闭")
            box.exec()
        else:
            box = MessageBox(
                "清除失败",
                "配置文件删除失败，请查看控制台输出",
                self,
            )
            box.hideYesButton()
            box.cancelButton.setText("关闭")
            box.cancelButton.setStyleSheet("color: #dc3545;")
            box.exec()

    def _build_reset_all_card(self):
        """恢复默认设置卡片：清除 app_config.json 与 sensor_config.json 到默认值。"""
        card = SettingCard(
            FIF.UPDATE, "恢复默认设置",
            "将应用配置和传感器校准配置全部恢复为默认值", None)
        btn = PushButton("恢复", card)
        btn.setFixedHeight(34)
        btn.clicked.connect(self._on_reset_all_clicked)
        card.hBoxLayout.addWidget(btn)
        card.hBoxLayout.addSpacing(16)
        return card

    def _on_reset_all_clicked(self):
        """恢复默认设置：确认后重置 app_config.json 和 sensor_config.json。"""
        box = MessageBox(
            "恢复默认设置",
            "将清除应用配置（主题/引擎等）和所有传感器校准配置，\n"
            "恢复为出厂默认值。\n是否继续？",
            self,
        )
        box.yesButton.setText("确定")
        box.cancelButton.setText("取消")
        if not box.exec():
            return
        ok, msg = reset_all_config()
        if ok:
            box = MessageBox("已恢复", msg, self)
            box.hideYesButton()
            box.cancelButton.setText("关闭")
            box.exec()
        else:
            box = MessageBox("恢复失败", msg, self)
            box.hideYesButton()
            box.cancelButton.setText("关闭")
            box.cancelButton.setStyleSheet("color: #dc3545;")
            box.exec()

    def _build_engine_card(self):
        """图表引擎切换卡片：matplotlib / pyqtgraph 运行时热切换。

        选择立即生效：所有已打开模块的图表原地换引擎并重放当前数据；
        同时写入 app_config.json，下次启动沿用。
        """
        self._engine_values = ["matplotlib", "pyqtgraph"]
        _default = app_cfg.chartEngine.value
        labels = [
            f"matplotlib{'（默认）' if _default == 'matplotlib' else ''}",
            f"pyqtgraph{'（默认）' if _default == 'pyqtgraph' else ''}",
        ]
        available = []
        for i, engine in enumerate(self._engine_values):
            if chart_engine_available(engine):
                available.append(engine)
            else:
                labels[i] += "（未安装）"
        # 副标题按安装情况给出提示
        if len(available) == len(self._engine_values):
            content = "切换立即生效"
        elif len(available) == 1:
            missing = "pyqtgraph" if available[0] == "matplotlib" else "matplotlib"
            content = f"当前仅 {available[0]} 可用（{missing} 未安装）"
        else:
            content = "未检测到图表引擎，图表区域将显示占位提示"

        card = SettingCard(FIF.TILES, "图表引擎", content, None)
        combo = ComboBox(card)
        combo.addItems(labels)
        for i, engine in enumerate(self._engine_values):
            if not chart_engine_available(engine):
                combo.setItemEnabled(i, False)   # 灰显 + 不可点击
        combo.setMinimumWidth(180)
        # 显示实际生效引擎：配置引擎被卸载时 resolve 已自动降级
        current = resolve_chart_engine(app_cfg.chartEngine.value)
        combo.setCurrentIndex(
            self._engine_values.index(current)
            if current in self._engine_values else 0)
        combo.currentIndexChanged.connect(self._on_engine_combo_changed)
        card.hBoxLayout.addWidget(combo)
        card.hBoxLayout.addSpacing(16)
        self._engine_combo = combo
        return card

    def _on_engine_combo_changed(self, idx: int):
        if not (0 <= idx < len(self._engine_values)):
            return
        engine = self._engine_values[idx]
        if not chart_engine_available(engine):
            return   # 未安装引擎的选项已禁用，此处为双保险
        # 从 pyqtgraph 切换到 matplotlib 时弹确认框（pyqtgraph 推荐）
        if engine == "matplotlib" and app_cfg.chartEngine.value == "pyqtgraph":
            box = MessageBox(
                "切换到 matplotlib",
                "matplotlib 在 PySide6 中存在一些兼容性 bug，\n"
                "pyqtgraph 可以提供更好的兼容性与性能，\n"
                "建议保留在 pyqtgraph。\n"
                "是否继续切换？\n\n"
                "已知 bug：使用滚轮在模块内翻页时，到图标这个区域时，滚轮会失效",
                self,
            )
            box.yesButton.setText("继续切换")
            box.cancelButton.setText("保留 pyqtgraph")
            if not box.exec():
                # 取消：下拉框切回 pyqtgraph（blockSignals 防递归）
                self._engine_combo.blockSignals(True)
                self._engine_combo.setCurrentIndex(
                    self._engine_values.index("pyqtgraph"))
                self._engine_combo.blockSignals(False)
                return
        qconfig.set(app_cfg.chartEngine, engine)   # 落盘 + 下次启动沿用
        self.engine_change_requested.emit(engine)  # 通知主窗口热切换

    def _build_about_card(self, icon, title, value, content=None):
        """只读信息卡片：右侧显示 value 文本，content 为副标题（可选）"""
        card = SettingCard(icon, title, content)
        value_lbl = BodyLabel(value)
        # 次要文字色，比标题弱一档
        value_lbl.setStyleSheet("color: #888888;")
        card.hBoxLayout.addWidget(value_lbl)
        card.hBoxLayout.addSpacing(16)
        return card

    def _build_link_card(self, icon, title, content, url):
        """带"访问"按钮的链接卡片（使用 PushButton 打开超链接）。"""
        card = SettingCard(icon, title, content)
        link_btn = self._make_link_button("访问", url)
        link_btn.setFixedHeight(34)
        card.hBoxLayout.addWidget(link_btn)
        card.hBoxLayout.addSpacing(16)
        return card

    def _build_repo_card(self, icon, title, url):
        """仓库链接卡片：图标 + 标题 + "访问" PushButton。"""
        card = SettingCard(icon, title, url)
        btn = self._make_link_button("访问", url)
        btn.setFixedHeight(34)
        card.hBoxLayout.addWidget(btn)
        card.hBoxLayout.addSpacing(16)
        return card

    def _build_feedback_card(self, icon, title, content, links):
        """反馈卡片：支持多个按钮（如 GitHub Issue / GitCode Issue）。

        Args:
            links: list of (btn_text, url)
        """
        card = SettingCard(icon, title, content)
        for btn_text, url in links:
            btn = self._make_link_button(btn_text, url)
            btn.setFixedHeight(34)
            card.hBoxLayout.addWidget(btn)
            card.hBoxLayout.addSpacing(8)
        card.hBoxLayout.addSpacing(16)
        return card

    @staticmethod
    def _load_icon(path):
        """从本地图片加载 QIcon，失败返回 None。"""
        try:
            from PySide6.QtGui import QPixmap
            pix = QPixmap(path)
            if not pix.isNull():
                return QIcon(pix)
        except Exception:
            pass
        return None

    def _make_link_button(self, text, url):
        """带超链接的 PushButton：点击用 webbrowser 打开 url。"""
        btn = PushButton(text)
        if url:
            btn.clicked.connect(lambda _=False, u=url: webbrowser.open(u))
        return btn

    def _build_font_credit_card(self, family, vendor, url):
        """内嵌字体致谢卡片：字体名 + 出品公司 + 官网链接。

        两家字体的许可条款都要求「在软件中特别注明使用了该字体」，
        这栏既是署名，也是致谢——故 content 统一写明"由…免费提供，
        谨致谢意"。右侧「官网」按钮用 webbrowser 打开对应字体主页。
        """
        card = SettingCard(
            FIF.FONT, family,
            "%s 免费提供，谨致谢意" % vendor)
        link_btn = self._make_link_button("官网", url)
        link_btn.setFixedHeight(34)
        card.hBoxLayout.addWidget(link_btn)
        card.hBoxLayout.addSpacing(16)
        return card

    def _build_open_source_card(self):
        """开源信息可折叠卡片：展示本项目依赖的开源库、协议与官网。

        使用 FluentWidgets 原生的 ExpandGroupSettingCard，自动适配亮/暗主题，
        自带展开/折叠箭头。每个库一行：图标 + 名称 + 协议/用途描述 + 访问按钮。
        """
        card = ExpandGroupSettingCard(
            FIF.HEART, "开源信息",
            "本项目依赖的开源库、协议与官网，点击展开查看详情")

        # 依赖的开源库（名称, 协议, 用途, 官网/仓库链接）
        for lib_name, lib_license, lib_purpose, lib_url in (
            ("PySide6", "LGPLv3 / 商业双协议", "Qt for Python 图形界面框架",
             "https://www.qt.io/"),
            ("PySide6-Fluent-Widgets", "GPLv3 / 商业双协议",
             "WinUI3 风格组件库（主窗口基于 FluentWindow）",
             "https://qfluentwidgets.com/"),
            ("pyserial", "Python Software Foundation License",
             "串口通信", "https://github.com/pyserial/pyserial"),
            ("matplotlib", "Matplotlib License (PSF based)",
             "数据可视化", "https://matplotlib.org/"),
            ("numpy", "BSD 3-Clause License",
             "数值计算", "https://numpy.org/"),
        ):
            link_btn = self._make_link_button("访问", lib_url)
            content = f"{lib_license} · {lib_purpose}"
            card.addGroup(FIF.CODE, lib_name, content, link_btn)

        # 分组分隔：协议链接
        for proto_name, proto_url, proto_desc in (
            ("PhysChem-DigitizerP 协议",
             "https://github.com/wangzhidong2/PhysChem-DigitizerP/blob/main/LICENSE",
             "GPL-3.0-only · 本应用遵循此协议开源"),
            ("PySide6 许可证",
             "https://www.qt.io/licensing/",
             "LGPLv3 / 商业双协议 · Qt 官方授权说明"),
            ("Fluent-Widgets 许可证",
             "https://github.com/zhiyiYo/PyQt-Fluent-Widgets/blob/main/LICENSE",
             "GPLv3 / 商业双协议 · 组件库授权说明"),
        ):
            link_btn = self._make_link_button("查看", proto_url)
            card.addGroup(FIF.CERTIFICATE, proto_name, proto_desc, link_btn)

        self._open_source_card = card
        return card

    def _on_theme_combo_changed(self, idx: int):
        if not (0 <= idx < len(self._theme_combo_values)):
            return
        # 占位项（深色模式 / 跟随系统）已被禁用，不应触发；防御性忽略。
        if not self._theme_combo.items[idx].isEnabled:
            return
        mode = self._theme_combo_values[idx]
        self._theme_mode = mode
        # 统一由 MainWindow.change_app_theme 写入配置并触发刷新；
        # auto 也走同一入口，不再单独 setTheme(Theme.AUTO)
        self.theme_change_requested.emit(mode)

    def _sync_theme_combo_from_current(self):
        """按当前主题模式反向同步下拉框选项。

        用显式维护的 _theme_mode（qconfig.theme 会把 AUTO 解析成
        LIGHT/DARK，无法区分「跟随系统」）。

        必须 blockSignals：setCurrentIndex 会触发 currentIndexChanged，
        进而回调 _on_theme_combo_changed 二次 emit → change_app_theme
        全量刷新递归（主题切换被放大数倍、跟随系统时反复横跳卡死）。
        本方法只是 UI 同步，不应触发任何事件。
        """
        idx = {"light": 0, "dark": 1, "auto": 2}.get(self._theme_mode, 0)
        self._theme_combo.blockSignals(True)
        try:
            self._theme_combo.setCurrentIndex(idx)
        finally:
            self._theme_combo.blockSignals(False)

    def apply_theme(self, theme):
        """主题切换时刷新本页背景与下拉框同步（InfoBar 声明条随 Fluent 自动换色）。"""
        # 用存储的引用刷新页面/滚动区背景
        self._scroll.setStyleSheet(scroll_area_style())
        self._content.setStyleSheet(page_bg_style())
        # 自由软件声明已是 Fluent 原生 InfoBar，随主题自动换色，无需手动刷新
        # 同步下拉框
        self._sync_theme_combo_from_current()



# ============================================================
# 主窗口 + 动态加载器
# ============================================================
class _ContentStyleWatcher(QObject):
    """监听内容区样式被库重套（StyleChange），延迟补回去边框规则。

    qfluentwidgets 的 updateStyleSheet 会用库样式整表覆盖 stackedWidget，
    换肤与换字体都会触发。setStyleSheet 过程本身同步触发 StyleChange，
    直接在事件里再 setStyleSheet 会重入，故用 singleShot(0) 排到本轮事件
    之后再补；_flatten_content_frame 里的标记保证不会重复追加。

    这里刻意用独立 QObject 而不是让 MainWindow 自己 installEventFilter：
    FluentWindow 已把主窗口当多个子控件的事件过滤器，复用时会混淆 watched
    对象；独立过滤器只监听 stackedWidget，行为稳定。
    """

    def __init__(self, callback, parent=None):
        super().__init__(parent)
        self._callback = callback

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.StyleChange:
            QTimer.singleShot(0, self._callback)
        return False


class MainWindow(FluentWindow):
    """主窗口 - 启动时扫描模块目录并动态加载各传感器模块

    基于 FluentWindow（PySide6-Fluent-Widgets），自动获得 WinUI3 风格的
    NavigationInterface（左侧导航）+ stackedWidget（内容栈）+ 主题切换。
    各传感器 widget 通过 addSubInterface 注册到导航。
    """

    def __init__(self):
        super().__init__()

        # 监听内容区样式重套：换字体（updateStyleSheet(lazy=True)）或换肤时，
        # 库会重新 setStyleSheet，把 _flatten_content_frame 追加的规则冲掉。
        # 用独立 QObject 做过滤器（原因见 _ContentStyleWatcher 注释）。
        self._content_style_watcher = _ContentStyleWatcher(
            self._flatten_content_frame, self)
        self.stackedWidget.installEventFilter(self._content_style_watcher)

        font = QFont("Segoe UI", 9)
        self.setFont(font)

        # 主题模式从配置派生（app_config.json 的 QFluentWidgets.ThemeMode，
        # 启动时 restore_app_theme 已恢复），不再硬编码 light
        self.current_theme = "dark" if isDarkTheme() else "light"
        self._theme_mode = current_theme_mode()
        # 退出确认状态：closeEvent 延迟弹框（详见 closeEvent 注释）
        self._exit_confirmed = False
        self._exit_dialog_open = False
        self._intro_shown = False   # 启动弹出「项目信息」每次运行只弹一次
        self.modules = {}  # name -> widget
        self.module_widgets = []  # 按注册顺序排列的 widget 列表
        self._nav_icons = {}  # name -> (icon_text, nav_item)，主题切换时重建图标

        self.init_ui()
        # 主题变化统一入口：固定模式由 change_app_theme 触发 setTheme，
        # 跟随系统由 qfluentwidgets 系统主题监听器触发，均广播 themeChanged，
        # 自定义控件（QSS 背景、文字色、图表、导航图标）在此统一刷新
        from qfluentwidgets import qconfig
        qconfig.themeChanged.connect(self._on_fluent_theme_changed)
        # 换肤/换字体导致库重套内容区样式时，由 _ContentStyleWatcher 监听
        # StyleChange 补回去边框规则（见 _flatten_content_frame），无需再连接信号。
        # 不再调用 apply_modern_style()：该方法强制浅色，既会覆盖启动时
        # restore_app_theme() 恢复的主题，其内部 apply_theme 已随主题重写移除

    def init_ui(self):
        self.setWindowTitle("PhysChem-DigitizerP")
        # 默认尺寸按屏幕可用区自适应（85%）：小屏（如 1280×680 工作区）
        # 不会溢出屏幕、大屏也不至过大。窗口记忆（上次退出的位置/大小、
        # 最大化状态）优先于此默认值，见 _restore_window_geometry
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            self.resize(int(avail.width() * 0.85), int(avail.height() * 0.85))
        # 窗口记忆：最大化状态取上次退出时的值；位置/大小优先还原记忆值
        self.start_maximized = bool(app_cfg.windowMaximized.value)
        self._restore_window_geometry()
        # FluentWindow 自带 NavigationInterface + stackedWidget，无需手动布局

        # === 加载模块 ===
        # 确定传感器模块目录（与 main.py 同级）
        app_dir = os.path.dirname(os.path.abspath(__file__))
        modules_dir = os.path.join(app_dir, 'sensors')

        discovered = scan_modules(modules_dir)

        # 主页（始终在第 0 位）—— 用 FluentIcon.HOME 注册到导航顶部
        home_page = HomePageWidget()
        home_page.module_clicked.connect(self.on_home_module_clicked)
        home_page.setObjectName("home_page")
        self.addSubInterface(home_page, FIF.HOME, "主页")
        self.modules["主页"] = home_page
        self.module_widgets.append(home_page)

        # 各传感器模块（按发现顺序加载）
        # 图标：模块目录 assets/ 下 SVG 优先，无 SVG 回退文字图标
        home_modules = []  # [(icon, name, category, icon_svg), ...] 给主页用

        for info in discovered:
            cls = getattr(info['module'], info['class_name'])
            kernel = None
            kernel_cls = info.get('kernel_class')
            if kernel_cls is not None:
                try:
                    kernel = kernel_cls()
                except Exception as e:
                    log.error("实例化模块内核 %s 失败: %s", info['name'], e)
                    continue
            try:
                widget = cls(kernel) if kernel is not None else cls()
            except Exception as e:
                log.error("实例化模块 %s 失败: %s", info['name'], e)
                continue

            # FluentWindow.addSubInterface 要求 widget 有 objectName
            # 用模块名作为唯一标识（去掉空格等特殊字符）
            obj_name = "module_" + info['name'].replace(" ", "_").replace("（", "_").replace("）", "_")
            widget.setObjectName(obj_name)
            # 图标：模块目录 assets/ 下 SVG 优先，无 SVG 回退文字图标
            svg_path = module_icon_path(info)
            module_icon = (make_svg_icon(svg_path)
                           if svg_path and not make_svg_icon(svg_path).isNull()
                           else make_text_icon(info.get('icon', '?')))
            nav_item = self.addSubInterface(widget, module_icon, info['name'])
            # 存 info（而非固定路径）：主题切换时按新主题重选深/浅 SVG
            self._nav_icons[info['name']] = (info.get('icon', '?'), nav_item, info)
            self.modules[info['name']] = widget
            self.module_widgets.append(widget)

            home_modules.append((
                info['icon'], info['name'], info['category'], info,
                self._get_module_desc(info['name'])))

        # 设置（始终在最后）—— 用 FluentIcon.SETTING 注册到导航底部
        # 用 FluentWidgets SettingCard 系列组件实现的真实设置页
        settings_widget = SettingsWidget()
        settings_widget.setObjectName("settings_page")
        settings_widget.theme_change_requested.connect(self.change_app_theme)
        settings_widget.engine_change_requested.connect(self.change_chart_engine)
        self.addSubInterface(
            settings_widget, FIF.SETTING, "设置",
            position=NavigationItemPosition.BOTTOM
        )
        self.modules["设置"] = settings_widget
        self.module_widgets.append(settings_widget)

        # 把模块列表传给主页
        home_page.set_modules(home_modules)
        # 磁贴运行状态来源：轮询各模块内核的 connected / collecting
        if hasattr(home_page, 'set_state_provider'):
            home_page.set_state_provider(self._collect_module_runtime_states)
        # 主页引用（启动时的「项目信息」卡片经它弹出，见 _maybe_show_project_intro）
        self.home_page = home_page

        # 默认显示主页
        self.switchTo(home_page)
        # 全局 Ctrl+K：任意页面切回主页并聚焦模块搜索框
        self._search_shortcut = QShortcut(QKeySequence("Ctrl+K"), self)
        self._search_shortcut.activated.connect(self._focus_home_search)

        # === 内核注册表（HTTP / MCP / CLI 直接调用内核）===
        # View 只持有内核；外部接口通过 KernelRegistry 拿到同一个内核实例，
        # 不再通过 QWidget / mode_combo / port_combo 做反射。
        self.kernel_registry = KernelRegistry()
        self._module_keys = {}  # widget -> key
        for info, widget in zip(
                [d for d in discovered if d['name'] in self.modules],
                [self.modules[d['name']] for d in discovered
                 if d['name'] in self.modules]):
            kernel = getattr(widget, 'kernel', None)
            key = getattr(kernel, 'key', '') or self._module_key(info, widget)
            self._module_keys[widget] = key
            if kernel is None:
                log.warning("模块 %s 没有内核，跳过 HTTP 注册", info['name'])
                continue
            self.kernel_registry.register(
                key, info['name'], kernel,
                icon_path=module_icon_path(info, theme='light'))

        # === 插件加载（失败静默，不影响主程序）===
        self.plugins = load_plugins(app_dir)
        self.data_plugin = None
        for plugin in self.plugins:
            try:
                plugin.attach({
                    'service': self.kernel_registry,
                    'app_cfg': app_cfg,
                    'log': log,
                })
                if getattr(plugin, 'name', '') == 'flaskserver':
                    self.data_plugin = plugin
            except Exception as e:
                log.error("插件 attach 失败 %s: %s", plugin, e)
        # 主页数据接口入口卡片（插件缺失时主页保持原样）
        if hasattr(home_page, 'set_data_plugin'):
            home_page.set_data_plugin(self.data_plugin)

        # === 自动开启本地数据接口（仅回环，不开放局域网）===
        # 放到事件循环里延迟启动：不阻塞窗口显示，失败也能弹 InfoBar 提示
        if self.data_plugin is not None:
            QTimer.singleShot(0, home_page._autostart_data_server)

    def _collect_module_runtime_states(self):
        """汇总各模块内核运行状态：{模块名: (connected, collecting)}。"""
        states = {}
        for name, widget in self.modules.items():
            if name in ("主页", "设置"):
                continue
            kernel = getattr(widget, 'kernel', None)
            if kernel is None:
                continue
            try:
                connected = bool(kernel.connected_any())
                collecting = bool(getattr(kernel, 'collecting', False))
            except Exception:
                connected, collecting = False, False
            states[name] = (connected, collecting)
        return states

    @staticmethod
    def _module_key(info, widget):
        """模块在 API 里的稳定 key：类名蛇形化并去掉 Widget 后缀。"""
        key = info.get('key')
        if key:
            return key
        cls = info['class_name']
        snake = re.sub(r'(?<!^)(?=[A-Z])', '_', cls).lower()
        # 去掉 _widget 后缀与尾随下划线（如 PHSensorWidget -> ph_sensor）
        if snake.endswith('_widget'):
            snake = snake[:-len('_widget')]
        return snake.strip('_')

    #: 追加到 StackedWidget 样式末尾的覆盖规则（标记用于防止重复追加）
    _FLAT_CONTENT_QSS = (
        "\n/* flat-content */\n"
        "StackedWidget { border: none; border-radius: 0; background: transparent; }\n"
    )

    def _flatten_content_frame(self):
        """让内容区与标题栏/导航齐平，去掉默认的 1px 边框与左上圆角。

        qfluentwidgets 的 StackedWidget 默认按「内容卡片」绘制：上/左各 1px
        边框 + 左上 10px 圆角 + 半透明背景。本项目每个页面都铺了不透明背景，
        方形页面会把圆角盖成缺角，同时留下一条与页面底色不同的 1px 亮线
        （高分屏缩放下尤其明显）。

        这里在库样式后追加一条覆盖规则：只设 frameWidth / 动态属性都不够，
        因为样式重套时会按 QSS 的 border 把 frameWidth 重新算回 1；让样式表
        本身不含边框，view 才会铺满、页面也与标题栏和导航齐平。
        """
        sw = getattr(self, 'stackedWidget', None)
        if sw is None:
            return
        try:
            qss = sw.styleSheet()
        except RuntimeError:
            # 窗口已销毁（退出/重建）：延迟回调晚于 C++ 对象析构，直接放弃
            return
        if '/* flat-content */' in qss:
            return
        sw.setStyleSheet(qss + self._FLAT_CONTENT_QSS)

    def showEvent(self, event):
        """首次显示主窗口后，按配置自动弹出「项目信息」卡片。

        延迟到事件循环里弹（不阻塞 show 本身），且每次运行只弹一次；
        关掉窗口内「启动时自动显示」复选框后，下次启动不再弹出。
        """
        super().showEvent(event)
        # 首次 show 期间库还会再套一遍窗口样式（会把 frameWidth 重置为 1），
        # 故延后到当前事件处理完再归零内容区边框。
        QTimer.singleShot(0, self._flatten_content_frame)
        if self._intro_shown or not bool(app_cfg.showIntroOnStartup.value):
            return
        self._intro_shown = True
        QTimer.singleShot(400, self._show_project_intro)

    def _show_project_intro(self):
        """弹出「项目信息」卡片（复用主页持有的那一份实例）。"""
        home = getattr(self, 'home_page', None)
        if home is None:
            return
        try:
            home._open_project_dialog()
        except Exception as e:
            log.warning("启动弹出项目信息失败: %s", e)

    def _get_module_desc(self, name):
        """根据模块名返回简短描述"""
        descs = {
            '超声波位移': '测量物体位移和运动轨迹',
            '超声波速度': '回声定位法测量物体速度',
            '力传感器': 'HX711 力/质量传感器测量',
            '温度传感器': 'DS18B20 温度采集与换算',
            '电压传感器': 'ADC 电压采集与分压换算',
            '电学综合': '电压/电流同步采集，计算电阻与电功率',
            'pH传感器': '测量溶液酸碱度',
            '电流传感器': 'ADC 原始数据采集',
        }
        return descs.get(name, '传感器数据采集')

    def switch_module(self, index):
        """兼容旧接口：按索引切换（实际用 switchTo(widget)）"""
        if 0 <= index < len(self.module_widgets):
            self.switchTo(self.module_widgets[index])

    def on_home_module_clicked(self, module_name):
        """主页模块卡片点击 → 切换到对应模块"""
        if module_name in self.modules:
            self.switchTo(self.modules[module_name])

    def _focus_home_search(self):
        """Ctrl+K：切回主页并把焦点交给搜索框。"""
        home = self.modules.get("主页")
        if home is None:
            return
        if self.stackedWidget.currentWidget() is not home:
            self.switchTo(home)
        QTimer.singleShot(0, home.focus_search)

    def change_app_theme(self, theme):
        """切换应用主题（light/dark/auto）：统一走 core.set_app_theme_mode。

        setTheme 落盘 QFluentWidgets.ThemeMode 并广播 themeChanged，
        自定义控件刷新由 _on_fluent_theme_changed 统一完成（固定模式与
        跟随系统同一路径），此处不再手动全量刷新，避免重复与递归。
        """
        if theme not in ("light", "dark", "auto"):
            return
        self._theme_mode = theme
        set_app_theme_mode(theme)

    def _on_fluent_theme_changed(self, _theme=None):
        """qconfig.themeChanged 回调：统一刷新自定义控件。

        固定模式由 change_app_theme 触发，跟随系统由 qfluentwidgets 的
        系统主题监听器触发，二者都经本回调刷新；isDarkTheme() 此时已
        反映新主题（qconfig.set 先更新值再发信号）。
        """
        try:
            actual = "dark" if isDarkTheme() else "light"
            self.current_theme = actual
            self._refresh_custom_theme(actual)
        except Exception as e:
            log.warning("主题变化刷新自定义控件失败: %s", e)

    def _refresh_custom_theme(self, theme):
        """按当前亮/暗主题刷新自定义 widget 颜色（不调用 setTheme）。

        覆盖：导航文字图标重绘 + 设置页 / 主页 / 各传感器模块 apply_theme
        （QScrollArea 背景、QLabel 颜色、图表主题等）。FluentWidgets 组件
        的颜色由 setTheme 统一刷新，不在本方法职责内。
        """
        # 重建侧边栏模块图标（按当前主题重选深/浅 SVG；文字图标换 Normal 颜色）
        for name, (icon_text, nav_item, info) in self._nav_icons.items():
            try:
                svg_path = module_icon_path(info)
                if svg_path:
                    icon = make_svg_icon(svg_path)
                    if not icon.isNull():
                        nav_item.setIcon(icon)
                        continue
                nav_item.setIcon(make_text_icon(icon_text))
            except Exception as e:
                log.warning("重建模块 %s 导航图标失败: %s", name, e)

        # 先刷新设置页（主题下拉框需要反向同步当前主题）
        if "设置" in self.modules:
            try:
                self.modules["设置"].apply_theme(theme)
            except Exception as e:
                log.warning("设置页主题切换失败: %s", e)

        # 主页（卡片、滚动区背景）
        if "主页" in self.modules:
            try:
                self.modules["主页"].apply_theme(theme)
            except Exception as e:
                log.warning("主页主题切换失败: %s", e)

        # 各传感器模块若支持主题切换则一并刷新
        for name, widget in self.modules.items():
            if name in ("主页", "设置"):
                continue
            if hasattr(widget, 'apply_theme'):
                try:
                    widget.apply_theme(theme)
                except Exception as e:
                    log.warning("模块 %s 主题切换失败: %s", name, e)

    def change_chart_engine(self, engine):
        """热切换图表引擎：所有已加载模块的 ChartPanel 原地换引擎。

        ChartPanel.set_engine 内部重建控件并重放最近一次绘制内容，
        当前数据无需重新采集即可在另一引擎下显示。
        未安装的引擎请求在此拦截（设置页已灰显，此处为双保险）。
        """
        if not chart_engine_available(engine):
            log.warning("图表引擎 %s 未安装，忽略切换请求", engine)
            return
        count = 0
        for name, widget in self.modules.items():
            if name in ("主页", "设置"):
                continue
            for panel in widget.findChildren(ChartPanel):
                try:
                    panel.set_engine(engine)
                    count += 1
                except Exception as e:
                    log.warning("[%s] 图表引擎切换失败: %s", name, e)
        log.info("✓ 图表引擎已切换为 %s（%d 个图表面板）", engine, count)

    def refresh_chart_fonts(self):
        """按新字体重绘所有图表面板（切换应用字体后调用）。

        matplotlib 的文字由 rcParams 决定（plot 时读取），pyqtgraph 的
        轴标签同理——两者都要重放一次最近事务才会用上新字体。
        """
        count = 0
        for name, widget in self.modules.items():
            if name in ("主页", "设置"):
                continue
            for panel in widget.findChildren(ChartPanel):
                try:
                    if panel._last is not None:
                        panel._commit(panel._last)   # 重放最近一次事务
                    count += 1
                except Exception as e:
                    log.warning("[%s] 图表字体重绘失败: %s", name, e)
        log.info("✓ 已按新字体重绘 %d 个图表面板", count)

    def _restore_window_geometry(self):
        """窗口记忆：还原上次退出时记住的窗口位置与大小。

        仅在记忆数据合法（尺寸不小于 640×480）且窗口至少一部分仍落在
        当前某块屏幕的可用区内时应用。多屏拔插、分辨率变化导致记忆
        位置跑到屏幕外时放弃还原，保持默认尺寸，避免“打开后找不到窗口”。
        """
        try:
            geo = app_cfg.windowGeometry.value or {}
            rect = QRect(int(geo["x"]), int(geo["y"]),
                         int(geo["w"]), int(geo["h"]))
        except (KeyError, TypeError, ValueError):
            return
        if rect.width() < 640 or rect.height() < 480:
            return
        for screen in QGuiApplication.screens():
            inter = screen.availableGeometry().intersected(rect)
            if inter.width() >= 160 and inter.height() >= 80:
                break
        else:
            log.info("窗口记忆的位置已不在任何屏幕内，使用默认尺寸")
            return
        self.setGeometry(rect)

    def _save_window_state(self):
        """窗口记忆：退出前把位置/大小与最大化状态写入 app_config.json。

        最大化/最小化时记录 normalGeometry（还原前的窗口几何），否则记录
        当前几何；下次启动由 _restore_window_geometry / start_maximized 还原。
        """
        try:
            state = self.windowState()
            maximized = bool(state & Qt.WindowState.WindowMaximized)
            qconfig.set(app_cfg.windowMaximized, maximized)
            if state & (Qt.WindowState.WindowMaximized |
                        Qt.WindowState.WindowMinimized):
                geo = self.normalGeometry()
            else:
                geo = self.geometry()
            qconfig.set(app_cfg.windowGeometry, {
                "x": geo.x(), "y": geo.y(),
                "w": geo.width(), "h": geo.height(),
            })
        except Exception as e:
            log.warning("保存窗口记忆失败: %s", e)

    def closeEvent(self, event):
        """关闭前先弹确认框：未保存实验数据将被销毁。确认后才停止各模块线程。

        注意：确认框**不能**在 closeEvent 内直接 exec()——窗口正处于关闭
        状态时弹出模态对话框，对话框可能无法激活、按钮点击无响应（表现为
        界面卡死）。正确做法：先 event.ignore() 取消本次关闭，再用
        QTimer.singleShot(0) 延迟到正常事件循环里弹框；确认后置
        _exit_confirmed 并再次 close()，此次直接走清理 + 接受关闭。

        子页面销毁不会触发模块自身的 closeEvent，若串口/模拟器线程
        仍在运行，QThread 对象被销毁时会触发 Qt fail-fast 闪退
        （0xC0000409）。确认退出后逐模块调用断开方法（不同模块方法名
        不同：disconnect_all / disconnect_serial）停线程。
        """
        if self._exit_confirmed:
            self._save_window_state()   # 窗口记忆：退出前落盘位置/大小/最大化
            self._stop_module_threads()
            super().closeEvent(event)
            return

        event.ignore()
        if self._exit_dialog_open:
            return  # 已有确认框在等待，避免重复弹框
        self._exit_dialog_open = True
        QTimer.singleShot(0, self._prompt_exit)

    def _prompt_exit(self):
        """在正常事件循环中弹出退出确认框（避免 closeEvent 内嵌套模态循环）。

        用 qfluentwidgets `Dialog`（真正的顶层窗口）而不是 `MessageBox`：
        MessageBox 基于 MaskDialogBase，会被改造成父窗口内部的 WS_CHILD
        叠加层，输入路由依赖 Qt 内部子控件路径，在部分环境下会出现窗口
        能显示但鼠标点击无效（表现为弹窗卡死）。Dialog 是独立顶层窗口，
        输入与焦点处理可靠（与 AI 分析窗口同一组件）。
        """
        self._exit_dialog_open = False
        box = Dialog(
            "退出确认",
            "程序即将退出，所有未保存的实验数据将被销毁。\n确定要退出吗？",
            self,
        )
        box.yesButton.setText("确认退出")
        box.cancelButton.setText("取消")
        # × 与 windowTitleLabel（vBoxLayout[0]，弹窗真正的顶部标题行）同行，
        # 等效「取消」（reject 后 exec() 返回假，不退出）。Dialog 的
        # textLayout 里还有个 titleLabel（库的既有双标题设计），不动它
        add_titlebar_close_button(box, box.vBoxLayout, box.windowTitleLabel)
        box.raise_()
        box.activateWindow()
        if box.exec():
            self._exit_confirmed = True
            self.close()

    def _stop_module_threads(self):
        """逐模块调用断开方法停止串口/模拟器线程（退出清理）。"""
        for name, widget in self.modules.items():
            if name in ("主页", "设置"):
                continue
            for meth in ("shutdown", "disconnect_all", "disconnect_serial"):
                dispose = getattr(widget, meth, None)
                if callable(dispose):
                    try:
                        dispose()
                    except Exception as e:
                        log.warning("退出清理 [%s.%s] 失败: %s", name, meth, e)
                    break


APP_USER_MODEL_ID = 'PhysChem.DigitizerP'


def _set_windows_appusermodelid():
    """设置 Windows AppUserModelID。

    用 python.exe 启动时，任务栏按 AppUserModelID 分组图标；未设置时
    沿用 python.exe 自身图标，窗口 QIcon 对任务栏无效。设置唯一 ID 后
    任务栏才会显示窗口图标（标题栏图标不受影响，一直正常）。
    """
    if sys.platform == 'win32':
        import ctypes
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                APP_USER_MODEL_ID)
        except Exception:
            pass


def _apply_taskbar_identity(window):
    """给主窗口写入任务栏身份属性（显示名 / 图标 / AUMID / 重启命令）。

    仅设置进程级 AUMID 只影响分组：任务栏按钮的名称与图标仍会回退到
    宿主的 python.exe（显示为“Python”）。参照 Chromium 的做法，在窗口
    首次显示前通过 SHGetPropertyStoreForWindow 写入 PKEY_AppUserModel_*：
      - ID                          : 与进程 AUMID 一致，保证分组唯一
      - RelaunchCommand             : 固定到任务栏后的启动命令
      - RelaunchDisplayNameResource : 任务栏按钮 / 跳转列表显示名
      - RelaunchIconResource        : 任务栏按钮图标（assets/images/icon.ico）

    属性必须在 window.show() **之前**写入，Windows 才会采用；
    失败静默忽略（仅影响任务栏外观，不影响功能）。
    """
    if sys.platform != 'win32':
        return
    import ctypes
    from ctypes import wintypes, byref, POINTER

    class GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8),
        ]

    class PROPERTYKEY(ctypes.Structure):
        _fields_ = [("fmtid", GUID), ("pid", wintypes.DWORD)]

    class _PropUnion(ctypes.Union):
        _fields_ = [("pwszVal", wintypes.LPWSTR), ("pad", ctypes.c_byte * 16)]

    class PROPVARIANT(ctypes.Structure):
        _fields_ = [
            ("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort),
            ("r2", ctypes.c_ushort), ("r3", ctypes.c_ushort),
            ("u", _PropUnion),
        ]

    def _guid(text):
        import uuid
        u = uuid.UUID(text)
        return GUID(u.time_low, u.time_mid, u.time_hi_version,
                    (ctypes.c_ubyte * 8)(*u.bytes[8:]))

    try:
        # winId() 会立即创建原生窗口，保证属性写入先于首次显示
        hwnd = int(window.winId())
        store = ctypes.c_void_p()
        shell32 = ctypes.windll.shell32
        shell32.SHGetPropertyStoreForWindow.restype = ctypes.c_long
        shell32.SHGetPropertyStoreForWindow.argtypes = [
            wintypes.HWND, POINTER(GUID), POINTER(ctypes.c_void_p)]
        hr = shell32.SHGetPropertyStoreForWindow(
            wintypes.HWND(hwnd),
            byref(_guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99")),
            byref(store))
        if hr != 0 or not store:
            return

        # IPropertyStore vtable: ... GetValue(5) / SetValue(6) / Commit(7)
        vtbl = ctypes.cast(store, POINTER(POINTER(ctypes.c_void_p))).contents
        SetValue = ctypes.WINFUNCTYPE(
            ctypes.c_long, ctypes.c_void_p, POINTER(PROPERTYKEY),
            POINTER(PROPVARIANT))(vtbl[6])
        Commit = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)(vtbl[7])

        main_script = os.path.abspath(__file__)
        if getattr(sys, 'frozen', False):      # PyInstaller 打包：exe 自身
            relaunch = f'"{sys.executable}"'
        else:                                  # 源码运行：python + main.py
            relaunch = f'"{sys.executable}" "{main_script}"'
        icon_path = os.path.join(
            os.path.dirname(main_script), 'assets', 'images', 'icon.ico')

        appid_fmtid = _guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3")
        # 属性 pid：2=RelaunchCommand 3=RelaunchIconResource
        #          4=RelaunchDisplayNameResource 5=ID
        for pid, value in (
            (5, APP_USER_MODEL_ID),
            (2, relaunch),
            (4, 'PhysChem-DigitizerP'),
            (3, f'{icon_path},0'),
        ):
            buf = ctypes.create_unicode_buffer(value)
            pv = PROPVARIANT()
            pv.vt = 31                          # VT_LPWSTR
            pv.u.pwszVal = ctypes.cast(buf, wintypes.LPWSTR)
            SetValue(store, byref(PROPERTYKEY(appid_fmtid, pid)), byref(pv))
        Commit(store)
    except Exception as e:
        log.warning("设置任务栏身份失败: %s", e)


def _install_qt_warning_filter():
    """过滤两条已知无害的 Qt 内部告警，避免控制台刷屏（不影响功能）。

    - QFont::setPointSize: Point size <= 0 ...：Qt 富文本/Markdown 文本引擎
      在像素字号字体（qfluentwidgets 组件统一用像素字号）上换算点值时触发。
    - QWidgetWindow(...) must be a top level window.：Qt 为窗口设置 transient
      parent 时对 qfluentwidgets 掩码对话框（AI 分析/校准等）父窗口的内部
      检查，对话框功能与显示不受影响。

    仅屏蔽这两条文案；其余 Qt 消息原样交给安装前的处理器（无则写 stderr）。
    """
    from PySide6.QtCore import qInstallMessageHandler

    suppressed = ("QFont::setPointSize: Point size <= 0",
                  "must be a top level window")
    state = {"prev": None}

    def handler(msg_type, context, message):
        if any(k in message for k in suppressed):
            return
        prev = state["prev"]
        if prev is not None:
            prev(msg_type, context, message)
        else:
            sys.stderr.write(message + "\n")

    state["prev"] = qInstallMessageHandler(handler)


def _cli_enabled(argv):
    """GUI 进程里是否开启终端命令控制台（见 cli.py）。

    优先级：--no-cli > --cli > 环境变量 PCD_INTERACTIVE > 自动判断。

    自动判断服务「从终端 python src/main.py 启动」这个常用场景：stdin 是终端
    就开；双击启动或打包成窗口程序（sys.stdin 为 None）时自动跳过，
    默认行为与以前完全一致。
    """
    args = [str(a).lower() for a in argv[1:]]
    if '--no-cli' in args:
        return False
    if '--cli' in args:
        return True
    env = os.environ.get('PCD_INTERACTIVE', '').strip().lower()
    if env in ('0', 'false', 'no', 'off'):
        return False
    if env in ('1', 'true', 'yes', 'on'):
        return True
    if sys.stdin is None:
        return False
    try:
        return bool(sys.stdin.isatty())
    except Exception:
        return False


def _attach_cli(window):
    """起终端命令控制台线程；失败只记日志，不影响界面。"""
    try:
        cli_console.attach_console(
            window.kernel_registry,
            plugin=getattr(window, 'data_plugin', None),
            port=app_cfg.serverPort.value)
    except Exception as e:
        log.warning("终端命令行启动失败: %s", e)


def main():
    _set_windows_appusermodelid()
    _install_qt_warning_filter()
    setup_logging()          # 按 app_config.json 初始化运行日志（默认静默）
    app = QApplication(sys.argv)
    # 触摸屏适配：单指拖动滚动容器执行滚动手势（不改布局与控件尺寸）
    try:
        from touch_scroll import install_touch_scroll
        install_touch_scroll(app)
    except Exception as e:
        log.warning("安装触摸滚动支持失败: %s", e)
    # 恢复上次主题模式（QFluentWidgets.ThemeMode，存于 app_config.json）：
    # 必须在任何 Fluent 组件创建之前执行，否则配置与组件样式不一致
    # （配置深色 + 组件浅色的混合界面，issue #13）
    restore_app_theme()
    # 应用图标（.ico 同时设在 app 和 window 上）
    icon_path = str(Path(__file__).parent / "assets" / "images" / "icon.ico")
    app_icon = QIcon(icon_path)
    # 显式注册各尺寸，避免任务栏按需缩放时取不到合适位图
    for size in (16, 24, 32, 48, 64, 128, 256):
        app_icon.addFile(icon_path, QSize(size, size))
    app.setWindowIcon(app_icon)
    # 内嵌字体：把 assets/fonts/MiSans-Regular.ttf 注册进 Qt（需在 QApplication
    # 之后），再按 app_config.json 的 General.FontFamily 应用。必须在建窗口前
    # 完成——FluentWidgets 组件的字体族来自 qconfig.fontFamilies，晚了就得全量重刷
    try:
        load_embedded_font()
        apply_app_font()
    except Exception as e:
        log.warning("应用字体初始化失败: %s", e)
    # 让 ComboBox 展开时箭头朝上（FluentWidgets 默认始终朝下）
    patch_combobox_arrow_flip()
    # 主题色：「跟随系统主题色」模式读取 Windows 强调色（不落盘）；
    # 自定义模式沿用配置（默认蓝色）。在窗口创建前应用，组件直接以新色渲染
    try:
        if app_cfg.themeColorMode.value == "system":
            set_app_theme_color(system_accent_color(), save=False)
    except Exception as e:
        log.warning("应用系统主题色失败: %s", e)
    # 监听 Windows 系统强调色变化（仅「跟随系统主题色」模式生效）；
    # 引用挂在 app 上防止被垃圾回收
    try:
        from core_ui import SystemAccentListener
        app._system_accent_listener = SystemAccentListener()
        app.installNativeEventFilter(app._system_accent_listener)
    except Exception as e:
        log.warning("安装系统强调色监听失败: %s", e)
    # FluentWidgets 自带 WinUI3 风格，不再需要 Fusion
    window = MainWindow()
    window.setWindowIcon(app_icon)
    # 任务栏身份（显示名/图标）必须在首次 show() 前写入
    _apply_taskbar_identity(window)
    # 窗口记忆：上次退出时最大化则最大化启动，否则按记忆的位置/大小显示
    # （init_ui 已还原窗口几何；首次启动/记忆失效时为自适应的默认尺寸）
    if window.start_maximized:
        window.showMaximized()
    else:
        window.show()
    # 终端命令行：GUI 模式下也能用 CLI 操作同一份内核状态（见 cli.py）。
    # 须在建窗口之后——registry / 数据接口插件都在 MainWindow.init_ui 里创建。
    if _cli_enabled(sys.argv):
        _attach_cli(window)
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
