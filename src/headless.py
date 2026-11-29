# Copyright (c) 2026 wangzhidong2
# SPDX-License-Identifier: GPL-3.0-only

# -*- coding: utf-8 -*-
"""
headless.py — 无 GUI 入口：只启动内核 + HTTP 数据接口，用浏览器访问。

与主程序（main.py）的区别：完全不 import PySide6 / qfluentwidgets /
core_ui，因此在没有图形界面的服务器、Docker、树莓派上也能跑。
浏览器仪表盘在 ``flaskserver/web/``，由 Flask 直接托管。

内核加载与 MCP 的 local 后端共用 ``module_loader.build_registry()``——
只加载各模块的 ``_kernel*.py``，不 import View 文件。

运行（工作目录必须是项目根，见 AGENTS.md）：::

    python src/headless.py

然后浏览器访问 http://127.0.0.1:8765 （或局域网地址）。

环境变量：
    PCD_HEADLESS_HOST   监听地址，默认 127.0.0.1；设 0.0.0.0 允许局域网访问
    PCD_HEADLESS_PORT   端口，默认 8765
    PCD_TOKEN           局域网访问令牌（回环来源永远免令牌；局域网来源需带）
    PCD_AUTH            局域网是否鉴权：1（默认）/ 0（关闭，同网段免令牌）
    PCD_CORS            是否允许跨域：0（默认）/ 1
    PCD_SENSORS_DIR     传感器目录，默认 src/sensors
    PCD_LOG             设为 1 打开内核日志
    PCD_REPORT_DIR      MCP/报告输出目录（仅提示用，本入口不生成报告）
"""

import os
import sys
import secrets
import time

# 工作目录容错：从任意目录执行时都能 import core / module_loader / flaskserver。
_SRC = os.path.dirname(os.path.abspath(__file__))
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)


def _env_int(name, default):
    try:
        return int(os.environ.get(name, '').strip() or default)
    except (TypeError, ValueError):
        return default


def _env_bool(name, default):
    v = os.environ.get(name, '').strip().lower()
    if not v:
        return default
    return v in ('1', 'true', 'yes', 'on')


def main():
    # flask 是必需依赖（主程序里是可选插件，无头模式下它就是核心）
    try:
        import flask  # noqa: F401
    except ImportError:
        sys.stderr.write(
            '无头模式需要 flask：pip install flask\n'
            '（主程序里 flask 是可选插件，但无头模式下 HTTP 服务是唯一的界面）\n')
        return 2

    import core
    import module_loader
    from flaskserver import server as server_mod

    log_enabled = os.environ.get('PCD_LOG') == '1'
    core.setup_logging(enabled=log_enabled)

    sensors_dir = os.environ.get('PCD_SENSORS_DIR') or os.path.join(_SRC, 'sensors')
    try:
        registry = module_loader.build_registry(
            sensors_dir=sensors_dir, log_enabled=log_enabled)
    except Exception as e:
        sys.stderr.write('内核加载失败：%s\n' % e)
        return 3

    host = os.environ.get('PCD_HEADLESS_HOST', '127.0.0.1').strip() or '127.0.0.1'
    port = _env_int('PCD_HEADLESS_PORT', 8765)
    allow_lan = host not in ('127.0.0.1', 'localhost', '::1')
    enable_auth = _env_bool('PCD_AUTH', True)
    enable_cors = _env_bool('PCD_CORS', False)

    # 令牌只约束局域网来源；回环访问永远免密钥。
    token = os.environ.get('PCD_TOKEN', '').strip()
    if allow_lan and enable_auth and not token:
        token = secrets.token_hex(8)
        sys.stderr.write('[headless] 未设置 PCD_TOKEN，已生成随机局域网密钥：%s\n' % token)
        sys.stderr.write('[headless] 重启后若想沿用，请设置环境变量 PCD_TOKEN 为上面的值。\n')
    if not allow_lan or not enable_auth:
        token = ''

    app = server_mod.build_app(
        registry, token=token, allow_lan=allow_lan,
        enable_cors=enable_cors, app_cfg=None)

    # 令牌重生：无头进程不持久化，重生只在本次运行有效（写到 app 上供路由读取）
    app._token_regen = lambda: (setattr(app, '_token', secrets.token_hex(8)) or app._token)

    lan_ip = server_mod.lan_ip()
    print('[headless] 内核已加载：%d 个模块' % len(registry.keys()))
    print('[headless] 数据接口：http://%s:%d' % (
        '127.0.0.1' if host in ('0.0.0.0', '') else host, port))
    if allow_lan and lan_ip:
        print('[headless] 局域网设备访问：http://%s:%d' % (lan_ip, port))
    if token:
        print('[headless] 局域网访问密钥：%s' % token)
        print('[headless] 局域网来源需在地址栏带 ?token=<密钥> 或请求头 X-Auth-Token。')
    else:
        print('[headless] 本机访问免密钥；局域网鉴权' + ('开启（请设置 PCD_TOKEN）' if allow_lan else '未启用'))
    print('[headless] 按 Ctrl+C 退出')

    try:
        app.run(host=host, port=port, threaded=True, use_reloader=False)
    except KeyboardInterrupt:
        print('\n[headless] 已退出')
    finally:
        for key in list(registry.keys()):
            try:
                registry.get(key).shutdown()
            except Exception:
                pass
    return 0


if __name__ == '__main__':
    sys.exit(main())
