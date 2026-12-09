# -*- mode: python ; coding: utf-8 -*-
# Copyright (c) 2026 wangzhidong2
# SPDX-License-Identifier: GPL-3.0-only

"""PhysChem-DigitizerP 打包配置（PyInstaller onedir 模式）

用法：
    pip install pyinstaller
    pyinstaller --noconfirm PhysChem-DigitizerP.spec

产物：dist/PhysChem-DigitizerP/ 整个目录即绿色程序，压缩后即可分发。
入口仍是 src/main.py：`PhysChem-DigitizerP.exe headless` 可直接跑无头模式
（main.py 顶部按 argv[1] 分流到 headless.py）。

原理（无需改动源码）：
- 源码根 src/ 同时是运行时资源根：core.py 的配置/日志、内嵌字体、传感器与
  插件目录都按 `__file__` 定位。
- 传感器模块由 module_loader.py 用 importlib 按 `__file__` 相对路径动态加载，
  PyInstaller 静态分析发现不了，必须作为**数据文件**手动收集；onedir 模式下
  main 脚本的 `__file__` 指向 _internal/（PyInstaller 6+），datas 收集的文件
  恰好落在同一目录，运行时路径自然对上。注意 datas 的 dest 必须去掉 `src/`
  前缀（落到 _internal/sensors，而不是 _internal/src/sensors）。
- 收集规则与运行期发现规则严格对齐（见 module_loader.scan_modules）：
    · 模块目录**顶层**的 .py：`*_sensor.py` 等 View 文件 + `_kernel*.py` 内核
      （下划线开头且不是 _kernel 的、test* 的、子目录里的都不收）；
    · 模块目录下 **assets/ 整目录**：icon.svg / icon_dark.svg 等界面图标，
      main.module_icon_path() 按「模块文件同级 assets/」取用，漏收则界面回退
      成文字图标（功能不受影响，但外观降级）；
    · 不收 .ino 固件、README.md、vendor-docs/（商家资料，会把包体撑大）。
- flaskserver 插件同理整目录手动收集，含 web/ 静态资源（index.html、app.js、
  style.css、echarts.min.js）——漏了仪表盘能开但图表空白。
- 窗口图标 src/assets/images/、内嵌字体 src/assets/fonts/ 均按 `__file__`
  相对路径查找，整目录打包（新增资源无需再改 spec）。
- 内嵌组件库 qfluentwidgets / qframelesswindow / darkdetect 三个包：
    · 源码内嵌在 src/ 下，_vendor_boot.py 要求三者**成套**存在才会把它们
      放到 sys.path 最前（否则回退已安装版本），所以三个都要收集；
    · qfluentwidgets 的图标/QSS 以 Python 源码形式内嵌在 _rc/resource.py，
      没有独立资源文件，整目录收 .py 即可（不再需要 collect_data_files）。

注意事项：
- onedir 目录模式（非单文件）：onefile 每次运行解压到临时目录，启动慢且
  sensor_config.json / app_config.json 无法跨次持久。
- console=True 保留控制台窗口，传感器加载、串口收发日志实时可见。
- 打包产物内也可以直接往 _internal/sensors/<子目录>/ 丢 .py 与 assets/
  实现免重打包热插拔。
- 可选依赖缺失仍可打包：pyserial 缺失 → 只能跑「模拟器」模式；flask 缺失
  → 主页「数据接口」卡片灰显；matplotlib / pyqtgraph 至少装一个才有图表。
"""

import os
from PyInstaller.utils.hooks import collect_data_files

# 项目根 = spec 所在目录（SPECPATH 由 PyInstaller 注入）。
# 全程用绝对路径，这样在任何目录执行 `pyinstaller .../PhysChem-DigitizerP.spec`
# 都能正确找到源码与资源。
ROOT = os.path.abspath(SPECPATH)
SRC = os.path.join(ROOT, 'src')

#: 打包时整棵剪掉的目录：字节码缓存 + 商家资料（PDF/DOC/实物接线图）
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


