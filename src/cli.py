# Copyright (c) 2026 wangzhidong2
# SPDX-License-Identifier: GPL-3.0-only

# -*- coding: utf-8 -*-
"""
cli.py — 终端命令行控制台：用一条条命令操作**正在运行**的实例。

三种用法（操作的都是同一份内核状态，桌面端/网页端的改动立即可见）::

    # 1) 另开一个终端，连正在运行的 GUI（或 headless）的数据接口
    python src/cli.py                    # 交互式控制台
    python src/cli.py modules            # 一次性命令，执行完就退出
    python src/cli.py --port 8765 status

    # 2) GUI 从终端启动时，直接在同一个终端里敲命令
    python src/main.py --cli             # 强制开启
    python src/main.py                   # stdin 是终端时自动开启

    # 3) 不连任何服务，本进程直连内核（无 GUI、无 flask；会独占串口）
    python src/cli.py --local modules

设计约束（与 AGENTS.md 一致）：

- 本文件**只用标准库**（json / os / shlex / sys / threading / urllib /
  webbrowser），不 import PySide6 / qfluentwidgets / flask / core_ui，
  因此没有图形界面、没有 flask 的机器也能跑。
- 命令本身不碰 QWidget：一律走 ``core.KernelRegistry``（进程内）或
  flaskserver 的 REST 接口（跨进程），与网页端共用同一条链路。
- 输出用 ``_write()``（本质是 print）：这是用户要看的命令行结果，
  不是运行日志，所以不走 ``core.get_logger``。

后端两条：

    HttpBackend   → REST（默认）。连正在运行的桌面端/无头服务，需 flask
    LocalBackend  → 进程内直连 registry。GUI 同终端控制台与 --local 用这条

命令一览见 ``help``：``python src/cli.py help``。
"""

import json
import os
import shlex
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

_SRC = os.path.dirname(os.path.abspath(__file__))
if _SRC not in sys.path:
    # 让 --local / GUI 进程内控制台都能 import core / module_loader
    sys.path.insert(0, _SRC)

DEFAULT_HOST = '127.0.0.1'
DEFAULT_PORT = 8765
DEFAULT_TIMEOUT = 10.0

PROMPT = 'pcd> '

HELP_TEXT = (
    '命令：\n'
    '  status                          后端与服务状态（地址 / 模块数 / 鉴权 / 串口占用）\n'
    '  modules                         模块列表（key / 名称 / 连接 / 采集 / 点数）\n'
    '  info <key>                      模块详情（通道、参数、最新读数）\n'
    '  actions <key>                   该模块支持的动作清单\n'
    '  collect <key> <start|stop|toggle>  启停/切换采集\n'
    '  clear <key>                     清空该模块已采集的数据\n'
    '  interval <key> <ms>             设置采样间隔（全部通道）\n'
    '  connect <key> [通道id]          按当前模式/端口连接（省略通道=全部）\n'
    '  disconnect <key> [通道id]       断开（省略通道=全部）\n'
    '  params <key> [键=值 ...]        读参数 / 写参数（如 params ph_sensor unit=mV）\n'
    '  reading <key>                   最新读数 + 最近窗口的均值/极值\n'
    '  series <key> [点数]             最近 N 个数据点（默认 10）\n'
    '  csv <key> [文件路径]            导出 CSV（默认当前目录）\n'
    '  lan [on|off|status]             局域网访问开关（会重新绑定监听地址）\n'
    '  token [regen]                   密钥状态 / 重生局域网密钥\n'
    '  open                            浏览器打开仪表盘\n'
    '  help                            显示本帮助\n'
    '  quit / exit                     退出（不影响正在运行的 GUI）\n'
    '\n'
    '通用参数：--url <地址>  --port <端口>  --token <局域网密钥>\n'
    '          --local（本进程直连内核，不连服务）  --timeout <秒>'
)


class CliError(Exception):
    """后端操作失败（连不上 / 鉴权失败 / 接口返回 ok=false）。

    命令处理器只捕获这一种异常，转成一行 ``[错误] ...``；
    其余异常按 bug 处理，打印类型便于排障。
    """


