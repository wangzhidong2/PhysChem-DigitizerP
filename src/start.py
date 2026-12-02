# Copyright (c) 2026 wangzhidong2
# SPDX-License-Identifier: GPL-3.0-only

# -*- coding: utf-8 -*-
"""
start.py — 交互式启动器：选择「GUI 桌面端」「无头模式（浏览器访问）」或「命令行」。

用法：
    python src/start.py              # 交互菜单
    python src/start.py gui          # 直接启动 GUI（跳过菜单）
    python src/start.py headless     # 直接启动无头模式（跳过菜单）
    python src/start.py cli          # 命令行（连正在运行的实例）
    python src/start.py cli modules  # 命令行 + 参数原样透传

本文件保持零第三方依赖：只用标准库，因此在任何能跑 Python 的机器上都能
先启动起来，再由它决定拉起哪个子进程。GUI / 无头 / 命令行都用独立进程启动，
避免两套 import（Qt / Flask）互相污染。

命令行模式与 GUI 无关：它通过数据接口（127.0.0.1:8765）操作**已经运行**的
桌面端或无头服务，所以两者可以并存——一边看曲线，一边在终端敲命令。

工作目录：脚本会以项目根目录为基准启动子进程（见 AGENTS.md 的路径约定）。
"""

import os
import subprocess
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_MAIN = os.path.join(_HERE, 'main.py')
_HEADLESS = os.path.join(_HERE, 'headless.py')
_CLI = os.path.join(_HERE, 'cli.py')


def _run(script, extra_args=()):
    """以子进程启动脚本，返回子进程退出码。

    显式把项目根目录设为工作目录：sensor_config.json / app_config.json /
    logs.json 都以项目根为基准（AGENTS.md）。
    """
    root = os.path.dirname(_HERE)
    cmd = [sys.executable, script] + list(extra_args)
    try:
        return subprocess.call(cmd, cwd=root)
    except KeyboardInterrupt:
        print('\n[start] 已取消')
        return 130


def _menu():
    print('=' * 46)
    print('  PhysChem-Digitizer  启动器')
    print('=' * 46)
    print('  1) GUI 桌面端（需要 PySide6 / qfluentwidgets）')
    print('  2) 无头模式（仅浏览器访问，需要 flask）')
    print('  3) 命令行（操作已运行的 1 或 2，需其开启数据接口）')
    print('=' * 46)


def main():
    args = sys.argv[1:]
    if args:
        choice = args[0].lower()
        if choice in ('gui', 'desktop', '1'):
            return _run(_MAIN)
        if choice in ('headless', 'web', '2'):
            return _run(_HEADLESS)
        if choice in ('cli', 'shell', '3'):
            # 其余参数原样透传给 cli.py（如 cli modules / cli --local status）
            return _run(_CLI, args[1:])
        print('[start] 未知参数：%s（可用：gui / headless / cli）' % args[0])
        return 2

    _menu()
    try:
        choice = input('请选择 [1/2/3，默认 1]：').strip()
    except (KeyboardInterrupt, EOFError):
        print('\n[start] 已取消')
        return 130
    if choice == '2':
        return _run(_HEADLESS)
    if choice == '3':
        return _run(_CLI)
    if choice in ('', '1'):
        return _run(_MAIN)
    print('[start] 无效选择：%s' % choice)
    return 2


if __name__ == '__main__':
    sys.exit(main())
