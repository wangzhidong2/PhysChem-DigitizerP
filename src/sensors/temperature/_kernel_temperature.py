# Copyright (c) 2026 wangzhidong2
# SPDX-License-Identifier: GPL-3.0-only

# -*- coding: utf-8 -*-
"""DS18B20 温度传感器内核 — 纯 Python，不依赖 Qt。

负责通道配置、串口/模拟器传输、温度解析、单点偏移校准、缓存、快照与
CSV。View（temperature_sensor.py）只负责控件。
"""

import math

from core import (
    MultiChannelKernel, ChannelBase, load_sensor_config, save_sensor_config,
    get_logger, CHANNEL_COLORS,
    PluginSpec, UiSpec, SidebarPlacement, HomePlacement, SettingsPlacement,
    WebPlacement, McpPlacement,
)

PLUGIN = PluginSpec(
    id='temperature_sensor',
    name='温度传感器',
    description='DS18B20 温度采集与换算',
    icon='T',
    search_aliases=('temperature', 'DS18B20', '测温', '温度计', '1-Wire'),
    icon_file='icon.svg',
    category='physics',
    view='temperature_sensor.py:TemperatureSensorWidget',
    ui=UiSpec(
        sidebar=SidebarPlacement(show=True, order=50),
        home=HomePlacement(show=True, group='physics', order=50),
        settings=SettingsPlacement(show=False),
        webui=WebPlacement(show=True, order=50),
        mcp=McpPlacement(show=True),
    ),
)

log = get_logger('temperature_sensor_kernel')

CONFIG_KEY = 'temperature_sensor'

CHANNEL_COLORS = CHANNEL_COLORS

# DS18B20 物理量程（℃）与 12 位分辨率下的最小步进
TEMP_MIN_C = -55.0
TEMP_MAX_C = 125.0
TEMP_RESOLUTION_C = 0.0625
# 单点偏移校准允许范围（℃）
OFFSET_LIMIT_C = 10.0
# 12 位转换约需 750ms，默认 1s 采样
DEFAULT_SAMPLE_INTERVAL_MS = 1000


class TemperatureChannel(ChannelBase):
    """一路 DS18B20 连接的数据模型（不持有任何 Qt 控件）。"""

    def __init__(self, cid, name, color, mode='serial', port='',
                 sample_interval_ms=DEFAULT_SAMPLE_INTERVAL_MS, visible=True,
                 offset_c=0.0):
        super().__init__(cid, name, color, mode=mode, port=port,
                         sample_interval_ms=sample_interval_ms,
                         visible=visible)
        self.offset_c = float(offset_c or 0.0)

        self.temp_data = []
        self.sensor_temp_data = []
        # 基类 channel_info / clear 使用这两个名字；保持别名
        self.raw_data = self.sensor_temp_data
        self.value_data = self.temp_data