# ============================================================
# 小工具
# ============================================================

def _write(text=''):
    """CLI 结果输出。命令行结果不是运行日志，因此用 print 而非 get_logger。"""
    print(text)


def split_args(line):
    """把一行命令拆成参数列表。

    用 ``posix=False`` 是为了让 Windows 路径里的反斜杠不被当成转义符
    （``csv ph D:\\data\\a.csv`` 能原样取到）；拆完再手工剥掉成对引号。
    """
    try:
        parts = shlex.split(line, posix=False)
    except ValueError:
        # 引号没配对：退化成按空白切分，至少别把整行丢掉
        parts = line.split()
    out = []
    for p in parts:
        if len(p) >= 2 and p[0] == p[-1] and p[0] in ('"', "'"):
            p = p[1:-1]
        out.append(p)
    return out


def _fmt(v, digits=4):
    """把读数/数值格式化成人看的样子。"""
    if v is None:
        return '-'
    if isinstance(v, bool):
        return '是' if v else '否'
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        if v != v:                      # NaN
            return 'nan'
        if abs(v) >= 1e5 or (v and abs(v) < 1e-4):
            return '%.*g' % (digits, v)
        return ('%.*f' % (digits, v)).rstrip('0').rstrip('.') or '0'
    return str(v)


def _int_or(value, default):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


# ============================================================
# 后端一：HTTP（连正在运行的 GUI / 无头服务）
# ============================================================

class HttpBackend:
    """通过 flaskserver 的 REST 接口操作另一个进程里的内核。

    只用到公开端点（见 src/flaskserver/README.md），不反射任何控件；
    本机回环来源免密钥，跨机/局域网来源需要 ``X-Auth-Token``。
    """

    kind = 'http'

    def __init__(self, base_url=None, token='', timeout=DEFAULT_TIMEOUT):
        base = (base_url or 'http://%s:%d' % (DEFAULT_HOST, DEFAULT_PORT)).strip()
        if base and not base.startswith(('http://', 'https://')):
            base = 'http://' + base
        self.base_url = base.rstrip('/')
        self.token = (token or os.environ.get('PCD_TOKEN', '') or '').strip()
        self.timeout = float(timeout or DEFAULT_TIMEOUT)

    # ---- 底层 ----
    def _request(self, method, path, body=None):
        url = self.base_url + path
        data = None
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode('utf-8')
        req = urllib.request.Request(url, data=data, method=method)
        if data is not None:
            req.add_header('Content-Type', 'application/json; charset=utf-8')
        if self.token:
            req.add_header('X-Auth-Token', self.token)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            raise CliError(self._http_error_text(e))
        except urllib.error.URLError as e:
            raise CliError(
                '连不上数据接口 %s：%s\n'
                '（桌面端启动时会自动开启数据接口；也可在启动 GUI 的终端里直接用 '
                '--cli，或改用 --local 直连内核）' % (self.base_url, e.reason))
        except OSError as e:            # 超时、连接被重置等
            raise CliError('请求 %s 失败：%s' % (url, e))

    @staticmethod
    def _http_error_text(err):
        """把服务端统一格式的 {ok, error, message} 转成一句人话。"""
        try:
            payload = json.loads(err.read().decode('utf-8', 'replace'))
        except Exception:
            payload = {}
        msg = (payload.get('message') or payload.get('error')
               or 'HTTP %d' % err.code)
        if err.code in (401, 403):
            msg += '\n（局域网来源需要密钥：--token <密钥> 或环境变量 PCD_TOKEN）'
        return msg

    def _json(self, method, path, body=None):
        raw = self._request(method, path, body)
        try:
            payload = json.loads(raw.decode('utf-8', 'replace'))
        except Exception:
            raise CliError('服务端返回的不是 JSON：%r' % raw[:120])
        if isinstance(payload, dict) and payload.get('ok') is False:
            raise CliError(payload.get('message') or payload.get('error')
                           or '操作失败')
        return payload

    # ---- 读 ----
    def health(self):
        payload = self._json('GET', '/api/health')
        payload.setdefault('url', self.base_url)
        return payload

    def modules(self):
        return self._json('GET', '/api/modules').get('modules') or []

    def snapshot(self, key, points=1):
        return self._json('GET', '/api/modules/%s?points=%d'
                          % (_quote(key), max(0, int(points))))

    # ---- 写 ----
    def command(self, key, action, params=None):
        return self._json('POST', '/api/modules/%s/command' % _quote(key),
                          {'action': action, 'params': params or {}})

    def set_lan(self, enabled):
        return self._json('POST', '/api/settings/web',
                          {'lan_access': bool(enabled)})

    def regen_token(self):
        return self._json('POST', '/api/token/regenerate', {})

    def csv_text(self, key):
        return self._request(
            'GET', '/api/modules/%s/export.csv' % _quote(key)
        ).decode('utf-8', 'replace')

    def dashboard_url(self):
        return self.base_url

    def describe(self):
        return self.base_url

    def close(self):
        """HTTP 后端无长连接，留接口给调用方统一收尾。"""


