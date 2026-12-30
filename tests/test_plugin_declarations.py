# -*- coding: utf-8 -*-
"""声明驱动插件渲染测试（测试代码，不参与打包）。

在临时目录里链接真实 src，并模拟新增一个传感器模块 sensors/demo：
- 内核文件里的 PLUGIN 声明应被无头发现与内核注册；
- 声明应驱动桌面端侧边栏（底部导航）、主页磁贴（化学分组/排序/自定义 SVG 图标）
  以及设置页分组（按 order 插入核心分组之间）的渲染。

用法（需先安装 requirements.txt 依赖，Linux 无显示环境用 offscreen）：
    QT_QPA_PLATFORM=offscreen python tests/test_plugin_declarations.py
    QT_QPA_PLATFORM=offscreen python tests/test_plugin_declarations.py \
        --screenshot-dir /path/to/shots
"""

import argparse
import os
import shutil
import sys
import tempfile
import textwrap
import time

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(REPO_ROOT, 'src')


# ---------------- 模拟新模块的测试夹具 ----------------
DEMO_KERNEL = '''\
# -*- coding: utf-8 -*-
from core import (
    SensorKernel, ChannelBase, get_logger, CHANNEL_COLORS,
    PluginSpec, UiSpec, SidebarPlacement, HomePlacement, SettingsPlacement,
    WebPlacement, McpPlacement,
)

PLUGIN = PluginSpec(
    id='demo_sensor',
    name='模拟传感器',
    description='声明驱动渲染验证模块',
    version='0.1.0',
    icon='D',
    icon_file='icon.svg',
    category='chemistry',
    view='demo_sensor.py:DemoSensorWidget',
    search_aliases=('demo', '模拟', '测试模块'),
    ui=UiSpec(
        sidebar=SidebarPlacement(show=True, position='bottom', order=15,
                                 label='模拟实验'),
        home=HomePlacement(show=True, slot='grid', group='chemistry', order=15,
                           description='由内核 PLUGIN 声明生成的测试磁贴'),
        settings=SettingsPlacement(show=True, title='模拟实验设置',
                                   section='demo_sensor', order=35,
                                   builder='_ui_settings.py:build_group'),
        webui=WebPlacement(show=True, order=15),
        mcp=McpPlacement(show=True),
    ),
)

log = get_logger('demo_sensor_kernel')


class DemoChannel(ChannelBase):
    def __init__(self, cid, name, color, mode='serial', port='',
                 sample_interval_ms=100, visible=True):
        super().__init__(cid, name, color, mode=mode, port=port,
                         sample_interval_ms=sample_interval_ms,
                         visible=visible)
        self.data = []
        self.raw_data = self.data
        self.value_data = self.data


class DemoKernel(SensorKernel):
    key = 'demo_sensor'
    title = '模拟传感器'
    y_label = '模拟值'

    def __init__(self):
        super().__init__()
        self.channels.append(self.make_channel())

    def make_channel(self, color=None, mode='serial', port='', name=None,
                     sample_interval_ms=None, visible=True, **params):
        return DemoChannel(1, name or '通道1', color or CHANNEL_COLORS[0],
                           mode=mode, port=port,
                           sample_interval_ms=sample_interval_ms or 100,
                           visible=visible)

    def decode_line(self, line, channel):
        try:
            return float(str(line).strip().split(',')[-1])
        except (ValueError, IndexError):
            return None

    def convert(self, channel, raw):
        return float(raw)
'''

