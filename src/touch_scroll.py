# -*- coding: utf-8 -*-
"""全局触摸滚动支持。

只做一层很薄的输入适配：给页面级 ``SmoothScrollArea`` 的 viewport 挂上
QScroller 的 TouchGesture，让触屏上的单指拖动变成滚动，并由 Qt 负责
惯性、方向锁定与边界回弹。不改布局、控件尺寸或视觉样式。

安装方式（必须在 QApplication 创建之后、主窗口创建之前）::

    from touch_scroll import install_touch_scroll
    install_touch_scroll(app)

注意：只处理 ``SmoothScrollArea``（主页 / 设置页 / 模块页 / 弹窗的页面级
滚动容器）。不要对所有 QAbstractScrollArea 挂：``FluentCard`` 等卡片本身
也继承 QScrollArea，并且它们的 wheelEvent 会显式转交父级滚动区（见
``core_ui.FluentCard.wheelEvent``）；若在它们上面也装 QScroller，触摸拖动
时内外两个 scroller 会同时进入 Dragging，反而滚不动页面。
"""

from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import QApplication, QScroller

from core import get_logger
from qfluentwidgets import SmoothScrollArea

log = get_logger('touch_scroll')


def enable_touch_scroll(widget):
    """给页面级 SmoothScrollArea 开启单指触摸滚动；无需开启时返回 False。"""
    if not isinstance(widget, SmoothScrollArea):
        return False
    viewport = widget.viewport()
    if viewport is None or QScroller.hasScroller(viewport):
        return False
    QScroller.grabGesture(viewport, QScroller.ScrollerGestureType.TouchGesture)
    return True


class TouchScrollSupport(QObject):
    """QApplication 事件过滤器：为页面级滚动容器安装 QScroller 触摸手势。"""

    def __init__(self, app):
        super().__init__(app)
        self._app = app
        app.installEventFilter(self)

    def eventFilter(self, watched, event):
        et = event.type()
        if et in (QEvent.Type.Polish, QEvent.Type.Show):
            try:
                enable_touch_scroll(watched)
            except Exception as exc:  # 不能让滚动增强拖垮主界面
                log.warning('开启触摸滚动失败 %s: %s',
                            type(watched).__name__, exc)
        return False


def install_touch_scroll(app=None):
    """在主程序启动时安装一次；返回过滤器对象（需由 app 持有引用）。"""
    if app is None:
        app = QApplication.instance()
    if app is None:
        return None
    existing = getattr(app, '_touch_scroll_support', None)
    if existing is not None:
        return existing
    support = TouchScrollSupport(app)
    app._touch_scroll_support = support
    # 已经存在的控件（一般此时还没有）也尽量补挂。
    for widget in app.allWidgets():
        try:
            enable_touch_scroll(widget)
        except Exception:
            pass
    return support