def _quote(key):
    return urllib.parse.quote(str(key), safe='')


# ============================================================
# 后端二：进程内直连内核（GUI 同终端控制台 / --local）
# ============================================================

class LocalBackend:
    """直接调用 ``core.KernelRegistry``，不经过 HTTP。

    两条调用方：
      * GUI 进程内的终端控制台（``main.py --cli``）——plugin 是桌面端已经
        启动的 flaskserver 插件，因此 lan / token 命令也能用；
      * ``python src/cli.py --local``——没有 GUI、没有 flask，只驱动内核，
        **会独占串口**（与 headless 一样，别和桌面端抢同一台设备）。
    """

    kind = 'local'

    def __init__(self, registry, plugin=None, port=None):
        self.registry = registry
        self.plugin = plugin
        self.port = port

    # ---- 内部 ----
    def _flask_app(self):
        return getattr(self.plugin, '_app', None) if self.plugin is not None else None

    def is_running(self):
        try:
            return bool(self.plugin is not None and self.plugin.is_running())
        except Exception:
            return False

    def _require_plugin(self, action):
        if self.plugin is None:
            raise CliError('当前进程没有数据接口插件（flask 未安装或被删除），'
                           '无法%s' % action)
        return self.plugin

    # ---- 读 ----
    def health(self):
        app = self._flask_app()
        token = bool(getattr(app, '_token', '')) if app is not None else False
        lan = bool(getattr(app, '_allow_lan', False)) if app is not None else False
        running = self.is_running()
        if running and not lan:
            scope = 'loopback'
        else:
            scope = 'auth' if token else 'off'
        return {
            'ok': True,
            'url': (self.plugin.url if running else ''),
            'modules_n': len(self.registry.keys()),
            'lan_access': lan,
            'auth_enabled': token,
            'scope': scope,
            'serial_owners': (self.registry.serial_owners()
                              if hasattr(self.registry, 'serial_owners') else {}),
        }

    def modules(self):
        return self.registry.modules()

    def snapshot(self, key, points=1):
        snap = self.registry.snapshot(key, points=max(0, int(points)))
        if snap is None:
            raise CliError('模块不存在：%s（用 modules 查看）' % key)
        return snap

    # ---- 写 ----
    def command(self, key, action, params=None):
        if key not in self.registry.keys():
            raise CliError('模块不存在：%s（用 modules 查看）' % key)
        res = self.registry.submit_command(key, action, params or {})
        if not isinstance(res, dict):
            res = {'ok': True, 'message': str(res)}
        if res.get('ok') is False:
            raise CliError(res.get('message') or res.get('error') or '命令执行失败')
        return res

    def set_lan(self, enabled):
        plugin = self._require_plugin('切换局域网访问')
        ok, msg = plugin.set_lan_access(bool(enabled))
        if not ok:
            raise CliError(msg)
        return {'ok': True, 'message': msg, 'lan_access': bool(enabled)}

    def regen_token(self):
        """重生密钥；服务在跑就带着新密钥重启（与桌面端按钮行为一致）。"""
        plugin = self._require_plugin('重生局域网密钥')
        cfg = getattr(plugin, '_app_cfg', None)
        token = plugin.regenerate_token()
        if plugin.is_running():
            port = int(self.port or (cfg.serverPort.value if cfg else DEFAULT_PORT))
            plugin.stop()
            ok, msg = plugin.start(
                port=port,
                allow_lan=bool(cfg.serverLanAccess.value) if cfg else False,
                enable_cors=bool(cfg.serverCors.value) if cfg else False,
                token=token)
            if not ok:
                raise CliError('密钥已生成，但数据接口重启失败：%s' % msg)
        return {'ok': True, 'token': token}

    def csv_text(self, key):
        if key not in self.registry.keys():
            raise CliError('模块不存在：%s（用 modules 查看）' % key)
        text = self.registry.csv(key)
        if not text:
            raise CliError('%s 还没有数据可导出' % key)
        return text

    def dashboard_url(self):
        running = self.is_running()
        if running:
            return self.plugin.url or ''
        port = self.port or DEFAULT_PORT
        return 'http://%s:%s' % (DEFAULT_HOST, port)

    def describe(self):
        return '本进程内核（%d 个模块）' % len(self.registry.keys())

    def close(self):
        """内核归 GUI/调用方所有，这里不 shutdown（会断掉正在跑的采集）。"""


