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

**交互命令**：在终端直接敲命令（stdin 是终端时自动启用），见 ``help``：

    status                       服务与鉴权状态
    modules                      模块列表（连接/采集/点数）
    collect <key> start|stop     启停采集
    token                        显示密钥状态（不回读明文）
    token regen                  重生密钥并打印到终端
    help / quit

环境变量：
    PCD_HEADLESS_HOST   监听地址，默认 127.0.0.1；设 0.0.0.0 允许局域网访问
    PCD_HEADLESS_PORT   端口，默认 8765
    PCD_TOKEN           局域网访问令牌（回环来源永远免令牌；局域网来源需带）
    PCD_AUTH            局域网是否鉴权：1（默认）/ 0（关闭，同网段免令牌）
    PCD_CORS            是否允许跨域：0（默认）/ 1
    PCD_SENSORS_DIR     传感器目录，默认 src/sensors
    PCD_LOG             设为 1 打开内核日志
    PCD_INTERACTIVE     1 强制启用交互命令 / 0 强制纯服务；缺省按 stdin 是否终端判断
"""

import os
import sys
import secrets
import threading

# 工作目录容错：从任意目录执行时都能 import core / module_loader / flaskserver。
_SRC = os.path.dirname(os.path.abspath(__file__))
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)


HELP_TEXT = (
    '命令：\n'
    '  status                          服务与鉴权状态\n'
    '  modules                         模块列表（key / 连接 / 采集 / 点数）\n'
    '  collect <key> <start|stop|toggle>  启停采集\n'
    '  token                           显示密钥状态（不回读明文）\n'
    '  token regen                     重生局域网密钥并打印到终端\n'
    '  help                            显示本帮助\n'
    '  quit / exit                     退出服务'
)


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


def _env_tri(name):
    """环境变量三态：'1'→True，'0'→False，未设置→None（自动判断）。"""
    v = os.environ.get(name, '').strip().lower()
    if not v:
        return None
    return v in ('1', 'true', 'yes', 'on')


# ============================================================
# 交互命令：纯函数，便于测试（不依赖 tty / HTTP）
# ============================================================

def handle_command(line, ctx):
    """处理一行交互命令，返回 (输出文本, 是否退出)。

    ctx 由 main() 注入：app / registry / host / port / allow_lan / regen。
    命令直接操作进程内的 registry 与 app，不绕 HTTP。
    """
    parts = line.strip().split()
    if not parts:
        return '', False
    cmd = parts[0].lower()
    app = ctx['app']
    registry = ctx['registry']

    if cmd in ('help', '?'):
        return HELP_TEXT, False

    if cmd == 'status':
        scope = 'loopback' if not ctx['allow_lan'] else ('auth' if app._token else 'off')
        host = ctx['host']
        shown = '127.0.0.1' if host in ('0.0.0.0', '') else host
        return ('\n'.join((
            '[status] 服务：运行中  http://%s:%d' % (shown, ctx['port']),
            '[status] 鉴权档位：%s' % scope,
            '[status] 局域网访问：%s' % ('开启' if ctx['allow_lan'] else '关闭'),
            '[status] 模块数：%d' % len(registry.keys()),
        )), False)

    if cmd == 'modules':
        rows = []
        for key in registry.keys():
            snap = registry.snapshot(key)
            if snap is None:
                continue
            rows.append('  %-24s %-10s %-10s %6d 点' % (
                key,
                ('已连接' if snap.get('connected') else '未连接'),
                ('采集中' if snap.get('collecting') else '未采集'),
                int(snap.get('total_points') or 0)))
        if not rows:
            return '[modules] 没有可用模块', False
        return '[modules]\n' + '\n'.join(rows), False

    if cmd == 'collect':
        if len(parts) < 3 or parts[2].lower() not in ('start', 'stop', 'toggle'):
            return '用法：collect <key> <start|stop|toggle>', False
        key, action = parts[1], parts[2].lower()
        if key not in registry.keys():
            return '未知模块：%s（用 modules 查看）' % key, False
        try:
            res = registry.submit_command(key, action, {})
        except Exception as e:
            return '[collect] %s %s 失败：%s' % (key, action, e), False
        text = res.get('message') if isinstance(res, dict) else str(res)
        snap = registry.snapshot(key) or {}
        return ('[collect] %s %s：%s（当前 %d 点，%s）' % (
            key, action, text or '已执行',
            int(snap.get('total_points') or 0),
            '采集中' if snap.get('collecting') else '未采集')), False

    if cmd == 'token':
        if len(parts) >= 2 and parts[1].lower() in ('regen', 'new', 'refresh'):
            ctx['regen']()
            return '', False
        if not app._token:
            return ('[token] 密钥未启用（本机回环免密钥；局域网鉴权关闭或未监听局域网）', False)
        return ('[token] 局域网密钥已启用（长度 %d）；重生请输入：token regen' % len(app._token), False)

    if cmd in ('quit', 'exit', 'q'):
        return '', True

    return '未知命令：%s（输入 help 查看）' % cmd, False


def _interactive_loop(ctx):
    """主线程命令循环。stdout 输出用 print：这是 CLI 结果，不是运行日志。"""
    print('[headless] 交互命令就绪，输入 help 查看；直接回车忽略。')
    while True:
        try:
            line = input('pcd> ')
        except (EOFError, KeyboardInterrupt):
            print()
            break
        out, quit_now = handle_command(line, ctx)
        if out:
            print(out)
        if quit_now:
            break


def _make_regen(app, port):
    """重生密钥：更新 app._token、打印到终端（用户要能拿到新密钥）。"""
    def regen():
        new = secrets.token_hex(8)
        app._token = new
        print('[headless] 已重生局域网密钥：%s' % new)
        print('[headless] 局域网来源访问：http://<本机IP>:%d/?token=%s' % (port, new))
        print('[headless] （本机回环仍免密钥，不需要带 token）')
        return new
    return regen


def main():
    # flask 是必需依赖（主程序里是可选插件，无头模式下它就是核心）
    try:
        import flask  # noqa: F401
        from werkzeug.serving import make_server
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

    regen = _make_regen(app, port)
    # /api/token/regenerate 路由也走同一个重生函数，终端与 HTTP 行为一致
    app._token_regen = regen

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

    httpd = make_server(host, port, app, threaded=True)
    ctx = {
        'app': app, 'registry': registry, 'host': host, 'port': port,
        'allow_lan': allow_lan, 'regen': regen,
    }
    interactive = _env_tri('PCD_INTERACTIVE')
    if interactive is None:
        interactive = bool(sys.stdin and sys.stdin.isatty())

    code = 0
    try:
        if interactive:
            thread = threading.Thread(
                target=httpd.serve_forever, kwargs={'poll_interval': 0.5},
                daemon=True, name='headless-http')
            thread.start()
            print('[headless] HTTP 服务已在后台线程启动。')
            _interactive_loop(ctx)
        else:
            print('[headless] 非交互模式（stdin 非终端），仅提供 HTTP 服务。')
            print('[headless] 按 Ctrl+C 退出；设 PCD_INTERACTIVE=1 可强制启用命令控制台。')
            httpd.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        print('\n[headless] 已退出')
    finally:
        httpd.shutdown()
        for key in list(registry.keys()):
            try:
                registry.get(key).shutdown()
            except Exception:
                pass
    return code


if __name__ == '__main__':
    sys.exit(main())
