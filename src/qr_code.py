# Copyright (c) 2026 wangzhidong2
# SPDX-License-Identifier: GPL-3.0-only

# -*- coding: utf-8 -*-
"""极简纯 Python QR 码生成器（字节模式，纠错等级 M，版本 1~10）。

只依赖标准库，用于主页「数据接口」卡片生成局域网访问二维码；
不引入 qrcode / segno 等第三方依赖，离线可用。
"""


#: 各版本在纠错等级 M 下的 RS 分块表：(块数, 总码字数, 数据码字数)
_RS_BLOCKS_M = {
    1: ((1, 26, 16),),
    2: ((1, 44, 28),),
    3: ((1, 70, 44),),
    4: ((2, 50, 32),),
    5: ((2, 67, 43),),
    6: ((4, 43, 27),),
    7: ((4, 49, 31),),
    8: ((2, 60, 38), (2, 61, 39)),
    9: ((3, 58, 36), (2, 59, 37)),
    10: ((4, 69, 43), (1, 70, 44)),
}

_MAX_VERSION = 10


class QRCodeError(ValueError):
    """内容过长或无法生成二维码。"""


def _build_gf_tables():
    exp = [0] * 512
    log = [0] * 256
    x = 1
    for i in range(255):
        exp[i] = x
        log[x] = i
        x <<= 1
        if x & 0x100:
            x ^= 0x11D
    for i in range(255, 512):
        exp[i] = exp[i - 255]
    return exp, log


_GF_EXP, _GF_LOG = _build_gf_tables()


def _gf_mul(a, b):
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_generator(degree):
    """生成 degree 次 Reed-Solomon 生成多项式（高次在前）。"""
    poly = [1]
    for i in range(degree):
        root = _GF_EXP[i]
        nxt = [0] * (len(poly) + 1)
        for j, coeff in enumerate(poly):
            nxt[j] ^= coeff
            nxt[j + 1] ^= _gf_mul(coeff, root)
        poly = nxt
    return poly


def _rs_remainder(data, ec_len):
    gen = _rs_generator(ec_len)
    rem = [0] * ec_len
    for byte in data:
        factor = byte ^ rem[0]
        rem = rem[1:] + [0]
        if factor:
            for i in range(ec_len):
                rem[i] ^= _gf_mul(gen[i + 1], factor)
    return rem


def _blocks(version):
    """展开某版本的 RS 分块列表：[(总码字数, 数据码字数), ...]。"""
    expanded = []
    for count, total, data in _RS_BLOCKS_M[version]:
        expanded.extend([(total, data)] * count)
    return expanded


def _data_capacity(version):
    return sum(data for _total, data in _blocks(version))