# ============================================================
# 命令分发：与后端无关，HttpBackend / LocalBackend 共用
# ============================================================

READING_POINTS = 50        # reading 统计窗口（最近多少个点）


class Console:
    """一行命令 → 一段输出。不依赖 tty，便于 GUI 复用与自动化测试。"""

    def __init__(self, backend, out=None, prompt=PROMPT):
        self.backend = backend
        self._out = out or _write
        self.prompt = prompt

    # ---- 入口 ----
    def execute(self, line):
        """执行一行命令，返回 ``(输出文本, 是否退出)``。

        只把 ``CliError`` 转成 ``[错误] ...``；其余异常带上类型名，
        免得控制台被一个意外异常直接带崩。
        """
        args = split_args(line or '')
        if not args:
            return '', False
        cmd = args[0].lower()
        if cmd in ('quit', 'exit', 'q'):
            return '', True
        handler = _COMMANDS.get(cmd)
        if handler is None:
            return '未知命令：%s（输入 help 查看）' % args[0], False
        try:
            return handler(self, args[1:]) or '', False
        except CliError as e:
            return '[错误] %s' % e, False
        except Exception as e:
            return '[错误] %s: %s' % (type(e).__name__, e), False

    # ---- 小助手 ----
    def _brief(self, key):
        """取一份轻量快照（只留 1 个点，但保留 total_points / latest）。"""
        return self.backend.snapshot(key, points=1)

    def _states(self, snap):
        return ('已连接' if snap.get('connected') else '未连接',
                '采集中' if snap.get('collecting') else '未采集')

    def _channel_arg(self, args, usage):
        """解析可选的通道 id：缺省返回 None（内核按「全部通道」处理）。"""
        if not args:
            return None
        value = _int_or(args[0], None)
        if value is None:
            raise CliError('通道 id 必须是整数：%s\n用法：%s' % (args[0], usage))
        return value

    # ---- 只读命令 ----
    def cmd_help(self, args):
        return HELP_TEXT

    def cmd_status(self, args):
        backend = self.backend
        health = backend.health()
        lines = ['[status] 后端：%s   %s' % (backend.kind, backend.describe())]
        url = health.get('url') or ''
        if url:
            lines.append('[status] 数据接口：%s' % url)
        lines.append('[status] 模块数：%s' % _fmt(health.get('modules_n')))
        lines.append('[status] 局域网访问：%s'
                     % ('开启' if health.get('lan_access') else '关闭'))
        scope = str(health.get('scope') or '')
        if scope:
            label = {'loopback': '本机回环免密钥',
                     'off': '不鉴权（局域网也免密钥）',
                     'auth': '局域网需密钥'}.get(scope, scope)
            lines.append('[status] 鉴权档位：%s' % label)
        owners = health.get('serial_owners') or {}
        if isinstance(owners, dict) and owners:
            rows = []
            for port, owner in owners.items():
                if isinstance(owner, dict):
                    who = owner.get('key') or owner.get('name') or json.dumps(
                        owner, ensure_ascii=False)
                else:
                    who = str(owner)
                rows.append('  %s <- %s' % (port, who))
            lines.append('[status] 串口占用：\n' + '\n'.join(rows))
        return '\n'.join(lines)

    def cmd_modules(self, args):
        rows = self.backend.modules()
        if not rows:
            return '[modules] 没有可用模块'
        lines = ['[modules] %-22s %-14s %-8s %-8s %8s'
                 % ('KEY', '名称', '连接', '采集', '点数')]
        for snap in rows:
            connected, collecting = self._states(snap)
            lines.append('  %-20s %-12s %-6s %-6s %8d' % (
                str(snap.get('key') or ''), str(snap.get('name') or ''),
                connected, collecting, int(snap.get('total_points') or 0)))
        return '\n'.join(lines)

    def cmd_info(self, args):
        if not args:
            return '用法：info <key>'
        key = args[0]
        snap = self._brief(key)
        connected, collecting = self._states(snap)
        lines = ['[info] %s  %s' % (key, snap.get('name') or '')]
        lines.append('  连接：%s   采集：%s   总点数：%s'
                     % (connected, collecting, _fmt(snap.get('total_points'))))
        latest = snap.get('latest') or {}
        if latest:
            lines.append('  最新：t=%s  %s=%s'
                         % (_fmt(latest.get('t')), snap.get('y_label') or 'y',
                            _fmt(latest.get('y'))))
        else:
            lines.append('  最新：暂无数据（先 connect 再 collect start）')
        conn = snap.get('connection') or {}
        if conn:
            lines.append('  连接方式：%s   端口：%s'
                         % (conn.get('mode') or '-', conn.get('port') or '-'))
        for ch in snap.get('channels') or []:
            lines.append('  通道 %-2s %-10s 模式=%-9s 端口=%-8s 间隔=%-6sms 点数=%s 连接=%s'
                         % (_fmt(ch.get('id')), ch.get('name') or '-',
                            ch.get('mode') or '-', ch.get('port') or '-',
                            _fmt(ch.get('sample_interval_ms')),
                            _fmt(ch.get('points_n', ch.get('points',
                                                           ch.get('count')))),
                            '是' if ch.get('connected') else '否'))
        values = snap.get('param_values') or {}
        if values:
            lines.append('  参数：%s' % ', '.join(
                '%s=%s' % (k, _fmt(v)) for k, v in values.items()))
        return '\n'.join(lines)

    def cmd_actions(self, args):
        if not args:
            return '用法：actions <key>'
        snap = self._brief(args[0])
        actions = snap.get('actions') or []
        if not actions:
            return '[actions] %s 没有报告可用动作' % args[0]
        return '[actions] %s\n  %s' % (args[0], '  '.join(actions))

    def cmd_params(self, args):
        if not args:
            return '用法：params <key> [键=值 ...]'
        key = args[0]
        pairs = args[1:]
        if not pairs:
            snap = self._brief(key)
            schema = snap.get('param_schema') or []
            values = snap.get('param_values') or {}
            if not schema:
                return '[params] %s 没有声明可调参数' % key
            lines = ['[params] %s 当前可调参数（写：params %s 键=值）' % (key, key)]
            for field in schema:
                k = field.get('key')
                text = '%s = %s' % (k, _fmt(values.get(k)))
                unit = field.get('unit') or ''
                if unit:
                    text += ' ' + unit
                hint = field.get('label') or ''
                if field.get('type') == 'select':
                    opts = [str(o.get('value')) for o in (field.get('options') or [])]
                    if opts:
                        hint += '（可选：%s）' % ' / '.join(opts)
                lines.append('  %-30s %s' % (text, hint))
            return '\n'.join(lines)

        values = {}
        for pair in pairs:
            if '=' not in pair:
                return '参数格式应为 键=值（如 unit=mV），收到：%s' % pair
            k, v = pair.split('=', 1)
            if not k.strip():
                return '参数名不能为空：%s' % pair
            values[k.strip()] = v.strip()
        res = self.backend.command(key, 'set_params', {'params': values})
        parts = []
        applied = res.get('applied') or {}
        rejected = res.get('rejected') or {}
        if applied:
            parts.append('已应用：%s' % ', '.join(
                '%s=%s' % (k, _fmt(v)) for k, v in applied.items()))
        if rejected:
            parts.append('被拒绝：%s' % ', '.join(
                '%s（%s）' % (k, v) for k, v in rejected.items()))
        if not parts:
            parts.append(str(res.get('message') or '已提交'))
        return '[params] %s %s' % (key, '；'.join(parts))

    def cmd_reading(self, args):
        if not args:
            return '用法：reading <key>'
        key = args[0]
        snap = self.backend.snapshot(key, points=READING_POINTS)
        connected, collecting = self._states(snap)
        y_label = snap.get('y_label') or 'y'
        lines = ['[reading] %s  %s' % (key, snap.get('name') or '')]
        latest = snap.get('latest') or {}
        if latest:
            lines.append('  最新：t=%s  %s=%s'
                         % (_fmt(latest.get('t')), y_label, _fmt(latest.get('y'))))
        else:
            lines.append('  最新：暂无数据（先 connect 再 collect start）')
        ys = [p[1] for p in (snap.get('points') or [])
              if isinstance(p, (list, tuple)) and len(p) >= 2
              and isinstance(p[1], (int, float))]
        if ys:
            lines.append('  最近 %d 点：均值 %s   最小 %s   最大 %s'
                         % (len(ys), _fmt(sum(ys) / len(ys)),
                            _fmt(min(ys)), _fmt(max(ys))))
        lines.append('  总点数：%s   连接：%s   采集：%s'
                     % (_fmt(snap.get('total_points')), connected, collecting))
        return '\n'.join(lines)

    def cmd_series(self, args):
        if not args:
            return '用法：series <key> [点数]'
        key = args[0]
        limit = _int_or(args[1], 10) if len(args) > 1 else 10
        limit = max(1, min(1000, limit))
        snap = self.backend.snapshot(key, points=limit)
        pts = [p for p in (snap.get('points') or [])
               if isinstance(p, (list, tuple)) and len(p) >= 2]
        if not pts:
            return '[series] %s 还没有数据' % key
        lines = ['[series] %s 最后 %d 点（t / %s）'
                 % (key, len(pts), snap.get('y_label') or 'y')]
        for t, y in pts:
            lines.append('  %12s  %s' % (_fmt(t), _fmt(y)))
        return '\n'.join(lines)

    # ---- 写命令 ----
    def cmd_collect(self, args):
        if len(args) < 2 or args[1].lower() not in ('start', 'stop', 'toggle'):
            return '用法：collect <key> <start|stop|toggle>'
        key, action = args[0], args[1].lower()
        res = self.backend.command(key, action)
        snap = self._brief(key)
        return '[collect] %s %s：%s（当前 %s 点，%s）' % (
            key, action, str(res.get('message') or '已执行'),
            _fmt(snap.get('total_points')), self._states(snap)[1])

    def cmd_clear(self, args):
        if not args:
            return '用法：clear <key>'
        key = args[0]
        res = self.backend.command(key, 'clear')
        return '[clear] %s %s（当前 %s 点）' % (
            key, str(res.get('message') or '数据已清空'),
            _fmt(self._brief(key).get('total_points')))

    def cmd_interval(self, args):
        if len(args) < 2:
            return '用法：interval <key> <毫秒>'
        key = args[0]
        ms = _int_or(args[1], None)
        if ms is None or ms < 10:
            return '采样间隔必须是 ≥10 的整数（毫秒）：%s' % args[1]
        res = self.backend.command(key, 'set_sample_interval', {'ms': ms})
        return '[interval] %s %s' % (key, str(res.get('message') or '已设置'))

    def cmd_connect(self, args):
        if not args:
            return '用法：connect <key> [通道id]'
        key = args[0]
        cid = self._channel_arg(args[1:], 'connect <key> [通道id]')
        params = {'channel_id': cid} if cid is not None else {}
        res = self.backend.command(key, 'connect', params)
        snap = self._brief(key)
        return '[connect] %s %s（%s，%s 点）' % (
            key, str(res.get('message') or '已连接'),
            self._states(snap)[0], _fmt(snap.get('total_points')))

    def cmd_disconnect(self, args):
        if not args:
            return '用法：disconnect <key> [通道id]'
        key = args[0]
        cid = self._channel_arg(args[1:], 'disconnect <key> [通道id]')
        params = {'channel_id': cid} if cid is not None else {}
        res = self.backend.command(key, 'disconnect', params)
        return '[disconnect] %s %s' % (key, str(res.get('message') or '已断开'))

    def cmd_csv(self, args):
        if not args:
            return '用法：csv <key> [文件路径]'
        key = args[0]
        path = args[1] if len(args) > 1 else '%s_cli_%s.csv' % (
            key, time.strftime('%Y%m%d_%H%M%S'))
        text = self.backend.csv_text(key)
        try:
            with open(path, 'w', encoding='utf-8', newline='') as f:
                f.write(text)
        except OSError as e:
            raise CliError('写入 %s 失败：%s' % (path, e))
        rows = max(0, text.count('\n') - 1)
        return '[csv] 已导出 %d 行 → %s' % (rows, os.path.abspath(path))

    def cmd_lan(self, args):
        sub = args[0].lower() if args else 'status'
        if sub == 'status':
            health = self.backend.health()
            return '[lan] 局域网访问：%s（数据接口 %s）' % (
                '开启' if health.get('lan_access') else '关闭',
                health.get('url') or '-')
        if sub in ('on', 'off'):
            res = self.backend.set_lan(sub == 'on')
            return '[lan] %s' % str(res.get('message')
                                    or ('局域网访问已%s'
                                        % ('开启' if sub == 'on' else '关闭')))
        return '用法：lan on|off|status'

    def cmd_token(self, args):
        if args and args[0].lower() in ('regen', 'new', 'refresh'):
            res = self.backend.regen_token()
            token = str(res.get('token') or '')
            lines = ['[token] 已重生局域网密钥（长度 %d）：%s' % (len(token), token)]
            lines.append('[token] 本机回环仍免密钥；局域网设备需带请求头 '
                         'X-Auth-Token 或地址 ?token=<密钥>')
            return '\n'.join(lines)
        health = self.backend.health()
        if not health.get('auth_enabled'):
            return '[token] 未启用密钥（仅本机回环，或局域网鉴权已关闭）'
        return '[token] 局域网密钥已启用；重生请输入：token regen（不回显明文）'

    def cmd_open(self, args):
        url = self.backend.dashboard_url()
        if not url:
            return ('[open] 数据接口未运行：先在 GUI 主页「数据接口」卡片打开开关，'
                    '或在本进程控制台执行 lan on')
        try:
            import webbrowser
            webbrowser.open(url)
        except Exception as e:
            return '[open] 打开浏览器失败：%s（地址：%s）' % (e, url)
        return '[open] 已在浏览器打开：%s' % url