DEMO_VIEW = '''\
# -*- coding: utf-8 -*-
import os
import sys
import importlib.util

_here = os.path.dirname(os.path.abspath(__file__))
_src = os.path.dirname(os.path.dirname(_here))
if _src not in sys.path:
    sys.path.insert(0, _src)

import _vendor_boot  # noqa: F401
from PySide6.QtWidgets import QWidget, QVBoxLayout
from qfluentwidgets import TitleLabel, BodyLabel, CaptionLabel, FluentIcon as FIF

from core import get_logger
from core_ui import FluentCard, page_bg_style, apply_module_theme

log = get_logger('demo_sensor')


class DemoSensorWidget(QWidget):
    def __init__(self, kernel=None):
        super().__init__()
        self.kernel = kernel or self._create_default_kernel()
        self.init_ui()

    @staticmethod
    def _create_default_kernel():
        path = os.path.join(_here, '_kernel_demo.py')
        spec = importlib.util.spec_from_file_location('_sensor_kernel_demo', path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.DemoKernel()

    def init_ui(self):
        self.setStyleSheet(page_bg_style())
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 24)
        outer.setSpacing(16)
        card = FluentCard("模拟实验模块", expanded=True,
                          icon=FIF.DEVELOPER_TOOLS)
        card.add_widget(TitleLabel("模拟传感器（声明驱动）"))
        card.add_widget(BodyLabel(
            "本页面由 sensors/demo/_kernel_demo.py 中的 PLUGIN 声明自动注册，"
            "未修改 main.py 或任何中心列表。"))
        card.add_widget(CaptionLabel(
            "声明内容：侧边栏=模拟实验(bottom, order=15) / "
            "主页=chemistry 磁贴 / 设置=模拟实验设置(order=35)"))
        outer.addWidget(card)
        outer.addStretch(1)

    def apply_theme(self, theme):
        apply_module_theme(self, theme)
'''

DEMO_SETTINGS = '''\
# -*- coding: utf-8 -*-
from core import get_logger

log = get_logger('demo_sensor.ui_settings')


def build_group(parent, ctx=None):
    from qfluentwidgets import (
        FluentIcon as FIF, InfoBar, InfoBarPosition, PushButton,
        SettingCard, SettingCardGroup,
    )

    ctx = ctx or {}
    placement = ctx.get('settings')
    title = getattr(placement, 'title', '') or '模拟实验设置'
    group = SettingCardGroup(title, parent)

    card = SettingCard(
        FIF.DEVELOPER_TOOLS,
        "模拟实验参数",
        "本卡片由模块 _ui_settings.py:build_group 声明式构建",
        None,
    )
    btn = PushButton("触发提示", card)

    def _on_click():
        win = parent.window() if parent is not None else None
        InfoBar.success(
            title="模拟传感器",
            content="设置页 builder 已生效",
            duration=2000,
            position=InfoBarPosition.TOP,
            parent=win,
        )

    btn.clicked.connect(_on_click)
    card.hBoxLayout.addWidget(btn)
    card.hBoxLayout.addSpacing(16)
    group.addSettingCard(card)
    group.addSettingCard(SettingCard(
        FIF.INFO,
        "声明来源",
        "sensors/demo/_kernel_demo.py: PLUGIN.ui.settings.order = 35",
        None,
    ))
    return group
'''

DEMO_SVG = '''\
<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">
  <rect x="6" y="6" width="52" height="52" rx="12" fill="#0078d4"/>
  <path d="M22 18h11c9 0 15 5.5 15 14s-6 14-15 14H22V18zm9 22c5 0 8-2.8 8-8s-3-8-8-8h-2v16h2z" fill="#ffffff"/>
</svg>
'''


def build_sandbox():
    """在临时目录链接真实 src，并加入模拟模块 sensors/demo。"""
    tmp = tempfile.mkdtemp(prefix='pcd-plugin-test-')
    app_dir = os.path.join(tmp, 'src')
    os.makedirs(app_dir)
    for name in os.listdir(SRC_DIR):
        if name in ('__pycache__', 'sensors'):
            continue
        os.symlink(os.path.join(SRC_DIR, name), os.path.join(app_dir, name))
    sensors_dir = os.path.join(app_dir, 'sensors')
    os.makedirs(sensors_dir)
    for name in os.listdir(os.path.join(SRC_DIR, 'sensors')):
        if name == '__pycache__':
            continue
        os.symlink(os.path.join(SRC_DIR, 'sensors', name),
                   os.path.join(sensors_dir, name))

    demo_dir = os.path.join(sensors_dir, 'demo')
    os.makedirs(os.path.join(demo_dir, 'assets'))
    for filename, content in (
        ('_kernel_demo.py', DEMO_KERNEL),
        ('demo_sensor.py', DEMO_VIEW),
        ('_ui_settings.py', DEMO_SETTINGS),
        ('assets/icon.svg', DEMO_SVG),
    ):
        with open(os.path.join(demo_dir, filename), 'w', encoding='utf-8') as f:
            f.write(textwrap.dedent(content))
    return tmp, app_dir