class TemperatureKernel(MultiChannelKernel):
    """DS18B20 温度传感器内核。"""

    CHANNEL_EXTRA_FIELDS = ('offset_c',)

    def create_channel(self, cid, name, color, mode, port,
                       sample_interval_ms, visible, params):
        return TemperatureChannel(
            cid, name, color, mode=mode, port=port,
            sample_interval_ms=sample_interval_ms, visible=visible,
            offset_c=params.get('offset_c', 0.0))

    def channel_restore_params(self, item):
        return {'offset_c': item.get('offset_c', 0.0)}

    def legacy_channel_params(self):
        return {'offset_c': self.offset_c}

    def after_restore_channels(self):
        self.mirror_first_channel('offset_c', 'sample_interval_ms')

    def csv_comments(self):
        lines = []
        for ch in self.channels:
            lines.append(f'# {ch.name}: 温度偏移 {ch.offset_c:+.2f} ℃')
        return lines

    def csv_header(self):
        return ['channel', 'timestamp_s', 'sensor_temp_c', 'temperature_c']

    def csv_row_values(self, ch, i):
        t = ch.time_data[i] if i < len(ch.time_data) else 0.0
        raw = ch.sensor_temp_data[i] if i < len(ch.sensor_temp_data) else 0.0
        value = ch.temp_data[i] if i < len(ch.temp_data) else 0.0
        return [ch.name, f'{t:.3f}', f'{raw:.3f}', f'{value:.3f}']

    key = CONFIG_KEY
    title = '温度传感器'
    x_label = '时间 (秒)'
    y_label = '温度 (℃)'

    def raw_unit(self, channel=None):
        # sensor_temp_data 存的是传感器温度（℃），不是 ADC 计数
        return '℃'

    def value_unit(self, channel=None):
        return '℃'

    def __init__(self):
        super().__init__()
        # 模块级镜像字段（旧配置兼容；第 1 路为准）
        self.offset_c = 0.0
        self.sample_interval_ms = DEFAULT_SAMPLE_INTERVAL_MS
        self.config = self.load_config()
        self._restore_channels()

    # ---------------- 配置 ----------------
    def load_config(self):
        config = load_sensor_config(CONFIG_KEY)
        if config:
            self.sample_interval_ms = config.get(
                'sample_interval_ms', DEFAULT_SAMPLE_INTERVAL_MS)
            self.offset_c = float(config.get('offset_c', 0.0) or 0.0)
        return config

    def save_config(self):
        first = self.channels[0] if self.channels else None
        config = {'offset_c': (first.offset_c if first else self.offset_c)}
        return save_sensor_config(CONFIG_KEY, self.base_config(config))

    # ---------------- 校准 / 物理 ----------------
    @staticmethod
    def _clamp_temp(value):
        return max(TEMP_MIN_C, min(TEMP_MAX_C, float(value)))

    def set_offset(self, cid, offset_c):
        """设置一路的温度偏移（校准值 = 传感器读数 + 偏移），并重算已采数据。"""
        ch = self.get_channel(cid)
        if ch is None:
            return {'ok': False, 'error': 'channel_not_found',
                    'message': '通道不存在'}
        try:
            value = float(offset_c)
        except (TypeError, ValueError):
            return {'ok': False, 'error': 'bad_offset',
                    'message': '偏移必须是数字'}
        if not math.isfinite(value):
            return {'ok': False, 'error': 'bad_offset',
                    'message': '偏移必须是有限数字'}
        value = round(max(-OFFSET_LIMIT_C, min(OFFSET_LIMIT_C, value)), 3)
        ch.offset_c = value
        # 偏移变化后，已采集的曲线整体平移，避免历史点与新点基准不一致
        ch.temp_data[:] = [self._clamp_temp(raw + value)
                           for raw in ch.sensor_temp_data]
        # 长度不变但值整体平移：增量统计缓存必须失效
        ch.invalidate_stats()
        if self.channels and ch is self.channels[0]:
            self.offset_c = value
        self.save_config()
        self._publish('channels_changed', cid)
        return {'ok': True, 'offset_c': value,
                'message': f'{ch.name} 温度偏移已设为 {value:+.2f} ℃'}

    def get_offset(self, cid):
        ch = self.get_channel(cid)
        if ch is None:
            return {'ok': False, 'error': 'channel_not_found',
                    'message': '通道不存在'}
        return {'ok': True, 'channel_id': ch.id, 'name': ch.name,
                'offset_c': ch.offset_c}

    def zero_calibrate(self, cid=None):
        """以当前传感器读数作为 0℃ 零点（冰水单点校准）。

        cid 为 None 时对所有有读数的通道分别归零（各路独立）；WebUI 的
        「零点校准」按钮不带参数，走的就是这条路径。
        """
        targets = ([self.get_channel(cid)] if cid is not None
                   else list(self.channels))
        applied = []
        skipped = []
        for ch in targets:
            if ch is None or not ch.sensor_temp_data:
                continue
            reading = ch.sensor_temp_data[-1]
            if abs(reading) > OFFSET_LIMIT_C:
                skipped.append(
                    f'{ch.name} 读数 {reading:.2f}℃ 超出偏移范围 '
                    f'±{OFFSET_LIMIT_C:g}℃')
                continue
            ch.offset_c = round(-reading, 3)
            ch.temp_data[:] = [self._clamp_temp(raw + ch.offset_c)
                               for raw in ch.sensor_temp_data]
            # 长度不变但值整体平移：增量统计缓存必须失效
            ch.invalidate_stats()
            if self.channels and ch is self.channels[0]:
                self.offset_c = ch.offset_c
            applied.append(ch.name)
        if not applied:
            return {'ok': False, 'error': 'no_reading',
                    'message': '；'.join(skipped) or
                    '暂无可用温度读数，无法零点校准'}
        self.save_config()
        self._publish('channels_changed', cid)
        message = '已零点校准: ' + '、'.join(applied)
        if skipped:
            message += '；跳过: ' + '；'.join(skipped)
        return {'ok': True, 'message': message, 'channels': applied}

    # ---------------- 解析 / 采样 ----------------
    def simulator_spec(self, channel):
        return {
            'value_min': -10,
            'value_max': 40,
            'interval_ms': channel.sample_interval_ms,
            'start_value': 25,
        }

    def decode_line(self, line, channel):
        if ',' not in line:
            return None
        parts = line.split(',')
        if len(parts) != 2:
            return None
        try:
            temp = float(parts[1])
        except ValueError:
            return None
        if not math.isfinite(temp):
            return None
        if temp < TEMP_MIN_C or temp > TEMP_MAX_C:
            return None
        return temp

    def convert(self, channel, raw):
        return self._clamp_temp(raw + channel.offset_c)

    def append_sample(self, channel, t, raw, value):
        channel.time_data.append(t)
        channel.sensor_temp_data.append(float(raw))
        channel.temp_data.append(value)

    def clear_channel_data(self, channel):
        channel.time_data.clear()
        channel.sensor_temp_data.clear()
        channel.temp_data.clear()
        channel.last_sample_s = None

    def channel_values(self, channel):
        return channel.temp_data

    def channel_info(self, channel):
        info = super().channel_info(channel)
        info['offset_c'] = channel.offset_c
        info['latest_raw'] = (
            channel.sensor_temp_data[-1] if channel.sensor_temp_data else None)
        return info

    # ---------------- 快照 / 导出 ----------------
    def ai_data(self):
        active = [ch for ch in self.channels if ch.temp_data]
        if not active:
            return None
        main = max(active, key=lambda c: len(c.temp_data))
        channels_desc = '、'.join(
            f'{ch.name}[{len(ch.temp_data)}点]' for ch in active)
        return {
            'title': self.title,
            'x_label': self.x_label,
            'y_label': self.y_label,
            'points': list(zip(main.time_data, main.temp_data)),
            'params': (
                f'传感器=DS18B20 单总线数字温度传感器, '
                f'量程={TEMP_MIN_C:g}~{TEMP_MAX_C:g}℃, '
                f'分辨率={TEMP_RESOLUTION_C:g}℃（12 位）, '
                f'出厂精度=±0.5℃（-10~+85℃）, '
                f'主分析通道={main.name}, '
                f'温度偏移={main.offset_c:+.2f}℃（显示值 = 传感器读数 + 偏移）, '
                f'多路连接: 共{len(active)}路（{channels_desc}），各路偏移独立, '
                f'采样间隔={main.sample_interval_ms}ms（各路独立）'),
        }

    # ---------------- 网页参数卡 ----------------
    def parameter_schema(self):
        return [{
            'scope': 'channel', 'key': 'offset_c', 'label': '温度偏移',
            'type': 'number', 'unit': '℃',
            'min': -OFFSET_LIMIT_C, 'max': OFFSET_LIMIT_C, 'step': 0.1,
            'hint': '显示值 = 传感器读数 + 偏移；'
                    '冰水单点校准可设为 0 − 传感器读数',
        }]

    def _param_channel(self, cid=None):
        if cid is not None:
            return self.get_channel(cid)
        return self.channels[0] if self.channels else None

    def parameter_values(self, cid=None):
        ch = self._param_channel(cid)
        if ch is None:
            return {'channel_id': None, 'values': {}, 'channel_values': {}}
        return {
            'channel_id': ch.id,
            'values': {},
            'channel_values': {'offset_c': float(ch.offset_c)},
        }

    def set_parameter(self, key, value, cid=None):
        ch = self._param_channel(cid)
        if ch is None:
            return {'ok': False, 'error': 'channel_not_found',
                    'message': '通道不存在'}
        if key == 'offset_c':
            try:
                offset = float(value)
            except (TypeError, ValueError):
                return {'ok': False, 'error': 'bad_value',
                        'message': '温度偏移必须是数字'}
            if not math.isfinite(offset) or abs(offset) > OFFSET_LIMIT_C:
                return {'ok': False, 'error': 'bad_value',
                        'message': f'温度偏移必须在 ±{OFFSET_LIMIT_C:g}℃ 内'}
            return self.set_offset(ch.id, offset)
        return {'ok': False, 'error': 'unsupported_parameter',
                'message': f'不支持的参数: {key}'}

    # ---------------- 命令 ----------------
    def sensor_actions(self):
        # 偏移属于参数卡（parameter_schema）；动作列表只暴露无参的零点校准
        return ['zero_cal']

    def sensor_command(self, action, params):
        cid = params.get('channel_id', params.get('cid'))
        if action == 'zero_cal':
            return self.zero_calibrate(cid)
        ch = (self.get_channel(cid) if cid is not None
              else (self.channels[0] if self.channels else None))
        if ch is None:
            return {'ok': False, 'message': '通道不存在'}
        if action == 'get_offset':
            return self.get_offset(ch.id)
        if action == 'set_offset':
            if 'offset_c' not in params:
                return {'ok': False, 'message': '缺少偏移 offset_c'}
            return self.set_offset(ch.id, params.get('offset_c'))
        return None