# --- 传感器模块：模块顶层 .py + 模块 assets/ 整目录 ---
sensor_datas = []
for dirpath, dirnames, filenames in os.walk(os.path.join(SRC, 'sensors')):
    dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIRS)
    dest = _dest(dirpath)
    parts = dest.split('/')          # sensors / <模块> / [assets / ...]
    in_assets = len(parts) > 2 and parts[2] == 'assets'
    top_of_module = len(parts) == 2 and parts[0] == 'sensors'
    for fn in filenames:
        if fn.endswith(_SKIP_EXTS):
            continue
        path = os.path.join(dirpath, fn)
        if in_assets:
            # 模块图标：main.module_icon_path() 按模块文件同级 assets/ 查找
            sensor_datas.append((path, dest))
        elif (top_of_module and fn.endswith('.py')
                and not fn.startswith('test')
                and (not fn.startswith('_') or fn.startswith('_kernel'))):
            # View 文件（*_sensor.py / *_velocity.py …）与内核（_kernel*.py）；
            # 与 module_loader.scan_modules() 的过滤规则保持一致
            sensor_datas.append((path, dest))

# --- flaskserver 插件：整目录手动收集（.py 与 web/ 静态资源都要）---
# 插件由 module_loader.load_plugins() 按路径 importlib 动态加载，
# PyInstaller 静态分析发现不了；collect_data_files 依赖包可被 import 定位，
# 源码在 src/ 下不可靠，故直接 walk。
plugin_datas = _tree_datas(os.path.join(SRC, 'flaskserver'), 'flaskserver')

# --- 内嵌组件库三件套：整目录收集 .py（含 qfluentwidgets/_rc/resource.py）---
# _vendor_boot.py 用 `os.path.isfile(SRC_DIR/<包>/__init__.py)` 判断内嵌是否齐备，
# 而打包后 SRC_DIR 就是 _internal/，所以三个包的源码必须作为 datas 落到那里；
# 只收 qfluentwidgets 会让判断失败、来源判定与实际导入不一致。
_VENDOR_PACKAGES = ('qfluentwidgets', 'qframelesswindow', 'darkdetect')
vendor_datas = []
for _pkg in _VENDOR_PACKAGES:
    _pkg_dir = os.path.join(SRC, _pkg)
    if os.path.isdir(_pkg_dir):
        vendor_datas += _tree_datas(_pkg_dir, _pkg)
    else:
        # 内嵌目录缺失：退回已安装的同名包（开发机常见），与运行时回退路径一致
        vendor_datas += collect_data_files(_pkg)

datas = (
    sensor_datas
    + plugin_datas
    + vendor_datas
    # 窗口图标 icon.ico、Gitee / GitCode 平台 logo：main.py 按 assets/images/
    # 相对路径加载（github.svg 缺失时回退 FluentIcon，故整目录收即可）
    + _tree_datas(os.path.join(SRC, 'assets', 'images'), 'assets/images')
    # 内嵌字体：core_ui.load_embedded_font() 按 assets/fonts/ 注册。
    #   MiSans-Regular.ttf                     默认字体（桌面端）
    #   HarmonyOS_Sans_SC_Regular.ttf          可选中文面
    #   HarmonyOS_Sans_SC_Regular.woff2        浏览器仪表盘经 /font.css 提供
    #   HarmonyOS_Sans_SC_LICENSE.txt          许可证，随字体一并分发
    # 漏带只会回退系统字体，不会崩；整目录收便于以后换字体。
    + _tree_datas(os.path.join(SRC, 'assets', 'fonts'), 'assets/fonts')
    # 主页「操作说明」弹窗读取的 Markdown 说明书：
    # main.ManualDialog._manual_path() 打包后按 _MEIPASS/docs/user-manual.md 查找
    + [(os.path.join(ROOT, 'docs', 'user-manual.md'), 'docs')]
)
# docs/ 下其余文件（README 截图 png、设计文档）运行时用不到，不打包以控包体。
# sensor_config.json / app_config.json 属于运行期状态，首次启动自动生成，不打包。

a = Analysis(
    [os.path.join(SRC, 'main.py')],
    pathex=[SRC],
    binaries=[],
    datas=datas,
    hiddenimports=[
        # qfluentwidgets 图标渲染依赖 QtSvg（静态扫描可能漏掉）
        'PySide6.QtSvg',
        'PySide6.QtSvgWidgets',
        # flaskserver 插件延迟导入 flask（插件顶层不 import），静态分析漏掉
        'flask',
        'werkzeug',
        # 串口枚举：core.py 在 try 里 `import serial.tools.list_ports`，
        # pyserial 未安装时只是降级为模拟器模式
        'serial.tools.list_ports',
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='PhysChem-DigitizerP',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,           # 保留控制台：传感器加载/串口日志直接可见，便于排障
    icon=os.path.join(SRC, 'assets', 'images', 'icon.ico'),   # exe 文件图标
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name='PhysChem-DigitizerP',
)