def headless_checks(sensors_dir):
    """无头阶段：只读内核声明，确认未导入 PySide6。"""
    from module_loader import discover_sensor_plugins, build_registry

    records = discover_sensor_plugins(sensors_dir)
    ids = [r['spec'].id for r in records]
    assert 'demo_sensor' in ids, ids
    spec = next(r['spec'] for r in records if r['spec'].id == 'demo_sensor')
    assert spec.name == '模拟传感器'
    assert spec.category == 'chemistry'
    assert spec.home_group == 'chemistry'
    assert spec.home_description == '由内核 PLUGIN 声明生成的测试磁贴'
    assert spec.sidebar_label == '模拟实验'
    assert spec.ui.sidebar.show and spec.ui.sidebar.position == 'bottom'
    assert spec.ui.home.show and spec.ui.home.slot == 'grid'
    assert spec.ui.settings.show and spec.ui.settings.order == 35
    assert spec.ui.settings.builder == '_ui_settings.py:build_group'
    assert spec.search_aliases == ('demo', '模拟', '测试模块')
    assert (ids.index('current_sensor') < ids.index('demo_sensor')
            < ids.index('electronics_sensor')), ids
    assert 'PySide6' not in sys.modules, '无头发现阶段不应导入 PySide6'

    reg = build_registry(sensors_dir, log_enabled=False)
    assert 'demo_sensor' in reg.keys()
    assert 'PySide6' not in sys.modules, 'build_registry 不应导入 PySide6'
    print('[PASS] 无头发现/内核注册:', ids)


