# Copyright (c) 2026 wangzhidong2
# SPDX-License-Identifier: GPL-3.0-only

# -*- coding: utf-8 -*-
"""
module_loader.py — 传感器模块与插件加载器

只负责扫描目录、解析声明、importlib 动态加载，不含任何 UI。
核心声明放在内核文件（或系统插件入口 __init__.py）的 PLUGIN = PluginSpec(...)；
旧的 MODULE META / PLUGIN META 注释识别区继续兼容。
"""

import os
import sys
import glob
import re
import hashlib
import importlib.util

from core import (
    get_logger,
    PluginSpec, UiSpec, SidebarPlacement, HomePlacement, SettingsPlacement,
    WebPlacement, McpPlacement, SensorKernel,
)

log = get_logger('module_loader')


META_PATTERN = re.compile(
    r'#\s*===\s*MODULE META\s*===\s*\n'
    r'(.*?)'
    r'#\s*===+\s*',
    re.DOTALL
)


def parse_module_meta(file_path):
    """解析模块文件头的识别区注释块（旧格式，兼容保留）。

    Args:
        file_path: 模块 .py 文件的绝对路径

    Returns:
        dict: {'icon': ..., 'name': ..., 'category': ..., 'class': ...,
               可选 'icon_file': ...（assets/ 下图标文件名，多模块共目录时区分图标）}
        解析失败返回 None
    """
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            # 只读前 50 行，识别区在文件头
            head = ''.join(f.readline() for _ in range(50))
    except Exception as e:
        log.warning("读取模块文件失败 %s: %s", file_path, e)
        return None

    m = META_PATTERN.search(head)
    if not m:
        return None

    meta = {}
    for line in m.group(1).splitlines():
        line = line.strip()
        if line.startswith('#'):
            line = line.lstrip('#').strip()
        if ':' in line:
            key, _, value = line.partition(':')
            meta[key.strip().lower()] = value.strip()

    if 'name' not in meta or 'class' not in meta:
        return None

    meta.setdefault('icon', '?')
    meta.setdefault('category', 'physics')
    return meta