def _choose_version(byte_len):
    for version in range(1, _MAX_VERSION + 1):
        cci = 8 if version <= 9 else 16
        if 4 + cci + byte_len * 8 <= _data_capacity(version) * 8:
            return version
    raise QRCodeError("内容过长，无法生成二维码（最多 %d 字节）"
                      % ((_data_capacity(_MAX_VERSION) * 8 - 4 - 16) // 8))


def _encode_codewords(text, version):
    """字节模式编码 → 交织后的完整码字序列（数据 + 纠错）。"""
    data = text.encode('utf-8')
    capacity_bits = _data_capacity(version) * 8
    bits = []

    def put(value, length):
        for shift in range(length - 1, -1, -1):
            bits.append((value >> shift) & 1)

    put(0x4, 4)   # 字节模式
    put(len(data), 8 if version <= 9 else 16)
    for byte in data:
        put(byte, 8)
    bits.extend([0] * min(4, capacity_bits - len(bits)))   # 终止符
    while len(bits) % 8:
        bits.append(0)
    pad = 0xEC
    while len(bits) < capacity_bits:
        put(pad, 8)
        pad ^= 0xFD   # 0xEC ⇄ 0x11 交替

    codewords = []
    for i in range(0, len(bits), 8):
        byte = 0
        for bit in bits[i:i + 8]:
            byte = (byte << 1) | bit
        codewords.append(byte)

    data_blocks, ec_blocks = [], []
    offset = 0
    for total, data_count in _blocks(version):
        block = codewords[offset:offset + data_count]
        offset += data_count
        data_blocks.append(block)
        ec_blocks.append(_rs_remainder(block, total - data_count))

    interleaved = []
    for i in range(max(len(b) for b in data_blocks)):
        for block in data_blocks:
            if i < len(block):
                interleaved.append(block[i])
    for i in range(max(len(b) for b in ec_blocks)):
        for block in ec_blocks:
            if i < len(block):
                interleaved.append(block[i])
    return interleaved


def _alignment_positions(version):
    if version == 1:
        return []
    num = version // 7 + 2
    if version == 32:
        step = 26
    else:
        step = ((version * 4 + num * 2 + 1) // (num * 2 - 2)) * 2
    result = [6]
    pos = version * 4 + 10
    for _ in range(num - 1):
        result.insert(1, pos)
        pos -= step
    return result


def _format_bits(mask):
    # 纠错等级 M 的格式指示位为 00
    data = (0b00 << 3) | mask
    rem = data
    for _ in range(10):
        rem = (rem << 1) ^ ((rem >> 9) * 0x537)
    return ((data << 10) | rem) ^ 0x5412


def _version_bits(version):
    rem = version
    for _ in range(12):
        rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
    return (version << 12) | rem


def _mask_bit(mask, row, col):
    if mask == 0:
        return (row + col) % 2 == 0
    if mask == 1:
        return row % 2 == 0
    if mask == 2:
        return col % 3 == 0
    if mask == 3:
        return (row + col) % 3 == 0
    if mask == 4:
        return (row // 2 + col // 3) % 2 == 0
    if mask == 5:
        return (row * col) % 2 + (row * col) % 3 == 0
    if mask == 6:
        return ((row * col) % 2 + (row * col) % 3) % 2 == 0
    return ((row * col) % 3 + (row + col) % 2) % 2 == 0


def _build_matrix(version, codewords, mask):
    size = version * 4 + 17
    modules = [[False] * size for _ in range(size)]
    is_func = [[False] * size for _ in range(size)]

    def set_func(x, y, dark):
        modules[y][x] = bool(dark)
        is_func[y][x] = True

    # 三个定位图案（含分隔符）
    for cx, cy in ((3, 3), (size - 4, 3), (3, size - 4)):
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                x, y = cx + dx, cy + dy
                if 0 <= x < size and 0 <= y < size:
                    dist = max(abs(dx), abs(dy))
                    set_func(x, y, dist not in (2, 4))

    # 校正图案
    positions = _alignment_positions(version)
    for x in positions:
        for y in positions:
            if is_func[y][x]:
                continue
            for dy in range(-2, 3):
                for dx in range(-2, 3):
                    set_func(x + dx, y + dy,
                             max(abs(dx), abs(dy)) != 1)

    # 时序图案
    for i in range(size):
        if not is_func[6][i]:
            set_func(i, 6, i % 2 == 0)
        if not is_func[i][6]:
            set_func(6, i, i % 2 == 0)

    # 格式信息
    fmt = _format_bits(mask)
    for i in range(15):
        bit = (fmt >> i) & 1
        if i < 6:
            set_func(8, i, bit)
        elif i < 8:
            set_func(8, i + 1, bit)
        else:
            set_func(8, size - 15 + i, bit)
    for i in range(15):
        bit = (fmt >> i) & 1
        if i < 8:
            set_func(size - 1 - i, 8, bit)
        elif i < 9:
            set_func(7, 8, bit)
        else:
            set_func(14 - i, 8, bit)
    set_func(8, size - 8, True)   # 固定深色模块

    # 版本信息（版本 7 及以上）
    if version >= 7:
        vbits = _version_bits(version)
        for i in range(18):
            bit = (vbits >> i) & 1
            set_func(i % 3 + size - 11, i // 3, bit)
            set_func(i // 3, i % 3 + size - 11, bit)

    # 数据位：按列对蛇形填充，跳过功能区并应用掩码
    data_bits = []
    for byte in codewords:
        for shift in range(7, -1, -1):
            data_bits.append((byte >> shift) & 1)
    idx = 0
    right = size - 1
    while right >= 1:
        if right == 6:
            right = 5
        upward = ((right + 1) & 2) == 0
        for vert in range(size):
            for j in range(2):
                x = right - j
                y = (size - 1 - vert) if upward else vert
                if is_func[y][x]:
                    continue
                dark = bool(data_bits[idx]) if idx < len(data_bits) else False
                if _mask_bit(mask, y, x):
                    dark = not dark
                modules[y][x] = dark
                idx += 1
        right -= 2
    return modules


def _penalty(modules):
    """按 ISO/IEC 18004 四条规则计算掩码罚分。"""
    size = len(modules)
    score = 0

    # 规则 1：同色连续段
    for line in list(modules) + [
            [modules[r][c] for r in range(size)] for c in range(size)]:
        run_color = line[0]
        run_len = 1
        for cell in line[1:]:
            if cell == run_color:
                run_len += 1
            else:
                if run_len >= 5:
                    score += 3 + (run_len - 5)
                run_color, run_len = cell, 1
        if run_len >= 5:
            score += 3 + (run_len - 5)

    # 规则 2：2×2 同色块
    for r in range(size - 1):
        row = modules[r]
        nxt = modules[r + 1]
        for c in range(size - 1):
            if row[c] == row[c + 1] == nxt[c] == nxt[c + 1]:
                score += 3

    # 规则 3：类似定位图案的 1:1:3:1:1 序列
    for line in list(modules) + [
            [modules[r][c] for r in range(size)] for c in range(size)]:
        for i in range(size - 10):
            seg = line[i:i + 11]
            if (not seg[1] and seg[4] and not seg[5] and seg[6]
                    and not seg[9]):
                if ((seg[0] and seg[2] and seg[3]
                     and not seg[7] and not seg[8] and not seg[10])
                        or (not seg[0] and not seg[2] and not seg[3]
                            and seg[7] and seg[8] and seg[10])):
                    score += 40

    # 规则 4：明暗比例偏差
    dark = sum(1 for row in modules for cell in row if cell)
    percent = dark / float(size * size)
    score += int(abs(percent * 100 - 50) / 5) * 10
    return score


def qr_matrix(text):
    """把文本编码为 QR 码矩阵（不含静区），返回 list[list[bool]]。

    使用字节模式、纠错等级 M；调用方可自行按模块尺寸缩放绘制。
    """
    raw = text.encode('utf-8')
    version = _choose_version(len(raw))
    codewords = _encode_codewords(text, version)
    best = None
    best_score = None
    for mask in range(8):
        matrix = _build_matrix(version, codewords, mask)
        score = _penalty(matrix)
        if best_score is None or score < best_score:
            best, best_score = matrix, score
    return best
