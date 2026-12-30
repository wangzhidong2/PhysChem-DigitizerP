# -*- coding: utf-8 -*-
"""flaskserver 插件主页右栏卡片（GUI 懒加载）。

由插件 PLUGIN.ui.home 的 slot='rail' + builder 声明加载；
保存数据接口卡片、局域网二维码弹窗与相关操作。
"""

import socket
from urllib.parse import quote

from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel
from PySide6.QtCore import Qt, QSize, QTimer, QUrl, Signal
from PySide6.QtGui import (QFont, QColor, QPainter, QGuiApplication,
                           QDesktopServices)
from qfluentwidgets import (
    FluentIcon as FIF, InfoBar, InfoBarPosition, MessageBox, MessageBoxBase,
    CaptionLabel, SubtitleLabel, LineEdit, PushButton, SwitchButton,
    TransparentToolButton, IconWidget, qconfig,
)

from core import get_logger
from core_ui import FluentCard, app_cfg
from qr_code import qr_matrix

log = get_logger('flaskserver.ui_home')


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


class DataInterfaceCard(FluentCard):
    """主页右栏「数据接口」插件卡片。"""

    data_state_changed = Signal()

    def __init__(self, plugin=None, title='数据接口', icon=None, parent=None):
        """数据接口可折叠卡片（放在主页右栏，默认展开）。

        展开时显示运行状态 / 地址 / 密钥 / 局域网 / 鉴权 / 打开仪表盘等完整内容，
        右上角箭头仍可折叠成一条状态栏；服务生命周期只由开关决定，与卡片展开
        状态解耦。
        """
        super().__init__(title or "数据接口", expanded=True,
                         icon=icon or FIF.IOT, parent=parent)
        self._data_plugin = plugin
        self._data_card = self
        self._restart_busy = False
        self.data_state_changed.connect(self._refresh_data_card)
        if self._data_plugin is not None:
            try:
                self._data_plugin.on_state_change = self.data_state_changed.emit
            except Exception:
                pass

        # ---- header 右侧：状态点 + 状态文字 + 打开仪表盘 + 启停开关（折叠时可见） ----
        # 状态点与文字合成一个控件再挂到 header：右栏较窄，避免原生
        # add_header_widget 的 19px 档间距把标题挤掉
        self._data_status_dot = QLabel(self)
        self._data_status_dot.setFixedSize(10, 10)
        self._data_status_text = CaptionLabel("未运行", self)
        status_box = QWidget(self)
        status_lay = QHBoxLayout(status_box)
        status_lay.setContentsMargins(0, 0, 0, 0)
        status_lay.setSpacing(6)
        status_lay.addWidget(self._data_status_dot)
        status_lay.addWidget(self._data_status_text)
        status_lay.addStretch(1)
        # 服务运行时在折叠态直接给一个打开仪表盘的入口，无需展开卡片
        self._open_dash_btn = TransparentToolButton(FIF.GLOBE, self)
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
        self.add_header_widget(status_box)
        self.add_header_widget(self._open_dash_btn)
        self.add_header_widget(self._sw_server)

        # ---- 内容区（展开后显示） ----
        intro = CaptionLabel("把实验数据开放给 AI Agent 与浏览器仪表盘")
        intro.setWordWrap(True)
        self.add_widget(intro)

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
        self.add_widget(self._sw_lan)

        self._sw_auth = SwitchButton("局域网访问需密钥")
        self._sw_auth.setOnText("局域网访问需密钥")
        self._sw_auth.setToolTip(
            "本机回环访问始终免密钥；开启后局域网设备必须带密钥才能读写")
        self._sw_auth.setChecked(bool(app_cfg.serverAuth.value))
        self._sw_auth.checkedChanged.connect(self._on_auth_switch)
        self.add_widget(self._sw_auth)

        self._sw_autostart = SwitchButton("启动时自动开启")
        self._sw_autostart.setOnText("启动时自动开启")
        self._sw_autostart.setToolTip(
            "程序启动后自动在 127.0.0.1 上开启数据接口（仅本机，不对局域网开放）")
        self._sw_autostart.setChecked(bool(app_cfg.serverAutoStart.value))
        self._sw_autostart.checkedChanged.connect(self._on_autostart_switch)
        self.add_widget(self._sw_autostart)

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
        self.add_widget(self._open_row)

        # ---- flask 未装提示（默认隐藏） ----
        self._hint = CaptionLabel("")
        self._hint.setVisible(False)
        self.add_widget(self._hint)

        # 行距放宽一点，地址/开关行不至于太挤；内容齐了重算一次卡片高度
        self.body.setContentsMargins(20, 12, 20, 16)
        self.body.setSpacing(12)
        self._adjustViewSize()
        self._refresh_data_card()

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
        self.add_widget(row)
        return row

    def _refresh_data_card(self):
        """按插件可用性与服务状态刷新数据接口卡片（含动态显示规则）。"""
        plugin = getattr(self, '_data_plugin', None)
        # 只控制数据接口卡片显隐：右栏里还有「依赖状态」卡片，不能整栏隐藏
        self.setVisible(plugin is not None)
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
            self._adjustViewSize()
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

    def autostart(self):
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
    def ensure_lan_token(self):
        return self._ensure_lan_token()



def build_card(parent=None, ctx=None):
    """根据插件声明构建主页右栏卡片。"""
    ctx = ctx or {}
    placement = ctx.get('home')
    plugin = ctx.get('plugin')
    title = getattr(placement, 'title', '') or '数据接口'
    icon_name = getattr(placement, 'icon', '') or ''
    icon = FIF.IOT
    if icon_name:
        try:
            icon = getattr(FIF, icon_name)
        except Exception:
            icon = FIF.IOT
    return DataInterfaceCard(plugin=plugin, title=title, icon=icon, parent=parent)