# 命令名（含别名）→ Console 方法。quit/exit/q 在 execute() 里直接处理
_COMMANDS = {
    'help': Console.cmd_help,
    '?': Console.cmd_help,
    'status': Console.cmd_status,
    'modules': Console.cmd_modules,
    'ls': Console.cmd_modules,
    'info': Console.cmd_info,
    'actions': Console.cmd_actions,
    'params': Console.cmd_params,
    'reading': Console.cmd_reading,
    'read': Console.cmd_reading,
    'series': Console.cmd_series,
    'collect': Console.cmd_collect,
    'clear': Console.cmd_clear,
    'interval': Console.cmd_interval,
    'connect': Console.cmd_connect,
    'disconnect': Console.cmd_disconnect,
    'csv': Console.cmd_csv,
    'lan': Console.cmd_lan,
    'token': Console.cmd_token,
    'open': Console.cmd_open,
}


# ============================================================
# GUI 进程内控制台（main.py 调用）
# ============================================================

def attach_console(registry, plugin=None, port=None, out=None):
    """在 GUI 进程里起一个读 stdin 的守护线程，返回该线程。

    是否启用由调用方判断（stdin 是终端 / 显式 ``--cli``）；这里只负责
    起线程。线程是 daemon，窗口关掉后随进程一起消失。
    """
    console = Console(LocalBackend(registry, plugin=plugin, port=port), out=out)
    thread = threading.Thread(target=interactive_loop, args=(console,),
                              daemon=True, name='cli-console')
    thread.start()
    return thread


