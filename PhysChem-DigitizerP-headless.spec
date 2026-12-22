# -*- mode: python ; coding: utf-8 -*-
# Copyright (c) 2026 wangzhidong2
# SPDX-License-Identifier: GPL-3.0-only

"""PhysChem-DigitizerP 无头版（headless）打包配置（PyInstaller onedir 模式）

用法：
    uv sync                                     # dev 组包含 PyInstaller
    uv pip install --python .venv/bin/python "mcp[cli]>=2.3"   # 可选：MCP
    uv run pyinstaller --noconfirm PhysChem-DigitizerP-headless.spec

产物：dist/PhysChem-DigitizerP-headless/（入口 PhysChem-DigitizerP-headless）
    ./PhysChem-DigitizerP-headless      启动无头服务（内核 + Flask + 浏览器仪表盘）
    ./PhysChem-DigitizerP-headless mcp  MCP 服务（stdio / streamable-http）

与有头版（PhysChem-DigitizerP.spec）的区别：
- 不收集 PySide6 / qfluentwidgets / matplotlib / pyqtgraph / GL 兜底库，
  包体明显更小，也不需要系统 libEGL；
- 入口是 src/headless.py，只带内核、Flask HTTP、Vue 仪表盘静态文件与网页字体；
- 传感器模块由 module_loader.build_registry() 在运行期按 __file__ 相对路径动态
  扫描加载（只读 View 文件头部的 MODULE META、只 import _kernel*.py），PyInstaller
  静态分析发现不了，因此把 sensors 顶层 .py（View 头部 + 内核）作为数据文件
  收集到 _internal/sensors/；
- flaskserver 插件整目录收集，含 web/ 下 Vue 构建产物与移动端页面；
- assets/fonts 只带网页内嵌字体 woff2（/font.css、/font-file 使用）；
- src/main.py 作为数据收集到 _internal/main.py，供 flaskserver._app_version()
  读取 APP_VERSION；
- numpy 由内核数据文件在运行期 import，静态分析发现不了，hiddenimports 显式加入。
"""

import os
from PyInstaller.utils.hooks import collect_submodules

ROOT = os.path.abspath(SPECPATH)
SRC = os.path.join(ROOT, 'src')

_SKIP_DIRS = {'__pycache__', 'vendor-docs'}
_SKIP_EXTS = ('.pyc', '.pyo')


def _dest(path):
    """src/ 下的绝对路径 → datas 落点（相对包根，去掉 src/ 前缀）。"""
    return os.path.relpath(path, SRC).replace(os.sep, '/')


def _tree_datas(abs_dir, dest_dir):
    """把某个资源目录整个收进包，落到 dest_dir（相对 _internal/）。"""
    collected = []
    for dirpath, dirnames, filenames in os.walk(abs_dir):
        dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIRS)
        rel = os.path.relpath(dirpath, abs_dir).replace(os.sep, '/')
        for fn in filenames:
            if fn.endswith(_SKIP_EXTS):
                continue
            collected.append((
                os.path.join(dirpath, fn),
                dest_dir if rel == '.' else dest_dir + '/' + rel,
            ))
    return collected


# --- 传感器模块：顶层 .py（View 头部 MODULE META + _kernel*.py 内核）---
# 必须与 module_loader.build_registry() 的扫描规则保持一致：
# 顶层、非 test*、非下划线开头（View）或 _kernel 开头（内核）。
sensor_datas = []
for dirpath, dirnames, filenames in os.walk(os.path.join(SRC, 'sensors')):
    dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIRS)
    dest = _dest(dirpath)
    parts = dest.split('/')
    top_of_module = len(parts) == 2 and parts[0] == 'sensors'
    for fn in filenames:
        if fn.endswith(_SKIP_EXTS):
            continue
        path = os.path.join(dirpath, fn)
        if (top_of_module and fn.endswith('.py')
                and not fn.startswith('test')
                and (not fn.startswith('_') or fn.startswith('_kernel'))):
            sensor_datas.append((path, dest))

# --- flaskserver 插件：整目录收集（.py 与 web/ 静态资源都要）---
plugin_datas = _tree_datas(os.path.join(SRC, 'flaskserver'), 'flaskserver')

# --- 网页内嵌字体：只带 woff2 与许可证 ---
font_datas = []
_font_dir = os.path.join(SRC, 'assets', 'fonts')
for _fn in ('HarmonyOS_Sans_SC_Regular.woff2',
            'HarmonyOS_Sans_SC_LICENSE.txt'):
    _fp = os.path.join(_font_dir, _fn)
    if os.path.isfile(_fp):
        font_datas.append((_fp, 'assets/fonts'))

datas = (
    sensor_datas
    + plugin_datas
    + font_datas
    # 版本号来源：flaskserver._app_version() 在打包后读取 _internal/main.py
    + [(os.path.join(SRC, 'main.py'), '.')]
)

# sensor_config.json / app_config.json / logs.json 属于运行期状态，不打包。

a = Analysis(
    [os.path.join(SRC, 'headless.py')],
    pathex=[SRC],
    binaries=[],
    datas=datas,
    hiddenimports=[
        # flaskserver 延迟导入 flask / werkzeug，静态分析可能漏掉
        'flask',
        'werkzeug',
        # 传感器内核作为数据文件在运行期 import，numpy 需显式收集
        'numpy',
        # 串口枚举：core.py 在 try 里 import
        'serial.tools.list_ports',
    ] + collect_submodules('mcp'),   # 无头版 `PhysChem-DigitizerP-headless mcp`
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        # 无头版彻底排除图形与绘图栈（内核数据文件不会静态 import 它们）
        'PySide6', 'qfluentwidgets', 'qframelesswindow', 'darkdetect',
        'matplotlib', 'pyqtgraph', 'tkinter',
    ],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='PhysChem-DigitizerP-headless',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name='PhysChem-DigitizerP-headless',
)
