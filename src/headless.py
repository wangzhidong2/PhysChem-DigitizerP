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
    python src/headless.py mcp      # 无头版 MCP 服务（stdio / streamable-http）

然后浏览器访问 http://127.0.0.1:8765 （或局域网地址）。

**交互命令**：在终端直接敲命令（stdin 是终端时自动启用），见 ``help``：

    status                       服务与鉴权状态
    modules                      模块列表（连接/采集/点数）
    collect <key> start|stop     启停采集
    lan on|off|status            开关局域网访问（重新绑定监听地址）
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
    PCD_OPEN_BROWSER    启动后自动打开浏览器：1 开 / 0 关；缺省本机监听且非 CI 时自动
"""

import os
import sys
import secrets
import threading

# 工作目录容错：从任意目录执行时都能 import core / module_loader / flaskserver。
_SRC = os.path.dirname(os.path.abspath(__file__))
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

# MCP 服务分流（无头包里同样可用）：python src/headless.py mcp
if len(sys.argv) > 1 and sys.argv[1].lower() == 'mcp':
    from flaskserver import mcp_server
    sys.exit(mcp_server.main())


HELP_TEXT = (
    '命令：\n'
    '  status                          服务与鉴权状态\n'
    '  modules                         模块列表（key / 连接 / 采集 / 点数）\n'
    '  collect <key> <start|stop|toggle>  启停采集\n'
    '  lan on|off|status               开关局域网访问（重新绑定监听地址）\n'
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
# 服务控制器：管理 Flask 服务的生命周期，支持在线重绑监听地址
# ============================================================

class ServerController:
    """持有 registry / app / httpd，提供 start / rebind / stop。

    局域网开关本质是「停掉旧 httpd → 用新的 host/token 重建 app → 重新
    绑定端口」。端口不变（同一端口重绑），因此 webui 的 lan_url 仍正确。
    与桌面端插件的 set_lan_access 语义一致。
    """

    def __init__(self, registry, server_mod, port, enable_auth, enable_cors,
                 token=''):
        self.registry = registry
        self.server_mod = server_mod
        self.port = port
        self.enable_auth = enable_auth
        self.enable_cors = enable_cors
        self.base_token = token          # 用户设置的持久令牌（可能为空）
        self.allow_lan = False
        self.app = None
        self.httpd = None
        self._thread = None
        self._host = '127.0.0.1'
        self._lock = threading.Lock()

    def _make_app(self, allow_lan):
        """按当前配置重建 app。局域网开且鉴权开但无令牌时自动生成并记住。

        生成的令牌写入 ``self.base_token``，之后反复开关局域网访问都复用它，
        不会每次重建 app 都换一枚新密钥（否则已打开的链接/扫码立即失效）。
        """
        token = self.base_token
        if allow_lan and self.enable_auth and not token:
            token = secrets.token_urlsafe(24)
            self.base_token = token
            print('[headless] 已生成局域网访问密钥：%s' % token)
            ip = self.server_mod.lan_ip() or '<本机IP>'
            print('[headless] 局域网设备访问：http://%s:%d/?token=%s'
                  % (ip, self.port, token))
        if not allow_lan or not self.enable_auth:
            token = ''
        app = self.server_mod.build_app(
            self.registry, token=token, allow_lan=allow_lan,
            enable_cors=self.enable_cors, app_cfg=None)
        app._token_regen = self.regen_token
        app._lan_control = self.set_lan_access   # webui 开关走这里
        app._port = self.port
        self.allow_lan = allow_lan
        self.app = app
        return app

    def _bind(self, host):
        from werkzeug.serving import make_server
        return make_server(host, self.port, self.app, threaded=True)

    def start(self, host):
        """首次启动：建 app + 绑定 + 后台线程。返回 (ok, msg)。"""
        with self._lock:
            old_app, old_allow = self.app, self.allow_lan
            # 监听地址决定是否处于局域网模式；不能沿用 __init__ 里恒为
            # False 的旧值，否则以 0.0.0.0 启动时 token 会被清空。
            self.allow_lan = host not in ('127.0.0.1', 'localhost', '::1')
            self._make_app(self.allow_lan)
            try:
                self.httpd = self._bind(host)
            except Exception as e:
                self.app = old_app
                self.allow_lan = old_allow
                return False, '绑定 %s:%d 失败：%s' % (host, self.port, e)
            self._thread = threading.Thread(
                target=self.httpd.serve_forever,
                kwargs={'poll_interval': 0.5}, daemon=True, name='headless-http')
            self._thread.start()
            self._host = host
            return True, 'http://%s:%d' % (
                '127.0.0.1' if host in ('0.0.0.0', '') else host, self.port)

    @staticmethod
    def _shutdown_httpd(httpd, thread=None):
        """彻底停止一个 HTTP 服务：结束 accept 循环、关闭监听 socket、等待线程。"""
        if httpd is None:
            return
        try:
            httpd.shutdown()
        except Exception:
            pass
        try:
            httpd.server_close()
        except Exception:
            pass
        if thread is not None and thread is not threading.current_thread():
            try:
                thread.join(2.0)
            except Exception:
                pass

    def set_lan_access(self, enabled):
        """开/关局域网：停旧服务并释放端口 → 重建 app → 重绑 0.0.0.0 / 127.0.0.1。"""
        if not isinstance(enabled, bool):
            return False, 'lan_access 必须是布尔值'
        with self._lock:
            if enabled == self.allow_lan:
                return True, '局域网访问已是%s状态' % ('开启' if enabled else '关闭')
            old = self.httpd
            old_thread = self._thread
            old_host = getattr(self, '_host', '127.0.0.1')
            old_app = self.app
            old_allow = self.allow_lan
            host = '0.0.0.0' if enabled else '127.0.0.1'
            # 必须先停旧监听（shutdown + server_close + join），释放同端口的
            # socket 后再绑定新地址；否则 Linux/macOS 会 EADDRINUSE。
            # 令牌在 _make_app 内复用 self.base_token，不会因重绑而变化。
            self._shutdown_httpd(old, old_thread)
            self.httpd = None
            self._thread = None
            self._make_app(enabled)
            try:
                new_httpd = self._bind(host)
            except Exception as e:
                # 回滚：恢复旧 app / allow_lan，并按旧地址重新绑定
                self.app = old_app
                self.allow_lan = old_allow
                try:
                    rollback = self._bind(old_host)
                except Exception as e2:
                    return False, '重绑失败：%s（回滚也失败：%s）' % (e, e2)
                self.httpd = rollback
                self._thread = threading.Thread(
                    target=rollback.serve_forever,
                    kwargs={'poll_interval': 0.5}, daemon=True, name='headless-http')
                self._thread.start()
                self._host = old_host
                return False, '重绑失败：%s' % e
            self.httpd = new_httpd
            self._thread = threading.Thread(
                target=new_httpd.serve_forever,
                kwargs={'poll_interval': 0.5}, daemon=True, name='headless-http')
            self._thread.start()
            self._host = host
            return True, '局域网访问已%s' % ('开启' if enabled else '关闭')

    def stop(self):
        with self._lock:
            self._shutdown_httpd(self.httpd, self._thread)
            self.httpd = None
            self._thread = None

    def regen_token(self):
        """重生令牌：同步 base_token（后续开关局域网继续沿用）并打印到终端。"""
        new = secrets.token_urlsafe(24)
        self.base_token = new
        if self.app is not None:
            self.app._token = new
        ip = self.server_mod.lan_ip() or '<本机IP>'
        print('[headless] 已重生局域网密钥：%s' % new)
        if self.allow_lan:
            print('[headless] 局域网来源访问：http://%s:%d/?token=%s' % (ip, self.port, new))
        print('[headless] （本机回环仍免密钥，不需要带 token）')
        return new


# ============================================================
# 交互命令：纯函数，便于测试（不依赖 tty / HTTP）
# ============================================================

def handle_command(line, ctx):
    """处理一行交互命令，返回 (输出文本, 是否退出)。

    ctx 由 main() 注入：ctl(ServerController) / registry / port。
    命令直接操作进程内的 controller 与 registry，不绕 HTTP。
    """
    parts = line.strip().split()
    if not parts:
        return '', False
    cmd = parts[0].lower()
    ctl = ctx['ctl']
    registry = ctx['registry']
    app = ctl.app

    if cmd in ('help', '?'):
        return HELP_TEXT, False

    if cmd == 'status':
        scope = 'loopback' if not ctl.allow_lan else ('auth' if app._token else 'off')
        host = getattr(ctl, '_host', '127.0.0.1')
        shown = '127.0.0.1' if host in ('0.0.0.0', '') else host
        return ('\n'.join((
            '[status] 服务：运行中  http://%s:%d' % (shown, ctl.port),
            '[status] 鉴权档位：%s' % scope,
            '[status] 局域网访问：%s' % ('开启' if ctl.allow_lan else '关闭'),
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

    if cmd == 'lan':
        sub = parts[1].lower() if len(parts) >= 2 else 'status'
        if sub == 'status':
            return ('[lan] 局域网访问：%s（监听 %s）' % (
                '开启' if ctl.allow_lan else '关闭',
                '0.0.0.0' if ctl.allow_lan else '127.0.0.1')), False
        if sub in ('on', 'off'):
            ok, msg = ctl.set_lan_access(sub == 'on')
            return '[lan] %s%s' % (msg, '' if ok else '（已回滚）'), False
        return '用法：lan on|off|status', False

    if cmd == 'token':
        if len(parts) >= 2 and parts[1].lower() in ('regen', 'new', 'refresh'):
            ctl.regen_token()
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


def _is_ci():
    """CI 环境（不自动弹浏览器）。"""
    v = os.environ.get('CI', '').strip().lower()
    return v in ('1', 'true', 'yes', 'on')


def _has_desktop_for_browser():
    """当前会话是否有可用的桌面浏览器环境。

    Linux 无 DISPLAY / WAYLAND_DISPLAY / BROWSER 时（服务器、Docker、SSH 无 X11）
    不自动打开，避免 webbrowser 回退到 lynx/w3m 等终端浏览器卡住进程。
    """
    if sys.platform.startswith('linux'):
        return bool(os.environ.get('DISPLAY')
                    or os.environ.get('WAYLAND_DISPLAY')
                    or os.environ.get('BROWSER'))
    return True


def _should_open_browser(host):
    """是否在启动成功后自动打开仪表盘。

    优先级：PCD_OPEN_BROWSER 显式指定 > 自动判断（非 CI、本机回环监听、有桌面）。
    """
    forced = _env_tri('PCD_OPEN_BROWSER')
    if forced is not None:
        return forced
    if _is_ci():
        return False
    if host not in ('127.0.0.1', 'localhost', '::1'):
        return False
    return _has_desktop_for_browser()


def _open_dashboard_browser(port):
    """用系统默认浏览器打开仪表盘（失败只提示，不影响服务）。"""
    url = 'http://127.0.0.1:%d' % port
    try:
        import webbrowser
        opened = webbrowser.open(url)
    except Exception as e:
        print('[headless] 自动打开浏览器失败：%s（请手动访问 %s）' % (e, url))
        return
    if opened:
        print('[headless] 已在浏览器打开：%s' % url)
    else:
        print('[headless] 未找到可用浏览器，请手动访问：%s' % url)


def _print_startup(ctl, base_token):
    """打印启动信息（含密钥）。"""
    ip = ctl.server_mod.lan_ip()
    print('[headless] 内核已加载：%d 个模块' % len(ctl.registry.keys()))
    print('[headless] 数据接口：http://127.0.0.1:%d' % ctl.port)
    if ctl.allow_lan and ip:
        print('[headless] 局域网设备访问：http://%s:%d' % (ip, ctl.port))
    token = ctl.app._token if ctl.app else ''
    if token:
        print('[headless] 局域网访问密钥：%s' % token)
        print('[headless] 局域网来源需在地址栏带 ?token=<密钥> 或请求头 X-Auth-Token。')
    else:
        print('[headless] 本机访问免密钥；局域网鉴权' + (
            '开启（开启局域网访问时会生成密钥）' if ctl.enable_auth else '未启用'))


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
    base_token = os.environ.get('PCD_TOKEN', '').strip()

    ctl = ServerController(registry, server_mod, port, enable_auth,
                           enable_cors, token=base_token)
    ok, msg = ctl.start(host)
    if not ok:
        sys.stderr.write('[headless] 启动失败：%s\n' % msg)
        return 4
    _print_startup(ctl, base_token)

    if _should_open_browser(host):
        # 稍等片刻，确保启动信息先打印、端口就绪后再拉起浏览器
        timer = threading.Timer(0.4, _open_dashboard_browser, args=(port,))
        timer.daemon = True
        timer.start()

    ctx = {'ctl': ctl, 'registry': registry, 'port': port}
    interactive = _env_tri('PCD_INTERACTIVE')
    if interactive is None:
        interactive = bool(sys.stdin and sys.stdin.isatty())

    code = 0
    try:
        if interactive:
            _interactive_loop(ctx)
        else:
            # 非交互：httpd 由 start() 的后台线程跑；主线程只等待退出信号。
            # 这样 webui 触发 set_lan_access() 重绑 httpd 时，主线程不受影响。
            print('[headless] 非交互模式（stdin 非终端），仅提供 HTTP 服务。')
            print('[headless] 按 Ctrl+C 退出；设 PCD_INTERACTIVE=1 可强制启用命令控制台。')
            threading.Event().wait()
    except KeyboardInterrupt:
        print('\n[headless] 已退出')
    finally:
        ctl.stop()
        for key in list(registry.keys()):
            try:
                registry.get(key).shutdown()
            except Exception:
                pass
    return code


if __name__ == '__main__':
    sys.exit(main())
