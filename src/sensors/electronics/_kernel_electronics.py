# Copyright (c) 2026 wangzhidong2
# SPDX-License-Identifier: GPL-3.0-only

# -*- coding: utf-8 -*-
"""电学综合内核 — 纯 Python，不依赖 Qt。

电压与电流是两个**独立数据源**：各自选串口/模拟器、各自连接、各自校准
（电压侧分压比/放大倍数/去皮，电流侧 ACS712 量程/零点）。内核在时间轴上
把两路样本配对（容差 ``PAIR_TOL_S``），再由 U、I 派生：

- 等效电阻 R = U / I（电流近零时无意义，记 None）
- 电功率   P = U · I
- 累计电能 W = ∫P dt（焦耳，同时给出瓦时）
- 累计电荷 Q = ∫I dt（库仑，同时给出毫安时）

View（electronics_sensor.py）只负责控件；本文件负责配置、串口/模拟器、
换算、配对、积分、快照与 CSV。
"""


import numpy as np

from core import (
    MultiChannelKernel, ChannelBase, load_sensor_config, save_sensor_config,
    EVENT_CHANNELS_CHANGED, get_logger, CHANNEL_COLORS, SERIAL_AVAILABLE,
    PluginSpec, UiSpec, SidebarPlacement, HomePlacement, SettingsPlacement,
    WebPlacement, McpPlacement,
)

PLUGIN = PluginSpec(
    id='electronics_sensor',
    name='电学综合',
    description='电压/电流同步采集，计算电阻与电功率',
    icon='E',
    search_aliases=('electronics', '欧姆定律', '电阻', '电功率', '功率',
                    'ohm', 'power', 'ACS712', 'ADS1115', 'HX711', '伏安'),
    category='physics',
    view='electronics_sensor.py:ElectronicsSensorWidget',
    ui=UiSpec(
        sidebar=SidebarPlacement(show=True, order=20),
        home=HomePlacement(show=True, group='physics', order=20),
        settings=SettingsPlacement(show=False),
        webui=WebPlacement(show=True, order=20),
        mcp=McpPlacement(show=True),
    ),
)

log = get_logger('electronics_kernel')

CONFIG_KEY = 'electronics_sensor'

#: 两路角色（固定为这两路，不做任意多通道）
ROLE_VOLTAGE = 'voltage'
ROLE_CURRENT = 'current'
ROLE_LABELS = {ROLE_VOLTAGE: '电压源', ROLE_CURRENT: '电流源'}
ROLES = (ROLE_VOLTAGE, ROLE_CURRENT)

# ADC 位数 → 满量程计数值（2**bits - 1）
ADC_BITS_OPTIONS = {8: 255, 10: 1023, 12: 4095, 14: 16383, 16: 65535}
# ESP32 ADC 参考电压
VREF = 3.3

# ADS1115 可编程增益档位 → 满量程电压（有符号 16 位）
ADS1115_PGA_RANGES = {
    '±6.144V': 6.144,
    '±4.096V': 4.096,
    '±2.048V': 2.048,
    '±1.024V': 1.024,
    '±0.512V': 0.512,
    '±0.256V': 0.256,
}

# 电压采样方式
V_SOURCE_OPTIONS = {
    'ads1115': 'ADS1115 (16位)',
    'esp32': 'ESP32 内置 ADC',
    'hx711': 'HX711 (24位)',
}

# ACS712 量程参数：灵敏度（V/A）、标称量程（A）、说明
ACS712_RANGES = {
    '5A':  {'sensitivity': 0.185, 'range_a': 5,  'desc': 'ACS712ELC-05B  ±5A  185mV/A'},
    '20A': {'sensitivity': 0.100, 'range_a': 20, 'desc': 'ACS712ELC-20A  ±20A  100mV/A'},
    '30A': {'sensitivity': 0.066, 'range_a': 30, 'desc': 'ACS712ELC-30A  ±30A  66mV/A'},
}

#: 两路配对容差（秒）：超出此时间差视为「不同时刻」，不生成派生点
PAIR_TOL_S = 0.2
#: 积分断档上限（秒）：拔线/暂停的空档不计入电能与电荷
MAX_GAP_S = 5.0
#: 判定「电流近似为零」的阈值（安培）
R_CURRENT_EPS = 1e-5


