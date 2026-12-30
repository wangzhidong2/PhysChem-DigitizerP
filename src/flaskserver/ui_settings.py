# -*- coding: utf-8 -*-
"""flaskserver 插件设置页贡献（GUI 懒加载）。

由插件声明 ``SettingsPlacement(builder='ui_settings.py:build_group')`` 指定，
只有桌面 GUI 真正构建设置页时才导入本文件，因此内核/无头环境不会加载 Qt。
"""

from core import get_logger

log = get_logger('flaskserver.ui_settings')


def build_group(parent, ctx=None):
    """构建设置页「数据接口」分组（6 张设置卡）。"""
    from qfluentwidgets import (
        FluentIcon as FIF, InfoBar, InfoBarPosition, MessageBox,
        PushButton, SettingCard, SettingCardGroup, SwitchButton,
    )
    from core_ui import SpinBox, app_cfg

    ctx = ctx or {}
    window = ctx.get('window')
    placement = ctx.get('settings')
    title = getattr(placement, 'title', '') or '数据接口'
    group = SettingCardGroup(title, parent)

    def _port_card():
        card = SettingCard(
            FIF.GLOBE, "监听端口",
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

    def _lan_card():
        card = SettingCard(
            FIF.WIFI, "允许局域网访问",
            "开启后同一网络的设备可访问数据接口（含控制）", None)
        sw = SwitchButton(card)
        sw.setOnText("开")
        sw.setOffText("关")
        sw.setChecked(bool(app_cfg.serverLanAccess.value))

        def on_lan_changed(checked):
            if checked:
                box = MessageBox(
                    "开启局域网访问？",
                    "同一网络内的设备将能访问本机数据接口（含控制）。\n"
                    "本机访问始终免密钥；局域网设备默认需要密钥（见下方开关）。\n"
                    "请仅在可信网络中开启。",
                    parent)
                if not box.exec():
                    sw.blockSignals(True)
                    sw.setChecked(False)
                    sw.blockSignals(False)
                    return
                ensure = getattr(window, '_ensure_lan_token', None)
                if callable(ensure):
                    ensure()
            app_cfg.serverLanAccess.value = bool(checked)

        sw.checkedChanged.connect(on_lan_changed)
        card.hBoxLayout.addWidget(sw)
        card.hBoxLayout.addSpacing(16)
        return card

    def _autostart_card():
        card = SettingCard(
            FIF.PLAY, "启动时自动开启数据接口",
            "程序启动后自动在 127.0.0.1 上监听，仅本机可用，不需要密钥", None)
        sw = SwitchButton(card)
        sw.setOnText("开")
        sw.setOffText("关")
        sw.setChecked(bool(app_cfg.serverAutoStart.value))
        sw.checkedChanged.connect(
            lambda c: setattr(app_cfg.serverAutoStart, 'value', bool(c)))
        card.hBoxLayout.addWidget(sw)
        card.hBoxLayout.addSpacing(16)
        return card

    def _auth_card():
        card = SettingCard(
            FIF.CERTIFICATE, "局域网访问需密钥",
            "本机回环访问始终免密钥；开启后局域网设备必须带密钥", None)
        sw = SwitchButton(card)
        sw.setOnText("开")
        sw.setOffText("关")
        sw.setChecked(bool(app_cfg.serverAuth.value))
        sw.checkedChanged.connect(
            lambda c: setattr(app_cfg.serverAuth, 'value', bool(c)))
        card.hBoxLayout.addWidget(sw)
        card.hBoxLayout.addSpacing(16)
        return card

    def _cors_card():
        card = SettingCard(
            FIF.CODE, "允许跨域 (CORS)",
            "允许网页前端跨域调用数据接口（默认关闭）", None)
        sw = SwitchButton(card)
        sw.setOnText("开")
        sw.setOffText("关")
        sw.setChecked(bool(app_cfg.serverCors.value))
        sw.checkedChanged.connect(
            lambda c: setattr(app_cfg.serverCors, 'value', bool(c)))
        card.hBoxLayout.addWidget(sw)
        card.hBoxLayout.addSpacing(16)
        return card

    def _token_card():
        card = SettingCard(
            FIF.CERTIFICATE, "重新生成局域网密钥",
            "旧密钥立即失效，已连接的局域网设备需更新（本机不受影响）",
            None)
        btn = PushButton("重新生成", card)
        btn.setFixedHeight(30)

        def on_regenerate():
            plugin = getattr(window, 'data_plugin', None)
            if plugin is not None:
                token = plugin.regenerate_token()
                if plugin.is_running():
                    plugin.stop()
                    ok, msg = plugin.start(
                        port=app_cfg.serverPort.value,
                        allow_lan=app_cfg.serverLanAccess.value,
                        enable_cors=app_cfg.serverCors.value,
                        token=token)
                    if not ok:
                        log.warning("数据接口带新密钥重启失败: %s", msg)
            InfoBar.success(
                title="密钥已重生",
                content="旧密钥立即失效（本机访问不受影响）",
                duration=2000, position=InfoBarPosition.TOP, parent=parent)

        btn.clicked.connect(on_regenerate)
        card.hBoxLayout.addWidget(btn)
        card.hBoxLayout.addSpacing(16)
        return card

    group.addSettingCard(_autostart_card())
    group.addSettingCard(_port_card())
    group.addSettingCard(_lan_card())
    group.addSettingCard(_auth_card())
    group.addSettingCard(_cors_card())
    group.addSettingCard(_token_card())
    return group