def _load_python_file(file_path, mod_prefix):
    """按显式文件路径加载 Python 模块（不进 sys.path）。"""
    base = os.path.splitext(os.path.basename(file_path))[0]
    digest = hashlib.md5(os.path.abspath(file_path).encode('utf-8')).hexdigest()[:8]
    mod_name = '%s_%s_%s' % (mod_prefix, base, digest)
    spec = importlib.util.spec_from_file_location(mod_name, file_path)
    if spec is None or spec.loader is None:
        raise ImportError('无法加载模块: %s' % file_path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


def load_module_kernel(module_file, meta):
    """按旧 MODULE META 的 kernel 字段加载同目录内核类（兼容保留）。

    新内核文件自身声明 PLUGIN；此处仍兼容旧 ``_kernel.py`` 加载方式。
    没有 kernel 字段时返回 None。
    """
    spec_text = str(meta.get('kernel') or '').strip()
    if not spec_text:
        return None
    if ':' in spec_text:
        rel_path, cls_name = spec_text.split(':', 1)
    else:
        rel_path, cls_name = spec_text, 'Kernel'
    rel_path = rel_path.strip()
    cls_name = cls_name.strip()
    if not rel_path.endswith('.py'):
        rel_path += '.py'
    kernel_path = os.path.join(os.path.dirname(module_file), rel_path)
    if not os.path.isfile(kernel_path):
        log.warning("模块内核文件不存在: %s", kernel_path)
        return None
    try:
        mod = _load_python_file(kernel_path, '_sensor_kernel')
        kernel_cls = getattr(mod, cls_name)
        log.info("✓ 已加载内核: %s (%s)", cls_name, kernel_path)
        return kernel_cls
    except Exception as e:
        log.error("模块内核加载失败 %s: %s", kernel_path, e)
        return None


def _scan_view_metas(sub_dir):
    """扫描一个模块目录里的旧 View 文件及其 MODULE META。

    返回 (view_files, kernel_meta_map)：
    - view_files: [(py_file, meta), ...]
    - kernel_meta_map: {kernel 文件名: (view_file, meta)}
    """
    view_files = []
    kernel_meta_map = {}
    for py_file in sorted(glob.glob(os.path.join(sub_dir, '*.py'))):
        base = os.path.basename(py_file)
        if base.startswith('_') or base.startswith('test'):
            continue
        meta = parse_module_meta(py_file)
        if meta:
            view_files.append((py_file, meta))
            k_text = str(meta.get('kernel') or '').strip()
            if k_text:
                k_file = k_text.split(':', 1)[0].strip()
                if not k_file.endswith('.py'):
                    k_file += '.py'
                kernel_meta_map[k_file] = (py_file, meta)
    return view_files, kernel_meta_map


def _fallback_spec_from_meta(meta, view_file, kernel_file=None):
    """旧式 MODULE META 没有内核 PLUGIN 时的兼容声明。"""
    view_base = os.path.basename(view_file)
    key = meta.get('key') or os.path.splitext(view_base)[0]
    return PluginSpec(
        id=key,
        name=meta.get('name', key),
        description=meta.get('desc', ''),
        icon=meta.get('icon', '?'),
        icon_file=meta.get('icon_file', ''),
        category=meta.get('category', 'physics'),
        kind='sensor',
        view='%s:%s' % (view_base, meta.get('class', '')),
        kernel=meta.get('kernel', ''),
        ui=UiSpec(
            sidebar=SidebarPlacement(show=True),
            home=HomePlacement(show=True),
            settings=SettingsPlacement(show=False),
        ),
    )


def _find_kernel_class(mod, kernel_file, kernel_meta_map):
    """从内核模块中找出内核类（兼容旧 META 指定类名）。"""
    base = os.path.basename(kernel_file)
    if base in kernel_meta_map:
        _, meta = kernel_meta_map[base]
        cls_name = str(meta.get('kernel', '')).split(':', 1)[-1].strip()
        if cls_name and hasattr(mod, cls_name):
            return getattr(mod, cls_name)
    candidates = []
    for name, obj in vars(mod).items():
        if not isinstance(obj, type):
            continue
        try:
            if issubclass(obj, SensorKernel) and obj is not SensorKernel:
                if getattr(obj, '__module__', '') == mod.__name__:
                    candidates.append(obj)
        except TypeError:
            continue
    return candidates[0] if candidates else None


def discover_sensor_plugins(sensors_dir):
    """扫描传感器目录：优先读取内核文件里的 PLUGIN 声明。

    返回按侧边栏排序的 record 列表；每个 record 含：
    spec / kernel_class / kernel_file / view_file / view_class_name /
    module_dir / legacy_info
    """
    records = []
    seen_ids = set()
    if not os.path.isdir(sensors_dir):
        log.warning("模块目录不存在: %s", sensors_dir)
        return records

    for sub in sorted(os.listdir(sensors_dir)):
        sub_dir = os.path.join(sensors_dir, sub)
        if not os.path.isdir(sub_dir):
            continue
        view_files, kernel_meta_map = _scan_view_metas(sub_dir)
        kernel_files = sorted(glob.glob(os.path.join(sub_dir, '_kernel*.py')))
        # 兼容旧 META 指向的内核文件（理论上都是 _kernel*.py）
        for k_base in sorted(kernel_meta_map):
            kp = os.path.join(sub_dir, k_base)
            if os.path.isfile(kp) and kp not in kernel_files:
                kernel_files.append(kp)

        used_view_files = set()
        for kernel_file in kernel_files:
            try:
                mod = _load_python_file(kernel_file, '_sensor_kernel')
            except Exception as e:
                log.error("模块内核加载失败 %s: %s", kernel_file, e)
                continue
            kernel_cls = _find_kernel_class(mod, kernel_file, kernel_meta_map)
            if kernel_cls is None:
                log.warning("内核文件未找到内核类: %s", kernel_file)
                continue

            spec = getattr(mod, 'PLUGIN', None)
            view_file = None
            view_class_name = ''
            if not isinstance(spec, PluginSpec):
                # 旧模块没有 PLUGIN：从同目录 View 的 MODULE META 兜底
                meta_entry = kernel_meta_map.get(os.path.basename(kernel_file))
                if meta_entry is None and view_files:
                    meta_entry = view_files[0]
                if meta_entry is None:
                    log.warning("内核缺少 PLUGIN 声明且无 View META: %s",
                                kernel_file)
                    continue
                view_file, meta = meta_entry
                spec = _fallback_spec_from_meta(meta, view_file, kernel_file)
                view_class_name = meta.get('class', '')
            else:
                # 解析 spec.view 指向的 View 文件
                if spec.view:
                    path_part, _, cls_name = spec.view.partition(':')
                    view_file = (path_part if os.path.isabs(path_part)
                                 else os.path.join(sub_dir, path_part))
                    view_class_name = cls_name.strip()
                elif view_files:
                    view_file, meta = view_files[0]
                    view_class_name = meta.get('class', '')
                if spec.view and not os.path.isfile(view_file):
                    log.warning("插件 %s 声明的 View 不存在: %s",
                                spec.id, view_file)
                    view_file = None

            if spec.id in seen_ids:
                log.warning("重复的插件 id，已跳过: %s (%s)",
                            spec.id, kernel_file)
                continue
            seen_ids.add(spec.id)

            if not spec.icon_file:
                # 兼容只有 View META 有 icon_file 的旧模块
                meta_entry = kernel_meta_map.get(os.path.basename(kernel_file))
                if meta_entry:
                    spec.icon_file = meta_entry[1].get('icon_file', '')

            if view_file is None and view_files:
                view_file, meta = view_files[0]
                if not view_class_name:
                    view_class_name = meta.get('class', '')

            records.append({
                'spec': spec,
                'kernel_class': kernel_cls,
                'kernel_file': kernel_file,
                'view_file': view_file,
                'view_class_name': view_class_name or spec.id,
                'module_dir': sub_dir,
                'legacy_view_files': view_files,
            })
            if view_file is not None:
                used_view_files.add(os.path.abspath(view_file))
            log.info("✓ 已发现插件 %s (%s) <- %s",
                     spec.name, spec.category, os.path.basename(kernel_file))

        # 兼容更早的纯 GUI 模块：只有 View META、没有内核文件
        for view_file, meta in view_files:
            if os.path.abspath(view_file) in used_view_files:
                continue
            key = meta.get('key') or os.path.splitext(
                os.path.basename(view_file))[0]
            if key in seen_ids:
                log.warning("重复的插件 id，已跳过: %s (%s)", key, view_file)
                continue
            seen_ids.add(key)
            spec = _fallback_spec_from_meta(meta, view_file)
            records.append({
                'spec': spec,
                'kernel_class': None,
                'kernel_file': None,
                'view_file': view_file,
                'view_class_name': meta.get('class', '') or spec.id,
                'module_dir': sub_dir,
                'legacy_view_files': view_files,
            })
            log.info("✓ 已发现旧式模块 %s (%s) <- %s",
                     spec.name, spec.category, os.path.basename(view_file))

    records.sort(key=lambda r: (r['spec'].ui.sidebar.order,
                                r['spec'].name))
    return records


def _load_view_class(spec, record):
    """按 PLUGIN.view 指定的文件/类名导入 View 类。"""
    view_file = record.get('view_file')
    cls_name = record.get('view_class_name')
    if not view_file or not os.path.isfile(view_file):
        raise FileNotFoundError('View 文件不存在: %s' % view_file)
    mod = _load_python_file(view_file, '_sensor_module')
    if not cls_name or not hasattr(mod, cls_name):
        raise AttributeError('View 文件未定义类 %s: %s' % (cls_name, view_file))
    return mod, getattr(mod, cls_name)


def scan_modules(modules_dir):
    """扫描传感器目录，发现并加载 GUI View（供主窗口使用）。

    声明来自内核文件 PLUGIN；返回 dict 同时保留旧字段名，减少调用方迁移成本。
    """
    discovered = []
    for record in discover_sensor_plugins(modules_dir):
        spec = record['spec']
        try:
            mod, cls = _load_view_class(spec, record)
        except Exception as e:
            log.error("模块加载失败 %s: %s", spec.name, e)
            continue
        view_file = record.get('view_file') or record['kernel_file']
        info = {
            'name': spec.name,
            'key': spec.id,
            'icon': spec.icon,
            'icon_file': spec.icon_file,
            'category': spec.category,
            'class_name': record.get('view_class_name', ''),
            'module': mod,
            'file_path': view_file,
            'kernel_file': record['kernel_file'],
            'kernel_class': record['kernel_class'],
            'spec': spec,
            'module_dir': record['module_dir'],
        }
        discovered.append(info)
        log.info("✓ 已加载模块: %s (%s) <- %s",
                 spec.name, spec.category, os.path.basename(view_file))
    return discovered


def build_registry(sensors_dir=None, log_enabled=True, registry=None):
    """扫描传感器目录，把所有内核加载进一个 ``KernelRegistry``。

    只读取内核文件的 PLUGIN 声明与内核类，**不 import View 文件**，因此可在
    无 GUI 的进程里运行：无头模式（headless.py）、MCP 的 local 后端、CI。
    """
    import core as _core

    if not log_enabled:
        _core.setup_logging(enabled=False)

    src = os.path.dirname(os.path.abspath(__file__))
    if src not in sys.path:
        sys.path.insert(0, src)

    d = sensors_dir or os.path.join(src, 'sensors')
    if not os.path.isdir(d):
        raise RuntimeError('找不到传感器目录: %s' % d)

    reg = registry if registry is not None else _core.KernelRegistry()
    loaded = 0
    for record in discover_sensor_plugins(d):
        spec = record['spec']
        cls = record['kernel_class']
        if cls is None:
            log.info('模块 %s 没有内核，跳过无头注册', spec.id)
            continue
        try:
            kernel = cls()
        except Exception as e:
            log.error('内核 %s 初始化失败: %s', cls.__name__, e)
            continue
        reg.register(spec.id, spec.name, kernel)
        loaded += 1
    if not reg.keys():
        raise RuntimeError('传感器目录下没有可用的内核（含 PLUGIN 声明）: %s' % d)
    log.info('无头内核加载完成：%d 个模块 <- %s', loaded, d)
    return reg


# ============================================================
# 插件加载（flaskserver 等）
#
# 扫描 main.py 所在目录（src/）下的一级子目录：内有 __init__.py 且定义
# PLUGIN = PluginSpec(...)（或旧的 PLUGIN META 识别区）即视为插件。
# 按显式路径加载成正规包（不进 sys.path），失败只记日志并跳过。
# ============================================================

PLUGIN_META_PATTERN = re.compile(r'#\s*===\s*PLUGIN\s+META\s*===\s*(.*)', re.S)
PLUGIN_DECL_PATTERN = re.compile(r'^\s*PLUGIN\s*=\s*PluginSpec\s*\(', re.M)


def _is_plugin_entry(init_path):
    """静态判断目录入口是否声明了插件，避免把内嵌库/普通包当插件执行。"""
    try:
        with open(init_path, 'r', encoding='utf-8') as f:
            text = f.read()
    except Exception as e:
        log.warning("读取插件文件失败 %s: %s", init_path, e)
        return False
    if PLUGIN_DECL_PATTERN.search(text):
        return True
    head = ''.join(text.splitlines(True)[:50])
    return PLUGIN_META_PATTERN.search(head) is not None


def parse_plugin_meta(init_path):
    """解析插件 __init__.py 头部识别区，返回 meta dict 或 None。"""
    try:
        with open(init_path, 'r', encoding='utf-8') as f:
            head = ''.join(f.readline() for _ in range(50))
    except Exception as e:
        log.warning("读取插件文件失败 %s: %s", init_path, e)
        return None
    m = PLUGIN_META_PATTERN.search(head)
    if not m:
        return None
    meta = {}
    for line in m.group(1).splitlines():
        line = line.strip().lstrip('#').strip()
        if ':' in line:
            key, _, value = line.partition(':')
            meta[key.strip().lower()] = value.strip()
    if 'name' not in meta or 'class' not in meta:
        return None
    return meta


def _plugin_spec_from_meta(meta):
    return PluginSpec(
        id=meta.get('name', 'plugin'),
        name=meta.get('name', 'plugin'),
        description=meta.get('desc', ''),
        category='plugin',
        kind='plugin',
        ui=UiSpec(
            sidebar=SidebarPlacement(show=False),
            home=HomePlacement(show=False),
            settings=SettingsPlacement(show=False),
        ),
    )


def load_plugins(app_dir):
    """扫描并加载 app_dir 下的插件，返回插件实例列表。

    插件实例上会挂 ``plugin_spec`` / ``plugin_base_dir`` 供 UI 注册表读取声明。
    """
    plugins = []
    if not os.path.isdir(app_dir):
        return plugins
    for sub in sorted(os.listdir(app_dir)):
        plugin_dir = os.path.join(app_dir, sub)
        init_path = os.path.join(plugin_dir, '__init__.py')
        if not os.path.isfile(init_path):
            continue
        if not _is_plugin_entry(init_path):
            continue
        mod_name = 'physchem_plugin_%s' % sub
        try:
            spec = importlib.util.spec_from_file_location(
                mod_name, init_path,
                submodule_search_locations=[plugin_dir])
            mod = importlib.util.module_from_spec(spec)
            sys.modules[mod_name] = mod
            spec.loader.exec_module(mod)
            plugin_spec = getattr(mod, 'PLUGIN', None)
            meta = parse_plugin_meta(init_path)
            if not isinstance(plugin_spec, PluginSpec):
                if not meta:
                    continue
                plugin_spec = _plugin_spec_from_meta(meta)
                cls_name = meta.get('class')
            else:
                cls_name = (meta or {}).get('class') or plugin_spec.kernel
                if not cls_name:
                    # 无旧 META 时按插件 id 在模块里找 Plugin 类
                    cls_name = 'Plugin'
            cls = getattr(mod, cls_name, None)
            if cls is None:
                log.error("插件未定义类 %s: %s", cls_name, init_path)
                continue
            plugin = cls()
            plugin.plugin_spec = plugin_spec
            plugin.plugin_base_dir = plugin_dir
            plugins.append(plugin)
            log.info("✓ 已加载插件: %s <- %s/", plugin_spec.name, sub)
        except Exception as e:
            log.error("插件加载失败 %s: %s", sub, e)
    return plugins


# ============================================================
# UI 贡献注册表与懒加载工厂
# ============================================================

class PluginRegistry:
    """收集所有传感器模块与系统插件的 PLUGIN 声明，按界面区域排序查询。"""

    def __init__(self):
        self._records = []

    def add(self, spec, **extra):
        if not isinstance(spec, PluginSpec):
            raise ValueError('spec 必须是 PluginSpec')
        if self.get(spec.id) is not None:
            log.warning("重复的插件 id，已忽略: %s", spec.id)
            return None
        record = {'spec': spec, 'id': spec.id}
        record.update(extra)
        self._records.append(record)
        return record

    def all(self):
        return list(self._records)

    def get(self, plugin_id):
        for rec in self._records:
            if rec['id'] == plugin_id:
                return rec
        return None

    def sidebar_entries(self):
        entries = [r for r in self._records
                   if r['spec'].ui.sidebar.show]
        entries.sort(key=lambda r: (
            0 if r['spec'].ui.sidebar.position == 'top' else 1,
            r['spec'].ui.sidebar.order,
            r['spec'].name))
        return entries

    def home_entries(self, slot=None):
        entries = [r for r in self._records
                   if r['spec'].ui.home.show
                   and (slot is None or r['spec'].ui.home.slot == slot)]
        entries.sort(key=lambda r: (
            r['spec'].home_group,
            r['spec'].ui.home.order,
            r['spec'].name))
        return entries

    def settings_entries(self):
        entries = [r for r in self._records
                   if r['spec'].ui.settings.show]
        entries.sort(key=lambda r: (r['spec'].ui.settings.order,
                                    r['spec'].name))
        return entries

    def webui_entries(self):
        entries = [r for r in self._records
                   if r['spec'].ui.webui.show]
        entries.sort(key=lambda r: (r['spec'].ui.webui.order,
                                    r['spec'].name))
        return entries

    def mcp_entries(self):
        return [r for r in self._records if r['spec'].ui.mcp.show]


def load_ui_builder(builder, base_dir):
    """按 ``相对路径.py:函数名`` 加载 GUI 懒加载工厂。

    只在 GUI 线程真正需要设置页/界面时调用，因此不会让内核在无头环境
    导入 PySide6。
    """
    if not builder:
        return None
    path_part, sep, func_name = str(builder).partition(':')
    if not sep or not path_part.strip() or not func_name.strip():
        raise ValueError('UI builder 格式应为 path.py:function: %r' % builder)
    path = path_part.strip()
    if not os.path.isabs(path):
        path = os.path.join(base_dir or '', path)
    path = os.path.abspath(path)
    if not os.path.isfile(path):
        raise FileNotFoundError('UI builder 文件不存在: %s' % path)
    mod = _load_python_file(path, '_plugin_ui')
    func = getattr(mod, func_name.strip(), None)
    if not callable(func):
        raise AttributeError('UI builder 函数不存在: %s' % builder)
    return func