class ElectronicsChannel(ChannelBase):
    """一路数据源（电压源或电流源），不持有任何 Qt 控件。

    两路共用同一个类，差异由 ``role`` 决定：电压路按 ADC→分压/放大换算成
    伏特，电流路按 ACS712 换算成安培。``data`` 存放本路工程量（V 或 A），
    并别名到 ``value_data`` 以复用基类的统计逻辑。
    """

    def __init__(self, cid, name, color, mode='serial', port='',
                 sample_interval_ms=100, visible=True, role=ROLE_VOLTAGE,
                 params=None):
        super().__init__(cid, name, color, mode=mode, port=port,
                         sample_interval_ms=sample_interval_ms,
                         visible=visible)

        p = params or {}
        self.role = role if role in ROLES else ROLE_VOLTAGE

        # ---- 电压侧参数 ----
        self.v_source = str(p.get('v_source', 'ads1115'))
        self.v_adc_bits = int(p.get('v_adc_bits', 12))
        self.divider_ratio = float(p.get('divider_ratio', 1.0))
        self.amp_ratio = float(p.get('amp_ratio', 1.0))
        self.ads1115_pga = p.get('ads1115_pga', '±6.144V')
        self.hx711_avdd = float(p.get('hx711_avdd', 5.0))
        self.hx711_channel = p.get('hx711_channel', 'B')
        self.v_tare_active = bool(p.get('v_tare_active', False))
        self.v_tare_offset = float(p.get('v_tare_offset', 0.0))

        # ---- 电流侧参数（ACS712）----
        self.acs_range = p.get('acs_range', '5A')
        self.vcc = float(p.get('vcc', 5.0))
        self.v_quiescent = float(p.get('v_quiescent', self.vcc / 2.0))
        self.i_divider_ratio = float(p.get('i_divider_ratio', 1.515))
        self.i_adc_bits = int(p.get('i_adc_bits', 12))
        self.i_zero_cal_active = bool(p.get('i_zero_cal_active', False))

        # ---- 本路数据（工程量：电压路存 V，电流路存 A）----
        self.data = []
        self.raw_seq = []
        # 基类统计/快照按 value_data 取数
        self.value_data = self.data
        self.raw_data = self.raw_seq