def gui_checks(app_dir, shot_dir=None):
    os.chdir(app_dir)
    import main as app_main
    from PySide6.QtWidgets import QApplication
    from core_ui import (restore_app_theme, load_embedded_font,
                         apply_app_font, app_cfg)
    from qfluentwidgets import SettingCardGroup

    app = QApplication(sys.argv)
    restore_app_theme()
    load_embedded_font()
    apply_app_font()
    # 跳过首次启动弹窗与默认数据接口自启动，避免离屏测试阻塞/占用端口
    app_cfg.showIntroOnStartup.value = False
    app_cfg.windowMaximized.value = False
    app_cfg.serverAutoStart.value = False

    window = app_main.MainWindow()
    window.resize(1280, 820)
    window.show()

    def pump(ms=350):
        end = time.time() + ms / 1000.0
        while time.time() < end:
            app.processEvents()
            time.sleep(0.02)

    pump(600)
    if shot_dir:
        window.navigationInterface.expand(useAni=False)
        pump(300)

    try:
        # 侧边栏：底部出现「模拟实验」
        nav_panel = window.navigationInterface.panel
        nav_hit = None
        for key, item in nav_panel.items.items():
            try:
                if item.widget.text() == '模拟实验':
                    nav_hit = (key, item.widget)
                    break
            except Exception:
                continue
        assert nav_hit is not None, '侧边栏未找到「模拟实验」'
        nav_key, nav_widget = nav_hit
        assert nav_panel.bottomLayout.indexOf(nav_widget) >= 0, \
            '「模拟实验」未渲染到底部区域'
        assert nav_widget.isVisible(), '「模拟实验」导航项不可见'
        print('[PASS] 侧边栏底部导航:', nav_key)

        # 主页：磁贴描述、SVG 图标、分组、order 排序、点击跳转
        home = window.modules['主页']
        tile = home._tiles.get('模拟传感器')
        assert tile is not None, '主页未生成模拟传感器磁贴'
        assert tile._desc == '由内核 PLUGIN 声明生成的测试磁贴', tile._desc
        assert tile._icon_info['spec'].id == 'demo_sensor'
        icon_path = app_main.module_icon_path(tile._icon_info)
        assert icon_path and icon_path.endswith(
            os.path.join('demo', 'assets', 'icon.svg')), icon_path
        assert not tile.icon_widget.icon.pixmap(28, 28).isNull(), 'SVG 图标未生效'
        assert home._phys_flow.indexOf(tile) < 0, 'chemistry 不应进入物理分组'
        demo_i = home._chem_flow.indexOf(tile)
        assert demo_i >= 0, '模拟传感器未进入化学分组'
        ph_tile = home._tiles.get('pH传感器')
        if ph_tile is not None and home._chem_flow.indexOf(ph_tile) >= 0:
            assert demo_i < home._chem_flow.indexOf(ph_tile), \
                'order=15 应排在 pH(order=40) 之前'
        assert tile.isVisible(), '主页磁贴不可见'
        print('[PASS] 主页磁贴: 描述/图标/化学分组/order 排序')

        # 搜索别名来自内核声明：demo 只命中模拟模块；真实模块的 HX711 命中 3 个模块
        home._apply_search_filter('demo')
        assert tile.isVisible(), '内核声明的 search_aliases 未参与搜索'
        assert all(not t.isVisible() for n, t in home._tiles.items()
                   if n != '模拟传感器')
        home._apply_search_filter('HX711')
        visible = {n for n, t in home._tiles.items() if t.isVisible()}
        assert {'力传感器', '电学综合', '电压传感器'} <= visible, visible
        home._apply_search_filter('')
        print('[PASS] 主页搜索别名来自 PLUGIN.search_aliases')

        window.switchTo(home)
        pump(500)
        if shot_dir:
            window.grab().save(os.path.join(shot_dir, 'plugin-fake-home.png'))

        home.on_module_clicked('模拟传感器')
        pump(400)
        fake_widget = window.modules.get('模拟传感器')
        assert fake_widget is not None
        assert window.stackedWidget.currentWidget() is fake_widget, \
            '主页点击未切换到模拟模块'
        assert getattr(fake_widget.kernel, 'key', '') == 'demo_sensor'
        print('[PASS] 主页磁贴点击跳转模块页面')
        if shot_dir:
            window.grab().save(os.path.join(shot_dir, 'plugin-fake-module.png'))

        # 设置页：模块声明的分组按 order 插在核心分组之间
        settings = window.modules['设置']
        lay = settings._content.layout()
        groups = []
        for i in range(lay.count()):
            w = lay.itemAt(i).widget()
            if isinstance(w, SettingCardGroup):
                groups.append(w)
        titles = [g.titleLabel.text() for g in groups]
        fake_group = next(
            (g for g in groups if g.titleLabel.text() == '模拟实验设置'), None)
        assert fake_group is not None, titles
        assert '数据与配置' in titles and '数据接口' in titles, titles
        i_data = titles.index('数据与配置')
        i_fake = titles.index('模拟实验设置')
        i_api = titles.index('数据接口')
        assert i_data < i_fake < i_api, titles
        assert len(fake_group.findChildren(app_main.SettingCard)) >= 2
        print('[PASS] 设置页分组排序:', ' -> '.join(titles))

        window.switchTo(settings)
        pump(400)
        if shot_dir:
            settings._scroll.ensureWidgetVisible(fake_group)
            pump(500)
            window.grab().save(os.path.join(shot_dir, 'plugin-fake-settings.png'))
            print('[PASS] 截图已保存到:', shot_dir)
    finally:
        window._exit_confirmed = True
        window.close()
        pump(150)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--screenshot-dir', default='',
                        help='保存渲染截图的目录（不填则不截图）')
    args = parser.parse_args()
    if args.screenshot_dir:
        os.makedirs(args.screenshot_dir, exist_ok=True)

    sandbox, app_dir = build_sandbox()
    old_cwd = os.getcwd()
    try:
        os.chdir(app_dir)
        sys.path.insert(0, app_dir)
        headless_checks(os.path.join(app_dir, 'sensors'))
        gui_checks(app_dir, args.screenshot_dir or None)
        print('ALL_SIM_TESTS_PASSED')
    finally:
        os.chdir(old_cwd)
        shutil.rmtree(sandbox, ignore_errors=True)


if __name__ == '__main__':
    main()