def interactive_loop(console):
    """读一行执行一行，直到 EOF / Ctrl+C / quit。"""
    _write('[cli] 终端命令行已就绪（后端：本进程内核），输入 help 查看命令，'
           'quit 关闭命令行（不会关窗口）。')
    while True:
        try:
            line = input(console.prompt)
        except (EOFError, KeyboardInterrupt):
            _write()
            return
        text, quit_now = console.execute(line)
        if text:
            _write(text)
        if quit_now:
            return


# ============================================================
# 独立入口：python src/cli.py [...]
# ============================================================

def _parse_args(argv):
    """手工解析参数：已知开关在前，第一个非开关词起算命令与命令参数。"""
    opts = {'url': None, 'port': None, 'token': '',
            'local': False, 'timeout': DEFAULT_TIMEOUT}
    rest = []
    i = 0
    while i < len(argv):
        arg = argv[i]
        if rest:                          # 命令之后的词一律当命令参数
            rest.append(arg)
        elif arg in ('-h', '--help'):
            opts['help'] = True
        elif arg in ('-l', '--local'):
            opts['local'] = True
        elif arg in ('-u', '--url'):
            i += 1
            opts['url'] = argv[i] if i < len(argv) else ''
        elif arg.startswith('--url='):
            opts['url'] = arg.split('=', 1)[1]
        elif arg in ('-p', '--port'):
            i += 1
            opts['port'] = _int_or(argv[i] if i < len(argv) else '', None)
        elif arg.startswith('--port='):
            opts['port'] = _int_or(arg.split('=', 1)[1], None)
        elif arg in ('-t', '--token'):
            i += 1
            opts['token'] = argv[i] if i < len(argv) else ''
        elif arg.startswith('--token='):
            opts['token'] = arg.split('=', 1)[1]
        elif arg == '--timeout':
            i += 1
            try:
                opts['timeout'] = float(argv[i] if i < len(argv) else '')
            except (TypeError, ValueError):
                pass
        elif arg.startswith('--timeout='):
            try:
                opts['timeout'] = float(arg.split('=', 1)[1])
            except (TypeError, ValueError):
                pass
        else:
            rest.append(arg)
        i += 1
    return opts, rest