class ElectronicsKernel(MultiChannelKernel):
    """电学综合（欧姆定律 + 电功率）内核。"""

    key = 'electronics_sensor'
    title = '电学综合'
    x_label = '时间 (秒)'
    y_label = '电压 (V)'

    def raw_unit(self, channel=None):
        return 'ADC'

    def value_unit(self, channel=None):
        # 电压路 convert() 返回 V，电流路返回 A
        role = getattr(channel, 'role', ROLE_VOLTAGE)
        return 'V' if role == ROLE_VOLTAGE else 'A'

    CHANNEL_EXTRA_FIELDS = (
        'role',
        'v_source', 'v_adc_bits', 'divider_ratio', 'amp_ratio',
        'ads1115_pga', 'hx711_avdd', 'hx711_channel',
        'v_tare_active', 'v_tare_offset',
        'acs_range', 'vcc', 'v_quiescent', 'i_divider_ratio',
        'i_adc_bits', 'i_zero_cal_active',
    )

    #: 各参数属于哪一路（无 cid 时据此定位通道）
    VOLTAGE_FIELDS = frozenset((
        'v_source', 'v_adc_bits', 'divider_ratio', 'amp_ratio',
        'ads1115_pga', 'hx711_avdd', 'hx711_channel',
        'v_tare_active', 'v_tare_offset',
    ))
    CURRENT_FIELDS = frozenset((
        'acs_range', 'vcc', 'v_quiescent', 'i_divider_ratio',
        'i_adc_bits', 'i_zero_cal_active',
    ))

    # 换算法常量（View 读取用于下拉框/量程展示）
    ADC_BITS_OPTIONS = ADC_BITS_OPTIONS
    ADS1115_PGA_RANGES = ADS1115_PGA_RANGES
    ACS712_RANGES = ACS712_RANGES
    V_SOURCE_OPTIONS = V_SOURCE_OPTIONS
    VREF = VREF
    PAIR_TOL_S = PAIR_TOL_S

    # ---------------- 构造 / 配置 ----------------
    def __init__(self):
        super().__init__()
        # 模块级默认（旧配置兼容 / View 初值 / 新建通道的基准）
        self.v_source = 'ads1115'
        self.v_adc_bits = 12
        self.divider_ratio = 1.0
        self.amp_ratio = 1.0
        self.ads1115_pga = '±6.144V'
        self.hx711_avdd = 5.0
        self.hx711_channel = 'B'
        self.v_tare_active = False
        self.v_tare_offset = 0.0
        self.acs_range = '5A'
        self.vcc = 5.0
        self.v_quiescent = 2.5
        self.i_divider_ratio = 1.515
        self.i_adc_bits = 12
        self.i_zero_cal_active = False
        self.sample_interval_ms = 100

        # 派生序列（两路配对后才有值）
        self.d_t = []
        self.d_u = []
        self.d_i = []
        self.d_r = []
        self.d_p = []
        self.d_w = []
        self.d_q = []

        self.config = self.load_config()
        self._restore_channels()

    def load_config(self):
        config = load_sensor_config(CONFIG_KEY)
        if config:
            for f in self.CHANNEL_EXTRA_FIELDS:
                if f in config and f != 'role':
                    setattr(self, f, config[f])
            self.sample_interval_ms = config.get('sample_interval_ms', 100)
        return config

    def save_config(self):
        config = {f: getattr(self, f, None)
                  for f in self.CHANNEL_EXTRA_FIELDS if f != 'role'}
        return save_sensor_config(CONFIG_KEY, self.base_config(config))

    # ---------------- 通道 ----------------
    def create_channel(self, cid, name, color, mode, port,
                       sample_interval_ms, visible, params):
        return ElectronicsChannel(
            cid, name, color, mode=mode, port=port,
            sample_interval_ms=sample_interval_ms, visible=visible,
            role=params.get('role', ROLE_VOLTAGE), params=params)

    def channel_restore_params(self, item):
        """配置里的一路 dict → make_channel 的额外关键字（保持扁平）。"""
        return {f: item[f] for f in self.CHANNEL_EXTRA_FIELDS if f in item}

    def legacy_channel_params(self):
        return self._default_params(ROLE_VOLTAGE)

    def _default_params(self, role):
        p = {f: getattr(self, f) for f in self.CHANNEL_EXTRA_FIELDS
             if f != 'role'}
        p['role'] = role
        p['v_tare_active'] = False
        p['v_tare_offset'] = 0.0
        p['i_zero_cal_active'] = False
        return p

    def _restore_channels(self):
        """按配置重建通道；无配置时建「电压源 + 电流源」两路。"""
        saved = (self.config or {}).get('channels') or []
        if saved:
            for item in saved:
                mode = item.get('mode', 'serial')
                if mode != 'simulator' and not SERIAL_AVAILABLE:
                    mode = 'simulator'   # pyserial 缺失时优雅降级
                self.channels.append(self.make_channel(
                    name=item.get('name') or None,
                    color=item.get('color') or None,
                    mode=mode, port=item.get('port', ''),
                    baudrate=item.get('baudrate'),
                    sample_interval_ms=item.get('sample_interval_ms'),
                    visible=item.get('visible', True),
                    **self.channel_restore_params(item)))
            self._ensure_roles()
        else:
            mode = 'serial' if SERIAL_AVAILABLE else 'simulator'
            for role in ROLES:
                self.channels.append(self.make_channel(
                    name=ROLE_LABELS[role], mode=mode,
                    **self._default_params(role)))
        self.after_restore_channels()

    def _ensure_roles(self):
        """旧配置可能只有一路：补齐缺失的角色，保证 U 与 I 都存在。"""
        have = {ch.role for ch in self.channels}
        for role in ROLES:
            if role not in have:
                self.channels.append(self.make_channel(
                    name=ROLE_LABELS[role], **self._default_params(role)))

    def after_restore_channels(self):
        self.mirror_first_channel('sample_interval_ms')

    # ---------------- 角色定位 ----------------
    def voltage_channel(self):
        return next((ch for ch in self.channels if ch.role == ROLE_VOLTAGE),
                    None)

    def current_channel(self):
        return next((ch for ch in self.channels if ch.role == ROLE_CURRENT),
                    None)

    def channel_by_role(self, role):
        return (self.voltage_channel() if role == ROLE_VOLTAGE
                else self.current_channel())

    # ---------------- 电压换算 ----------------
    def voltage_full_scale(self, channel=None):
        """电压侧 ADC 输入端满量程（伏）与计数值，用于量程/分辨率展示。"""
        ch = channel or self.voltage_channel()
        if ch is None:
            return VREF, 4095.0
        if ch.v_source == 'ads1115':
            return (ADS1115_PGA_RANGES.get(ch.ads1115_pga, 6.144), 32768.0)
        if ch.v_source == 'hx711':
            gain = 128 if ch.hx711_channel == 'A' else 32
            return (ch.hx711_avdd / gain / 2, 8388608.0)
        return (VREF, float(ADC_BITS_OPTIONS.get(ch.v_adc_bits, 4095)))

    def adc_to_vadc(self, adc_value, channel=None):
        """电压 ADC 原始值 → ADC 引脚处电压（未还原分压/放大）。

        - ADS1115：16 位**有符号**补码，0 对应 0V，满码 FSR
        - HX711：24 位有符号补码，满码 = AVDD / 增益 / 2
        - ESP32 内置：无符号 0~2**bits-1，对应 0~VREF
        """
        ch = channel or self.voltage_channel()
        if ch is None:
            return 0.0
        if ch.v_source == 'ads1115':
            fsr = ADS1115_PGA_RANGES.get(ch.ads1115_pga, 6.144)
            return adc_value / 32768.0 * fsr
        if ch.v_source == 'hx711':
            gain = 128 if ch.hx711_channel == 'A' else 32
            return adc_value / 8388608.0 * (ch.hx711_avdd / gain / 2)
        max_adc = ADC_BITS_OPTIONS.get(ch.v_adc_bits, 4095)
        return adc_value / float(max_adc) * VREF

    def adc_to_voltage(self, adc_value, channel=None, apply_tare=True):
        """实际被测电压 = ADC 端电压 × 分压比 ÷ 放大倍数 -（可选）去皮零点。"""
        ch = channel or self.voltage_channel()
        if ch is None:
            return 0.0
        v = (self.adc_to_vadc(adc_value, ch)
             * ch.divider_ratio / ch.amp_ratio)
        if apply_tare and ch.v_tare_active:
            v -= ch.v_tare_offset
        return v

    # ---------------- 电流换算 ----------------
    def sensitivity_of(self, channel=None):
        """ACS712 灵敏度（V/A），按本路量程取。"""
        ch = channel or self.current_channel()
        key = ch.acs_range if ch is not None else '5A'
        return ACS712_RANGES.get(key, ACS712_RANGES['5A'])['sensitivity']

    def current_full_scale(self, channel=None):
        """电流侧 ADC 满量程计数值（无符号 0~max）。"""
        ch = channel or self.current_channel()
        bits = ch.i_adc_bits if ch is not None else 12
        return float(ADC_BITS_OPTIONS.get(bits, 4095))

    def adc_to_vsensor(self, adc_value, channel=None):
        """电流 ADC 原始值 → ACS712 输出端电压（还原分压电路）。"""
        ch = channel or self.current_channel()
        if ch is None:
            return 0.0
        v_adc = (adc_value / self.current_full_scale(ch)) * VREF
        return v_adc * ch.i_divider_ratio

    def adc_to_current(self, adc_value, channel=None):
        """电流 ADC 原始值 → 电流（安培，瞬时值）。

        公式：(ACS712 输出电压 - 零电流电压) / 灵敏度。
        """
        ch = channel or self.current_channel()
        if ch is None:
            return 0.0
        v_sensor = self.adc_to_vsensor(adc_value, ch)
        return (v_sensor - ch.v_quiescent) / self.sensitivity_of(ch)

    def current_measurable_range(self, channel=None):
        """按参数反算可测电流范围（安培）与满量程计数值。"""
        ch = channel or self.current_channel()
        if ch is None:
            return 0.0, 0.0, 4095.0
        sensitivity = self.sensitivity_of(ch)
        max_adc = self.current_full_scale(ch)
        v_sensor_max = VREF * ch.i_divider_ratio
        i_pos = (v_sensor_max - ch.v_quiescent) / sensitivity
        i_neg = (0.0 - ch.v_quiescent) / sensitivity
        return min(i_pos, i_neg), max(i_pos, i_neg), max_adc

    # ---------------- 派生量 ----------------
    @staticmethod
    def resistance_of(u, i):
        """等效电阻 R = U / I；电流近似为零时返回 None（无物理意义）。"""
        if u is None or i is None or abs(i) < R_CURRENT_EPS:
            return None
        return u / i

    def latest_values(self):
        """最新一对配对样本派生出的 U/I/R/P 与累计 W/Q。"""
        w_j = self.d_w[-1] if self.d_w else 0.0
        q_c = self.d_q[-1] if self.d_q else 0.0
        return {
            't': self.d_t[-1] if self.d_t else 0.0,
            'u': self.d_u[-1] if self.d_u else None,
            'i': self.d_i[-1] if self.d_i else None,
            'r': self.d_r[-1] if self.d_r else None,
            'p': self.d_p[-1] if self.d_p else None,
            'w_j': w_j,
            'wh': w_j / 3600.0,
            'q_c': q_c,
            'mah': q_c / 3.6,       # 1 C = 1 A·s = 1000/3600 mAh
            'points_n': len(self.d_t),
        }

    # ---------------- 解析 / 采样 ----------------
    def simulator_spec(self, channel):
        """模拟器参数：电压路给 ADC 原始量程，电流路围绕零电流点漂移。"""
        if channel.role == ROLE_VOLTAGE:
            if channel.v_source == 'ads1115':
                return {'value_min': -32767, 'value_max': 32767,
                        'start_value': 0,
                        'interval_ms': channel.sample_interval_ms}
            if channel.v_source == 'hx711':
                gain = 128 if channel.hx711_channel == 'A' else 32
                span = int(channel.hx711_avdd / gain / 2 / 0.0005)
                span = max(1000, min(span, 8000000))
                return {'value_min': -span, 'value_max': span,
                        'start_value': 0,
                        'interval_ms': channel.sample_interval_ms}
            max_adc = ADC_BITS_OPTIONS.get(channel.v_adc_bits, 4095)
            return {'value_min': 0, 'value_max': max_adc,
                    'start_value': max_adc / 2.0,
                    'interval_ms': channel.sample_interval_ms}

        # 电流路：零电流对应的 ADC 计数作为起点，围绕它小幅漂移
        max_adc = self.current_full_scale(channel)
        zero_adc = (channel.v_quiescent / max(1e-9, channel.i_divider_ratio)
                    / VREF * max_adc)
        return {'value_min': 0, 'value_max': int(max_adc),
                'start_value': max(0.0, min(max_adc, zero_adc)),
                'interval_ms': channel.sample_interval_ms}

    def decode_line(self, line, channel):
        """解析固件输出，返回本路对应的 ADC 原始值。

        支持两种固件输出：
        - `时间戳,ADC`：单通道固件（V_* / I_*）与模拟器
        - `时间戳,adc_v,adc_i`：一体固件（VI_*），按本路角色取对应字段
        """
        if ',' not in line:
            return None
        parts = line.split(',')
        try:
            if len(parts) >= 3:
                idx = 1 if channel.role == ROLE_VOLTAGE else 2
                return int(parts[idx])
            return int(parts[1])
        except (TypeError, ValueError):
            return None

    def convert(self, channel, raw):
        """ADC 原始值 → 本路工程量（电压路是 V，电流路是 A）。"""
        # 每个有效样本都进实时滚动窗口（未采集时也供校准使用）
        channel.live_window.append(int(raw))
        if channel.role == ROLE_VOLTAGE:
            return self.adc_to_voltage(raw, channel)
        return self.adc_to_current(raw, channel)

    def append_sample(self, channel, t, raw, value):
        """落一个样本到本路，并尝试与另一路配对生成派生点。"""
        channel.time_data.append(t)
        channel.raw_seq.append(int(raw))
        channel.data.append(value)
        self._append_derived(t)

    def clear_channel_data(self, channel):
        channel.time_data.clear()
        channel.raw_seq.clear()
        channel.data.clear()
        channel.last_sample_s = None
        channel.invalidate_stats()
        # 任一路清空都会让配对失效：派生序列整体清掉，避免留下半截数据
        self._clear_derived()

    def channel_values(self, channel):
        return channel.data

    def channel_info(self, channel):
        info = super().channel_info(channel)
        info['role'] = channel.role
        info['role_label'] = ROLE_LABELS.get(channel.role, channel.role)
        info['latest_raw'] = channel.raw_seq[-1] if channel.raw_seq else None
        if channel.role == ROLE_VOLTAGE:
            info.update({
                'v_source': channel.v_source,
                'divider_ratio': channel.divider_ratio,
                'amp_ratio': channel.amp_ratio,
                'ads1115_pga': channel.ads1115_pga,
                'v_tare_active': channel.v_tare_active,
                'v_tare_offset': channel.v_tare_offset,
            })
        else:
            info.update({
                'acs_range': channel.acs_range,
                'v_quiescent': channel.v_quiescent,
                'i_divider_ratio': channel.i_divider_ratio,
                'i_zero_cal_active': channel.i_zero_cal_active,
            })
        return info

    # ---------------- 配对与积分 ----------------
    def _clear_derived(self):
        for seq in (self.d_t, self.d_u, self.d_i, self.d_r,
                    self.d_p, self.d_w, self.d_q):
            seq.clear()

    def _append_derived(self, t):
        """两路各取最新样本，时间差在容差内就追加一个派生点。"""
        vch = self.voltage_channel()
        ich = self.current_channel()
        if vch is None or ich is None:
            return
        if not vch.time_data or not ich.time_data:
            return
        tv, u = vch.time_data[-1], vch.data[-1]
        ti, i = ich.time_data[-1], ich.data[-1]
        if abs(tv - ti) > PAIR_TOL_S:
            return                      # 两路不在同一时刻，先不派生
        t_pair = max(tv, ti)
        if self.d_t and t_pair <= self.d_t[-1]:
            return                      # 同一瞬间不重复追加（两路先后来）
        self._derive_point(t_pair, u, i)

    def _derive_point(self, t, u, i):
        """按一对 (u, i) 追加派生点并做梯形积分。"""
        p = u * i
        dw = dq = 0.0
        if self.d_t:
            dt = t - self.d_t[-1]
            if 0.0 < dt <= MAX_GAP_S:
                dw = 0.5 * (self.d_p[-1] + p) * dt
                dq = 0.5 * (self.d_i[-1] + i) * dt
        self.d_t.append(t)
        self.d_u.append(u)
        self.d_i.append(i)
        self.d_r.append(self.resistance_of(u, i))
        self.d_p.append(p)
        self.d_w.append((self.d_w[-1] if self.d_w else 0.0) + dw)
        self.d_q.append((self.d_q[-1] if self.d_q else 0.0) + dq)

    def _rebuild_derived(self):
        """按两路已有历史重建派生序列（校准参数变化后调用）。"""
        self._clear_derived()
        merged = []
        for ch in self.channels:
            for t, v in zip(ch.time_data, ch.data):
                merged.append((t, ch.role, v))
        if not merged:
            return
        merged.sort(key=lambda x: x[0])
        last = {}
        for t, role, val in merged:
            last[role] = (t, val)
            lu = last.get(ROLE_VOLTAGE)
            li = last.get(ROLE_CURRENT)
            if lu is None or li is None:
                continue
            if abs(lu[0] - li[0]) > PAIR_TOL_S:
                continue
            t_pair = max(lu[0], li[0])
            if self.d_t and t_pair <= self.d_t[-1]:
                continue
            self._derive_point(t_pair, lu[1], li[1])

    def recompute_all(self):
        """按当前校准参数重算两路工程量并重建派生序列。"""
        with self._lock:
            for ch in self.channels:
                if ch.role == ROLE_VOLTAGE:
                    ch.data[:] = [self.adc_to_voltage(r, ch)
                                  for r in ch.raw_seq]
                else:
                    ch.data[:] = [self.adc_to_current(r, ch)
                                  for r in ch.raw_seq]
                ch.invalidate_stats()
            self._rebuild_derived()

    # ---------------- 校准 ----------------
    def tare_voltage(self, cid=None):
        """电压路去皮：取最近 10 个样本的电压均值作为零点。"""
        ch = (self.get_channel(cid) if cid is not None
              else self.voltage_channel())
        if ch is None or ch.role != ROLE_VOLTAGE:
            return {'ok': False, 'error': 'channel_not_found',
                    'message': '电压源通道不存在'}
        if not ch.live_window:
            return {'ok': False,
                    'message': '还没有收到数据，等数据流入后再去皮'}
        pre = [self.adc_to_voltage(r, ch, apply_tare=False)
               for r in ch.live_window]
        ch.v_tare_offset = float(np.mean(pre))
        ch.v_tare_active = True
        self.recompute_all()
        self.save_config()
        self.notify_change(ch.id)
        log.info('电压去皮：%s 零点=%.6gV', ch.name, ch.v_tare_offset)
        return {'ok': True,
                'message': f'已去皮（{ch.name} 零点={ch.v_tare_offset:.6g}V）'}

    def clear_tare(self, cid=None):
        """取消电压去皮。"""
        ch = (self.get_channel(cid) if cid is not None
              else self.voltage_channel())
        if ch is None or ch.role != ROLE_VOLTAGE:
            return {'ok': False, 'error': 'channel_not_found',
                    'message': '电压源通道不存在'}
        ch.v_tare_active = False
        ch.v_tare_offset = 0.0
        self.recompute_all()
        self.save_config()
        self.notify_change(ch.id)
        return {'ok': True, 'message': f'已取消去皮（{ch.name}）'}

    def zero_cal_current(self, cid=None):
        """电流零点校准：取最近 10 个样本的 ACS712 输出电压均值。

        需在回路断开（零电流）时操作；校准后重算已有数据的 I/P/R/W/Q。
        """
        ch = (self.get_channel(cid) if cid is not None
              else self.current_channel())
        if ch is None or ch.role != ROLE_CURRENT:
            return {'ok': False, 'error': 'channel_not_found',
                    'message': '电流源通道不存在'}
        if not ch.live_window:
            return {'ok': False,
                    'message': '还没有收到数据，等数据流入后再做零点校准'}
        v_sensor = [self.adc_to_vsensor(r, ch) for r in ch.live_window]
        ch.v_quiescent = float(np.mean(v_sensor))
        ch.i_zero_cal_active = True
        self.recompute_all()
        self.save_config()
        self.notify_change(ch.id)
        log.info('电流零点校准：%s 零点=%.6gV', ch.name, ch.v_quiescent)
        return {'ok': True,
                'message': f'已校准零点（{ch.name} 零电流电压='
                           f'{ch.v_quiescent:.6g}V）'}

    def cancel_zero_cal_current(self, cid=None):
        """取消电流零点校准，退回 VCC/2。"""
        ch = (self.get_channel(cid) if cid is not None
              else self.current_channel())
        if ch is None or ch.role != ROLE_CURRENT:
            return {'ok': False, 'error': 'channel_not_found',
                    'message': '电流源通道不存在'}
        ch.v_quiescent = ch.vcc / 2.0
        ch.i_zero_cal_active = False
        self.recompute_all()
        self.save_config()
        self.notify_change(ch.id)
        return {'ok': True, 'message': f'已取消零点校准（{ch.name}）'}

    def reset_energy(self):
        """累计电能/电荷归零（保留曲线，仅从当前点重新计）。"""
        with self._lock:
            if not self.d_w:
                return {'ok': False, 'message': '还没有数据'}
            w0 = self.d_w[-1]
            q0 = self.d_q[-1]
            self.d_w[:] = [v - w0 for v in self.d_w]
            self.d_q[:] = [v - q0 for v in self.d_q]
        return {'ok': True, 'message': '累计电能与电荷已归零'}

    # ---------------- 读取 / 导出 ----------------
    def ai_data(self):
        if not self.d_t:
            return None
        latest = self.latest_values()
        vch = self.voltage_channel()
        ich = self.current_channel()

        def _f(v, unit, nd=4):
            return '—' if v is None else f'{v:.{nd}g}{unit}'

        return {
            'title': self.title,
            'x_label': self.x_label,
            'y_label': '电压 (V)',
            'points': list(zip(self.d_t, self.d_u)),
            'params': (
                f"电压源: {V_SOURCE_OPTIONS.get(vch.v_source) if vch else '—'}, "
                f"分压比={vch.divider_ratio if vch else '—'}, "
                f"放大倍数={vch.amp_ratio if vch else '—'}, "
                f"ADS1115 PGA={vch.ads1115_pga if vch else '—'}, "
                f"去皮={'开' if vch and vch.v_tare_active else '关'}; "
                f"电流源: ACS712 {ich.acs_range if ich else '—'}"
                f"({ACS712_RANGES.get(ich.acs_range, {}).get('sensitivity') if ich else '—'}V/A), "
                f"零电流电压={(ich.v_quiescent if ich else 0):.4g}V"
                f"({'已校准' if ich and ich.i_zero_cal_active else 'VCC/2'}), "
                f"电流分压比={ich.i_divider_ratio if ich else '—'}; "
                f"配对容差={PAIR_TOL_S * 1000:.0f}ms, "
                f"共{len(self.d_t)}组, "
                f"最新: U={_f(latest['u'], 'V')} I={_f(latest['i'], 'A')} "
                f"R={_f(latest['r'], 'Ω')} P={_f(latest['p'], 'W')} "
                f"W={latest['wh']:.6g}Wh Q={latest['mah']:.6g}mAh"),
        }

    def snapshot(self, points=0):
        snap = super().snapshot(points=points)
        snap['derived'] = self.latest_values()
        snap['pair_tol_s'] = PAIR_TOL_S
        snap['y_label'] = '电压 (V)'
        return snap

    def csv_header(self):
        return ['timestamp_s', 'voltage_v', 'current_a', 'resistance_ohm',
                'power_w', 'energy_j', 'charge_c']

    def csv_comments(self):
        vch = self.voltage_channel()
        ich = self.current_channel()
        lines = ['# PhysChem 电学综合（电压源 + 电流源配对）']
        if vch is not None:
            lines.append(
                '# 电压源=%s: 采样方式=%s, 分压比=%.6g, 放大倍数=%.6g, '
                'PGA=%s, 去皮%s(零点=%.6gV)'
                % (vch.name, V_SOURCE_OPTIONS.get(vch.v_source, vch.v_source),
                   vch.divider_ratio, vch.amp_ratio, vch.ads1115_pga,
                   '开' if vch.v_tare_active else '关', vch.v_tare_offset))
        if ich is not None:
            lines.append(
                '# 电流源=%s: ACS712 %s(%.3fV/A), 零电流电压=%.6gV, '
                '电流分压比=%.6g, 零点校准=%s'
                % (ich.name, ich.acs_range, self.sensitivity_of(ich),
                   ich.v_quiescent, ich.i_divider_ratio,
                   '是' if ich.i_zero_cal_active else '否'))
        lines.append('# 两路配对容差=%.0fms；电能/电荷为梯形积分，断档>%.0fs不计入'
                     % (PAIR_TOL_S * 1000, MAX_GAP_S))
        return lines

    def csv_text(self):
        """配对后的长表：一行一个 (U, I) 组。"""
        if not self.d_t:
            return ''
        lines = list(self.csv_comments())
        lines.append(','.join(self.csv_header()))
        for idx, t in enumerate(self.d_t):
            r = self.d_r[idx]
            lines.append(','.join([
                f'{t:.3f}',
                f'{self.d_u[idx]:.6g}',
                f'{self.d_i[idx]:.6g}',
                '' if r is None else f'{r:.6g}',
                f'{self.d_p[idx]:.6g}',
                f'{self.d_w[idx]:.6g}',
                f'{self.d_q[idx]:.6g}',
            ]))
        return '\n'.join(lines) + '\n'

    # ---------------- 网页参数卡 ----------------
    def _param_channel(self, pkey, cid=None):
        """定位参数所属通道：显式 cid 优先，否则按参数名判断角色。"""
        if cid is not None:
            ch = self.get_channel(cid)
            if ch is not None:
                return ch
        if pkey in self.VOLTAGE_FIELDS:
            return self.voltage_channel()
        if pkey in self.CURRENT_FIELDS:
            return self.current_channel()
        return None

    def parameter_schema(self):
        return [
            # ---- 电压源 ----
            {'scope': 'channel', 'key': 'v_source', 'label': '电压采样方式',
             'type': 'select',
             'options': [{'value': k, 'label': v}
                         for k, v in V_SOURCE_OPTIONS.items()],
             'hint': '作用于电压源；必须与电压固件的采集方案一致'},
            {'scope': 'channel', 'key': 'divider_ratio', 'label': '电压分压比',
             'type': 'number', 'min': 0.001, 'max': 1000, 'step': 0.001,
             'hint': '电压源：(R1+R2)/R2，未分压填 1'},
            {'scope': 'channel', 'key': 'amp_ratio', 'label': '电压放大倍数',
             'type': 'number', 'min': 0.001, 'max': 1000, 'step': 0.001,
             'hint': '电压源：有放大电路时填写'},
            {'scope': 'channel', 'key': 'v_adc_bits', 'label': '电压 ADC 位数',
             'type': 'select',
             'options': [{'value': str(k), 'label': f'{k} 位'}
                         for k in sorted(ADC_BITS_OPTIONS)],
             'hint': '电压源：仅在 ESP32 内置 ADC 方式下生效'},
            {'scope': 'channel', 'key': 'ads1115_pga', 'label': 'ADS1115 PGA',
             'type': 'select',
             'options': [{'value': k, 'label': k}
                         for k in ADS1115_PGA_RANGES],
             'hint': '电压源：必须与固件 #define PGA_RANGE 一致'},
            {'scope': 'channel', 'key': 'hx711_avdd', 'label': 'HX711 AVDD',
             'type': 'number', 'unit': 'V', 'min': 0.1, 'max': 30,
             'step': 0.1, 'hint': '电压源：仅 HX711 方式生效'},
            {'scope': 'channel', 'key': 'hx711_channel', 'label': 'HX711 通道',
             'type': 'select',
             'options': [{'value': 'B', 'label': 'B（增益 32）'},
                         {'value': 'A', 'label': 'A（增益 128）'}]},
            {'scope': 'channel', 'key': 'v_tare_active', 'label': '电压启用来皮',
             'type': 'boolean', 'hint': '电压源：扣掉去皮零点'},
            {'scope': 'channel', 'key': 'v_tare_offset', 'label': '电压零点',
             'type': 'number', 'unit': 'V', 'step': 0.000001},
            # ---- 电流源 ----
            {'scope': 'channel', 'key': 'acs_range', 'label': 'ACS712 量程',
             'type': 'select',
             'options': [{'value': k, 'label': v['desc']}
                         for k, v in ACS712_RANGES.items()],
             'hint': '作用于电流源'},
            {'scope': 'channel', 'key': 'vcc', 'label': 'ACS712 供电 VCC',
             'type': 'number', 'unit': 'V', 'min': 0.1, 'max': 30,
             'step': 0.1},
            {'scope': 'channel', 'key': 'v_quiescent', 'label': '零电流电压',
             'type': 'number', 'unit': 'V', 'min': 0.0, 'max': 30,
             'step': 0.0001, 'hint': '电流源：点「零点校准」自动写入'},
            {'scope': 'channel', 'key': 'i_divider_ratio', 'label': '电流分压比',
             'type': 'number', 'min': 0.001, 'max': 1000, 'step': 0.001,
             'hint': '电流源：ACS712 输出到 ADC 的分压还原比'},
            {'scope': 'channel', 'key': 'i_adc_bits', 'label': '电流 ADC 位数',
             'type': 'select',
             'options': [{'value': str(k), 'label': f'{k} 位'}
                         for k in sorted(ADC_BITS_OPTIONS)]},
            {'scope': 'channel', 'key': 'i_zero_cal_active',
             'label': '启用零点校准', 'type': 'boolean'},
        ]

    def parameter_values(self, cid=None):
        ch = (self.get_channel(cid) if cid is not None
              else self.voltage_channel())
        if ch is None:
            return {'values': {}, 'channel_values': {}, 'channel_id': None}
        fields = (self.VOLTAGE_FIELDS if ch.role == ROLE_VOLTAGE
                  else self.CURRENT_FIELDS)
        return {
            'values': {},
            'channel_values': {f: getattr(ch, f) for f in fields},
            'channel_id': ch.id,
            'role': ch.role,
        }

    def set_parameter(self, pkey, value, cid=None):
        """写单个参数；改换算参数后重算两路数据与派生序列。"""
        if pkey not in self.CHANNEL_EXTRA_FIELDS or pkey == 'role':
            return {'ok': False, 'error': 'unsupported_parameter',
                    'message': f'不支持的参数: {pkey}'}
        ch = self._param_channel(pkey, cid)
        if ch is None:
            return {'ok': False, 'error': 'channel_not_found',
                    'message': '对应的电压源/电流源通道不存在'}

        try:
            if pkey == 'v_source':
                val = str(value).strip()
                if val not in V_SOURCE_OPTIONS:
                    return {'ok': False, 'error': 'bad_value',
                            'message': '电压采样方式只能是 ADS1115 / ESP32 / HX711'}
            elif pkey == 'ads1115_pga':
                val = str(value).strip()
                if val not in ADS1115_PGA_RANGES:
                    return {'ok': False, 'error': 'bad_value',
                            'message': '未知的 PGA 量程: %s' % val}
            elif pkey == 'acs_range':
                val = str(value).strip().upper()
                if val not in ACS712_RANGES:
                    return {'ok': False, 'error': 'bad_value',
                            'message': 'ACS712 量程只能是 5A / 20A / 30A'}
            elif pkey == 'hx711_channel':
                val = str(value).strip().upper()
                if val not in ('A', 'B'):
                    return {'ok': False, 'error': 'bad_value',
                            'message': 'HX711 通道只能是 A / B'}
            elif pkey in ('v_adc_bits', 'i_adc_bits'):
                val = int(float(value))
                if val not in ADC_BITS_OPTIONS:
                    return {'ok': False, 'error': 'bad_value',
                            'message': 'ADC 位数不支持: %s' % val}
            elif pkey in ('v_tare_active', 'i_zero_cal_active'):
                val = self._as_bool(value)
            else:
                val = float(value)
                if not np.isfinite(val):
                    return {'ok': False, 'error': 'bad_value',
                            'message': '参数必须是有限数值'}
                if pkey in ('divider_ratio', 'amp_ratio',
                            'i_divider_ratio') and val <= 0:
                    return {'ok': False, 'error': 'bad_value',
                            'message': '分压比/放大倍数必须大于 0'}
        except (TypeError, ValueError):
            return {'ok': False, 'error': 'bad_value',
                    'message': '参数值格式错误: %r' % (value,)}

        setattr(ch, pkey, val)
        if pkey == 'vcc' and not ch.i_zero_cal_active:
            ch.v_quiescent = val / 2.0
        if pkey == 'i_zero_cal_active' and not val:
            ch.v_quiescent = ch.vcc / 2.0

        self.recompute_all()
        self.save_config()
        self.notify_change(ch.id)
        return {'ok': True, 'message': '已保存 %s' % pkey,
                'key': pkey, 'value': val, 'channel_id': ch.id}

    # ---------------- 专有动作 ----------------
    def sensor_actions(self):
        return ['zero_cal', 'cancel_zero_cal', 'tare', 'clear_tare',
                'reset_energy']

    def sensor_command(self, action, params):
        cid = params.get('channel_id', params.get('cid'))
        if action == 'zero_cal':
            return self.zero_cal_current(cid)
        if action == 'cancel_zero_cal':
            return self.cancel_zero_cal_current(cid)
        if action == 'tare':
            return self.tare_voltage(cid)
        if action == 'clear_tare':
            return self.clear_tare(cid)
        if action == 'reset_energy':
            return self.reset_energy()
        return None