def _make_local_backend():
    """``--local``：本进程加载内核（不需要 GUI / flask，会独占串口）。"""
    try:
        import core
        import module_loader
    except Exception as e:
        raise CliError('加载公共内核失败：%s' % e)
    core.setup_logging(enabled=False)
    try:
        registry = module_loader.build_registry(log_enabled=False)
    except Exception as e:
        raise CliError('传感器内核加载失败：%s' % e)
    return LocalBackend(registry)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    opts, rest = _parse_args(argv)
    if opts.get('help') or (rest and rest[0].lower() in ('help', '?')):
        _write(HELP_TEXT)
        return 0

    backend = None
    try:
        if opts['local']:
            backend = _make_local_backend()
        else:
            base = opts['url']
            if not base and opts['port']:
                base = 'http://%s:%d' % (DEFAULT_HOST, opts['port'])
            backend = HttpBackend(base, token=opts['token'],
                                  timeout=opts['timeout'])
        console = Console(backend)
        if rest:                                   # 一次性命令
            text, _quit = console.execute(' '.join(rest))
            if text:
                _write(text)
            return 1 if text.startswith('[错误]') else 0
        _write('[cli] PhysChem-DigitizerP 命令行控制台（后端：%s  %s）'
               % (backend.kind, backend.describe()))
        interactive_loop(console)
        return 0
    except CliError as e:
        _write('[错误] %s' % e)
        return 1
    except KeyboardInterrupt:
        _write('\n[cli] 已退出')
        return 130
    finally:
        if backend is not None:
            try:
                backend.close()
            except Exception:
                pass


if __name__ == '__main__':
    sys.exit(main())